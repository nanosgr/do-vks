# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .. import engine

NG_FORMULA_FIELDS = (
    "ng_formula_unidad",
    "ng_formula_unitario",
    "ng_formula_importe",
    "ng_formula_condicion",
)


class HrSalaryRule(models.Model):
    _inherit = "hr.salary.rule"

    amount_select = fields.Selection(
        selection_add=[("ng", "Fórmula NG")],
        ondelete={"ng": "set default"},
    )
    condition_select = fields.Selection(
        selection_add=[("ng", "Fórmula NG")],
        ondelete={"ng": "set default"},
    )
    ng_formula_unidad = fields.Text(
        "Fórmula de unidad",
        help="Cantidad informativa del concepto (días, horas, %...). Disponible "
        "luego como UNIDAD. Vacía: se usa UNIDAD_MANUAL.",
    )
    ng_formula_unitario = fields.Text(
        "Fórmula de unitario",
        help="Valor unitario informativo. Disponible luego como UNITARIO.",
    )
    ng_formula_importe = fields.Text(
        "Fórmula de importe",
        help="Importe del concepto (total de la línea). Vacía: se usa IMPORTE_MANUAL.",
    )
    ng_formula_condicion = fields.Text(
        "Fórmula de condición",
        help="Se evalúa DESPUÉS de unidad e importe (puede usar UNIDAD e "
        "IMPORTE). Si da falso, el concepto no se liquida. Vacía: siempre.",
    )
    ng_decimales = fields.Integer("Decimales del importe", default=2)
    ng_permite_unidad_manual = fields.Boolean(
        "Permite unidad manual",
        help="Crea una entrada (input) con el código del concepto para cargar "
        "UNIDAD_MANUAL (campo 'Cantidad' de la entrada) en el recibo.",
    )
    ng_leyenda_unidad = fields.Char("Leyenda de unidad")
    ng_permite_importe_manual = fields.Boolean(
        "Permite importe manual",
        help="Crea una entrada (input) con el código del concepto para cargar "
        "IMPORTE_MANUAL (campo 'Importe' de la entrada) en el recibo.",
    )
    ng_leyenda_importe = fields.Char("Leyenda de importe")
    ng_columna = fields.Selection(
        engine.COLUMNAS,
        string="Columna",
        compute="_compute_ng_columna",
        help="Columna del recibo, derivada de la categoría.",
    )
    ng_referencias = fields.Text("Referencias", compute="_compute_ng_referencias")

    @api.depends("category_id", "category_id.ng_columna", "category_id.parent_id")
    def _compute_ng_columna(self):
        for rule in self:
            rule.ng_columna = rule.category_id._ng_columna_efectiva()

    @api.depends(*NG_FORMULA_FIELDS, "sequence")
    def _compute_ng_referencias(self):
        for rule in self:
            rule.ng_referencias = False
            if rule._name != "hr.salary.rule" or not engine.motor_disponible():
                continue
            if rule.amount_select != "ng" and rule.condition_select != "ng":
                continue
            try:
                motor = engine.get_motor(self.env, rule.company_id or self.env.company)
                codes, funcs = set(), set()
                for fname in NG_FORMULA_FIELDS:
                    if rule[fname]:
                        f = motor.compilar(rule[fname])
                        codes.update(f.conceptos())
                        funcs.update(f.funciones())
            except Exception as e:
                rule.ng_referencias = _("Error: %s", e)
                continue
            lines = []
            if codes:
                lines.append(_("Conceptos: %s", ", ".join(sorted(codes))))
                later = self.search(
                    [
                        ("code", "in", sorted(codes)),
                        ("sequence", ">", rule.sequence),
                        ("company_id", "in", [rule.company_id.id, False]),
                    ]
                )
                if later:
                    lines.append(
                        _(
                            "Atención: %s tienen secuencia mayor y todavía no "
                            "estarán calculados (valen 0).",
                            ", ".join(later.mapped("code")),
                        )
                    )
            if funcs:
                lines.append(_("Funciones: %s", ", ".join(sorted(funcs))))
            rule.ng_referencias = "\n".join(lines) or False

    @api.onchange("amount_select")
    def _onchange_amount_select_ng(self):
        if self.amount_select == "ng" and self.condition_select in ("none", False):
            self.condition_select = "ng"

    @api.constrains(*NG_FORMULA_FIELDS, "amount_select", "condition_select")
    def _check_ng_formulas(self):
        if self._name != "hr.salary.rule" or not engine.motor_disponible():
            return
        for rule in self:
            if rule.amount_select != "ng" and rule.condition_select != "ng":
                continue
            motor = engine.get_motor(self.env, rule.company_id or self.env.company)
            for fname in NG_FORMULA_FIELDS:
                if not rule[fname]:
                    continue
                try:
                    motor.compilar(rule[fname])
                except engine.formula_error_cls() as e:
                    raise ValidationError(
                        _(
                            "Concepto %(code)s, %(field)s:\n%(err)s",
                            code=rule.code or rule.name,
                            field=rule._fields[fname].string,
                            err=e,
                        )
                    ) from e

    # -- inputs para valores manuales --------------------------------------

    def _ng_sync_inputs(self):
        if self._name != "hr.salary.rule":
            return
        for rule in self:
            if not rule.code or not (
                rule.ng_permite_unidad_manual or rule.ng_permite_importe_manual
            ):
                continue
            if rule.input_ids.filtered(lambda i, r=rule: i.code == r.code):
                continue
            leyenda = rule.ng_leyenda_importe or rule.ng_leyenda_unidad or rule.name
            rule.input_ids = [(0, 0, {"name": leyenda, "code": rule.code})]

    @api.model_create_multi
    def create(self, vals_list):
        rules = super().create(vals_list)
        rules._ng_sync_inputs()
        return rules

    def write(self, vals):
        res = super().write(vals)
        if {"ng_permite_unidad_manual", "ng_permite_importe_manual", "code"} & set(
            vals
        ):
            self._ng_sync_inputs()
        return res

    # -- cálculo ------------------------------------------------------------

    def _satisfy_condition_ng(self, localdict):
        ctx = engine.contexto(localdict)
        return ctx.calcular_regla(self, con_condicion=True)

    def _compute_rule_ng(self, localdict):
        ctx = engine.contexto(localdict)
        res = ctx.pendiente.pop(self.id, None)
        if res is None:
            # la condición no es NG: calcular ahora sin condición
            ctx.calcular_regla(self, con_condicion=False)
            res = ctx.pendiente.pop(self.id)
        ctx.ultimo = dict(res, rule_id=self.id)
        return {
            "name": self.name,
            "quantity": 1.0,
            "rate": 100.0,
            "amount": float(res["importe"]),
            "ng_unidad": float(res["unidad"]),
            "ng_unitario": float(res["unitario"]),
            "ng_unidad_manual": float(res["unidad_manual"]),
            "ng_importe_manual": float(res["importe_manual"]),
            "ng_error": res["error"] or False,
        }

    def _get_formula_help_sections(self):
        sections = super()._get_formula_help_sections()
        sections.append(
            (
                _("Fórmulas NG (tipo de importe/condición 'Fórmula NG')"),
                [
                    (
                        "#codigo",
                        _("importe del concepto ya calculado en este recibo (0 si no)"),
                    ),
                    (
                        "UNIDAD, UNITARIO, IMPORTE",
                        _("resultados de las fórmulas previas del mismo concepto"),
                    ),
                    (
                        "UNIDAD_MANUAL, IMPORTE_MANUAL",
                        _(
                            "valores cargados en la entrada (input) con el código "
                            "del concepto"
                        ),
                    ),
                    (
                        "TOTAL_REMUNERATIVO, TOTAL_NO_REMUNERATIVO, TOTAL_DESCUENTO, "
                        "TOTAL_CONTRIBUCION, SUELDO_NETO, SUELDO_BRUTO, COSTO_LABORAL",
                        _(
                            "totales acumulados hasta el momento según la columna "
                            "de la categoría"
                        ),
                    ),
                    (
                        "FECHA_DESDE, FECHA_HASTA, FECHA, PERIODO, SUELDO",
                        _("datos del período y del contrato"),
                    ),
                    (
                        "CONCEPTOS(#x) / "
                        "CONCEPTOS(1..99|TAG|COLUMNA, +|MAX|MIN|AVG, expr)",
                        _(
                            "importe de un concepto o acumulado sobre conceptos "
                            "del recibo"
                        ),
                    ),
                    (
                        "IMPORTE_CONCEPTO, UNIDAD_CONCEPTO, UNITARIO_CONCEPTO, "
                        "IMPORTE_MANUAL_CONCEPTO, UNIDAD_MANUAL_CONCEPTO, EXISTE (#x)",
                        _("datos de otro concepto del recibo"),
                    ),
                    (
                        "TOTAL_REMUNERATIVO(#a,#b) ... SUELDO_NETO(#a)",
                        _("totales excluyendo los conceptos indicados"),
                    ),
                    (
                        "RECIBOS(rango, op, expr)",
                        _(
                            "acumulado sobre recibos confirmados: meses 1..6 del año, "
                            "relativos -5..0 (0 = actual) o fechas"
                        ),
                    ),
                    (
                        "TABLA(tabla, condición, COLn)",
                        _("búsqueda en tablas NG (COL1..COL9)"),
                    ),
                    (
                        "NOVEDADES(desde..hasta, op, TIPO), "
                        "EXISTE_NOVEDAD(desde..hasta, TIPO)",
                        _("novedades del empleado"),
                    ),
                    (
                        "DIAS(cód), HORAS(cód), INPUT(cód)",
                        _("días/horas trabajados e importes de entradas del recibo"),
                    ),
                    (
                        "IF, ROUND, INTEGER, ABSOLUTE, MIN, MAX, MONTH, YEAR, ADDDAY, "
                        "ADDMONTH, ADDYEAR, PADLEFT, SUBSTRING, REPLACE, CONTAINS",
                        _("funciones incorporadas del motor"),
                    ),
                    ("IF(UNIDAD_MANUAL<>0, UNIDAD_MANUAL, 30)", ""),
                    ("SUELDO / 30 * UNIDAD", ""),
                    (
                        "TABLA(ANTIGUEDAD_TABLA, "
                        "ANTIGUEDAD>=COL1 AND ANTIGUEDAD<COL2, COL3)",
                        "",
                    ),
                ],
            )
        )
        return sections
