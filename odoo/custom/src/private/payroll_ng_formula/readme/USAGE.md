1. Definir en cada categoría salarial su **Columna NG** (Remunerativo, No remunerativo,
   Descuento, Contribución o Auxiliar): determina los totales `TOTAL_*`, `SUELDO_NETO`,
   `SUELDO_BRUTO` y `COSTO_LABORAL`.
2. Crear los conceptos como reglas con tipo de importe _Fórmula NG_. El orden de cálculo
   es la secuencia; un `#codigo` con secuencia mayor vale 0.
3. Para cada concepto se evalúa UNIDAD → UNITARIO → IMPORTE → CONDICIÓN (la condición
   puede usar `UNIDAD` e `IMPORTE`). El importe se redondea a los decimales configurados
   (mitad hacia arriba).
4. Valores manuales: activar _Permite unidad/importe manual_; en el recibo se carga la
   entrada con el código del concepto (`Cantidad` = `UNIDAD_MANUAL`, `Importe` =
   `IMPORTE_MANUAL`).
5. Configuración > Fórmulas NG: auxiliares, tablas, tipos de novedad y el asistente
   _Probar fórmula_, que muestra las variables y conceptos usados.

Política ante errores de fórmula (parámetro de sistema
`payroll_ng_formula.error_policy`): `raise` (por defecto, detiene el cálculo) o `line`
(guarda la línea con importe 0 y el error).

Para agregar funciones de dominio: definir en `hr.payslip` un método
`_ng_fn_<NOMBRE>(self, ctx, view, args)`; para variables, extender
`_ng_variables(self, ctx)`.
