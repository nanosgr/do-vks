# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models

from .. import engine


class HrSalaryRuleCategory(models.Model):
    _inherit = "hr.salary.rule.category"

    ng_columna = fields.Selection(
        engine.COLUMNAS,
        string="Columna NG",
        help="Columna del recibo a la que suman los conceptos de esta categoría "
        "(TOTAL_REMUNERATIVO, TOTAL_DESCUENTO, ...). Si está vacía se hereda de "
        "la categoría padre.",
    )

    def _ng_columna_efectiva(self):
        cat = self[:1]
        while cat:
            if cat.ng_columna:
                return cat.ng_columna
            cat = cat.parent_id
        return False
