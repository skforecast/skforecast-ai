# LLM-exog-missing-advice-where

Detalle de la fila LLM-exog-missing-advice-where de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta**, y va primero, comprobar ejecutando qué pasa con un valor ausente de una exógena en el entrenamiento, en el `exog` futuro y en un backtest. Después, cambiar la frase, como se hizo con la del objetivo en #165.
- Ningún informe del check de pago ha visto una respuesta equivocada por esto.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La frase de las exógenas del paso `handle_missing_values` ("cannot predict from them, and `dropna_from_series` only drops the training rows that have one") se presta a la misma lectura que tenía la del objetivo antes de [#165](https://github.com/skforecast/skforecast-ai/pull/165): un problema que sigue ahí, sin decir cuándo falla. Antes de cambiarla, comprobar ejecutando qué pasa con un valor ausente de una exógena en el entrenamiento, en el `exog` futuro y en un backtest, como se hizo con el objetivo

**Prioridad**: P4

**Esfuerzo**: S

**Estado**: Visto al diseñar [#165](https://github.com/skforecast/skforecast-ai/pull/165); ningún informe del check de pago lo ha visto
