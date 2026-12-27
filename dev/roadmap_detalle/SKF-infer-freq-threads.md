# SKF-infer-freq-threads

Detalle de la fila SKF-infer-freq-threads de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 7).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- Se arregla en skforecast. El borrador del issue es del 2026-11-27 y lo abre Joaquín.
- Un lock en skforecast-ai no basta: no cubre las llamadas de skforecast.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: `_pandas_compat.infer_freq` pone `future.infer_freq_returns_offset` con `pd.option_context`, global para todos los hilos

**En skforecast**: Sin ID

**Estado**: Borrador del issue escrito el 2026-11-27; lo abre Joaquín

**Efecto aquí**: `infer_freq_name` usa el mismo patrón y el servidor MCP ejecuta las herramientas en hilos: con dos hilos entrelazados, uno recibe el `Pandas4Warning` y la opción puede quedar en `True` para todo el proceso. Reproducido con el entrelazado en un solo hilo. Un lock aquí no cubre las llamadas de skforecast
