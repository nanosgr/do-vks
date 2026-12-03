# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import re
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

from odoo.addons.payroll_ng_formula.engine import agregar, to_dec

from .ar_payroll_asignacion import TIPOS_LIQUIDACION

ESTADO_CIVIL = {
    "single": "SOLTERO",
    "married": "CASADO",
    "cohabitant": "CONCUBINATO",
    "widower": "VIUDO",
    "divorced": "DIVORCIADO",
}
SEXO = {"male": "M", "female": "F", "other": "X"}


def _digitos(txt):
    return re.sub(r"\D", "", txt or "")


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    ar_tipo_liquidacion = fields.Selection(
        TIPOS_LIQUIDACION,
        string="Tipo de liquidación",
        compute="_compute_ar_liquidacion",
        store=True,
        readonly=False,
        precompute=True,
    )
    ar_numero_recibo = fields.Integer(
        "Recibo n.º",
        compute="_compute_ar_liquidacion",
        store=True,
        readonly=False,
        precompute=True,
    )
    ar_snapshot = fields.Json(
        "Datos al confirmar",
        copy=False,
        help="Variables del empleado/contrato congeladas al confirmar el recibo.",
    )

    @api.depends("payslip_run_id")
    def _compute_ar_liquidacion(self):
        for slip in self:
            run = slip.payslip_run_id
            if run:
                slip.ar_tipo_liquidacion = run.ar_tipo_liquidacion
                slip.ar_numero_recibo = run.ar_numero_recibo or 1
            else:
                slip.ar_tipo_liquidacion = slip.ar_tipo_liquidacion or "MENSUAL"
                slip.ar_numero_recibo = slip.ar_numero_recibo or 1

    # ------------------------------------------------------------------
    # Selección de conceptos (general / estructura / contrato)
    # ------------------------------------------------------------------

    def _ar_asignaciones(self):
        self.ensure_one()
        contracts = self._get_employee_contracts()
        structs = (self.struct_id or contracts.struct_id).get_structure_with_parents()
        return (
            self.env["ar.payroll.asignacion"]
            .sudo()
            .search(
                [
                    "|",
                    "|",
                    ("ambito", "=", "general"),
                    "&",
                    ("ambito", "=", "estructura"),
                    ("struct_id", "in", structs.ids),
                    "&",
                    ("ambito", "=", "contrato"),
                    ("contract_id", "in", contracts.ids),
                    ("company_id", "in", [self.company_id.id, False]),
                ]
            )
        )

    def _get_salary_rules(self):
        rules = super()._get_salary_rules()
        if len(self) != 1 or not self.date_to or not self.employee_id:
            return rules
        asigs = self._ar_asignaciones()
        if not asigs:
            return rules
        aplicables = asigs.filtered(lambda a: a._aplica(self))
        filtradas = asigs.filtered(lambda a: a.ambito == "estructura").rule_id
        rules = rules.filtered(lambda r: r not in filtradas or r in aplicables.rule_id)
        rules |= aplicables.filtered(
            lambda a: a.ambito in ("general", "contrato")
        ).rule_id
        return rules.sorted(lambda r: (r.sequence, r.id))

    def _ng_input_defaults(self, rule, contract):
        res = super()._ng_input_defaults(rule, contract)
        asigs = self._ar_asignaciones().filtered(
            lambda a: a.rule_id == rule
            and (a.ambito != "contrato" or a.contract_id == contract)
            and a._aplica(self)
        )
        # prioridad: contrato > estructura > general
        orden = {"contrato": 0, "estructura": 1, "general": 2}
        for a in asigs.sorted(lambda a: (orden[a.ambito], a.sequence)):
            if a.unidad_manual or a.importe_manual:
                res.update(amount_qty=a.unidad_manual, amount=a.importe_manual)
                break
        return res

    # ------------------------------------------------------------------
    # Snapshot al confirmar
    # ------------------------------------------------------------------

    def action_payslip_done(self):
        res = super().action_payslip_done()
        for slip in self:
            slip.ar_snapshot = slip._ar_snapshot_vals()
        return res

    def _ar_snapshot_vals(self):
        self.ensure_one()
        contract = self._get_employee_contracts()[:1]
        if not contract:
            return {}
        vals = self._ar_variables_contrato(contract)
        res = {}
        for k, v in vals.items():
            if isinstance(v, Decimal):
                res[k] = {"d": format(v.normalize(), "f")}
            elif isinstance(v, date):
                res[k] = {"f": v.isoformat()}
            else:
                res[k] = v
        return res

    def _ar_snapshot_variables(self):
        res = {}
        for k, v in (self.ar_snapshot or {}).items():
            if isinstance(v, dict) and "d" in v:
                res[k] = Decimal(v["d"])
            elif isinstance(v, dict) and "f" in v:
                res[k] = date.fromisoformat(v["f"])
            else:
                res[k] = v
        return res

    # ------------------------------------------------------------------
    # Variables
    # ------------------------------------------------------------------

    def _ng_variables(self, ctx):
        res = super()._ng_variables(ctx)
        if self.state == "done" and self.ar_snapshot:
            res.update(self._ar_snapshot_variables())
        else:
            res.update(self._ar_variables_contrato(ctx.contract))
        res.update(self._ar_variables_liquidacion())
        return res

    def _ar_variables_liquidacion(self):
        self.ensure_one()
        run = self.payslip_run_id
        tipo = self.ar_tipo_liquidacion or "MENSUAL"
        company = self.company_id or self.env.company
        return {
            "LIQUIDACION_TIPO": tipo,
            "LIQUIDACION_MENSUAL": tipo == "MENSUAL",
            "LIQUIDACION_1_QUINCENA": tipo == "QUINCENA_1",
            "LIQUIDACION_2_QUINCENA": tipo == "QUINCENA_2",
            "LIQUIDACION_AGUINALDO": tipo == "AGUINALDO",
            "LIQUIDACION_VACACIONES": tipo == "VACACIONES",
            "LIQUIDACION_OTROS": tipo == "OTROS",
            "LIQUIDACION_ORDEN": run.ar_orden if run else 1,
            "LIQUIDACION_FECHA_DESDE": self.date_from,
            "LIQUIDACION_FECHA_HASTA": self.date_to,
            "NUMERO_RECIBO": self.ar_numero_recibo or 1,
            "FECHA_PAGO": (run.ar_fecha_pago if run else False) or self.date_to,
            "LUGAR_PAGO": (run.ar_lugar_pago if run else "") or "",
            "CUIT_NUMERICO_EMPRESA": _digitos(company.vat),
            "EMPRESA_CUIT_NUMERICO": _digitos(company.vat),
            "RAZON_SOCIAL": company.name or "",
            "TIPO_EMPRESA": company.ar_payroll_tipo_empleador or "1",
        }

    def _ar_fecha_antiguedad(self, contract):
        if contract.ar_fecha_antiguedad:
            return contract.ar_fecha_antiguedad
        contratos = (
            self.env["hr.contract"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", contract.employee_id.id),
                    ("state", "!=", "cancel"),
                ],
                order="date_start",
                limit=1,
            )
        )
        return (contratos or contract).date_start

    def _ar_variables_contrato(self, contract):
        """Catálogo de variables del empleado y su contrato (a ``date_to``)."""
        self.ensure_one()
        emp = contract.employee_id.sudo()
        contract = contract.sudo()
        ref = self.date_to
        conv = contract.ar_convenio_id
        cat = contract.ar_categoria_id
        os_ = contract.ar_obra_social_id
        sind = contract.ar_sindicato_id

        inicio = self._ar_fecha_antiguedad(contract)
        if inicio and inicio <= ref:
            rd = relativedelta(ref, inicio)
            anios = rd.years + (contract.ar_antiguedad_adicional or 0)
            meses_resto = rd.months
            dias_total = (ref - inicio).days + 1
        else:
            anios = contract.ar_antiguedad_adicional or 0
            meses_resto = 0
            dias_total = 0
        sueldo_cat, adic_cat, aux_cat = cat._escala_vigente(ref) if cat else (0, 0, 0)
        apellido, nombres = emp._ar_apellido_nombres()
        cuil = _digitos(emp.ar_cuil)

        def cod(rec):
            return rec.code if rec else ""

        horas_conv = conv.horas or 0
        dias_conv = conv.dias or 0
        return {
            # empleado
            "LEGAJO": emp.ar_legajo or str(emp.id),
            "NOMBRE": nombres,
            "APELLIDO": apellido,
            "CUIL": emp.ar_cuil or "",
            "CUIL_NUMERICO": cuil,
            "FECHA_NACIMIENTO": emp.birthday,
            "EDAD": relativedelta(ref, emp.birthday).years if emp.birthday else 0,
            "SEXO": SEXO.get(emp.gender, ""),
            "ESTADO_CIVIL": ESTADO_CIVIL.get(emp.marital, ""),
            "NACIONALIDAD": emp.country_id.name or "",
            "DIRECCION": " ".join(
                p for p in (emp.private_street, emp.private_street2) if p
            ),
            "LOCALIDAD": emp.private_city or "",
            "CODIGO_POSTAL": emp.private_zip or "",
            "PROVINCIA": emp.private_state_id.name or "",
            "CBU": emp.bank_account_id.acc_number or "",
            "ORDEN_EMPLEADO": emp.id,
            # contrato / antigüedad
            "FECHA_INGRESO": inicio,
            "FECHA_EGRESO": contract.date_end,
            "ANTIGUEDAD": anios,
            "ANTIGÜEDAD": anios,
            "ANTIGUEDAD_MES": meses_resto,
            "ANTIGUEDAD_MESES": anios * 12 + meses_resto,
            "ANTIGUEDAD_DIAS": dias_total,
            "SUELDO": to_dec(contract.wage),
            "ADICIONAL_EMPLEADO": to_dec(contract.ar_adicional),
            "AUXILIAR_EMPLEADO": to_dec(contract.ar_auxiliar),
            "PORCENTAJE_EMPLEADO": to_dec(contract.ar_porcentaje),
            "DIAS_EMPLEADO": to_dec(contract.ar_dias or dias_conv or 30),
            "HORAS_EMPLEADO": to_dec(contract.ar_horas or horas_conv),
            "JORNADA_COMPLETA": contract.ar_jornada in ("COMPLETA", False),
            "MEDIA_JORNADA": contract.ar_jornada == "MEDIA",
            "JORNADA_REDUCIDA": contract.ar_jornada == "REDUCIDA",
            "PROPORCIONAL": bool(contract.ar_proporcional),
            "EMPLEADO_JORNALIZADO": contract.ar_liquidacion == "JORNAL",
            "VACACIONES_EMPLEADO": to_dec(contract.ar_vacaciones),
            # convenio / categoría
            "TIENE_CONVENIO": bool(conv),
            "CONVENIO": cod(conv),
            "CATEGORIA": cod(cat),
            "SUELDO_CATEGORIA": to_dec(sueldo_cat),
            "ADICIONAL_CATEGORIA": to_dec(adic_cat),
            "AUXILIAR_CATEGORIA": to_dec(aux_cat),
            "DIAS_CONVENIO": to_dec(dias_conv),
            # 1 sin convenio (evita división por cero, como el sistema original)
            "HORAS_CONVENIO": to_dec(horas_conv or 1),
            # obra social / sindicato
            "TIENE_OBRA_SOCIAL": bool(os_),
            "OBRA_SOCIAL": cod(os_),
            "OBRA_SOCIAL_APORTE_PORCENTAJE": to_dec(os_.aporte_porcentaje),
            "OBRA_SOCIAL_RETENCION_PORCENTAJE": to_dec(os_.retencion_porcentaje),
            "TIENE_SINDICATO": bool(sind),
            "SINDICATO": cod(sind),
            "SINDICATO_APORTE_PORCENTAJE": to_dec(sind.aporte_porcentaje),
            "SINDICATO_RETENCION_PORCENTAJE": to_dec(sind.retencion_porcentaje),
            "SINDICATO_RETENCION_IMPORTE": to_dec(sind.retencion_importe),
            # AFIP
            "SITUACION_LABORAL": cod(contract.ar_situacion_id),
            "CONDICION_LABORAL": cod(contract.ar_condicion_id),
            "ACTIVIDAD": cod(contract.ar_actividad_id),
            "MODALIDAD": cod(contract.ar_modalidad_id),
            "INCAPACIDAD": cod(contract.ar_incapacidad_id),
            "CODIGO_ZONA": cod(contract.ar_zona_id),
            "SITUACION_REVISTA_1": cod(contract.ar_situacion_revista_1_id)
            or cod(contract.ar_situacion_id),
            "DIA_INICIO_1": contract.ar_dia_inicio_1 or 1,
            "SITUACION_REVISTA_2": cod(contract.ar_situacion_revista_2_id),
            "DIA_INICIO_2": contract.ar_dia_inicio_2 or 0,
            "SITUACION_REVISTA_3": cod(contract.ar_situacion_revista_3_id),
            "DIA_INICIO_3": contract.ar_dia_inicio_3 or 0,
        }

    # ------------------------------------------------------------------
    # Funciones
    # ------------------------------------------------------------------

    def _ng_fn_FAMILIARES(self, ctx, view, args):
        """FAMILIARES(parentesco, op, expresión).

        parentesco: CONYUGE, HIJO, PRENATAL, FAMILIAR, OTRO, TODOS o
        FAMILIAR_A_CARGO (familiar u otro marcado como a cargo). La expresión
        se evalúa por familiar con EDAD_FAMILIAR, ADHERENTE, DISCAPACIDAD, etc.
        """
        self._ng_args("FAMILIARES", args, 3)
        par, op, expr = args
        parentesco = self._ng_codigo(par)
        ref = self.date_to
        valores = []
        for fam in ctx.employee.sudo().ar_familiar_ids:
            if not fam._vigente(ref):
                continue
            if parentesco == "TODOS":
                pass
            elif parentesco == "FAMILIAR_A_CARGO":
                if not (fam.deducible and fam.parentesco in ("FAMILIAR", "OTRO")):
                    continue
            elif fam.parentesco != parentesco:
                continue
            valores.append(self._ng_eval_en(ctx, view, expr, fam._ng_vars(ref)))
        return agregar(op.nombre, valores)
