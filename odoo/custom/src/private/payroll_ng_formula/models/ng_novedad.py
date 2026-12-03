# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .ng_tabla import TIPOS, convertir


class NgNovedadTipo(models.Model):
    _name = "ng.novedad.tipo"
    _description = "Tipo de novedad NG"
    _order = "code"

    code = fields.Char(
        "Código",
        required=True,
        index=True,
        help="Nombre usado en NOVEDADES(..., CODIGO)",
    )
    name = fields.Char("Descripción", required=True)
    data_type = fields.Selection(
        TIPOS, string="Tipo de dato", required=True, default="DECIMAL"
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company
    )

    _sql_constraints = [
        (
            "code_company_uniq",
            "unique(code, company_id)",
            "Ya existe un tipo de novedad con ese código.",
        ),
    ]

    @api.onchange("code")
    def _onchange_code(self):
        if self.code:
            self.code = self.code.strip().upper()


class NgNovedad(models.Model):
    _name = "ng.novedad"
    _description = "Novedad NG"
    _order = "date desc, employee_id, id"

    employee_id = fields.Many2one(
        "hr.employee", string="Empleado", required=True, index=True
    )
    tipo_id = fields.Many2one(
        "ng.novedad.tipo", string="Tipo", required=True, index=True
    )
    data_type = fields.Selection(related="tipo_id.data_type")
    date = fields.Date(
        "Fecha", required=True, index=True, default=fields.Date.context_today
    )
    value = fields.Char("Valor", required=True, default="1")
    note = fields.Char("Nota")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)

    @api.constrains("value", "tipo_id")
    def _check_value(self):
        for nov in self:
            try:
                convertir(nov.value, nov.tipo_id.data_type)
            except ValueError as e:
                raise ValidationError(
                    _("Novedad %(t)s: %(e)s", t=nov.tipo_id.code, e=e)
                ) from e

    def _ng_valor(self):
        self.ensure_one()
        return convertir(self.value, self.tipo_id.data_type)
