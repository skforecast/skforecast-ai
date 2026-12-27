# LLM-cv-date-inclusive

Detalle de la fila LLM-cv-date-inclusive de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** decir que la fecha de "Initial training up to" es la última del entrenamiento. Nada de lo que se afirma hoy es falso.
- **Cómo se valida**: pasada parcial de pago con `time_zone_cv` y `cv` en bike_sharing.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: "Initial training up to 2012-12-07 00:00:00" no dice que esa fecha es la última del entrenamiento (lo es: la de la observación número `initial_train_size`), y una respuesta de `time_zone_cv` dice que el contexto no lo aclara ("does not say whether the cutoff date itself is included in the training window or is the first date of the test window"). No afirma nada falso. Pasada parcial: `time_zone_cv` y `cv` en bike_sharing

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto en REL-paid-check-partial-2 (bike_sharing), 1 respuesta de 2
