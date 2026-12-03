# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestL10nArPayroll(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.cat_rem = env.ref("l10n_ar_payroll.categoria_rem")
        cls.cat_desc = env.ref("l10n_ar_payroll.categoria_desc")
        cls.cat_aux = env.ref("l10n_ar_payroll.categoria_aux")
        cls.convenio = env["ar.payroll.convenio"].create(
            {"code": "130/75", "name": "Comercio", "horas": 200, "dias": 30}
        )
        cls.categoria = env["ar.payroll.categoria"].create(
            {
                "convenio_id": cls.convenio.id,
                "code": "ADM_A",
                "name": "Administrativo A",
                "sueldo": 100000,
                "escala_ids": [
                    (0, 0, {"date_from": date(2026, 1, 1), "sueldo": 500000}),
                    (
                        0,
                        0,
                        {
                            "date_from": date(2026, 6, 1),
                            "sueldo": 550000,
                            "adicional": 1000,
                        },
                    ),
                ],
            }
        )
        cls.sindicato = env["ar.payroll.sindicato"].create(
            {"code": "FAECYS", "name": "Comercio", "retencion_porcentaje": 2}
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

        cls.r_basico = rule(
            "AR10", 10, cls.cat_rem, ng_formula_importe="SUELDO_CATEGORIA"
        )
        cls.r_antig = rule(
            "AR20",
            20,
            cls.cat_rem,
            ng_formula_unidad="ANTIGUEDAD",
            ng_formula_importe="#AR10 * UNIDAD / 100",
            ng_formula_condicion="IMPORTE > 0",
        )
        cls.r_hijos = rule(
            "AR30",
            30,
            cls.cat_aux,
            ng_formula_unidad="FAMILIARES(HIJO, +, IF(EDAD_FAMILIAR < 18, 1, 0))",
            ng_formula_importe="UNIDAD",
        )
        cls.r_sind = rule(
            "AR40",
            40,
            cls.cat_desc,
            ng_formula_unidad="SINDICATO_RETENCION_PORCENTAJE",
            ng_formula_importe="TOTAL_REMUNERATIVO * UNIDAD / 100",
            ng_formula_condicion="TIENE_SINDICATO",
        )
        cls.r_sac = rule(
            "AR50",
            50,
            cls.cat_rem,
            ng_formula_importe="#AR10 / 2",
        )
        cls.r_bono = rule(
            "AR60",
            60,
            cls.cat_rem,
            ng_formula_importe="IMPORTE_MANUAL",
            ng_permite_importe_manual=True,
            ng_formula_condicion="IMPORTE <> 0",
        )
        cls.r_info = rule(
            "AR90",
            90,
            cls.cat_aux,
            ng_formula_importe="IF(CUIL_NUMERICO = '20123456786', 1, 0)",
        )
        cls.struct = env["hr.payroll.structure"].create(
            {
                "name": "Comercio",
                "code": "AR_COM",
                "rule_ids": [
                    (
                        6,
                        0,
                        (cls.r_basico | cls.r_antig | cls.r_hijos | cls.r_sind).ids
                        + (cls.r_sac | cls.r_info).ids,
                    )
                ],
            }
        )
        # el SAC sólo en liquidaciones de aguinaldo
        env["ar.payroll.asignacion"].create(
            {
                "ambito": "estructura",
                "struct_id": cls.struct.id,
                "rule_id": cls.r_sac.id,
                "tipo_liquidacion": "AGUINALDO",
            }
        )
        cls.employee = env["hr.employee"].create(
            {"name": "Pérez, Juan", "ar_cuil": "20-12345678-6"}
        )
        env["ar.payroll.familiar"].create(
            [
                {
                    "employee_id": cls.employee.id,
                    "name": "Hijo 1",
                    "parentesco": "HIJO",
                    "fecha_nacimiento": date(2015, 3, 1),
                },
                {
                    "employee_id": cls.employee.id,
                    "name": "Hijo 2",
                    "parentesco": "HIJO",
                    "fecha_nacimiento": date(2000, 3, 1),
                },
                {
                    "employee_id": cls.employee.id,
                    "name": "Cónyuge",
                    "parentesco": "CONYUGE",
                    "fecha_nacimiento": date(1985, 3, 1),
                },
            ]
        )
        cls.contract = env["hr.contract"].create(
            {
                "name": "Contrato AR",
                "employee_id": cls.employee.id,
                "wage": 500000,
                "date_start": date(2021, 3, 15),
                "struct_id": cls.struct.id,
                "state": "open",
                "ar_convenio_id": cls.convenio.id,
                "ar_categoria_id": cls.categoria.id,
                "ar_sindicato_id": cls.sindicato.id,
            }
        )

    def _payslip(self, desde, hasta, **vals):
        return self.env["hr.payslip"].create(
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

    def _lines(self, slip):
        return {ln.code: ln for ln in slip.line_ids}

    def test_liquidacion_mensual(self):
        slip = self._payslip(date(2026, 6, 1), date(2026, 6, 30))
        self.assertEqual(slip.ar_tipo_liquidacion, "MENSUAL")
        slip.compute_sheet()
        ln = self._lines(slip)
        # escala vigente a date_to (desde 01/06/2026)
        self.assertAlmostEqual(ln["AR10"].total, 550000)
        # 5 años de antigüedad al 30/06/2026 (ingreso 15/03/2021)
        self.assertAlmostEqual(ln["AR20"].ng_unidad, 5)
        self.assertAlmostEqual(ln["AR20"].total, 27500)
        # sólo un hijo menor de 18 años
        self.assertAlmostEqual(ln["AR30"].total, 1)
        self.assertAlmostEqual(ln["AR40"].total, round(577500 * 0.02, 2))
        self.assertAlmostEqual(ln["AR90"].total, 1)
        # SAC filtrado: la asignación de estructura es sólo para aguinaldo
        self.assertNotIn("AR50", ln)

    def test_escala_anterior_y_aguinaldo(self):
        slip = self._payslip(
            date(2026, 5, 1), date(2026, 5, 31), ar_tipo_liquidacion="AGUINALDO"
        )
        slip.compute_sheet()
        ln = self._lines(slip)
        self.assertAlmostEqual(ln["AR10"].total, 500000)
        self.assertAlmostEqual(ln["AR50"].total, 250000)

    def test_asignacion_individual_con_valor_por_defecto(self):
        self.env["ar.payroll.asignacion"].create(
            {
                "ambito": "contrato",
                "contract_id": self.contract.id,
                "rule_id": self.r_bono.id,
                "importe_manual": 1234.5,
                "date_from": date(2026, 6, 1),
                "date_to": date(2026, 6, 30),
            }
        )
        slip = self._payslip(date(2026, 6, 1), date(2026, 6, 30))
        slip.compute_sheet()
        ln = self._lines(slip)
        self.assertAlmostEqual(ln["AR60"].total, 1234.5)
        # fuera de vigencia no se liquida
        slip2 = self._payslip(date(2026, 7, 1), date(2026, 7, 31))
        slip2.compute_sheet()
        self.assertNotIn("AR60", self._lines(slip2))

    def test_asignacion_general(self):
        self.env["ar.payroll.asignacion"].create(
            {"ambito": "general", "rule_id": self.r_bono.id, "importe_manual": 10}
        )
        slip = self._payslip(date(2026, 6, 1), date(2026, 6, 30))
        slip.compute_sheet()
        self.assertAlmostEqual(self._lines(slip)["AR60"].total, 10)

    def test_lote_propaga_tipo(self):
        run = self.env["hr.payslip.run"].create(
            {
                "name": "SAC 1/2026",
                "date_start": date(2026, 6, 1),
                "date_end": date(2026, 6, 30),
                "ar_tipo_liquidacion": "AGUINALDO",
                "ar_numero_recibo": 2,
            }
        )
        wiz = (
            self.env["hr.payslip.employees"]
            .with_context(active_id=run.id)
            .create({"employee_ids": [(6, 0, self.employee.ids)]})
        )
        wiz.compute_sheet()
        slip = run.slip_ids
        self.assertEqual(slip.ar_tipo_liquidacion, "AGUINALDO")
        self.assertEqual(slip.ar_numero_recibo, 2)
        self.assertIn("AR50", self._lines(slip))

    def test_snapshot_al_confirmar(self):
        slip = self._payslip(date(2026, 6, 1), date(2026, 6, 30))
        slip.compute_sheet()
        slip.action_payslip_done()
        self.assertEqual(slip.ar_snapshot["CONVENIO"], "130/75")
        self.assertEqual(slip.ar_snapshot["SUELDO_CATEGORIA"], {"d": "550000"})
        # cambiar el contrato no altera las variables del recibo confirmado
        self.contract.ar_sindicato_id = False
        variables = slip._ar_snapshot_variables()
        self.assertTrue(variables["TIENE_SINDICATO"])
        self.assertEqual(variables["FECHA_INGRESO"], date(2021, 3, 15))

    def test_cuil_invalido(self):
        with self.assertRaises(ValidationError):
            self.env["hr.employee"].create({"name": "X", "ar_cuil": "20-12345678-0"})

    def test_apellido_nombres(self):
        self.assertEqual(self.employee._ar_apellido_nombres(), ("Pérez", "Juan"))
