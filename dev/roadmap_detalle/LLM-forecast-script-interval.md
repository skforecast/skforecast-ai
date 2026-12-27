# LLM-forecast-script-interval

Detalle de la fila LLM-forecast-script-interval de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** dar las columnas de `predictions` (`pred`, `lower_bound`, `upper_bound`) en la sección `<script>` de un `forecast`, como ya se hace en la de un `backtest`.
- **Cómo se valida**: pasada parcial de pago con `code` en los cuatro datasets (8 llamadas).

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La sección `<script>` de un script de `forecast` solo nombra la variable `predictions`; la de un `backtest` da también sus columnas (`pred`, `lower_bound`, `upper_bound`). `ask()` contesta que no puede confirmar que el script calcule los intervalos del plan y manda a mirar `result.code`, cuando sí los calcula. Dar las columnas también en el modo de predicción. Pasada parcial: `code` en los cuatro datasets (8 llamadas)

**Prioridad**: P3

**Esfuerzo**: XS

**Estado**: Visto en REL-paid-check-final, 4 respuestas de 4; ya salía en la pasada del 2026-12-10
