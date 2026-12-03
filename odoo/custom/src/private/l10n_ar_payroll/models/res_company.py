# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    ar_payroll_tipo_empleador = fields.Char(
        "Tipo de empleador (SICOSS)",
        default="1",
        help="Código de tipo de empleador/empresa para SICOSS (TIPO_EMPRESA).",
    )
