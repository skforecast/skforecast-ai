# BUG-stats-forecast-missing-train

Detalle de la fila BUG-stats-forecast-missing-train de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 5).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** en `forecast()` de `ForecasterStats` la comprobación que `backtest()` ya tiene desde #168: nombrar las fechas sin valor antes de ejecutar el script.
- El plan ya dice que hay que imputar, así que el fallo no llega sin aviso.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: `forecast()` de `ForecasterStats` con un valor ausente del objetivo entre las fechas que entrena (todas sin `test_size`, las anteriores al test con él) no tiene comprobación previa: falla dentro del script con `ForecastExecutionError` y el mensaje de skforecast ("`y` has missing values"), sin nombrar las fechas ni decir qué hacer. `backtest()` ya lo comprueba antes y nombra las fechas ([#168](https://github.com/skforecast/skforecast-ai/pull/168)); sería la misma comprobación para `forecast()`

**Prioridad**: P4

**Esfuerzo**: S

**Estado**: Visto en [#168](https://github.com/skforecast/skforecast-ai/pull/168); el plan ya dice que hay que imputar
