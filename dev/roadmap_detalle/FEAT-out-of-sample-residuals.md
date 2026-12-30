# FEAT-out-of-sample-residuals

Detalle de la fila FEAT-out-of-sample-residuals de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 2).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR que
cierre la fila.

## Estado vigente

- No empezado. Va después de publicar la 0.7.0: cambia los intervalos y los scripts de todos los
  usuarios que piden uno (Javier, 2026-12-31).
- **Causa**: LightGBM se ajusta tanto al entrenamiento que sus residuos ahí son casi cero, y el
  intervalo que sale de ellos es muy estrecho. Hoy se mide la cobertura y se avisa con
  `IntervalCoverageWarning`.
- **Propuesta**: guardar residuos de un tramo que el modelo no ha visto y usar `method='conformal'`
  en lugar de bootstrapping.
- **Sin comprobar**: más series, `forecast()`, las series cortas, los backtests con `refit` y si
  sirve otro tamaño del tramo reservado.
- Chronos-3 y ARIMA no cambian: sus intervalos no salen de estos residuos.

## Cómo se calcula

Dentro del entrenamiento inicial, sin tocar los folds que miden el error:

1. Reservar el último 25 %, con un mínimo de dos horizontes.
2. Entrenar con el resto y prever ese tramo, horizonte a horizonte, sin reentrenar.
3. Entrenar con todo el entrenamiento inicial y guardar los errores del paso 2.
4. Hacer el backtest con esos residuos.

```python
_, calibration = backtesting_forecaster(
    forecaster = forecaster,
    y          = y_train,
    cv         = TimeSeriesFold(
        steps=steps, initial_train_size=len(y_train) - n_calibration, refit=False
    ),
    metric     = "mean_absolute_error",
)
forecaster.fit(y=y_train, store_in_sample_residuals=True)
forecaster.set_out_sample_residuals(
    y_true = y_train.loc[calibration.index],
    y_pred = calibration["pred"],
)
backtesting_forecaster(
    ...,
    interval                = [0.1, 0.9],
    interval_method         = "conformal",
    use_in_sample_residuals = False,
)
```

## Medida del 2026-12-31

Cobertura de un intervalo del 80 % en los folds por defecto de `create_cv()`, con el plan de
ForecasterRecursive que da el paquete (skforecast 0.28.0). Series públicas de `fetch_dataset`: `h2o`
y `fuel_consumption` (gasolinas) a 12 meses, `website_visits` y `uk_daily_flights` (primera columna)
a 14 días, y las últimas 4.000 horas de `bike_sharing` y `vic_electricity` a 48 horas.

| Serie | Modelo | Hoy | Fuera de muestra, bootstrapping | Fuera de muestra, conformal |
|:--|:--|--:|--:|--:|
| `h2o` | LightGBM | 34 % | 52 % | 60 % |
| `h2o` | Ridge | 65 % | 52 % | 68 % |
| `fuel_consumption` | LightGBM | 8 % | 75 % | 90 % |
| `fuel_consumption` | Ridge | 54 % | 17 % | 93 % |
| `website_visits` | LightGBM | 30 % | 54 % | 87 % |
| `website_visits` | Ridge | 94 % | 2 % | 96 % |
| `uk_daily_flights` | LightGBM | 10 % | 10 % | 42 % |
| `uk_daily_flights` | Ridge | 42 % | 1 % | 85 % |
| `bike_sharing` | LightGBM | 48 % | 85 % | 71 % |
| `bike_sharing` | Ridge | 79 % | 94 % | 74 % |
| `vic_electricity` | LightGBM | 37 % | 69 % | 73 % |
| `vic_electricity` | Ridge | 66 % | 89 % | 71 % |
| **Media** | LightGBM | 28 % | 58 % | 71 % |
| **Media** | Ridge | 67 % | 43 % | 81 % |

- **Coste**: menos de 2 segundos más por backtest en estas series.
- **El método importa**: con bootstrapping, los residuos fuera de muestra empeoran a Ridge. Causa
  probable, sin comprobar: el bootstrapping suma en cada paso un residuo que ya trae el error
  acumulado del horizonte y su sesgo.
- **No es perfecto**: con LightGBM la media sigue por debajo del 80 %.
