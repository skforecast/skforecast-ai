# LLM-arima-auto-order

Detalle de la fila LLM-arima-auto-order de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** que la explicación de un plan de ForecasterStats sin `order` diga que la selección es automática. Cambia sus goldens.
- **Cómo se valida**: pasada parcial de pago con `stats_backtest` en h2o, más un escenario con `order` dado, que no existe.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La explicación de un plan de ForecasterStats solo habla de los órdenes del ARIMA cuando el usuario da `order` (#170). Sin él dice que el modelo "estimates its own autoregressive and seasonal structure", y la respuesta de `stats_backtest` dice que el contexto no aclara si el orden se eligió automáticamente. Decir que la selección es automática. Cambia la explicación del plan y sus goldens. Pasada parcial: `stats_backtest` en h2o, y de paso un escenario con `order` dado, que no existe

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto en REL-paid-check-final (h2o)
