# SKF-utc-anchored-dates

Detalle de la fila SKF-utc-anchored-dates de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 7).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- Se arregla en skforecast (`BUG-utc-midnight-anchored-freq` y `BUG-daily-utc-steps-ambiguous`, las dos P2 y abiertas en su roadmap el 2026-12-27).
- En `backtest()` ya avisa `PredictionDatesWarning` (#158). En `forecast()` sin `exog`, las fechas salen una hora después sin aviso.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Los forecasters de ML deciden si las fechas avanzan en hora local o en pasos de UTC (`_is_utc_anchored_index`) con `last_window.index`, solo las filas de la ventana

**En skforecast**: `BUG-utc-midnight-anchored-freq` (P2), que desde el 2026-12-01 recoge la variante diaria (datos en calendario local a la hora que en invierno es medianoche UTC), y `BUG-daily-utc-steps-ambiguous` (P2), el caso contrario

**Estado**: Sin empezar; no entran en la 0.28.0. Borrador del issue escrito el 2026-11-27; lo abre Joaquín

**Efecto aquí**: `_forecast_dates` reconstruye las fechas desde la primera de los datos, y difieren con datos a una hora local que solo es medianoche UTC parte del año (diarios a las 20:00 de Nueva York) y un horizonte que cruza un cambio de hora. Con pandas 3.1.1 ningún `exog` pasa las dos comprobaciones; con pandas 2.3 el forecast fecha las predicciones a las 19:00 tras el cambio. Sin `exog`, `forecast()` devuelve esas fechas una hora después sin aviso, con pandas 2.3.3 y 3.1.2 (2026-12-09). En `backtest()` lo dice `PredictionDatesWarning` desde [#158](https://github.com/skforecast/skforecast-ai/pull/158)
