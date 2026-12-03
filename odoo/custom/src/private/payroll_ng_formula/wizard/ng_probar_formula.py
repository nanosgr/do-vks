# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .. import engine


class NgProbarFormula(models.TransientModel):
    _name = "ng.probar.formula"
    _description = "Probar fórmula NG"

    rule_id = fields.Many2one(
        "hr.salary.rule",
        string="Concepto",
        required=True,
        domain="['|', ('amount_select', '=', 'ng'), ('condition_select', '=', 'ng')]",
    )
    payslip_id = fields.Many2one(
        "hr.payslip",
        string="Recibo",
        required=True,
        help="Se recalcula el recibo en memoria (sin guardar) hasta llegar al "
        "concepto.",
    )
    resultado = fields.Text(readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        if ctx.get("active_model") == "hr.salary.rule" and ctx.get("active_id"):
            res.setdefault("rule_id", ctx["active_id"])
        return res

    def action_probar(self):
        self.ensure_one()
        token = engine.nueva_traza()
        try:
            self.payslip_id.with_context(
                ng_traza=token,
                ng_traza_regla=self.rule_id.id,
                ng_politica_error="line",
            ).get_lines_dict()
        except Exception as e:
            engine.pop_traza(token)
            raise UserError(_("No se pudo calcular el recibo:\n%s", e)) from e
        traza = engine.pop_traza(token)
        if not traza:
            self.resultado = _(
                "El concepto no se evaluó en este recibo (no pertenece a su estructura "
                "o una regla padre no cumplió la condición)."
            )
        else:
            lineas = [
                _("Unidad: %s", traza.get("unidad")),
                _("Unitario: %s", traza.get("unitario")),
                _("Importe: %s", traza.get("importe")),
                _("Condición: %s", (_("sí") if traza.get("condicion") else _("no"))),
            ]
            if traza.get("error"):
                lineas.append(_("ERROR: %s", traza["error"]))
            if traza.get("variables"):
                lineas.append("")
                lineas.append(_("Variables usadas:"))
                lineas += [
                    f"  {k} = {v}" for k, v in sorted(traza["variables"].items())
                ]
            if traza.get("conceptos"):
                lineas.append("")
                lineas.append(_("Conceptos usados:"))
                lineas += [
                    f"  #{k} = {v}" for k, v in sorted(traza["conceptos"].items())
                ]
            self.resultado = "\n".join(lineas)
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
