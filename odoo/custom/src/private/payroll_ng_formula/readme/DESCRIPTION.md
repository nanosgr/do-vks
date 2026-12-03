Integra el motor de fórmulas NG (librería Rust `ng_motor`) con OCA `payroll`.

Cada concepto de liquidación es una regla salarial (`hr.salary.rule`) con tipo de
importe y de condición **Fórmula NG**, que define fórmulas de _unidad_, _unitario_,
_importe_ y _condición_ escritas en el lenguaje del sistema de sueldos NG (`#10`,
`TABLA(...)`, `RECIBOS(...)`, `NOVEDADES(...)`, auxiliares con `?`, etc.).

El módulo es genérico (sin lógica argentina): aporta las tablas, las fórmulas
auxiliares, las novedades, los valores manuales por concepto y el registro de funciones
y variables que otros módulos (p. ej. `l10n_ar_payroll`) extienden.
