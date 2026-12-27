# LLM-compare-margin

Detalle de la fila LLM-compare-margin de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** decir, en la regla 2 del prompt de rol o en el resumen de `compare`, que el margen ya calculado se puede citar. Ninguna respuesta es falsa.
- **Cómo se valida**: pasada parcial de pago con `compare`, `compare_default` y `compare_refined_plan`.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: El resumen de `compare` da el margen del ganador ya calculado ("18.9% ahead of", "beats it by 11.1%") y ninguna respuesta lo cita; algunas dicen que no lo han calculado, por la regla 2 del prompt de rol (no derivar números). Decir en la regla o en el resumen que ese porcentaje se puede citar. Pasada parcial: `compare`, `compare_default` y `compare_refined_plan`

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto en REL-paid-check-final, en los cuatro datasets; ninguna respuesta es falsa
