# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Puente entre OCA payroll y el motor de fórmulas Rust ``ng_motor``.

Un :class:`NgContext` vive durante el cálculo de un contrato dentro de un
recibo (se guarda en el ``localdict`` de OCA bajo la clave ``_ng_ctx``).
Mantiene una :class:`ReciboView` con las líneas ya calculadas, resuelve las
variables (``NgVars``), los conceptos ``#codigo`` y las funciones de dominio
(métodos ``_ng_fn_<NOMBRE>`` de ``hr.payslip``).
"""

import calendar
import logging
import threading
import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_logger = logging.getLogger(__name__)

try:
    import ng_motor
except ImportError:  # pragma: no cover
    ng_motor = None
    _logger.warning(
        "No se encontró la librería 'ng_motor': las fórmulas NG no se podrán evaluar."
    )

ZERO = Decimal(0)
ONE = Decimal(1)

COLUMNAS = [
    ("REMUNERATIVO", "Remunerativo"),
    ("NO_REMUNERATIVO", "No remunerativo"),
    ("DESCUENTO", "Descuento"),
    ("CONTRIBUCION", "Contribución"),
    ("AUXILIAR", "Auxiliar"),
]
NOMBRES_COLUMNAS = {c for c, _n in COLUMNAS}


class NgError(Exception):
    """Error de evaluación con contexto (regla, campo, fórmula)."""


def motor_disponible():
    return ng_motor is not None


def formula_error_cls():
    return ng_motor.FormulaError if ng_motor else ValueError


# ---------------------------------------------------------------------------
# Conversión de valores
# ---------------------------------------------------------------------------


def to_dec(value):
    """Convierte un valor del motor/Odoo a Decimal (None → 0)."""
    if value is None or value is False:
        return ZERO
    if value is True:
        return ONE
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, str):
        txt = value.strip().replace(",", ".")
        if not txt:
            return ZERO
        try:
            return Decimal(txt)
        except InvalidOperation as e:
            raise NgError(f"'{value}' no es un número") from e
    raise NgError(f"se esperaba un número y se obtuvo {type(value).__name__}")


def truthy(value):
    if value is None:
        return False
    if isinstance(value, Decimal | int | float):
        return value != 0
    if isinstance(value, str):
        return bool(value)
    return bool(value)


def redondear(value, decimales=2):
    return to_dec(value).quantize(ONE.scaleb(-int(decimales)), rounding=ROUND_HALF_UP)


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and ng_motor:
        return ng_motor.parsear_fecha(value)
    raise NgError(f"se esperaba una fecha y se obtuvo {value!r}")


def agregar(op, valores):
    """Aplica un acumulador del DSL (+ MAX MIN AVG COUNT AND OR)."""
    op = (op or "+").upper()
    valores = list(valores)
    if op == "AND":
        return all(truthy(v) for v in valores)
    if op == "OR":
        return any(truthy(v) for v in valores)
    if op in ("COUNT", "CANTIDAD"):
        return Decimal(len(valores))
    nums = [to_dec(v) for v in valores]
    if op in ("+", "SUM"):
        return sum(nums, ZERO)
    if op == "MAX":
        return max(nums) if nums else ZERO
    if op == "MIN":
        return min(nums) if nums else ZERO
    if op in ("AVG", "PROMEDIO"):
        return sum(nums, ZERO) / len(nums) if nums else ZERO
    raise NgError(
        f"acumulador desconocido '{op}' (use +, MAX, MIN, AVG, COUNT, AND u OR)"
    )


# ---------------------------------------------------------------------------
# Caché de motores (auxiliares por compañía)
# ---------------------------------------------------------------------------

_MOTORES = {}
_LOCK = threading.Lock()


def get_motor(env, company):
    """Motor con las fórmulas auxiliares de la compañía (cacheado por proceso)."""
    if not ng_motor:
        raise NgError("La librería 'ng_motor' no está instalada en el servidor.")
    recs = (
        env["ng.formula.auxiliar"]
        .sudo()
        .with_context(active_test=True)
        .search([("company_id", "in", [company.id, False])], order="sequence, id")
    )
    firma = tuple((r.id, str(r.write_date)) for r in recs)
    key = (env.cr.dbname, company.id)
    cached = _MOTORES.get(key)
    if cached and cached[0] == firma:
        return cached[1]
    motor = ng_motor.Motor([(r.formato, r.formula) for r in recs])
    with _LOCK:
        _MOTORES[key] = (firma, motor)
    return motor


def build_motor(pares):
    """Motor ad-hoc (validación de auxiliares)."""
    if not ng_motor:
        raise NgError("La librería 'ng_motor' no está instalada en el servidor.")
    return ng_motor.Motor(list(pares))


# ---------------------------------------------------------------------------
# Trazas (wizard "Probar fórmula")
# ---------------------------------------------------------------------------

_TRAZAS = {}


def nueva_traza():
    token = uuid.uuid4().hex
    _TRAZAS[token] = {}
    return token


def pop_traza(token):
    return _TRAZAS.pop(token, {})


# ---------------------------------------------------------------------------
# Recibo (actual o histórico)
# ---------------------------------------------------------------------------


class Linea:
    __slots__ = (
        "code",
        "importe",
        "unidad",
        "unitario",
        "importe_manual",
        "unidad_manual",
        "columna",
        "tags",
    )

    def __init__(
        self,
        code,
        importe=ZERO,
        unidad=ZERO,
        unitario=ZERO,
        importe_manual=ZERO,
        unidad_manual=ZERO,
        columna=None,
        tags=(),
    ):
        self.code = code
        self.importe = importe
        self.unidad = unidad
        self.unitario = unitario
        self.importe_manual = importe_manual
        self.unidad_manual = unidad_manual
        self.columna = columna
        self.tags = frozenset(tags)

    def variables(self):
        return {
            "IMPORTE": self.importe,
            "UNIDAD": self.unidad,
            "UNITARIO": self.unitario,
            "IMPORTE_MANUAL": self.importe_manual,
            "UNIDAD_MANUAL": self.unidad_manual,
            "CONCEPTO": self.code,
            "CONCEPTO_COLUMNA": self.columna or "",
        }


class ReciboView:
    """Líneas de un recibo indexadas por código de concepto (en mayúsculas)."""

    def __init__(
        self, fecha_desde, fecha_hasta, payslip=None, actual=False, lineas=None
    ):
        self.fecha_desde = fecha_desde
        self.fecha_hasta = fecha_hasta
        self.payslip = payslip
        self.actual = actual
        self.lineas = lineas if lineas is not None else {}
        # sólo para el recibo actual: inputs manuales por código
        self.inputs = {}

    @property
    def fecha(self):
        return self.fecha_hasta

    def linea(self, code):
        return self.lineas.get((code or "").upper())

    def importe(self, code):
        ln = self.linea(code)
        return ln.importe if ln else ZERO

    def existe(self, code):
        return (code or "").upper() in self.lineas

    def manual(self, code):
        """(unidad_manual, importe_manual) del concepto."""
        ln = self.linea(code)
        if ln:
            return ln.unidad_manual, ln.importe_manual
        inp = self.inputs.get((code or "").upper())
        if inp:
            return to_dec(inp.amount_qty), to_dec(inp.amount)
        return ZERO, ZERO

    def total(self, columna, excluir=()):
        excl = {c.upper() for c in excluir}
        return sum(
            (
                ln.importe
                for ln in self.lineas.values()
                if ln.columna == columna and ln.code not in excl
            ),
            ZERO,
        )

    def sueldo_neto(self, excluir=()):
        return (
            self.total("REMUNERATIVO", excluir)
            + self.total("NO_REMUNERATIVO", excluir)
            - self.total("DESCUENTO", excluir)
        )

    def sueldo_bruto(self, excluir=()):
        return self.total("REMUNERATIVO", excluir)

    def costo_laboral(self, excluir=()):
        return self.total("REMUNERATIVO", excluir) + self.total("CONTRIBUCION", excluir)

    def variable_dinamica(self, name):
        """Variables que dependen de lo calculado hasta el momento."""
        if name.startswith("TOTAL_"):
            col = name[6:]
            if col in NOMBRES_COLUMNAS:
                return self.total(col)
            return None
        if name == "SUELDO_NETO":
            return self.sueldo_neto()
        if name == "SUELDO_BRUTO":
            return self.sueldo_bruto()
        if name == "COSTO_LABORAL":
            return self.costo_laboral()
        return None

    def variables(self):
        res = {f"TOTAL_{c}": self.total(c) for c in NOMBRES_COLUMNAS}
        res.update(
            SUELDO_NETO=self.sueldo_neto(),
            SUELDO_BRUTO=self.sueldo_bruto(),
            COSTO_LABORAL=self.costo_laboral(),
        )
        return res

    def seleccionar(self, ctx, sel_arg):
        """Líneas que coinciden con el selector de CONCEPTOS(sel, op, expr)."""
        if sel_arg.es_rango:
            a, b = sel_arg.rango()
            lo, hi = to_dec(a.valor()), to_dec(b.valor())
            res = []
            for ln in self.lineas.values():
                try:
                    n = Decimal(ln.code)
                except InvalidOperation:
                    continue
                if lo <= n <= hi:
                    res.append(ln)
            return res
        nombre = sel_arg.nombre
        if nombre is None:
            nombre = str(sel_arg.valor())
        nombre = nombre.upper()
        if sel_arg.es_concepto:
            ln = self.linea(nombre)
            return [ln] if ln else []
        if nombre in NOMBRES_COLUMNAS:
            return [ln for ln in self.lineas.values() if ln.columna == nombre]
        if nombre in ctx.tags_conocidos():
            return [ln for ln in self.lineas.values() if nombre in ln.tags]
        ln = self.linea(nombre)
        return [ln] if ln else []


class NgVars(dict):
    """Mapping de variables para el motor (resolución perezosa).

    Orden: valores parciales de la regla en curso (UNIDAD, IMPORTE...) →
    variables dinámicas (TOTAL_*, SUELDO_NETO...) → variables estáticas del
    recibo/contrato (``hr.payslip._ng_variables``), calculadas una sola vez.
    """

    def __init__(self, ctx):
        super().__init__()
        self._ctx = ctx

    def __missing__(self, key):
        ctx = self._ctx
        if key in ctx.parcial:
            val = ctx.parcial[key]
        else:
            val = ctx.actual.variable_dinamica(key)
            if val is None:
                est = ctx.estaticas()
                if key not in est:
                    raise KeyError(key)
                val = est[key]
                if callable(val):
                    val = val()
                    est[key] = val
        if ctx.traza is not None:
            ctx.traza.setdefault("variables", {})[key] = val
        return val


class NgContext:
    """Estado del cálculo NG para un contrato de un recibo."""

    def __init__(self, payslip, contract, localdict):
        self.payslip = payslip
        self.contract = contract
        self.employee = contract.employee_id
        self.localdict = localdict
        self.env = payslip.env
        self.actual = ReciboView(
            payslip.date_from, payslip.date_to, payslip, actual=True
        )
        self.actual.inputs = {
            (i.code or "").upper(): i
            for i in payslip.input_line_ids
            if not i.contract_id or i.contract_id == contract
        }
        self.cache = {}
        self.parcial = {}
        self.pendiente = {}
        self.ultimo = None
        self.traza = None
        self._estaticas = None
        self._motor = None
        self._tags = None
        self.vars = NgVars(self)
        self.funciones = payslip._ng_funciones(self, self.actual)
        self.politica_error = self.env.context.get("ng_politica_error") or (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("payroll_ng_formula.error_policy", "raise")
        )
        self.traza_token = self.env.context.get("ng_traza")
        self.traza_regla = self.env.context.get("ng_traza_regla")

    # -- recursos perezosos -------------------------------------------------

    @property
    def motor(self):
        if self._motor is None:
            self._motor = get_motor(
                self.env, self.payslip.company_id or self.env.company
            )
        return self._motor

    def estaticas(self):
        if self._estaticas is None:
            self._estaticas = self.payslip._ng_variables(self)
        return self._estaticas

    def tags_conocidos(self):
        if self._tags is None:
            Tag = self.env.get("hr.salary.rule.tag")
            self._tags = (
                {(t.code or "").upper() for t in Tag.sudo().search([])}
                if Tag is not None
                else set()
            )
        return self._tags

    # -- evaluación ---------------------------------------------------------

    def concepto(self, code):
        val = self.actual.importe(code)
        if self.traza is not None:
            self.traza.setdefault("conceptos", {})[code] = val
        return val

    def evaluar(self, texto, variables=None):
        formula = self.motor.compilar(texto)
        vars_ = self.vars
        if variables:
            vars_ = _Overlay(self.vars, variables)
        return formula.evaluar(vars_, self.funciones, self.concepto)

    def calcular_regla(self, rule, con_condicion=True):
        """Evalúa UNIDAD → UNITARIO → IMPORTE → CONDICIÓN (orden del sistema
        original) y deja el resultado en ``self.pendiente[rule.id]``.
        Devuelve el resultado de la condición."""
        code = (rule.code or "").upper()
        u_man, i_man = self.actual.manual(code)
        p = self.parcial = {
            "UNIDAD_MANUAL": u_man,
            "IMPORTE_MANUAL": i_man,
            "UNIDAD": ZERO,
            "UNITARIO": ZERO,
            "IMPORTE": ZERO,
        }
        trazar = bool(self.traza_token) and self.traza_regla == rule.id
        if trazar:
            self.traza = {}
        campo = "unidad"
        error = False
        cond = True
        try:
            if rule.ng_formula_unidad:
                p["UNIDAD"] = to_dec(self.evaluar(rule.ng_formula_unidad))
            else:
                p["UNIDAD"] = u_man
            campo = "unitario"
            if rule.ng_formula_unitario:
                p["UNITARIO"] = to_dec(self.evaluar(rule.ng_formula_unitario))
            campo = "importe"
            if rule.ng_formula_importe:
                importe = self.evaluar(rule.ng_formula_importe)
            else:
                importe = i_man
            p["IMPORTE"] = redondear(importe, rule.ng_decimales)
            campo = "condición"
            if con_condicion and rule.ng_formula_condicion:
                cond = truthy(self.evaluar(rule.ng_formula_condicion))
        except Exception as e:
            msg = self.env._(
                "Error en la fórmula de %(campo)s del concepto %(code)s (%(name)s) "
                "para %(emp)s:\n%(err)s",
                campo=campo,
                code=rule.code,
                name=rule.name,
                emp=self.employee.name,
                err=e,
            )
            if self.politica_error != "line":
                from odoo.exceptions import UserError

                raise UserError(msg) from e
            _logger.warning(msg)
            error = msg
            p["IMPORTE"] = ZERO
            cond = True
        res = {
            "unidad": p["UNIDAD"],
            "unitario": p["UNITARIO"],
            "importe": p["IMPORTE"],
            "unidad_manual": u_man,
            "importe_manual": i_man,
            "condicion": cond,
            "error": error,
        }
        self.pendiente[rule.id] = res
        if trazar:
            self.traza.update(res)
            _TRAZAS.setdefault(self.traza_token, {}).update(self.traza)
            self.traza = None
        self.parcial = {}
        return cond

    def registrar_linea(self, rule, values):
        """Agrega al recibo actual la línea calculada por OCA."""
        code = (rule.code or "").upper()
        if not code:
            return
        ng = (
            self.ultimo
            if (self.ultimo and self.ultimo.get("rule_id") == rule.id)
            else None
        )
        if ng:
            linea = Linea(
                code,
                importe=ng["importe"],
                unidad=ng["unidad"],
                unitario=ng["unitario"],
                importe_manual=ng["importe_manual"],
                unidad_manual=ng["unidad_manual"],
            )
        else:
            u_man, i_man = self.actual.manual(code)
            linea = Linea(
                code,
                importe=to_dec(values.get("total")),
                unidad=to_dec(values.get("quantity")),
                unitario=to_dec(values.get("amount")),
                importe_manual=i_man,
                unidad_manual=u_man,
            )
        linea.columna = rule.category_id._ng_columna_efectiva()
        linea.tags = frozenset(
            (t.code or "").upper() for t in getattr(rule, "tag_ids", [])
        )
        self.actual.lineas[code] = linea
        self.ultimo = None

    # -- historial ----------------------------------------------------------

    def historial(self):
        """Recibos confirmados anteriores del empleado (ReciboView), ordenados."""
        if "historial" in self.cache:
            return self.cache["historial"]
        Slip = self.env["hr.payslip"].sudo()
        slips = Slip.search(
            [
                ("employee_id", "=", self.employee.id),
                ("state", "=", "done"),
                ("id", "!=", self.payslip.id or 0),
                ("credit_note", "=", False),
                ("date_to", "<=", self.payslip.date_to),
            ],
            order="date_to, date_from, id",
        )
        vistas = []
        if slips:
            Line = self.env["hr.payslip.line"].sudo()
            lines = Line.search([("slip_id", "in", slips.ids)])
            por_slip = {}
            for ln in lines:
                code = (ln.code or "").upper()
                if not code:
                    continue
                d = por_slip.setdefault(ln.slip_id.id, {})
                prev = d.get(code)
                tags = frozenset(
                    (t.code or "").upper()
                    for t in getattr(ln.salary_rule_id, "tag_ids", [])
                )
                if prev:
                    prev.importe += to_dec(ln.total)
                else:
                    d[code] = Linea(
                        code,
                        importe=to_dec(ln.total),
                        unidad=to_dec(
                            ln.ng_unidad if ln.amount_select == "ng" else ln.quantity
                        ),
                        unitario=to_dec(
                            ln.ng_unitario if ln.amount_select == "ng" else ln.amount
                        ),
                        importe_manual=to_dec(ln.ng_importe_manual),
                        unidad_manual=to_dec(ln.ng_unidad_manual),
                        columna=ln.ng_columna_linea
                        or ln.category_id._ng_columna_efectiva(),
                        tags=tags,
                    )
            for s in slips:
                vistas.append(
                    ReciboView(s.date_from, s.date_to, s, lineas=por_slip.get(s.id, {}))
                )
        self.cache["historial"] = vistas
        return vistas

    def periodo_de_rango(self, arg):
        """Interpreta el primer argumento de RECIBOS/NOVEDADES.

        Devuelve ``("rel", a, b)`` para recibos relativos (0 = actual, -1 =
        anterior...) o ``("fechas", desde, hasta)``.
        """
        if arg.es_rango:
            a, b = arg.rango()
            va, vb = a.valor(), b.valor()
        else:
            va = vb = arg.valor()
        anio = self.payslip.date_from.year

        def es_num(v):
            return isinstance(v, Decimal | int | float) and not isinstance(v, bool)

        if es_num(va) and es_num(vb):
            ia, ib = int(va), int(vb)
            if min(ia, ib) <= 0:
                return ("rel", min(ia, ib), max(ia, ib))
            return ("fechas", date(anio, ia, 1), _fin_de_mes(anio, ib))
        if es_num(va):
            hasta = as_date(vb)
            return ("fechas", date(hasta.year, int(va), 1), hasta)
        if es_num(vb):
            desde = as_date(va)
            return ("fechas", desde, _fin_de_mes(desde.year, int(vb)))
        return ("fechas", as_date(va), as_date(vb))

    def recibos_en_rango(self, arg):
        tipo, a, b = self.periodo_de_rango(arg)
        hist = self.historial()
        if tipo == "rel":
            # índice 0 = recibo actual, -1 = el anterior, ...
            todos = hist + [self.actual]
            n = len(todos)
            return [todos[n - 1 + i] for i in range(a, b + 1) if 0 <= n - 1 + i < n]
        res = [v for v in hist if a <= v.fecha <= b]
        if a <= self.actual.fecha <= b:
            res.append(self.actual)
        return res


def _fin_de_mes(anio, mes):
    return date(anio, mes, calendar.monthrange(anio, mes)[1])


class _Overlay(dict):
    """Mapping que superpone ``extra`` sobre ``base`` (sin copiarlo)."""

    def __init__(self, base, extra):
        super().__init__()
        self._base = base
        self._extra = extra

    def __missing__(self, key):
        if key in self._extra:
            return self._extra[key]
        return self._base[key]


def contexto(localdict):
    """Obtiene (o crea) el NgContext del localdict de OCA."""
    ctx = localdict.get("_ng_ctx")
    if ctx is None:
        ctx = localdict["_ng_ctx"] = NgContext(
            localdict["payslip"], localdict["contract"], localdict
        )
    return ctx
