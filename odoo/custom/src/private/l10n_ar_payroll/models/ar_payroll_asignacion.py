# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import api, fields, models

TIPOS_LIQUIDACION = [
    ("MENSUAL", "Mensual"),
    ("QUINCENA_1", "Primera quincena"),
    ("QUINCENA_2", "Segunda quincena"),
    ("AGUINALDO", "Aguinaldo (SAC)"),
    ("VACACIONES", "Vacaciones"),
    ("OTROS", "Otros"),
]


class ArPayrollAsignacion(models.Model):
    """Asignación de un concepto: general (todos), por estructura (grupo de
    conceptos del convenio) o por contrato (individual), con filtro por tipo
    de liquidación, número de recibo y vigencia, y valores manuales por defecto.

    - general / contrato: agregan el concepto a los recibos donde aplica.
    - estructura: si un concepto de la estructura tiene asignaciones de
      estructura, sólo se liquida cuando alguna aplica.
    """

    _name = "ar.payroll.asignacion"
    _description = "Asignación de concepto"
    _order = "sequence, id"

    ambito = fields.Selection(
        [
            ("general", "General"),
            ("estructura", "Estructura"),
            ("contrato", "Contrato"),
        ],
        required=True,
        default="contrato",
    )
    rule_id = fields.Many2one(
        "hr.salary.rule", string="Concepto", required=True, ondelete="cascade"
    )
    struct_id = fields.Many2one("hr.payroll.structure", string="Estructura")
    contract_id = fields.Many2one("hr.contract", string="Contrato", ondelete="cascade")
    employee_id = fields.Many2one(related="contract_id.employee_id", store=True)
    tipo_liquidacion = fields.Selection(
        TIPOS_LIQUIDACION, string="Tipo de liquidación", help="Vacío: todos"
    )
    numero_recibo = fields.Integer("Recibo n.º", help="0: todos")
    unidad_manual = fields.Float("Unidad manual", digits="Payroll")
    importe_manual = fields.Float("Importe manual", digits="Payroll")
    date_from = fields.Date("Vigente desde")
    date_to = fields.Date("Vigente hasta")
    sequence = fields.Integer(default=10)
    descripcion = fields.Char("Descripción")
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company
    )

    _sql_constraints = [
        (
            "ambito_check",
            "CHECK((ambito != 'estructura' OR struct_id IS NOT NULL) "
            "AND (ambito != 'contrato' OR contract_id IS NOT NULL))",
            "Indique la estructura o el contrato según el ámbito.",
        ),
    ]

    @api.onchange("ambito")
    def _onchange_ambito(self):
        if self.ambito != "estructura":
            self.struct_id = False
        if self.ambito != "contrato":
            self.contract_id = False

    def _aplica(self, payslip):
        """True si la asignación corresponde al recibo (tipo, número y
        vigencia respecto de la fecha hasta del recibo)."""
        self.ensure_one()
        if (
            self.tipo_liquidacion
            and self.tipo_liquidacion != payslip.ar_tipo_liquidacion
        ):
            return False
        if self.numero_recibo and self.numero_recibo != payslip.ar_numero_recibo:
            return False
        fecha = payslip.date_to
        if self.date_from and fecha < self.date_from:
            return False
        if self.date_to and fecha > self.date_to:
            return False
        return True
