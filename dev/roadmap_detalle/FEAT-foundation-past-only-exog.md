# FEAT-foundation-past-only-exog

Detalle de la fila FEAT-foundation-past-only-exog de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 2).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- Es una idea, sin diseño. skforecast ya lo admite desde la 0.28 (skforecast#1591).
- **Sin comprobar**: si algún camino de skforecast-ai predice hoy sin los valores futuros y recibe el `MissingExogWarning` nuevo.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: skforecast 0.28 añade `FoundationModel(..., past_only_exog=[...])` para las exógenas cuyos valores futuros no se conocen (skforecast#1591): solo se usa su historia, también en cada fold de `backtesting_foundation`. Aquí no hay forma de declararlas: toda exógena de un plan de foundation se trata como conocida de antemano

**Prioridad**: P4

**Esfuerzo**: M

**Estado**: Idea, del sync del 2026-12-14. Sin comprobar si algún camino de skforecast-ai predice sin los valores futuros y recibe el `MissingExogWarning` nuevo
