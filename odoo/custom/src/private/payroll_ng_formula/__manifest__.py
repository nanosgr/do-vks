# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Payroll - Fórmulas NG",
    "summary": "Conceptos de liquidación con el motor de fórmulas NG (Rust)",
    "version": "18.0.1.0.0",
    "category": "Payroll",
    "website": "https://vikingosoftware.com",
    "author": "Vikingo Software",
    "license": "LGPL-3",
    "depends": ["payroll", "payroll_rule_tag"],
    "external_dependencies": {"python": ["ng_motor"]},
    "data": [
        "security/ir.model.access.csv",
        "views/hr_salary_rule_views.xml",
        "views/hr_salary_rule_category_views.xml",
        "views/hr_payslip_views.xml",
        "views/ng_formula_auxiliar_views.xml",
        "views/ng_tabla_views.xml",
        "views/ng_novedad_views.xml",
        "wizard/ng_probar_formula_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
}
