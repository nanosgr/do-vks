# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import api, fields, models

JORNADAS = [
    ("COMPLETA", "Completa"),
    ("MEDIA", "Media jornada"),
    ("REDUCIDA", "Reducida"),
]


def _codigo(tipo, string, **kw):
    return fields.Many2one(
        "ar.payroll.codigo",
        string=string,
        domain=[("tipo", "=", tipo)],
        **kw,
    )


class HrContract(models.Model):
    _inherit = "hr.contract"

    ar_convenio_id = fields.Many2one(
        "ar.payroll.convenio", string="Convenio", tracking=True
    )
    ar_categoria_id = fields.Many2one(
        "ar.payroll.categoria",
        string="Categoría",
        domain="[('convenio_id', '=', ar_convenio_id)]",
        tracking=True,
    )
    ar_adicional = fields.Float(
        "Adicional", digits="Payroll", help="ADICIONAL_EMPLEADO"
    )
    ar_auxiliar = fields.Float("Auxiliar", digits="Payroll", help="AUXILIAR_EMPLEADO")
    ar_porcentaje = fields.Float("Porcentaje", help="PORCENTAJE_EMPLEADO")
    ar_dias = fields.Float("Días", help="DIAS_EMPLEADO (vacío: los del convenio)")
    ar_horas = fields.Float("Horas", help="HORAS_EMPLEADO (vacío: las del convenio)")
    ar_jornada = fields.Selection(JORNADAS, string="Jornada", default="COMPLETA")
    ar_proporcional = fields.Boolean("Liquidación proporcional")
    ar_liquidacion = fields.Selection(
        [("MENSUAL", "Mensual"), ("JORNAL", "Jornal")],
        string="Modalidad de liquidación",
        default="MENSUAL",
    )
    ar_vacaciones = fields.Float("Días de vacaciones", help="VACACIONES_EMPLEADO")
    ar_obra_social_id = fields.Many2one("ar.payroll.obra_social", string="Obra social")
    ar_sindicato_id = fields.Many2one("ar.payroll.sindicato", string="Sindicato")
    ar_fecha_antiguedad = fields.Date(
        "Fecha de antigüedad",
        help="Vacía: fecha de inicio del primer contrato del empleado.",
    )
    ar_antiguedad_adicional = fields.Integer(
        "Años de antigüedad reconocidos", help="Se suman a la antigüedad calculada."
    )
    # Datos AFIP (SICOSS / LSD)
    ar_situacion_id = _codigo("situacion_revista", "Situación de revista")
    ar_condicion_id = _codigo("condicion", "Condición")
    ar_actividad_id = _codigo("actividad", "Actividad")
    ar_modalidad_id = _codigo("modalidad", "Modalidad de contratación")
    ar_incapacidad_id = _codigo("incapacidad", "Siniestrado / incapacidad")
    ar_zona_id = _codigo("zona", "Zona")
    ar_situacion_revista_1_id = _codigo("situacion_revista", "Situación de revista 1")
    ar_dia_inicio_1 = fields.Integer("Día inicio 1")
    ar_situacion_revista_2_id = _codigo("situacion_revista", "Situación de revista 2")
    ar_dia_inicio_2 = fields.Integer("Día inicio 2")
    ar_situacion_revista_3_id = _codigo("situacion_revista", "Situación de revista 3")
    ar_dia_inicio_3 = fields.Integer("Día inicio 3")
    ar_asignacion_ids = fields.One2many(
        "ar.payroll.asignacion", "contract_id", string="Conceptos individuales"
    )

    @api.onchange("ar_convenio_id")
    def _onchange_ar_convenio_id(self):
        conv = self.ar_convenio_id
        if self.ar_categoria_id.convenio_id != conv:
            self.ar_categoria_id = False
        if conv:
            if conv.obra_social_id and not self.ar_obra_social_id:
                self.ar_obra_social_id = conv.obra_social_id
            if conv.struct_id:
                self.struct_id = conv.struct_id
            if conv.liquidacion:
                self.ar_liquidacion = conv.liquidacion

    @api.onchange("ar_categoria_id", "date_start")
    def _onchange_ar_categoria_id(self):
        cat = self.ar_categoria_id
        if cat:
            sueldo = cat._escala_vigente(self.date_start or fields.Date.today())[0]
            if sueldo:
                self.wage = sueldo
