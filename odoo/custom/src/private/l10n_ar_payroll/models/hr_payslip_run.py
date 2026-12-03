# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models

from .ar_payroll_asignacion import TIPOS_LIQUIDACION


class HrPayslipRun(models.Model):
    _inherit = "hr.payslip.run"

    ar_tipo_liquidacion = fields.Selection(
        TIPOS_LIQUIDACION,
        string="Tipo de liquidación",
        default="MENSUAL",
        required=True,
    )
    ar_numero_recibo = fields.Integer("Recibo n.º", default=1)
    ar_orden = fields.Integer(
        "Orden de liquidación",
        default=1,
        help="Número de liquidación dentro del período (LIQUIDACION_ORDEN, LSD).",
    )
    ar_fecha_pago = fields.Date("Fecha de pago")
    ar_lugar_pago = fields.Char("Lugar de pago")
    ar_fecha_deposito = fields.Date("Fecha último depósito")
    ar_periodo_deposito = fields.Char("Período último depósito")
    ar_banco_deposito = fields.Char("Banco último depósito")
