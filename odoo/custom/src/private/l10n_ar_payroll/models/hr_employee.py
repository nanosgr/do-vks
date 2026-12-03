# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from dateutil.relativedelta import relativedelta
from stdnum.ar import cuit as stdnum_cuit

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

PARENTESCOS = [
    ("CONYUGE", "Cónyuge"),
    ("HIJO", "Hijo/a"),
    ("PRENATAL", "Prenatal"),
    ("FAMILIAR", "Familiar a cargo"),
    ("OTRO", "Otro"),
]


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    ar_legajo = fields.Char("Legajo", groups="hr.group_hr_user", copy=False)
    ar_cuil = fields.Char("CUIL", groups="hr.group_hr_user", copy=False)
    ar_apellido = fields.Char("Apellido", groups="hr.group_hr_user")
    ar_nombres = fields.Char("Nombres", groups="hr.group_hr_user")
    ar_familiar_ids = fields.One2many(
        "ar.payroll.familiar",
        "employee_id",
        string="Familiares",
        groups="hr.group_hr_user",
    )

    @api.constrains("ar_cuil")
    def _check_ar_cuil(self):
        for emp in self.sudo():
            if emp.ar_cuil and not stdnum_cuit.is_valid(emp.ar_cuil):
                raise ValidationError(_("El CUIL %s no es válido.", emp.ar_cuil))

    def _ar_apellido_nombres(self):
        """(apellido, nombres): campos propios o, si faltan, a partir del nombre
        ('APELLIDO, Nombres' o 'Nombres Apellido')."""
        self.ensure_one()
        emp = self.sudo()
        if emp.ar_apellido or emp.ar_nombres:
            return emp.ar_apellido or "", emp.ar_nombres or ""
        name = (emp.name or "").strip()
        if "," in name:
            ape, nom = name.split(",", 1)
            return ape.strip(), nom.strip()
        partes = name.rsplit(" ", 1)
        return (partes[1], partes[0]) if len(partes) == 2 else (name, "")


class ArPayrollFamiliar(models.Model):
    _name = "ar.payroll.familiar"
    _description = "Familiar del empleado"
    _order = "employee_id, parentesco, fecha_nacimiento"

    employee_id = fields.Many2one(
        "hr.employee", required=True, ondelete="cascade", index=True
    )
    name = fields.Char("Nombre", required=True)
    parentesco = fields.Selection(PARENTESCOS, required=True, default="HIJO")
    cuil = fields.Char("CUIL")
    fecha_nacimiento = fields.Date()
    discapacidad = fields.Boolean()
    adopcion = fields.Boolean("Adopción")
    adherente = fields.Boolean(help="Adherente a la obra social")
    deducible = fields.Boolean(
        "A cargo / deducible", help="Deducible en Ganancias (a cargo)"
    )
    porcentaje = fields.Float("Porcentaje deducible", default=100)
    fecha_desde = fields.Date("Vigente desde", help="Vacío: sin límite")
    fecha_hasta = fields.Date("Vigente hasta", help="Vacío: sin límite")

    def _ng_vars(self, fecha):
        self.ensure_one()
        edad = (
            relativedelta(fecha, self.fecha_nacimiento).years
            if self.fecha_nacimiento
            else 0
        )
        return {
            "PARENTESCO": self.parentesco,
            "EDAD_FAMILIAR": edad,
            "FECHA_NACIMIENTO_FAMILIAR": self.fecha_nacimiento,
            "DISCAPACIDAD": self.discapacidad,
            "ADOPCION": self.adopcion,
            "ADHERENTE": self.adherente,
            "DEDUCIBLE": self.deducible,
            "A_CARGO": self.deducible,
            "PORCENTAJE_FAMILIAR": self.porcentaje,
        }

    def _vigente(self, fecha):
        self.ensure_one()
        return (not self.fecha_desde or self.fecha_desde <= fecha) and (
            not self.fecha_hasta or self.fecha_hasta >= fecha
        )
