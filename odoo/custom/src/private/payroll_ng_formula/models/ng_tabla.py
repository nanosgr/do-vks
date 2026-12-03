# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from datetime import datetime
from decimal import Decimal, InvalidOperation

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

TIPOS = [
    ("TEXT", "Texto"),
    ("INTEGER", "Entero"),
    ("DECIMAL", "Decimal"),
    ("DATE", "Fecha"),
]
N_COLS = 9


def convertir(valor, tipo):
    """Convierte el texto de una celda según el tipo de columna (vacío → None)."""
    if valor is None or valor is False:
        return None
    txt = str(valor).strip()
    if txt == "" or txt.upper() == "NULL":
        return None
    if tipo in ("INTEGER", "DECIMAL"):
        try:
            d = Decimal(txt.replace(",", "."))
        except InvalidOperation as e:
            raise ValueError(f"'{txt}' no es un número") from e
        return Decimal(int(d)) if tipo == "INTEGER" else d
    if tipo == "DATE":
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(txt, fmt).date()
            except ValueError:
                continue
        raise ValueError(f"'{txt}' no es una fecha")
    return txt


class NgTabla(models.Model):
    _name = "ng.tabla"
    _description = "Tabla NG"
    _order = "code"

    code = fields.Char(
        "Código", required=True, index=True, help="Nombre usado en TABLA(CODIGO, ...)"
    )
    name = fields.Char("Descripción", required=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company
    )
    fila_ids = fields.One2many("ng.tabla.fila", "tabla_id", string="Filas", copy=True)
    for _i in range(1, N_COLS + 1):
        locals()[f"col{_i}_name"] = fields.Char(f"Nombre col. {_i}")
        locals()[f"col{_i}_type"] = fields.Selection(
            TIPOS, string=f"Tipo col. {_i}", default="DECIMAL"
        )
    del _i

    _sql_constraints = [
        (
            "code_company_uniq",
            "unique(code, company_id)",
            "Ya existe una tabla con ese código.",
        ),
    ]

    @api.onchange("code")
    def _onchange_code(self):
        if self.code:
            self.code = self.code.strip().upper()

    def _ng_tipos(self):
        self.ensure_one()
        return [self[f"col{i}_type"] or "TEXT" for i in range(1, N_COLS + 1)]

    def _ng_filas(self):
        """Filas como dicts {COL1: valor tipado, ...} en orden."""
        self.ensure_one()
        tipos = self._ng_tipos()
        filas = []
        for fila in self.fila_ids.sorted(lambda f: (f.sequence, f.id)):
            filas.append(
                {
                    f"COL{i}": convertir(fila[f"col{i}"], tipos[i - 1])
                    for i in range(1, N_COLS + 1)
                }
            )
        return filas


class NgTablaFila(models.Model):
    _name = "ng.tabla.fila"
    _description = "Fila de tabla NG"
    _order = "tabla_id, sequence, id"

    tabla_id = fields.Many2one(
        "ng.tabla", required=True, ondelete="cascade", index=True
    )
    sequence = fields.Integer(default=10)
    for _i in range(1, N_COLS + 1):
        locals()[f"col{_i}"] = fields.Char(f"Col. {_i}")
    del _i

    @api.constrains(*[f"col{i}" for i in range(1, N_COLS + 1)])
    def _check_tipos(self):
        for fila in self:
            tipos = fila.tabla_id._ng_tipos()
            for i in range(1, N_COLS + 1):
                try:
                    convertir(fila[f"col{i}"], tipos[i - 1])
                except ValueError as e:
                    raise ValidationError(
                        _(
                            "Tabla %(t)s, columna %(c)s: %(e)s",
                            t=fila.tabla_id.code,
                            c=i,
                            e=e,
                        )
                    ) from e
