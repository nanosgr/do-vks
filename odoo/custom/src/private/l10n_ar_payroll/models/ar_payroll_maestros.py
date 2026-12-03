# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import api, fields, models

TIPOS_CODIGO = [
    ("situacion_revista", "Situación de revista"),
    ("condicion", "Condición"),
    ("actividad", "Actividad"),
    ("modalidad", "Modalidad de contratación"),
    ("incapacidad", "Siniestrado / incapacidad"),
    ("zona", "Zona"),
]


class ArPayrollCodigo(models.Model):
    """Tablas de códigos de AFIP (SICOSS / Libro de Sueldos Digital)."""

    _name = "ar.payroll.codigo"
    _description = "Código AFIP de sueldos"
    _order = "tipo, sequence, code"
    _rec_names_search = ["code", "name"]

    tipo = fields.Selection(TIPOS_CODIGO, required=True, index=True)
    code = fields.Char("Código", required=True, index=True)
    name = fields.Char("Descripción", required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("tipo_code_uniq", "unique(tipo, code)", "El código ya existe para ese tipo."),
    ]

    @api.depends("code", "name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"[{rec.code}] {rec.name}"


class ArPayrollObraSocial(models.Model):
    _name = "ar.payroll.obra_social"
    _description = "Obra social"
    _order = "code"
    _rec_names_search = ["code", "name"]

    code = fields.Char("Código RNOS", required=True, index=True)
    name = fields.Char("Nombre", required=True)
    aporte_porcentaje = fields.Float("Aporte (%)")
    aporte_importe = fields.Float("Aporte (importe)")
    retencion_porcentaje = fields.Float("Retención (%)")
    retencion_importe = fields.Float("Retención (importe)")
    active = fields.Boolean(default=True)

    _sql_constraints = [("code_uniq", "unique(code)", "El código RNOS ya existe.")]

    @api.depends("code", "name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"[{rec.code}] {rec.name}"


class ArPayrollSindicato(models.Model):
    _name = "ar.payroll.sindicato"
    _description = "Sindicato"
    _order = "code"
    _rec_names_search = ["code", "name"]

    code = fields.Char("Código", required=True)
    name = fields.Char("Nombre", required=True)
    aporte_porcentaje = fields.Float("Aporte (%)")
    aporte_importe = fields.Float("Aporte (importe)")
    retencion_porcentaje = fields.Float("Retención (%)")
    retencion_importe = fields.Float("Retención (importe)")
    active = fields.Boolean(default=True)


class ArPayrollConvenio(models.Model):
    _name = "ar.payroll.convenio"
    _description = "Convenio colectivo de trabajo"
    _order = "sequence, code"
    _rec_names_search = ["code", "name"]

    code = fields.Char("Código", required=True, help="Ej.: 130/75")
    name = fields.Char("Descripción", required=True)
    sequence = fields.Integer(default=10)
    liquidacion = fields.Selection(
        [("MENSUAL", "Mensual"), ("JORNAL", "Jornal")],
        default="MENSUAL",
    )
    dias = fields.Float("Días", help="DIAS_CONVENIO")
    horas = fields.Float(help="HORAS_CONVENIO")
    obra_social_id = fields.Many2one("ar.payroll.obra_social", string="Obra social")
    struct_id = fields.Many2one(
        "hr.payroll.structure",
        string="Estructura (grupo de conceptos)",
        help="Estructura salarial propuesta para los contratos del convenio.",
    )
    categoria_ids = fields.One2many(
        "ar.payroll.categoria", "convenio_id", string="Categorías"
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="Compañía")


class ArPayrollCategoria(models.Model):
    _name = "ar.payroll.categoria"
    _description = "Categoría de convenio"
    _order = "convenio_id, sequence, code"
    _rec_names_search = ["code", "name"]

    convenio_id = fields.Many2one(
        "ar.payroll.convenio", required=True, ondelete="cascade", index=True
    )
    code = fields.Char("Código", required=True)
    name = fields.Char("Descripción", required=True)
    sequence = fields.Integer(default=10)
    sueldo = fields.Float(
        "Sueldo básico", digits="Payroll", help="Si no hay escala vigente."
    )
    adicional = fields.Float(digits="Payroll")
    auxiliar = fields.Float(digits="Payroll")
    jornada = fields.Float("Jornada (horas)")
    escala_ids = fields.One2many(
        "ar.payroll.categoria.escala", "categoria_id", string="Escala salarial"
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "code_uniq",
            "unique(convenio_id, code)",
            "La categoría ya existe en el convenio.",
        ),
    ]

    def _escala_vigente(self, fecha):
        """Valores (sueldo, adicional, auxiliar) vigentes a ``fecha``."""
        self.ensure_one()
        escala = self.escala_ids.filtered(
            lambda e: e.date_from <= fecha and (not e.date_to or e.date_to >= fecha)
        ).sorted("date_from", reverse=True)[:1]
        src = escala or self
        return src.sueldo, src.adicional, src.auxiliar


class ArPayrollCategoriaEscala(models.Model):
    _name = "ar.payroll.categoria.escala"
    _description = "Escala salarial de categoría"
    _order = "categoria_id, date_from desc"

    categoria_id = fields.Many2one(
        "ar.payroll.categoria", required=True, ondelete="cascade", index=True
    )
    convenio_id = fields.Many2one(related="categoria_id.convenio_id", store=True)
    date_from = fields.Date("Vigente desde", required=True)
    date_to = fields.Date("Vigente hasta")
    sueldo = fields.Float("Sueldo básico", digits="Payroll", required=True)
    adicional = fields.Float(digits="Payroll")
    auxiliar = fields.Float(digits="Payroll")
