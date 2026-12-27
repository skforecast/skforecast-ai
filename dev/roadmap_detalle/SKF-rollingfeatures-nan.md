# SKF-rollingfeatures-nan

Detalle de la fila SKF-rollingfeatures-nan de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 7).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- Se arregla en skforecast (`BUG-rollingfeatures-nan`, P2, sin empezar el 2026-12-27).
- Aquí no hay nada que hacer hasta entonces.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: `RollingFeatures`: `transform_batch` (entrenamiento) da NaN en toda ventana con un valor que falta y `transform` (predicción) lo salta, sin leer `min_periods`

**En skforecast**: `BUG-rollingfeatures-nan` (P2)

**Estado**: Sin empezar

**Efecto aquí**: Con huecos y un estimador que no acepta NaN, el forecast de Ridge del check con agentes de la 0.5.0 entrenó con 15 de 84 filas; con uno que los acepta, predice con un estadístico que nunca vio
