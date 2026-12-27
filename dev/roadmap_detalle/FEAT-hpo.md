# FEAT-hpo

Detalle de la fila FEAT-hpo de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 2).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- No empezado y sin bloqueos desde skforecast 0.27.
- **Por decidir al diseñarlo**: el límite de la búsqueda, y si se admiten métricas en las que mayor es mejor (el ranking de `compare()` es hoy siempre ascendente).
- **Sin comprobar aquí**: las búsquedas de un paso adelante con series que acaban o empiezan tarde.
- Análisis en R06 "Ajuste de hiperparámetros".

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Un paso acotado de búsqueda de hiperparámetros con las funciones de skforecast, con su coste en `CostNotice` como los backtests. Hoy `compare()` solo ordena configuraciones fijas. Las búsquedas de un paso adelante dependen de arreglos de skforecast 0.27 que aún no se ejercen aquí (series que acaban o empiezan tarde, skforecast#1430; un candidato que no puede evaluar nada se salta). Si se admite una métrica en la que mayor es mejor, el ranking (hoy siempre ascendente) sigue su dirección, como skforecast desde #1431

**Prioridad**: P3

**Esfuerzo**: L

**Estado**: Desbloqueado desde skforecast 0.27; la 0.28 acelera las búsquedas en paralelo (skforecast#1503), y sus búsquedas bayesianas ignoran el `n_jobs` de `kwargs_study_optimize` y evalúan los trials de uno en uno (skforecast#1553)

**Detalle**: R06 "Ajuste de hiperparámetros"
