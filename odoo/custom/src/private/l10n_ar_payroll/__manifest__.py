# Copyright 2026 Vikingo Software
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Argentina - Liquidación de sueldos",
    "summary": "Convenios, escalas, datos AFIP, familiares y asignación de "
    "conceptos para liquidar sueldos argentinos con fórmulas NG",
    "version": "18.0.1.0.0",
    "category": "Payroll Localization",
    "author": "Vikingo Software",
    "website": "https://vikingosoftware.com",
    "license": "LGPL-3",
    "depends": ["payroll_ng_formula", "hr_contract", "l10n_ar"],
    "external_dependencies": {"python": ["python-stdnum"]},
    "data": [
        "security/ir.model.access.csv",
        "data/ar.payroll.codigo.csv",
        "data/ar.payroll.obra_social.csv",
        "data/hr_salary_rule_category_data.xml",
        "data/hr_salary_rule_tag_data.xml",
        "views/ar_payroll_maestros_views.xml",
        "views/hr_employee_views.xml",
        "views/hr_contract_views.xml",
        "views/hr_payslip_views.xml",
        "views/res_company_views.xml",
    ],
    "installable": True,
}
