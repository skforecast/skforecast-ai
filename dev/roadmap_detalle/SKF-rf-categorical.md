# SKF-rf-categorical

Detalle de la fila SKF-rf-categorical de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 7).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Falta** reportarlo en skforecast, con P3 propuesto.
- Por defecto no afecta: solo cambia algo con `categorical_features` en `estimator_kwargs`.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: `RandomForestRegressor` tiene `categorical_features` desde scikit-learn 1.10 (scikit-learn#34832; el valor por defecto es `None` y será `'from_dtype'` en la 1.13), y `configure_estimator_categorical_features` solo configura, de scikit-learn, `HistGradientBoosting`

**En skforecast**: Sin ID (P3 propuesto)

**Estado**: Por reportar; no hace falta para la 0.28.0

**Efecto aquí**: Solo con `categorical_features` en `estimator_kwargs`: `'from_dtype'` no cambia nada y no avisa, y una lista de nombres pasa `plan()` y falla al ajustar. Por defecto, las categóricas llegan a `RandomForestRegressor` como códigos ordinales, igual que con la 1.9
