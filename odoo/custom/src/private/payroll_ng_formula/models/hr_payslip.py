# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import functools
import weakref
from decimal import Decimal

from odoo import _, models
from odoo.exceptions import UserError

from .. import engine
from ..engine import ZERO, agregar, to_dec

FN_PREFIX = "_ng_fn_"
# clase del registro → nombres de funciones NG (se recalcula al recargar el registro)
_FN_CACHE = weakref.WeakKeyDictionary()


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    # ------------------------------------------------------------------
    # Integración con el cálculo de OCA
    # ------------------------------------------------------------------

    def _get_lines_dict(
        self, rule, localdict, lines_dict, key, values, previous_amount
    ):
        localdict, lines_dict = super()._get_lines_dict(
            rule, localdict, lines_dict, key, values, previous_amount
        )
        line = lines_dict[key]
        line["ng_columna_linea"] = rule.category_id._ng_columna_efectiva()
        engine.contexto(localdict).registrar_linea(rule, line)
        return localdict, lines_dict

    def compute_sheet(self):
        for payslip in self:
            payslip._ng_ensure_inputs()
        return super().compute_sheet()

    def _ng_ensure_inputs(self):
        """Crea las entradas de los conceptos NG con valores manuales que
        falten (p. ej. recibos generados por lote, donde OCA no las crea)."""
        self.ensure_one()
        contracts = self._get_employee_contracts()
        if not contracts:
            return
        existentes = {
            ((i.code or "").upper(), i.contract_id.id) for i in self.input_line_ids
        }
        nuevas = []
        for rule in self._get_salary_rules():
            if not rule.code or not (
                rule.ng_permite_unidad_manual or rule.ng_permite_importe_manual
            ):
                continue
            for contract in contracts:
                if (rule.code.upper(), contract.id) in existentes:
                    continue
                vals = {
                    "name": rule.ng_leyenda_importe
                    or rule.ng_leyenda_unidad
                    or rule.name,
                    "code": rule.code,
                    "contract_id": contract.id,
                    "payslip_id": self.id,
                }
                vals.update(self._ng_input_defaults(rule, contract))
                nuevas.append(vals)
        if nuevas:
            self.env["hr.payslip.input"].create(nuevas)

    def _ng_input_defaults(self, rule, contract):
        """Valores iniciales {'amount', 'amount_qty'} de la entrada manual de
        ``rule``. Para extender (p. ej. valores por defecto por asignación)."""
        return {}

    # ------------------------------------------------------------------
    # Variables
    # ------------------------------------------------------------------

    def _ng_variables(self, ctx):
        """Variables estáticas del recibo/contrato para las fórmulas NG.

        Se calculan una vez por contrato. Un valor puede ser un callable sin
        argumentos (se evalúa sólo si una fórmula lo usa). Otros módulos
        extienden este método para agregar su catálogo de variables.
        """
        self.ensure_one()
        contract = ctx.contract
        run = self.payslip_run_id
        return {
            "FECHA_DESDE": self.date_from,
            "FECHA_HASTA": self.date_to,
            "FECHA": self.date_to,
            "PERIODO": (run.name if run else False) or self.date_to.strftime("%m/%Y"),
            "SUELDO": to_dec(contract.wage),
            "CONTRATO_FECHA_INICIO": contract.date_start,
            "CONTRATO_FECHA_FIN": contract.date_end,
            "EMPLEADO_NOMBRE": self.employee_id.name or "",
            "NOTA_DE_CREDITO": bool(self.credit_note),
        }

    # ------------------------------------------------------------------
    # Funciones de dominio
    # ------------------------------------------------------------------

    def _ng_function_names(self):
        cls = type(self)
        names = _FN_CACHE.get(cls)
        if names is None:
            names = _FN_CACHE[cls] = sorted(
                n[len(FN_PREFIX) :] for n in dir(cls) if n.startswith(FN_PREFIX)
            )
        return names

    def _ng_funciones(self, ctx, view):
        """dict NOMBRE → callable(args) ligado al contexto y al recibo ``view``.

        Para agregar una función definir ``_ng_fn_<NOMBRE>(self, ctx, view, args)``.
        """
        return {
            name: functools.partial(getattr(self, FN_PREFIX + name), ctx, view)
            for name in self._ng_function_names()
        }

    def _ng_eval_en(self, ctx, view, arg, extra=None):
        """Evalúa ``arg`` en el contexto del recibo ``view`` (actual o histórico)."""
        if view.actual:
            if extra:
                return arg.evaluar(variables=extra)
            return arg.valor()
        variables = view.variables()
        if extra:
            variables.update(extra)
        return arg.evaluar(
            variables=variables,
            conceptos=view.importe,
            funciones=self._ng_funciones(ctx, view),
        )

    @staticmethod
    def _ng_args(name, args, minimo, maximo=None):
        maximo = minimo if maximo is None else maximo
        if not (minimo <= len(args) <= maximo):
            raise UserError(
                _(
                    "%(fn)s: se esperaban %(esp)s argumentos y se recibieron %(n)s",
                    fn=name,
                    esp=minimo if minimo == maximo else f"{minimo} a {maximo}",
                    n=len(args),
                )
            )

    @staticmethod
    def _ng_codigo(arg):
        """Código de concepto de un argumento (#10, 10, 'X' o expresión)."""
        nombre = arg.nombre
        if nombre is None:
            nombre = arg.valor()
            if isinstance(nombre, Decimal):
                nombre = str(nombre.normalize())
        return str(nombre).upper()

    # -- conceptos del recibo -------------------------------------------

    def _ng_fn_CONCEPTOS(self, ctx, view, args):
        self._ng_args("CONCEPTOS", args, 1, 3)
        if len(args) == 1:
            if args[0].es_rango or (
                args[0].es_identificador and not view.existe(args[0].nombre)
            ):
                return agregar(
                    "+", [ln.importe for ln in view.seleccionar(ctx, args[0])]
                )
            return view.importe(self._ng_codigo(args[0]))
        if len(args) == 2:
            raise UserError(
                _("CONCEPTOS: use CONCEPTOS(x) o CONCEPTOS(selección, op, expresión)")
            )
        sel, op, expr = args
        valores = [
            self._ng_eval_en(ctx, view, expr, ln.variables())
            for ln in view.seleccionar(ctx, sel)
        ]
        return agregar(op.nombre, valores)

    def _ng_fn_IMPORTE_CONCEPTO(self, ctx, view, args):
        self._ng_args("IMPORTE_CONCEPTO", args, 1)
        return view.importe(self._ng_codigo(args[0]))

    def _ng_fn_UNIDAD_CONCEPTO(self, ctx, view, args):
        self._ng_args("UNIDAD_CONCEPTO", args, 1)
        ln = view.linea(self._ng_codigo(args[0]))
        return ln.unidad if ln else ZERO

    def _ng_fn_UNITARIO_CONCEPTO(self, ctx, view, args):
        self._ng_args("UNITARIO_CONCEPTO", args, 1)
        ln = view.linea(self._ng_codigo(args[0]))
        return ln.unitario if ln else ZERO

    def _ng_fn_IMPORTE_MANUAL_CONCEPTO(self, ctx, view, args):
        self._ng_args("IMPORTE_MANUAL_CONCEPTO", args, 1)
        return view.manual(self._ng_codigo(args[0]))[1]

    def _ng_fn_UNIDAD_MANUAL_CONCEPTO(self, ctx, view, args):
        self._ng_args("UNIDAD_MANUAL_CONCEPTO", args, 1)
        return view.manual(self._ng_codigo(args[0]))[0]

    def _ng_fn_EXISTE(self, ctx, view, args):
        self._ng_args("EXISTE", args, 1)
        return view.existe(self._ng_codigo(args[0]))

    def _ng_fn_EXISTE_GRUPO(self, ctx, view, args):
        if not args:
            raise UserError(_("EXISTE_GRUPO: indique al menos un grupo (tag)"))
        grupos = {self._ng_codigo(a) for a in args}
        return any(ln.tags & grupos and ln.importe != 0 for ln in view.lineas.values())

    def _ng_total(self, view, args, metodo):
        excluir = [self._ng_codigo(a) for a in args]
        return metodo(excluir)

    def _ng_fn_TOTAL_REMUNERATIVO(self, ctx, view, args):
        return view.total("REMUNERATIVO", [self._ng_codigo(a) for a in args])

    def _ng_fn_TOTAL_NO_REMUNERATIVO(self, ctx, view, args):
        return view.total("NO_REMUNERATIVO", [self._ng_codigo(a) for a in args])

    def _ng_fn_TOTAL_DESCUENTO(self, ctx, view, args):
        return view.total("DESCUENTO", [self._ng_codigo(a) for a in args])

    def _ng_fn_TOTAL_CONTRIBUCION(self, ctx, view, args):
        return view.total("CONTRIBUCION", [self._ng_codigo(a) for a in args])

    def _ng_fn_SUELDO_NETO(self, ctx, view, args):
        return self._ng_total(view, args, view.sueldo_neto)

    def _ng_fn_SUELDO_BRUTO(self, ctx, view, args):
        return self._ng_total(view, args, view.sueldo_bruto)

    def _ng_fn_COSTO_LABORAL(self, ctx, view, args):
        return self._ng_total(view, args, view.costo_laboral)

    # -- historial ------------------------------------------------------

    def _ng_fn_RECIBOS(self, ctx, view, args):
        self._ng_args("RECIBOS", args, 3)
        rng, op, expr = args
        valores = [self._ng_eval_en(ctx, v, expr) for v in ctx.recibos_en_rango(rng)]
        return agregar(op.nombre, valores)

    # -- tablas ---------------------------------------------------------

    def _ng_fn_TABLA(self, ctx, view, args):
        self._ng_args("TABLA", args, 3)
        nombre, cond, col = args
        filas = self._ng_filas_tabla(ctx, self._ng_codigo(nombre))
        for fila in filas:
            if engine.truthy(cond.evaluar(variables=fila)):
                return col.evaluar(variables=fila)
        return ZERO

    def _ng_filas_tabla(self, ctx, codigo):
        cache = ctx.cache.setdefault("tablas", {})
        if codigo not in cache:
            tabla = (
                self.env["ng.tabla"]
                .sudo()
                .search(
                    [
                        ("code", "=ilike", codigo),
                        ("company_id", "in", [self.company_id.id, False]),
                    ],
                    limit=1,
                )
            )
            if not tabla:
                raise UserError(_("TABLA: no existe la tabla '%s'", codigo))
            cache[codigo] = tabla._ng_filas()
        return cache[codigo]

    # -- novedades ------------------------------------------------------

    def _ng_novedades(self, ctx, rng, tipo):
        tipo_c, desde, hasta = ctx.periodo_de_rango(rng)
        if tipo_c == "rel":
            raise UserError(
                _("NOVEDADES: el rango debe ser de fechas o de meses (1..12)")
            )
        cache = ctx.cache.setdefault("novedades", {})
        key = (tipo, desde, hasta)
        if key not in cache:
            novs = (
                self.env["ng.novedad"]
                .sudo()
                .search(
                    [
                        ("employee_id", "=", ctx.employee.id),
                        ("tipo_id.code", "=ilike", tipo),
                        ("date", ">=", desde),
                        ("date", "<=", hasta),
                    ],
                    order="date, id",
                )
            )
            cache[key] = [n._ng_valor() for n in novs]
        return cache[key]

    def _ng_fn_NOVEDADES(self, ctx, view, args):
        self._ng_args("NOVEDADES", args, 3)
        rng, op, tipo = args
        return agregar(op.nombre, self._ng_novedades(ctx, rng, self._ng_codigo(tipo)))

    def _ng_fn_EXISTE_NOVEDAD(self, ctx, view, args):
        self._ng_args("EXISTE_NOVEDAD", args, 2)
        return bool(self._ng_novedades(ctx, args[0], self._ng_codigo(args[1])))

    # -- días trabajados / entradas -----------------------------------

    def _ng_worked(self, ctx, codigo, campo):
        lines = self.worked_days_line_ids.filtered(
            lambda w: (w.code or "").upper() == codigo
            and (not w.contract_id or w.contract_id == ctx.contract)
        )
        return sum((to_dec(v) for v in lines.mapped(campo)), ZERO)

    def _ng_fn_DIAS(self, ctx, view, args):
        self._ng_args("DIAS", args, 1)
        return self._ng_worked(ctx, self._ng_codigo(args[0]), "number_of_days")

    def _ng_fn_HORAS(self, ctx, view, args):
        self._ng_args("HORAS", args, 1)
        return self._ng_worked(ctx, self._ng_codigo(args[0]), "number_of_hours")

    def _ng_fn_INPUT(self, ctx, view, args):
        self._ng_args("INPUT", args, 1, 2)
        inp = ctx.actual.inputs.get(self._ng_codigo(args[0]))
        if not inp:
            return ZERO
        if len(args) == 2 and (args[1].nombre or "").upper() in (
            "CANTIDAD",
            "QTY",
            "UNIDAD",
        ):
            return to_dec(inp.amount_qty)
        return to_dec(inp.amount)
