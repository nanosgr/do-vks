# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models

from .. import engine


class HrPayslipLine(models.Model):
    _inherit = "hr.payslip.line"

    ng_unidad = fields.Float("Unidad", digits="Payroll")
    ng_unitario = fields.Float("Unitario", digits="Payroll")
    ng_unidad_manual = fields.Float("Unidad manual", digits="Payroll")
    ng_importe_manual = fields.Float("Importe manual", digits="Payroll")
    ng_columna_linea = fields.Selection(engine.COLUMNAS, string="Columna (al liquidar)")
    ng_error = fields.Text("Error de fórmula")
