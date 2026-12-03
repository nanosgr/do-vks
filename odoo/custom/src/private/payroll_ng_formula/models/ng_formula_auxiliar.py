# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .. import engine


class NgFormulaAuxiliar(models.Model):
    _name = "ng.formula.auxiliar"
    _description = "Fórmula auxiliar NG"
    _order = "sequence, name"

    name = fields.Char("Nombre", compute="_compute_name", store=True, index=True)
    formato = fields.Char(
        required=True,
        help="Nombre o firma de la auxiliar, p. ej. VACACIONES o "
        "RETENCION_FIJA(<importe>). En la fórmula los parámetros se usan como "
        "? (el primero), ?0, ?1...",
    )
    formula = fields.Text("Fórmula", required=True)
    descripcion = fields.Char("Descripción")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company
    )

    _sql_constraints = [
        (
            "name_company_uniq",
            "unique(name, company_id)",
            "Ya existe una auxiliar con ese nombre.",
        ),
    ]

    @api.depends("formato")
    def _compute_name(self):
        for rec in self:
            m = re.match(r"\s*([^\s(]+)", rec.formato or "")
            rec.name = m.group(1).upper() if m else False

    @api.constrains("formato", "formula", "active", "company_id")
    def _check_formula(self):
        if not engine.motor_disponible():
            return
        companies = self.mapped("company_id") or self.env.company
        for company in companies:
            recs = self.search(
                [("company_id", "in", [company.id, False])], order="sequence, id"
            )
            try:
                engine.build_motor((r.formato, r.formula) for r in recs)
            except engine.formula_error_cls() as e:
                raise ValidationError(_("Fórmulas auxiliares inválidas:\n%s", e)) from e
