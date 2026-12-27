# FEAT-parquet

Detalle de la fila FEAT-parquet de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 2).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- No empezado. Va antes que FEAT-excel, que se apoya en lo que deje hecho.
- **Por decidir** (D50): el extra de pyarrow, que no entra en el lanzador, y si se aceptan URLs.
- **Sin comprobar**: el alcance es del 2026-10-11 sobre `0.4.x` y hay que revisarlo; el esfuerzo es una estimación.
- Análisis en R06 "Leer Parquet y Excel por ruta".

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Leer Parquet por ruta en la CLI y el servidor MCP; la API ya lo admite como DataFrame. Es un formato habitual para exportar de un warehouse y conserva los tipos. Toca el script (`pd.read_parquet`), la lectura de la librería, `resolve_csv_path` del servidor, sus textos y el SKILL.md. Decisiones: el extra de pyarrow (no en el lanzador) y las URLs

**Prioridad**: P3

**Esfuerzo**: M

**Estado**: Separado de Excel el 2026-12-22 para hacerlo antes: no tiene hojas, fechas como número de serie ni la revisión de seguridad del `.xlsx`. Esfuerzo estimado, sin medir. Alcance comprobado el 2026-10-11 sobre `0.4.x`: revisarlo

**Detalle**: R06 "Leer Parquet y Excel por ruta"
