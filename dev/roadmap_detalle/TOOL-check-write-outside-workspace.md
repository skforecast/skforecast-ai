# TOOL-check-write-outside-workspace

Detalle de la fila TOOL-check-write-outside-workspace de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 6).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Por decidir**: si el arnés limita `Write` al workspace o solo lo anota en el informe. No toca los datos del usuario.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: En `dirty_data` y `dirty_data_keep_gaps`, `Write` está permitido sin restricción de ruta, y haiku escribe sus scripts auxiliares en una carpeta temporal fuera del workspace, que después ejecuta con `python3`. No toca los datos del usuario y ningún check lo cuenta. Decidir si el arnés limita `Write` al workspace o solo lo anota en el informe

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto en el piloto `try-hook-haiku` de [#166](https://github.com/skforecast/skforecast-ai/pull/166)
