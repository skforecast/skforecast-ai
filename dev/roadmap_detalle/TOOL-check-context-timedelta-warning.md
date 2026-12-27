# TOOL-check-context-timedelta-warning

Detalle de la fila TOOL-check-context-timedelta-warning de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 6).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** cambiar la comparación con `pd.Timedelta("1D")` de `tools/ai/check_ask_context.py`. No cambia ningún contexto; con numpy 3 sería un error.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: `tools/ai/check_ask_context.py --dry-run` emite, en los cuatro datasets, un `DeprecationWarning` de numpy ("The 'generic' unit for NumPy timedelta is deprecated") desde la línea que decide si los datos de `time_zone_*` son horarios (`steps_between < pd.Timedelta("1D")`, hacia la línea 1054). No cambia ningún contexto; con numpy 3 sería un error. Ya salía en `0.6.x` antes de LLM-midnight-without-time

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto el 2026-12-10 en los modos en seco de esa fila
