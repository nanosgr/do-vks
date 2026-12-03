# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestNgPayroll(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        Cat = env["hr.salary.rule.category"]
        cls.cat_rem = Cat.create(
            {"name": "Remunerativo", "code": "NG_REM", "ng_columna": "REMUNERATIVO"}
        )
        cls.cat_norem = Cat.create(
            {
                "name": "No remunerativo",
                "code": "NG_NOREM",
                "ng_columna": "NO_REMUNERATIVO",
            }
        )
        cls.cat_desc = Cat.create(
            {"name": "Descuento", "code": "NG_DESC", "ng_columna": "DESCUENTO"}
        )
        cls.cat_aux = Cat.create(
            {"name": "Auxiliar", "code": "NG_AUX", "ng_columna": "AUXILIAR"}
        )
        cls.cat_hijo = Cat.create(
            {"name": "Hijo de REM", "code": "NG_REM2", "parent_id": cls.cat_rem.id}
        )

        env["ng.formula.auxiliar"].create(
            [
                {
                    "formato": "ANTIG_PORC",
                    "formula": "TABLA(ANTIGUEDAD_TABLA, "
                    "ANTIG>=COL1 AND (ANTIG<COL2 OR COL2 = NULL), COL3)",
                },
                # en l10n_ar la antigüedad la aporta el catálogo de variables
                {"formato": "ANTIG", "formula": "INPUT('ANTIG')"},
                {"formato": "DOBLE(<x>)", "formula": "? * 2"},
            ]
        )
        tabla = env["ng.tabla"].create(
            {
                "code": "ANTIGUEDAD_TABLA",
                "name": "Antigüedad",
                "col1_type": "INTEGER",
                "col2_type": "INTEGER",
                "col3_type": "DECIMAL",
            }
        )
        env["ng.tabla.fila"].create(
            [
                {
                    "tabla_id": tabla.id,
                    "sequence": 1,
                    "col1": "0",
                    "col2": "1",
                    "col3": "0",
                },
                {
                    "tabla_id": tabla.id,
                    "sequence": 2,
                    "col1": "1",
                    "col2": "5",
                    "col3": "2",
                },
                {
                    "tabla_id": tabla.id,
                    "sequence": 3,
                    "col1": "5",
                    "col2": "",
                    "col3": "5",
                },
            ]
        )
        cls.tipo_hx = env["ng.novedad.tipo"].create(
            {"code": "HORA_EXTRA", "name": "Horas extras", "data_type": "DECIMAL"}
        )

        Rule = env["hr.salary.rule"]

        def rule(code, seq, cat, **kw):
            vals = {
                "name": f"Concepto {code}",
                "code": code,
                "sequence": seq,
                "category_id": cat.id,
                "amount_select": "ng",
                "condition_select": "ng",
            }
            vals.update(kw)
            return Rule.create(vals)

        cls.rules = (
            rule(
                "10",
                10,
                cls.cat_rem,
                ng_formula_unidad="IF(UNIDAD_MANUAL<>0, UNIDAD_MANUAL, 30)",
                ng_formula_importe="SUELDO / 30 * UNIDAD",
                ng_permite_unidad_manual=True,
            )
            # referencia hacia adelante: #90 todavía no está calculado → 0
            | rule("15", 15, cls.cat_aux, ng_formula_importe="#90 + 1")
            | rule(
                "40",
                40,
                cls.cat_hijo,
                ng_formula_unidad="NOVEDADES(FECHA_DESDE..FECHA_HASTA, +, HORA_EXTRA)",
                ng_formula_importe="#10 / 200 * UNIDAD * 1.5",
                ng_formula_condicion="UNIDAD > 0",
            )
            | rule(
                "80",
                80,
                cls.cat_rem,
                ng_formula_unidad="ANTIG_PORC",
                ng_formula_importe="(#10 + #40) * UNIDAD / 100",
                ng_formula_condicion="IMPORTE > 0",
            )
            | rule(
                "90",
                90,
                cls.cat_norem,
                ng_formula_importe="IMPORTE_MANUAL",
                ng_permite_importe_manual=True,
                ng_formula_condicion="IMPORTE <> 0",
            )
            | rule(
                "400",
                400,
                cls.cat_desc,
                ng_formula_unidad="11",
                ng_formula_importe="TOTAL_REMUNERATIVO * UNIDAD / 100",
            )
            | rule(
                "500",
                500,
                cls.cat_aux,
                ng_formula_importe="TOTAL_REMUNERATIVO(#80) + DOBLE(1)",
            )
            | rule("900", 900, cls.cat_aux, ng_formula_importe="SUELDO_NETO")
            | rule(
                "990", 990, cls.cat_aux, ng_formula_importe="RECIBOS(1..12, MAX, #10)"
            )
        )
        cls.struct = env["hr.payroll.structure"].create(
            {"name": "Estructura NG", "code": "NG", "rule_ids": [(6, 0, cls.rules.ids)]}
        )
        cls.employee = env["hr.employee"].create({"name": "Empleado NG"})
        cls.contract = env["hr.contract"].create(
            {
                "name": "Contrato NG",
                "employee_id": cls.employee.id,
                "wage": 300000,
                "date_start": date(2020, 1, 1),
                "struct_id": cls.struct.id,
                "state": "open",
            }
        )

    def _payslip(self, desde, hasta, **vals):
        slip = self.env["hr.payslip"].create(
            dict(
                {
                    "employee_id": self.employee.id,
                    "contract_id": self.contract.id,
                    "struct_id": self.struct.id,
                    "date_from": desde,
                    "date_to": hasta,
                },
                **vals,
            )
        )
        slip.input_line_ids = [
            (0, 0, inp) for inp in slip.get_inputs(self.contract, desde, hasta)
        ]
        return slip

    def _lines(self, slip):
        return {ln.code: ln for ln in slip.line_ids}

    def _patch_antig(self, slip, valor):
        """Carga la antigüedad (variable ANTIG) como entrada del recibo."""
        slip.input_line_ids = [
            (
                0,
                0,
                {
                    "name": "Antigüedad",
                    "code": "ANTIG",
                    "amount": valor,
                    "contract_id": self.contract.id,
                },
            )
        ]

    def test_liquidacion_basica(self):
        self.env["ng.novedad"].create(
            [
                {
                    "employee_id": self.employee.id,
                    "tipo_id": self.tipo_hx.id,
                    "date": date(2026, 6, 10),
                    "value": "4",
                },
                {
                    "employee_id": self.employee.id,
                    "tipo_id": self.tipo_hx.id,
                    "date": date(2026, 6, 20),
                    "value": "6",
                },
                # fuera del período
                {
                    "employee_id": self.employee.id,
                    "tipo_id": self.tipo_hx.id,
                    "date": date(2026, 5, 20),
                    "value": "100",
                },
            ]
        )
        slip = self._payslip(date(2026, 6, 1), date(2026, 6, 30))
        self._patch_antig(slip, 3)
        slip.compute_sheet()
        ln = self._lines(slip)
        self.assertAlmostEqual(ln["10"].total, 300000)
        self.assertAlmostEqual(ln["10"].ng_unidad, 30)
        self.assertAlmostEqual(ln["15"].total, 1)  # #90 aún no calculado
        self.assertAlmostEqual(ln["40"].ng_unidad, 10)
        self.assertAlmostEqual(ln["40"].total, 22500)  # 300000/200*10*1.5
        self.assertAlmostEqual(ln["80"].ng_unidad, 2)
        self.assertAlmostEqual(ln["80"].total, 6450)  # (300000+22500)*2%
        self.assertNotIn("90", ln)  # condición IMPORTE <> 0 con importe manual 0
        rem = 300000 + 22500 + 6450
        self.assertAlmostEqual(ln["400"].total, round(rem * 0.11, 2))
        self.assertAlmostEqual(ln["500"].total, rem - 6450 + 2)
        self.assertAlmostEqual(ln["900"].total, round(rem - rem * 0.11, 2))
        self.assertEqual(
            ln["40"].ng_columna_linea, "REMUNERATIVO"
        )  # heredada del padre
        # RECIBOS incluye el recibo actual (mes 6 dentro de 1..12)
        self.assertAlmostEqual(ln["990"].total, 300000)

    def test_valores_manuales_se_conservan(self):
        slip = self._payslip(date(2026, 7, 1), date(2026, 7, 31))
        self._patch_antig(slip, 0)
        inp10 = slip.input_line_ids.filtered(lambda i: i.code == "10")
        inp90 = slip.input_line_ids.filtered(lambda i: i.code == "90")
        self.assertTrue(inp10 and inp90, "las reglas con carga manual crean sus inputs")
        inp10.amount_qty = 15
        inp90.amount = 5000
        slip.compute_sheet()
        ln = self._lines(slip)
        self.assertAlmostEqual(ln["10"].total, 150000)
        self.assertAlmostEqual(ln["90"].total, 5000)
        self.assertAlmostEqual(ln["90"].ng_importe_manual, 5000)
        self.assertNotIn("80", ln)  # ANTIG 0 → 0% → condición IMPORTE > 0 falsa
        slip.compute_sheet()
        self.assertAlmostEqual(self._lines(slip)["10"].total, 150000)

    def test_recibos_historicos(self):
        meses = [(1, 100000), (2, 400000), (3, 200000)]
        for mes, sueldo in meses:
            self.contract.wage = sueldo
            s = self._payslip(date(2025, mes, 1), date(2025, mes, 28))
            self._patch_antig(s, 0)
            s.compute_sheet()
            s.action_payslip_done()
        self.contract.wage = 50000
        slip = self._payslip(date(2025, 4, 1), date(2025, 4, 30))
        self._patch_antig(slip, 0)
        slip.compute_sheet()
        self.assertAlmostEqual(self._lines(slip)["990"].total, 400000)

    def test_validacion_de_formulas(self):
        with self.assertRaises(ValidationError):
            self.rules[0].ng_formula_importe = "SUELDO / "
        with self.assertRaises(ValidationError):
            self.env["ng.formula.auxiliar"].create(
                [{"formato": "A1", "formula": "B1"}, {"formato": "B1", "formula": "A1"}]
            )

    def test_error_de_evaluacion(self):
        self.rules[0].ng_formula_importe = "VARIABLE_INEXISTENTE * 2"
        slip = self._payslip(date(2026, 8, 1), date(2026, 8, 31))
        self._patch_antig(slip, 0)
        with self.assertRaisesRegex(UserError, "VARIABLE_INEXISTENTE"):
            slip.compute_sheet()
        # con política 'line' se guarda el error en la línea y el importe queda en 0
        self.env["ir.config_parameter"].sudo().set_param(
            "payroll_ng_formula.error_policy", "line"
        )
        slip.compute_sheet()
        ln = self._lines(slip)["10"]
        self.assertEqual(ln.total, 0)
        self.assertIn("VARIABLE_INEXISTENTE", ln.ng_error)

    def test_probar_formula(self):
        slip = self._payslip(date(2026, 9, 1), date(2026, 9, 30))
        self._patch_antig(slip, 7)
        wiz = self.env["ng.probar.formula"].create(
            {"rule_id": self.rules[3].id, "payslip_id": slip.id}
        )
        wiz.action_probar()
        self.assertIn("Importe: 15000", wiz.resultado)  # 300000 * 5%
        self.assertIn("Unidad: 5", wiz.resultado)
        self.assertIn("#10 = 300000", wiz.resultado)
        self.assertFalse(slip.line_ids, "probar no guarda líneas")
