# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
import trytond.config as config
from trytond.model import ModelSQL, ModelView, MatchMixin, Unique, fields
from trytond.pyson import Eval, Id, If, Bool
from trytond.pool import PoolMeta

DIGITS = config.getint('digits', 'unit_price_digits', default=4)

INVOICE_METHOD = [
    ('working_shift', 'Working Shifts'),
    ('intervention', 'Interventions'),
    ]


class Contract(ModelSQL, ModelView):
    'Working Shift Contract'
    __name__ = 'working_shift.contract'
    name = fields.Char('Name', required=True)
    party = fields.Many2One('party.party', 'Party', required=True)
    invoicing_method = fields.Selection(INVOICE_METHOD, 'Invoicing Method',
        required=True)
    requires_interventions = fields.Boolean('Requires Interventions', domain=[
            If(Eval('invoicing_method') == 'intervention',
                ('requires_interventions', '=', True),
                ()),
            ],
        states={
            'editable': Eval('invoicing_method') != 'intervention',
            },
        help='A Working Shift in a contract which requires interventions will '
        'show the user a warning if he closes it without creating any '
        'intervention.')
    working_shift_rules = fields.One2Many(
        'working_shift.contract.working_shift_rule',
        'contract', 'Working Shift Rules', states={
            'invisible': Eval('invoicing_method') != 'working_shift',
            })
    intervention_rules = fields.One2Many(
        'working_shift.contract.intervention_rule',
        'contract', 'Intervention Rules', states={
            'invisible': Eval('invoicing_method') != 'intervention',
            })
    intervention_fields = fields.One2Many('working_shift.contract.field',
        'contract', 'Intervention Fields')
    start_time = fields.Time('Start Time')
    end_time = fields.Time('End Time')
    center = fields.Many2One('working_shift.center', 'Center')

    @staticmethod
    def default_invoicing_method():
        return 'working_shift'

    @fields.depends('invoicing_method')
    def on_change_invoicing_method(self):
        if self.invoicing_method == 'intervention':
            self.requires_interventions = True

    def compute_matching_working_shift_rule(self, working_shift, pattern=None):
        if pattern is None:
            pattern = {}
        else:
            pattern = pattern.copy()
        pattern['hours'] = working_shift.estimated_hours
        for rule in self.working_shift_rules:
            pattern['start_date'] = working_shift.date
            if rule.match(pattern):
                return rule

    def compute_matching_intervention_rule(self, intervention, pattern=None):
        if pattern is None:
            pattern = {}
        else:
            pattern = pattern.copy()
        pattern['hours'] = intervention.hours
        for rule in self.intervention_rules:
            if rule.match(pattern):
                return rule


class RuleMixin(ModelSQL, ModelView, MatchMixin):
    name = fields.Char('Name', required=True)
    contract = fields.Many2One('working_shift.contract', 'Contract',
        required=True, ondelete='CASCADE')
    sequence = fields.Integer('Sequence')
    # Matching
    hours = fields.Float('Hours', domain=[
            ['OR',
                ('hours', '=', None),
                ('hours', '>', 0),
                ],
            ],
        help="If it is set, this rule will be used to invoice only when the "
        "hours are less or equal than this value.")
    # Result
    product = fields.Many2One('product.product', 'Product', required=True,
        domain=[
            ('template.default_uom.category', '=',
                Id('product', 'uom_cat_unit')),
            ])
    list_price = fields.Numeric('List Price', digits=(16, DIGITS),
        required=True, help="Price per hour to use when invoice to customers.")
    start_date = fields.Date('Start Date', states={
            'required': Bool(Eval('end_date')),
            })
    end_date = fields.Date('End Date')

    @classmethod
    def __setup__(cls):
        super(RuleMixin, cls).__setup__()
        cls._order = [
            ('contract', 'ASC'),
            ('sequence', 'ASC'),
            ('id', 'DESC'),
            ]

    @staticmethod
    def order_sequence(tables):
        table, _ = tables[None]
        return [table.sequence == None, table.sequence]

    @fields.depends('product')
    def on_change_product(self):
        if self.product:
            self.list_price = self.product.list_price_used

    def match(self, pattern):
        if 'hours' in pattern and self.hours:
            pattern = pattern.copy()
            if self.hours < pattern.pop('hours'):
                return False
        if 'start_date' in pattern and self.start_date:
            pattern = pattern.copy()
            if self.start_date > pattern['start_date']:
                pattern.pop('start_date')
                return False
        if 'start_date' in pattern and self.end_date:
            pattern = pattern.copy()
            if self.end_date < pattern.pop('start_date'):
                return False

        return super(RuleMixin, self).match(pattern)


class WorkingShiftRule(RuleMixin):
    'Contract Working Shift Rule'
    __name__ = 'working_shift.contract.working_shift_rule'


class InterventionRule(RuleMixin):
    'Working Shift Contract Intervention Rule'
    __name__ = 'working_shift.contract.intervention_rule'


class Field(metaclass=PoolMeta):
    __name__ = 'ir.model.field'
    working_shift_contract_managed = fields.Boolean('Contract Managed',
        states={
            'invisible': Eval('model') != 'working_shift.intervention',
            },
        help='If checked, this field will be available in the list of fields '
        'to be configured per Working Shift Contracts.')


class ContractField(ModelSQL, ModelView):
    'Working Shift Contract Field'
    __name__ = 'working_shift.contract.field'
    contract = fields.Many2One('working_shift.contract', 'Contract',
        required=True, ondelete='CASCADE')
    field = fields.Many2One('ir.model.field', 'Field', required=True,
        domain=[
            ('model.model', '=', 'working_shift.intervention'),
            ('working_shift_contract_managed', '=', True),
            ])
    required = fields.Boolean('Required')

    @classmethod
    def __setup__(cls):
        super(ContractField, cls).__setup__()
        t = cls.__table__()
        cls._sql_constraints += [
            ('contract_field_uniq',
                Unique(t, t.contract, t.field),
                'The Contract + Field tuple of the Working Shift Contract '
                'Field must be unique.'),
            ]

    def get_rec_name(self, name):
        parts = []
        if self.field:
            parts.append(self.field.rec_name)
        if self.contract:
            parts.append(self.contract.rec_name)
        return ' — '.join(parts) or super().get_rec_name(name)

    @classmethod
    def search_rec_name(cls, name, clause):
        operator = 'AND' if clause[1].startswith(('!', 'not ')) else 'OR'
        return [operator,
            ('field.rec_name', *clause[1:]),
            ('contract.rec_name', *clause[1:]),
            ]
