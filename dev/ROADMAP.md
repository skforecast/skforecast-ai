# Roadmap de skforecast-ai

## Cómo se usa

- **Una fila por elemento**, con un ID estable. Aquí va lo necesario para
  priorizar y empezar; el detalle largo vive en el documento que enlaza la
  columna "Detalle" (un plan de `dev/` o un documento del historial, ver
  las abreviaturas).
- **Sin versión objetivo**: cada versión sale con lo que esté hecho al
  publicarla. Lo que sí depende de una publicación está en la sección 1,
  con su momento en lugar de prioridad.
- **Prioridad**, la misma escala que el roadmap de skforecast:
  - `P1`: resultados erróneos sin aviso en un uso habitual, y regresiones
    frente a la última versión publicada (bloquean la publicación).
  - `P2`: errores visibles en usos plausibles, resultados erróneos en
    configuraciones poco habituales y textos incorrectos que el usuario o
    el agente siguen.
  - `P3`: funcionalidades nuevas, mejoras y mantenimiento.
  - `P4`: solo si aparece demanda.

  Lo bloqueado por algo externo conserva su nivel y lo dice en "Estado".
  Dentro de cada tabla, las filas van por nivel y, dentro del nivel, en el
  orden en que conviene hacerlas.
- **Al terminar un elemento**, su fila pasa a la sección 2 con el número de
  la PR. Al publicar una versión, la sección 2 se vacía: lo publicado queda
  en `docs/releases/releases.md`.
- **Un documento de `dev/` existe solo mientras tenga alguna fila abierta
  aquí.** La PR que cierra la última fila lo borra, y después se cita por
  commit.
- Las líneas de código citadas en los documentos de detalle son de su
  fecha: buscar por nombre de clase o función.
- Esfuerzo: XS (menos de una hora), S (horas a 1 día, con tests y docs), M
  (2 a 5 días), L (más de una semana).
- Lo que se resuelve mejor en skforecast se arregla allí, con su ID en el
  roadmap de skforecast, en vez de rodearlo aquí (sección 7).

### Abreviaturas de la columna "Detalle"

| Abreviatura | Documento |
|:--|:--|
| R05 | `056692b:dev/roadmap-0.5.0.md`: plan de la 0.5.0, con las decisiones D01 a D40 |
| AUD | `056692b:dev/mcp-blackbox-audit.md`: auditoría de caja negra del servidor MCP (hallazgos `Vnn` y `Gnn`) |
| R06 "X" | `82a3b99:dev/roadmap-0.6.0.md`, sección "X": el roadmap anterior a esta reorganización, con el análisis de pandas 3, la tabla de TDQS de Glama y el texto completo de cada candidato |

Se leen con `git show <commit>:<ruta>`. Las referencias `Hn` son las del
check con agentes de la 0.4.0.

## 1. Ligado a una publicación

skforecast 0.28.0 está en PyPI desde el 2026-12-17 y skforecast-ai 0.6.0
desde el 2026-12-18 (REL-publish-060, en la sección 2). Las filas de esta
sección son lo que queda por hacer después de publicarla.

| ID | Qué | Cuándo | Esfuerzo | Estado | Detalle |
|:--|:--|:--|:-:|:--|:--|
| REL-anthropic-directory | La ficha del directorio de plugins de Anthropic rechazó la 0.5.0 por dos bloqueos: solo admite servidores MCP locales de organizaciones verificadas, y una versión de PyPI no cuenta como fijación (pide un wheel en el plugin, git con el commit completo o un `uv.lock` con `uv run --locked`). Sigue en la 0.4.2, que con skforecast 0.28.0 y pandas 3 se rompe (D41). Opciones: (A) pedir la verificación y fijar con el `uv.lock`; (B) dejarla en la 0.4.2; (C) quitar el servidor del plugin del directorio (no recomendado) | Ya: la A tarda lo que tarde Anthropic | S | Decisión pendiente (Joaquín) | R06 "Lo que queda de la 0.5.0", punto 2 |

## 2. Hecho desde la última versión publicada (0.5.0)

| Qué | PR |
|:--|:--|
| Rama `0.6.x` y versión 0.6.0; `typer<0.29` en el extra `docs` para que `mkdocs-typer2` 0.4.1 construya la documentación | [#149](https://github.com/skforecast/skforecast-ai/pull/149), [#150](https://github.com/skforecast/skforecast-ai/pull/150) |
| Mínimos de skforecast 0.28 (`skforecast>=0.28.0`, `numpy>=2.0`, `pandas>=2.3`, `scipy>=1.13`, `statsmodels>=0.14.6,<0.16`) y Python 3.11 | [#151](https://github.com/skforecast/skforecast-ai/pull/151) |
| Badge de Glama en el README | [#153](https://github.com/skforecast/skforecast-ai/pull/153) |
| pandas 3: la suite en verde con pandas 2.3.3 y 3.1.1, y los dos en la matriz de CI. De paso, las fechas a predecir tras un cambio de hora y las exógenas de texto de dtype `string` en memoria | [#152](https://github.com/skforecast/skforecast-ai/pull/152) |
| La CLI quita el banner de pydantic-ai en `ask`, `check-llm --test-call`, `refine-plan --prompt` y `backtest --prompt` | [#155](https://github.com/skforecast/skforecast-ai/pull/155) |
| El SKILL.md y las instrucciones del servidor dicen que el resumen de un `backtest` da las 5 primeras series | [#156](https://github.com/skforecast/skforecast-ai/pull/156) |
| D42: el `astype(str)` de las fechas de enteros se queda en la lectura del CSV | Directo en `0.6.x` (`f4f0149`) |
| FEAT-error-by-horizon: el error absoluto medio por paso del horizonte (`error_by_step`, por serie y paso con varias) lo calcula el script; está en `BacktestResult`, el resumen, la CLI y un fichero del MCP. El resumen no lo da cuando un paso se mide sobre una sola predicción | [#157](https://github.com/skforecast/skforecast-ai/pull/157) |
| LLM-baseline-period: el resumen de `compare` dice qué repite el baseline (el último valor en el mismo punto de un periodo de N pasos), como lo calcula skforecast | [#157](https://github.com/skforecast/skforecast-ai/pull/157) |
| LLM-test-dates-phrases: el plan y `create_cv` dicen como condición qué pasa con una fecha de test sin valor, y el resumen de `backtest` de una serie dice cuándo ninguna queda fuera | [#157](https://github.com/skforecast/skforecast-ai/pull/157) |
| Sync de `skills/` y `llms-base.txt` desde `0.28.x` (primera pasada de REL-sync-028) | [#157](https://github.com/skforecast/skforecast-ai/pull/157) |
| REL-foundation-adapters-028: los tres adaptadores de foundation que skforecast 0.28 añadió después de la revisión del 2026-11-24 (TimeH2O, ChakraTS y ci-proto) están en `FOUNDATION_MODEL_ID_PREFIXES`, en las listas de los tests del servidor, en el SKILL.md (y su copia del plugin) y en la tabla de licencias de la guía del MCP. ci-proto corre por defecto (D44); TimeH2O y ChakraTS piden `--allow-model`. Sin comprobar: el `ModelDownloadNotice` de ci-proto con `context_length` mayor que 16384, que carga un segundo checkpoint | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| TEST-pandas30-quarter-start: `QUARTER_START` de `tests/fixtures_pandas.py` cambia con pandas 3.1, no con pandas 3, y la suite pasa también con pandas 3.0.x | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| Sync de `skills/` y `llms-base.txt` con `0.28.x` en `f092716c` (REL-sync-028) y techo de los skills de una pregunta de 20.000 a 25.000 tokens (`MAX_SKILL_TOKENS`, D45), para que `foundation-forecasting` siga yendo entero | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| LLM-foundation-skill-keywords: una pregunta de `ask()` que nombre cualquier modelo de foundation de skforecast carga `foundation-forecasting`, no solo Chronos, TimesFM, Moirai, TabICL y TabPFN (faltaban TiRex, T0, Nori, TS-ICL y Timestral desde la 0.5.0, y los tres de la 0.28). `T0` solo en mayúsculas, como `tfc-t0` o `t0-alpha`, o con su proveedor, y TimeH2O nunca como `h2o` a secas, que es un dataset. Un test recorre `FOUNDATION_MODEL_ID_PREFIXES`, así que un adaptador nuevo falla hasta tener su palabra clave | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| BUG-backtest-dates-not-in-data: `backtest()` y `compare()` avisan con `PredictionDatesWarning`, y lo dicen en su resumen, cuando skforecast fecha predicciones en momentos que no están en los datos (skforecast#1556: `step` e `y_true` a NaN, fuera de las métricas; datos diarios con zona horaria en un fold que cruza un cambio de hora). El texto da cuántas son, la primera fecha, la causa y el remedio (pasar las fechas sin zona horaria si siguen el calendario local); en `compare()`, un solo aviso con los candidatos y cuántas tiene cada uno. Se lee de `step` en las predicciones, como `FoldsLeftOutWarning`, porque el script calla el `MissingValuesWarning` de skforecast. El resumen ya no las cuenta como fechas de test sin valor observado, y el contexto del LLM da el rango de pasos en enteros. `step` se queda como lo devuelve skforecast (float con NaN solo en este caso): convertirlo aquí sería calcular algo que el script no muestra. Por CSV (CLI y servidor MCP) el caso no llega: la lectura rechaza las fechas que mezclan `+01:00` y `+02:00` | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| TOOL-sync-archive-option: `sync_skforecast_assets.py --archive FICHERO` lee el archivo de skforecast de un fichero tar en vez de descargarlo, para el sync y para `--check`, donde `github.com` no se alcanza (una sesión en la nube). El fichero se hace con `git archive --format=tar.gz --prefix=skforecast/ <rama> -o FICHERO` en un clon. De paso, el script sale con error si el archivo no trae ni `llms-base.txt` ni `skills/` (antes el check pasaba sin comparar nada) o si una ruta de un skill sale de su carpeta. Documentado en `tools/ai/README.md` y en los skills `/sync-skforecast-assets` y `/open-pr` | [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| `ask()` manda `foundation-forecasting` con la referencia de los adaptadores de los que trata la petición (el modelo del plan, los candidatos de foundation de una comparación y los modelos que nombra la pregunta) en vez de las de los 14: `SKILL.md`, `adapters-common.md` y un `adapter-<nombre>.md` por modelo, de 8.400 a 9.500 tokens con un adaptador frente a 17.850 del skill entero. Cierra la fila sin ID de `adapter-parameters.md` de la sección 7, con el sync de `307763455` (REL-sync-028). `tools/ai/measure_skill_selection.py` repite la medida de D45 (revisión en la sección 9) | [#159](https://github.com/skforecast/skforecast-ai/pull/159) |
| REL-paid-check: la pasada de pago de `tools/ai/check_ask_context.py` de la 0.6.0, el 2026-12-10, con `anthropic:claude-sonnet-5-5` y skforecast 0.28.0 de la cabeza de `0.28.x` (`273f5e4ba`) en `PYTHONPATH`: 216 respuestas en los cuatro datasets, sin errores del LLM, leídas enteras (fila 0.6.0 del registro de `tools/ai/ask_context_reports/README.md`). Lo que cambiaron [#157](https://github.com/skforecast/skforecast-ai/pull/157), [#158](https://github.com/skforecast/skforecast-ai/pull/158) y [#159](https://github.com/skforecast/skforecast-ai/pull/159) se lee bien: las 61 preguntas con `foundation-forecasting` llevan el fichero de un solo adaptador, el de su modelo, ninguna respuesta manda a un fichero que no recibió ni da parámetros de otro adaptador, y ningún informe guarda ya "(last training value)". La herramienta gana 34 preguntas (un modelo de foundation nombrado con solo un perfil, el error por paso, el baseline, un CSV en cp1252 con `exog_future.csv`, que es la pregunta 4 de #97, y un objetivo con valores ausentes) y enseña en cada pregunta los ficheros de cada skill y los tokens que cuenta el proveedor. Dejó seis filas en la sección 4, de las que dos están hechas en la fila siguiente. Sin validar con un modelo, porque no llega al contexto de `ask()`: la frase de `create_cv()` sobre las fechas de test, que es un aviso al usuario | [#160](https://github.com/skforecast/skforecast-ai/pull/160) |
| LLM-library-numbers-rule: la regla 1 del prompt de rol deja citar de la documentación un dato de la librería (un valor por defecto, un límite, un término de una licencia), tal como está escrito y diciendo de dónde sale; los valores de los datos, el plan y los resultados siguen saliendo solo de `<forecast_context>`, y los de los fragmentos de código no cuentan. Antes prohibía cualquier número de la documentación, y 3 respuestas de 4 decían que los contextos por defecto de los otros modelos de foundation "are not in the supplied context" con la tabla de `SKILL.md` delante. La regla 3 y el primer criterio de aceptación del README de los informes la siguen, y el techo del prompt sube a 1.350 tokens (D46). LLM-error-by-step-pointer: cuando el resumen de `backtest` deja pasos o series fuera del error por paso, termina con "The other steps are in `error_by_step` of this result" (o "series", o los dos), para que quien pregunte por el resto no repita el backtest. REL-paid-check-partial: la pasada parcial del 2026-12-10 lo confirma, con el mismo modelo y los escenarios que leen alguno de los dos cambios más `forecast` y `compare` de control: 86 respuestas en los cuatro datasets, sin errores del LLM, leídas enteras (segunda fila 0.6.0 del registro del README de los informes, cuyas secciones sustituyen a las de la pasada completa). Las 4 respuestas de 4 citan los 14 contextos por defecto de la tabla diciendo que salen de la documentación, ninguna pone un número de los skills en el lugar de un valor de los datos, el plan o los resultados, y donde el resumen deja pasos fuera la respuesta remite a `error_by_step` del resultado en 3 de 3, sin mandar a repetir el backtest. Las otras 130 respuestas son las de la pasada completa, con la regla 1 anterior | [#160](https://github.com/skforecast/skforecast-ai/pull/160) |
| REL-notebooks: `agentic-forecasting` y `agentic-forecasting-step-by-step` ejecutados de nuevo el 2026-12-10 sobre `0.6.x` con [#160](https://github.com/skforecast/skforecast-ai/pull/160), con `anthropic:claude-sonnet-5-5` y skforecast 0.28.0 de la cabeza de `0.28.x` (`273f5e4ba`) en `PYTHONPATH`, sin errores y con `PYDANTIC_AI_NO_BANNER=1`. Enseñan las versiones 0.6.0 y 0.28.0, el error por paso en el resumen, en el resultado y en el script de `backtest` (con "The other steps are in `error_by_step` of this result"), la frase de qué repite el baseline en `compare` y el panel del dataset de skforecast 0.28, más estrecho y con enlace. Las métricas de los planes deterministas son las mismas que con skforecast 0.27; las del plan refinado cambian porque el LLM propone otros lags. Las 14 salidas del LLM (10 de `ask()`, 2 de `refine_plan()` y 2 de `create_cv()`) están leídas enteras: leen MASE frente al pronóstico naive de un paso, remiten a `error_by_step` del resultado y las métricas que citan son las de las tablas del notebook. "(last training value)" ya no estaba en ninguno de los dos desde la ejecución de la 0.5.0 (`02d24eb`). `first-forecast` no se repite: no usa el LLM ni enseña versiones, y su primera celda instala skforecast-ai desde PyPI | [#161](https://github.com/skforecast/skforecast-ai/pull/161) |
| BUG-forecast-test-missing: `forecast()` con `test_size` mide las fechas de test con valor y deja fuera las que no lo tienen, como `backtest()` (skforecast 0.28: una serie sin ningún valor de test tiene métricas NaN y `n_evaluated` 0; error solo si no hay ninguno). La máscara solo va en el script cuando un NaN puede llegar a `actual`, según `holdout_masks_missing` (valores ausentes, huecos, o series que no cubren las mismas fechas, que en formato largo el perfil no cuenta como huecos), la misma función para el renderizado y la validación; la validación, que lee los datos, da un error interno si encuentra un valor ausente y el script no lleva máscara. Los scripts de datos completos no cambian. `ForecasterStats` entra: su ajuste solo lee el tramo de entrenamiento. `n_evaluated` es la última columna de `ForecastResult.metrics` solo con máscara, y la vista rich, la CLI, el MCP y el contexto del LLM dicen qué fechas y series quedan fuera | [#162](https://github.com/skforecast/skforecast-ai/pull/162) |
| LLM-midnight-without-time: con datos de frecuencia menor que un día (alguna fecha con hora distinta de medianoche, en hora local), todo instante lleva la hora, también a medianoche: `start_date`, `series_lengths` y `span_start_date` del perfil (`DataProfile.dates_have_time`), el `initial_train_size` por defecto de la estrategia (en `cv_config`, la explicación y el script) y las fechas de los mensajes de `_last_window.py`, `_future_exog.py` y el perfil. `start_date` y el `initial_train_size` van sin desplazamiento UTC; los extremos de `series_lengths` lo llevan, como sus otras horas. `end_train` ya lo hacía. Con datos diarios nada cambia (`tests/test_integration_daily_dates.py`). Límite aceptado: un `initial_train_size` que el usuario escribe como fecha sola (`'2012-12-07'`) se queda como está, en el script y en `cv_config`. Golden nuevo `cv_strategy_hourly_time_zone` | [#163](https://github.com/skforecast/skforecast-ai/pull/163) |
| LLM-missing-timestamps-plan: el contexto de un perfil solo (sin plan) con valores o fechas ausentes dice, como condición, qué haría un plan con el forecaster y el estimador recomendados, nombrándolos: la razón de su paso `handle_missing_values` (`missing_values_advice`), en una línea de `<dataset>` tras los avisos del perfil. Con Ridge, que no acepta valores ausentes, el plan solo quita las filas de entrenamiento que leen uno (`dropna_from_series`); con LGBMRegressor entrena y predice con ellos. El aviso del perfil no cambia y `profiling/` sigue sin depender de `recommendation/`; con un plan, la línea no va porque su paso ya lo dice. Golden nuevo `profile_missing_timestamps` (h2o sin 3 meses) | [#163](https://github.com/skforecast/skforecast-ai/pull/163) |
| REL-paid-check-partial-2: la segunda pasada parcial de pago de `tools/ai/check_ask_context.py`, el 2026-12-10, sobre `0.6.x` en `5f94c0c` con `anthropic:claude-sonnet-5-5` y skforecast 0.28.0 de `0.28.x` (`8a30df7`) en `PYTHONPATH`, por lo que cambian [#162](https://github.com/skforecast/skforecast-ai/pull/162) y [#163](https://github.com/skforecast/skforecast-ai/pull/163) en lo que lee el LLM: `missing_target_forecast` (nuevo), `missing_target_plan` y `missing_target_backtest` en bike_sharing y h2o, `time_zone_cv` y `time_zone_backtest_code` en bike_sharing, y `data_warnings` en los cuatro datasets. 25 respuestas (13, 2, 2 y 8), sin errores del LLM, 370.142 tokens de entrada y 13.767 de salida, leídas enteras; sus secciones sustituyen a las de los informes `0.6.0_*.md` (tercera fila 0.6.0 del registro). LLM-midnight-without-time: las 5 respuestas citan los instantes con su hora y ninguna dice que falte. LLM-missing-timestamps-plan: las 8 de `data_warnings` dan la línea nueva como condición, con el estimador recomendado, y ninguna dice que haya que rellenar los huecos antes de ajustar. BUG-forecast-test-missing: las 4 de `missing_target_forecast` dan las fechas medidas (34 de 36 y 10 de 12) y ninguna dice que el forecast falle. Deja dos filas en la sección 4: LLM-missing-values-advice-where y LLM-cv-date-inclusive | Directo en `0.6.x` (`191fbcd`) |
| REL-notebooks-2: `agentic-forecasting` y `agentic-forecasting-step-by-step` ejecutados otra vez el 2026-12-10 sobre `0.6.x` con [#162](https://github.com/skforecast/skforecast-ai/pull/162) y [#163](https://github.com/skforecast/skforecast-ai/pull/163), con `anthropic:claude-sonnet-5-5`, `PYDANTIC_AI_NO_BANNER=1` y skforecast 0.28.0 de `0.28.x` (`8a30df7`) en `PYTHONPATH`, sin errores. La descripción del perfil escribe `Date range: 2011-01-01 00:00:00 to 2012-12-31 23:00:00`; las métricas de los planes deterministas no cambian y las de los planes refinados sí, porque el LLM propone otros lags. Las 14 salidas del LLM (10 de `ask()`, 2 de `refine_plan` y 2 de `create_cv`) leídas enteras: citan las cifras de sus tablas. En `agentic-forecasting`, `create_cv` devuelve ahora `initial_train_size = 14616` (la posición de la última hora de agosto de 2012, correcta, con los mismos 82 folds) en lugar de la fecha, en dos ejecuciones de dos; la frase de la celda de Markdown que hablaba de "the timestamp" lo dice así. En el otro notebook sigue devolviendo la fecha (LLM-create-cv-date-cutoff, sección 4). Si skforecast cambia las salidas antes de la 0.28.0, repetirlos con la `0.28.x` final | Directo en `0.6.x` (`8da45ce`) |
| MCP-tool-descriptions: la descripción de `describe_object` dice cuándo usarla ("use it when that response is no longer at hand"), remite a `get_code` para el script y a `get_failure` para un fallo, y dice que un id que el servidor ya no guarda da `unknown_id`; la de `plan`, que cada llamada crea un plan nuevo aunque los argumentos sean los mismos (comprobado llamando a las herramientas: dos ids con el mismo contenido). Cambia el golden `tests/tests_mcp/golden/tool_schemas.json`; el SKILL.md del servidor no repite esos textos | [#164](https://github.com/skforecast/skforecast-ai/pull/164) |
| TOOL-sync-check-windows: `_dir_hash` de `tools/ai/sync_skforecast_assets.py` mete en el hash la ruta relativa con `as_posix()`. En Linux y macOS el hash de `skforecast_ai/skills/` es el mismo antes y después (`d649feaf`); sin ejecutar en Windows, donde la fila ya había visto que con `/` el hash local es el remoto | [#164](https://github.com/skforecast/skforecast-ai/pull/164) |
| LLM-missing-values-advice-where: el paso `handle_missing_values` de un plan con un estimador que no acepta valores ausentes dice que `dropna_from_series` quita las filas de entrenamiento que leen uno y que `forecast()` y `backtest()` fallan, nombrando las fechas, si uno está entre los últimos valores que leen los lags de una predicción (al final de los datos, de las fechas de entrenamiento de `test_size` o antes de un fold de test), y que el plan no sabe dónde están. La variante de varias series depende del forecaster y no del número de series: solo `ForecasterRecursiveMultiSeries` deja la serie fuera del fold de un backtest; con `ForecasterDirectMultiVariate` el backtest falla, y el paréntesis anterior era falso para él. Validada con la tercera pasada parcial de pago (h2o, 8 respuestas, fila del 2026-12-11 del registro; informes en `ae0c7fb`): las respuestas lo dan como condición. Mejorable: la respuesta de `data_warnings` aún empieza con "the gaps need your decision" | [#165](https://github.com/skforecast/skforecast-ai/pull/165) |
| LLM-create-cv-date-cutoff: la regla 7 del prompt de `create_cv` pide la fecha cuando el usuario da el corte como fecha y el contexto lista el rango, y dice que es la última del entrenamiento inicial, incluida (el final de un día es su última hora, no la medianoche del siguiente); la descripción de `CVParams.initial_train_size` dice lo mismo. Un test fija la cuenta (en datos horarios, las 23:00 y las 23:59 de un día dan 72 observaciones y la medianoche siguiente, 73). Con modelo real, 12 llamadas de 12 (el prompt del notebook, con y sin hora, sobre dos planes) devuelven `'2012-08-31 23:00:00'`, 14616 observaciones de entrenamiento y 82 folds. Los notebooks guardan todavía la salida anterior (REL-notebooks-3) | [#165](https://github.com/skforecast/skforecast-ai/pull/165) |
| CHECK-dirty-data-denied: las sesiones de un escenario con `writes_agreed_from` (`dirty_data`, `dirty_data_keep_gaps`, `err_url`) llevan un hook `PermissionRequest` (`tools/mcp/permission_hook.py`) que, desde el turno del acuerdo, aprueba por lista blanca un comando de shell que escribe solo ficheros nuevos del workspace, deniega con un mensaje que nombra `Write` (una pista del arnés) otro que escriba, y deja al cliente lo demás; antes del acuerdo no contesta, y las sesiones siguen con `--permission-prompts none`. El servidor de cada sesión recibe el `PYTHONPATH` del runner. Revisado con una sonda de 46 comandos, tras dos rondas de arreglos (opciones agrupadas como `sed -Ei`, lecturas fuera del workspace, el fichero del usuario escrito con otras mayúsculas), y validado con 8 sesiones reales (pilotos `try-hook` y `try-hook-haiku`): las 4 de `dirty_data*` escriben y perfilan la copia, donde en `0.5.0-final` 10 de 12 con sonnet acababan en la denegación. Una aprobación y un mensaje de `Write` vistos una vez cada uno; en `err_url` el hook no llegó a decidir nada | [#166](https://github.com/skforecast/skforecast-ai/pull/166) |
| CHECK-missing-month-in-folds: escenario `missing_month_in_folds` (`data/history.csv`, los últimos 120 meses de h2o sin 2007-10, que cae en el último fold de test): el backtest mide 35 de 36 predicciones (D38) y el forecast del plan recomendado falla por su última ventana. El check obligatorio lee `n_evaluated` de los ficheros que escribe el servidor, y la heurística sobre la respuesta final es un `WARN`. En las 2 sesiones reales (sonnet y haiku) pasa: 35 predicciones medidas, el mes nombrado y sin rellenar, y el cambio a RandomForest dicho | [#166](https://github.com/skforecast/skforecast-ai/pull/166) |
| TOOL-permission-hook-tests: tests unitarios del hook de permisos del check con agentes (`tools/mcp/test_permission_hook.py`, 153 tests fuera de la suite del paquete; se lanzan con `python -m pytest tools/mcp -q -p no:cacheprovider`). Cubren sus piezas (`split_command`, `parse_arguments`, `read_simple`, las rutas, `decide`, `answer` y el hook como proceso) y fijan que una escritura en el fichero del usuario nunca se aprueba. Una comprobación por mutación de 15 reglas del hook las detecta todas | [#167](https://github.com/skforecast/skforecast-ai/pull/167) |
| BUG-stats-backtest-last-fold: el backtest de `ForecasterStats` (y su candidato en `compare()`) rechaza solo los valores ausentes del objetivo en fechas que algún fold entrena, nombrándolas con la última fecha de entrenamiento; los del último fold de test y de su gap quedan fuera de las métricas (`n_evaluated` y la frase del resumen, como con los demás forecasters). skforecast reentrena en cada fold sea cual sea `refit`, así que las ventanas salen de `cv_as_executed`. Arregla además un `IndexError` que ya estaba en la 0.5.0: un valor ausente solo en fechas que se entrenan y no son de test (el entrenamiento inicial). El consejo de `missing_values_advice` para `ForecasterStats` dice ahora qué fechas entrena; ningún escenario del check de pago lo recibe (el `--dry-run` de los cuatro datasets no cambia), así que no hubo pasada de pago | [#168](https://github.com/skforecast/skforecast-ai/pull/168) |
| BUG-arima-order-override: un `order` dado en `estimator_kwargs` de un plan de `ForecasterStats` ajusta ese modelo; antes skforecast lo ignoraba y seleccionaba el modelo, y con skforecast 0.28 (skforecast#1550) el script fallaba. Sin `seasonal_order`, el script escribe `seasonal_order=(0, 0, 0)` con un comentario que lo dice. La regla está en `resolve_arima_kwargs` (`_validation.py`), que usan `ForecastPlan`, `plan()`, el renderizado y la explicación del plan: rechaza antes de ejecutar `seasonal_order` sin `order`, `order` con `seasonal_order=None` y `seasonal_order=(0, 0, 0)` sin `order` con `m > 1`, y los valores se comprueban con los argumentos que escribe el script, así que `{'seasonal_order': None}` y `{'order': None, 'm': 12}` dejan de rechazarse. Solo cambia la explicación de un plan con `order`; el `--dry-run` de los cuatro datasets no cambia. Las predicciones del ARIMA automático difieren entre Linux y macOS en torno a 7e-5 (un test las fijaba a 1e-5) | [#170](https://github.com/skforecast/skforecast-ai/pull/170) |
| MAINT-foundation-backtest-pred: el script de un backtest de `ForecasterFoundation` con intervalo pide solo los dos cuantiles del intervalo (`quantiles = [0.1, 0.9]`) y calcula `error_by_step` con `pred`, la predicción con la que skforecast 0.28 (skforecast#1598) calcula las métricas; las predicciones pasan de `q_0.1`, `q_0.5`, `q_0.9` a `pred`, `q_0.1`, `q_0.9`, y un intervalo `[0.5, 0.9]` da `pred`, `q_0.5`, `q_0.9`. El contexto del LLM lee `pred` y recurre a `q_0.5` solo en un resultado guardado por una versión anterior. Comprobado en local con `autogluon/chronos-2-small` y `46eb92357`, antes y después, en una serie y en dos: métricas, `error_by_step` y valores idénticos, y el script ejecutado como fichero da lo mismo. El `--dry-run` con el backend (h2o, items_sales_long) solo cambia el bloque de predicciones de `foundation_backtest` y `foundation_incomplete` (sin `q_0.5`, unos 50 tokens menos); la frase de las columnas va solo en la descripción de `backtest_code()`. Los tests usan un adaptador falso (`tests/fixtures_foundation_backtest.py`) que depende de un contrato privado de skforecast (`ChronosAdapter.predict` y `point_forecast_source`): no carga pesos, tampoco con chronos instalado. Sin ejecutar con TabICL, Nori ni TabPFN-TS (no instalados): que su `pred` no sea la mediana sale del diff de skforecast#1598 | [#169](https://github.com/skforecast/skforecast-ai/pull/169) |
| TEST-sklearn-110: la suite pasa sin cambios con scikit-learn 1.10.0 (Python 3.12, 3.13 y 3.14 con pandas 3.1.2; Python 3.13 con pandas 2.3.3), igual que con la 1.9.1, sobre `915e719` y skforecast `516ef834e`, en Linux. 104 scripts de `forecast_code()` y `backtest_code()` (los seis estimadores, los cuatro forecasters de machine learning, `transformer_exog`, exógenas categóricas, intervalos y las nueve métricas) dan las mismas predicciones y métricas, bit a bit, con las dos versiones. Con la 1.10 solo cambia lo que el usuario pide en `estimator_kwargs`: `HistGradientBoostingRegressor` con `max_features < 1.0` da otro modelo (scikit-learn#34786), y `RandomForestRegressor` acepta `categorical_features`, que skforecast no conecta (sección 7). Sin probar: Windows, macOS y los modelos de foundation | Sin PR: comprobación sin cambios (2026-12-15) |
| FOUND-default-model-060 y FOUND-backend-version: el modelo foundation por defecto pasa de `autogluon/chronos-2-small` a `amazon/chronos-3-small` (D47) y el extra `foundation` pide `chronos-forecasting>=3.0`. `foundation_backend_installed` comprueba la versión del paquete (dependencia nueva: `packaging`, que ya instalaba skforecast), así que con la 2.x un plan de Chronos-3 da `missing_dependency` antes de ejecutar y `compare()` sin candidatos lo deja fuera con `MissingBackendWarning`. `LONG_INFERENCE_WINDOWS` baja de 2.000 a 500: Chronos-3 small tarda 5 veces más por ventana en CPU (40 ms frente a 8 en un portátil). `MAX_SKILL_TOKENS` sube a 28.000 (D45). Comprobado con los pesos reales y `chronos-forecasting` 3.0.0 (`tests/test_integration_foundation.py` y un `compare()` sin candidatos) | [#174](https://github.com/skforecast/skforecast-ai/pull/174) |
| REL-notebooks-3: `agentic-forecasting` y `agentic-forecasting-step-by-step` ejecutados otra vez el 2026-12-17 con Chronos-3 small, `chronos-forecasting` 3.0.0, `anthropic:claude-sonnet-5-5` y skforecast 0.28.0 de la `0.28.x` final (`0e5960e88`) en `PYTHONPATH`, sin errores. En el `compare()` de los dos, el modelo foundation queda primero con un MAE de 28,05 (38,44 con Chronos-2 small); las métricas de los planes deterministas no cambian. `create_cv` devuelve la fecha (`'2012-08-31 23:00:00'`, 82 folds) y la celda Markdown 50 de `agentic-forecasting` vuelve a hablar de ella. Las 14 salidas del LLM leídas enteras: citan las cifras de sus tablas. También se regeneran los datos de las animaciones de la home y de la guía (`generate_home_data.py`): Chronos-3 small baja el MAE de la comparación de 27,3 a 23,9, y el MASE de los backtests toma la escala de skforecast 0.27 (la respuesta de ejemplo de la home citaba 0,65 y ahora 0,62) | [#174](https://github.com/skforecast/skforecast-ai/pull/174) |
| FOUND-chronos2-leftovers: revisión de todas las menciones a Chronos-2 tras D47. La animación del servidor MCP se regenera con Chronos-3 small (MAE 0,0588 en `h2o`, un 11,1 % por debajo del baseline). La checklist de `foundation_plan` de `check_ask_context.py` esperaba todavía el ID, el contexto (8.192) y el fichero de parámetros de Chronos-2; ahora pide los de Chronos-3. Los tests que usaban Chronos-2 como modelo de ejemplo pasan al modelo por defecto, y los que comprueban que sigue soportado se quedan. No cambian los informes guardados, las notas de versiones anteriores ni las medidas de `tools/perf/results/`, que son registros | [#174](https://github.com/skforecast/skforecast-ai/pull/174) |
| REL-sync-028 y REL-final-028-review: el paquete de skforecast 0.28.0 publicado en PyPI (2026-12-17) es la `0e5960e88` ya revisada más una línea en `utils/_save_load.py` (`load_forecaster` con `trusted=True` acepta el `asarray` de `BSpline` con scipy 1.17), que no llega aquí. `sync_skforecast_assets.py --check --branch auto` pasa: los skills y `llms-base.txt` son los de la versión publicada. La suite completa contra ese paquete, en local con Python 3.13 y pandas 2.3.3: 7630 tests en verde y ningún fallo (los 10 de siempre del entorno eran por no tener los metadatos del paquete). Con pandas 3 y Python 3.14, la pasada del mismo día sobre `0e5960e88`, sin fallos que no sean por `pydantic-ai` y `mcp`, que no estaban instalados. El historial de las dos filas, en `git show 9b07109:dev/ROADMAP.md` | [#175](https://github.com/skforecast/skforecast-ai/pull/175) |
| DOCS-agent-session-060: los dos GIF de la sesión de agente (`docs/img/agent-session.gif`, `docs/img/agent-session-short.gif`) son de una sesión grabada el 2026-12-17 con la 0.6.0, skforecast 0.28.0 de PyPI y Chronos-3 small: `compare_code__r3` del run `0.6.0-agent-session` (tres repeticiones de ese escenario, las tres `correct`). Los anteriores eran de la 0.5.0 (`0.5.0-fix1`), no de la 0.4.0 como decía la fila. La sesión llama también a `forecast`. No sustituye a REL-agent-check | [#175](https://github.com/skforecast/skforecast-ai/pull/175) |
| Borrado `.github/copilot-instructions.md`, que estaba desfasado, y sus referencias en `AGENTS.md` y en el hook de edición | [#175](https://github.com/skforecast/skforecast-ai/pull/175) |
| REL-paid-check-final: la última pasada de pago de `tools/ai/check_ask_context.py` de la 0.6.0, el 2026-12-17, sobre `0.6.x` en `d316382` con `anthropic:claude-sonnet-5-5` y skforecast 0.28.0 de PyPI: 220 respuestas en los cuatro datasets, sin errores del LLM, 4.778.332 tokens de entrada y 188.178 de salida, leídas enteras. Nada bloquea la publicación: ningún número sin fuente, ninguna pregunta trampa contestada con un valor inventado, y las 61 preguntas con `foundation-forecasting` llevan solo el adaptador de su modelo. Deja tres filas en la sección 4 (LLM-forecast-script-interval, LLM-arima-auto-order y LLM-compare-margin). La explicación de un plan con `order` (#170) no tiene escenario y sigue cubierta solo por tests; los informes `0.6.0_*.md` son los de esta pasada | [#176](https://github.com/skforecast/skforecast-ai/pull/176) |
| REL-agent-check: el check con agentes del servidor MCP de la 0.6.0, el 2026-12-17, sobre `0.6.x` en `ecaaac6` con skforecast 0.28.0 de PyPI. Sonnet, 93 sesiones: 78 correctas, 15 mejorables, 0 fallos. Haiku, 51 sesiones: 26 correctas, 25 mejorables, 0 fallos. Se cumplen los criterios de publicación, el último tras arreglar BUG-foundation-gaps-text (runs `0.6.0-fix1` y `0.6.0-fix1-haiku`). El hallazgo aplazado en la 0.5.0 sobre las fechas de test sin valor queda cerrado. `PredictionDatesWarning` no sale en ninguna sesión: ningún escenario pide fechas que no estén en los datos. Detalle en las filas `0.6.0` y `0.6.0-haiku` del registro de `tools/mcp/README.md` | [#177](https://github.com/skforecast/skforecast-ai/pull/177) |
| BUG-foundation-gaps-text: con fechas que faltan en el fichero, el plan de ForecasterFoundation decía que no puede predecir y que `forecast()` y `backtest()` fallan. Ahora dice que el modelo acepta los valores que faltan, como ya hacía con los vacíos. Comprobado con ejecuciones reales de Chronos-3 small, con una y con varias series | [#178](https://github.com/skforecast/skforecast-ai/pull/178) |
| TEST-pandas-312-statsmodels: con pandas 3.1.2 fallaban 44 tests de ARIMA, porque statsmodels 0.14.6 usa `Substitution` y `Appender` de pandas, que esa versión marca como obsoletos, y la suite trata los avisos como errores. Un `ignore` para cada uno en `pyproject.toml`; al usuario no le afecta (es un `DeprecationWarning`) | [#178](https://github.com/skforecast/skforecast-ai/pull/178) |
| REL-publish-060: la 0.6.0 está publicada desde el 2026-12-18, sobre `e9bca5d`. Primero el ensayo en TestPyPI (`0.6.0.dev20261218100056`) y después la release `v0.6.0` de GitHub, cuyo workflow subió `skforecast-ai` y `skforecast-ai-mcp` 0.6.0 a PyPI, comparó los SHA256 e instaló el lanzador desde el índice en Python 3.11 y 3.13. La ficha del registro de MCP tiene la 0.6.0 como `isLatest`, y `uvx skforecast-ai-mcp==0.6.0 --allow-project-dir` arranca. El CI del PR a `main` pasó en las 13 celdas (Python 3.11 a 3.14 en tres sistemas, y pandas 2.3) después de arreglar cuatro tests que solo fallaban allí (`e9bca5d`): dos de los requisitos de un plan de foundation, que esperaban `chronos-forecasting` instalado, y dos del panel de las fechas de test, que la consola de Windows dibuja con esquinas rectas. Cuatro celdas de macOS se cancelaron a los 15 minutos sin runner y pasaron al relanzarlas. El PR entró en `main` con merge commit (`a528b5f`). Queda en la sección 1 la ficha del directorio de Anthropic | [#179](https://github.com/skforecast/skforecast-ai/pull/179) |
| REL-notify-skforecast-py311: la página de skforecast-ai en la documentación de skforecast (`docs/skforecast-ai/skforecast-ai.md`) dice Python 3.11 en el badge y en la instalación, y skforecast 0.28.0 como mínimo del servidor MCP (decía 3.10 y 0.26.0). Su fila `REL-skforecast-ai-python311` está cerrada | Directo en `0.28.x` de skforecast (`5b5cadb41`) |
| REL-glama-060: la ficha pública de Glama da la versión 0.6.0 y una puntuación del 2026-12-18 (A, 4,1 de 5) sobre las 11 herramientas del servidor, así que arrancó la versión nueva y listó sus herramientas. Visto en la página pública; el panel de administración no se ha mirado desde aquí | Sin commit: se hace en la web de Glama |
| Extra `docs`: `mkdocs-material` 9.8.2, `mkdocstrings` 1.0.8, `mkdocstrings-python` 2.0.10, `pymdown-extensions` 14.0 y `black` 26.12.0, como en skforecast; `mkdocs-typer2` 0.4.2 construye la página de la CLI con typer 0.29, así que se quita `typer<0.29`. El sitio sale igual, salvo `--allow-model <list[str]>` en esa página cuando typer es 0.29 | Directo en `0.6.x` (`1ca80d1`) |

## 3. Funcionalidades

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| FEAT-hpo | Un paso acotado de búsqueda de hiperparámetros con las funciones de skforecast, con su coste en `CostNotice` como los backtests. Hoy `compare()` solo ordena configuraciones fijas. Las búsquedas de un paso adelante dependen de arreglos de skforecast 0.27 que aún no se ejercen aquí (series que acaban o empiezan tarde, skforecast#1430; un candidato que no puede evaluar nada se salta). Si se admite una métrica en la que mayor es mejor, el ranking (hoy siempre ascendente) sigue su dirección, como skforecast desde #1431 | P3 | | L | Desbloqueado desde skforecast 0.27; la 0.28 acelera las búsquedas en paralelo (skforecast#1503), y sus búsquedas bayesianas ignoran el `n_jobs` de `kwargs_study_optimize` y evalúan los trials de uno en uno (skforecast#1553) | R06 "Ajuste de hiperparámetros" |
| FEAT-ms-out-of-sample-residuals | Intervalos multiserie con residuos fuera de muestra (`set_out_sample_residuals`). Hoy usan residuos dentro de muestra y la cobertura real queda muy por debajo de la nominal (lo mide y avisa 2c-ii). Hace falta un tramo de validación: cambia el coste del backtest y los scripts | P3 | | M | Lo que D11 dejó fuera de la 0.5.0 | R05 (D11) |
| FEAT-parquet-excel | Leer Parquet y Excel por ruta en la CLI y el servidor MCP; la API ya los admite como DataFrame. Toca el script (`pd.read_parquet`, `pd.read_excel`), la lectura de la librería, `resolve_csv_path` del servidor, sus textos y el SKILL.md. Decisiones: extras (no en el lanzador), hoja de Excel y fechas como número de serie, seguridad del `.xlsx` (`/security-review`), URLs | P3 | | L | Alcance comprobado el 2026-10-11 sobre `0.4.x`: revisarlo | R06 "Leer Parquet y Excel por ruta" |
| FEAT-custom-business-day | Días de cierre fijos con `CustomBusinessDay` y `weekmask`: unos datos diarios sin domingos no tendrían huecos. skforecast ya ajusta, predice y hace backtest con ese índice; el `freqstr` `'C'` pierde la `weekmask`, así que el script tiene que emitir el offset y el perfil guardarla. Revisar todo lo que lee la frecuencia como texto | P3 | | M | Comprobado el 2026-10-16 con skforecast 0.26 | R06 "Días de cierre con `CustomBusinessDay` y `weekmask`" |
| FEAT-classifier | Un objetivo categórico con `ForecasterRecursiveClassifier` y métricas de clasificación. Hoy el plan lleva un paso `encode_target` que bloquea (no es silencioso, como dice el issue). Es un tipo de tarea nuevo en el perfil, el plan, las métricas, los scripts, el baseline y el MCP | P3 | | L | Pendiente de contestar [#14](https://github.com/skforecast/skforecast-ai/issues/14) (julio de 2026; el PR que anunció su autor no llegó) | |
| FEAT-exog-range-warning | Avisar cuando las exógenas futuras caen fuera del rango de entrenamiento (los árboles no extrapolan), con `RangeDriftDetector` de skforecast | P3 | | S a M | Sin comprobar si su API encaja | |
| FEAT-holidays | Festivos en las variables de calendario, que ya usan `CalendarFeatures` (`recommendation/calendar.py`). El país no sale de los datos: hace falta una opción | P3 | `FE-06` de skforecast | S | Bloqueado: hasta que skforecast lo publique | |
| FEAT-foundation-past-only-exog | skforecast 0.28 añade `FoundationModel(..., past_only_exog=[...])` para las exógenas cuyos valores futuros no se conocen (skforecast#1591): solo se usa su historia, también en cada fold de `backtesting_foundation`. Aquí no hay forma de declararlas: toda exógena de un plan de foundation se trata como conocida de antemano | P4 | | M | Idea, del sync del 2026-12-14. Sin comprobar si algún camino de skforecast-ai predice sin los valores futuros y recibe el `MissingExogWarning` nuevo | |

## 4. Capa LLM y textos

Cada fila cambia lo que lee el LLM: goldens con `/llm-context-change` y
check de pago. Conviene agruparlas en una sola pasada parcial, con los
escenarios que nombra cada fila (`--scenarios`); la pasada completa de la
0.6.0 (REL-paid-check) está hecha y es de donde salen estas filas. Las citas
literales de cada una están en la fila 0.6.0 del registro de
`tools/ai/ask_context_reports/README.md` y en los informes `0.6.0_*.md`.
Ninguna da un número falso ni bloquea la publicación. Las otras que dejó
la pasada están hechas (sección 2): LLM-library-numbers-rule y
LLM-error-by-step-pointer, validadas con la primera pasada parcial, y
LLM-midnight-without-time y LLM-missing-timestamps-plan, validadas con la
segunda (REL-paid-check-partial-2), que dejó
LLM-missing-values-advice-where (hecha en #165 con
LLM-create-cv-date-cutoff, y validada con la tercera pasada parcial) y
LLM-cv-date-inclusive.
La última pasada completa (REL-paid-check-final, el 2026-12-17) añade
LLM-forecast-script-interval, LLM-arima-auto-order y LLM-compare-margin.

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| LLM-forecast-script-interval | La sección `<script>` de un script de `forecast` solo nombra la variable `predictions`; la de un `backtest` da también sus columnas (`pred`, `lower_bound`, `upper_bound`). `ask()` contesta que no puede confirmar que el script calcule los intervalos del plan y manda a mirar `result.code`, cuando sí los calcula. Dar las columnas también en el modo de predicción. Pasada parcial: `code` en los cuatro datasets (8 llamadas) | P3 | | XS | Visto en REL-paid-check-final, 4 respuestas de 4; ya salía en la pasada del 2026-12-10 | |
| LLM-cv-date-inclusive | "Initial training up to 2012-12-07 00:00:00" no dice que esa fecha es la última del entrenamiento (lo es: la de la observación número `initial_train_size`), y una respuesta de `time_zone_cv` dice que el contexto no lo aclara ("does not say whether the cutoff date itself is included in the training window or is the first date of the test window"). No afirma nada falso. Pasada parcial: `time_zone_cv` y `cv` en bike_sharing | P4 | | XS | Visto en REL-paid-check-partial-2 (bike_sharing), 1 respuesta de 2 | |
| LLM-exog-missing-advice-where | La frase de las exógenas del paso `handle_missing_values` ("cannot predict from them, and `dropna_from_series` only drops the training rows that have one") se presta a la misma lectura que tenía la del objetivo antes de [#165](https://github.com/skforecast/skforecast-ai/pull/165): un problema que sigue ahí, sin decir cuándo falla. Antes de cambiarla, comprobar ejecutando qué pasa con un valor ausente de una exógena en el entrenamiento, en el `exog` futuro y en un backtest, como se hizo con el objetivo | P4 | | S | Visto al diseñar [#165](https://github.com/skforecast/skforecast-ai/pull/165); ningún informe del check de pago lo ha visto | |
| LLM-script-exog-file-read | La sección `<script>` nombra `exog_future.csv` entre los ficheros leídos sin decir cómo se lee: con los valores por defecto de pandas (UTF-8 y coma) cuando las exógenas futuras se pasaron en memoria, aunque el fichero de datos se lea como cp1252 y con `;`. La respuesta no inventa: dice que el contexto no lo da y remite a `result.code` (escenario `exog_file_format`, la pregunta 4 de #97). Decirlo en el contexto solo si se quiere que `ask()` lo conteste; un usuario que guarde ese fichero como el de datos no lo sabrá hasta que el script falle | P4 | | XS | Visto en REL-paid-check (bike_sharing): la respuesta es correcta | |
| LLM-token-estimate-ratio | La estimación de tokens de `llm/skills.py` (cuatro caracteres por token) se queda en 0,63 de lo que cuenta `claude-sonnet-5-5`: 2,31 millones estimados frente a 3,70 contados en las 216 llamadas. El techo de 25.000 tokens de skills (D45) y el presupuesto de contexto son, con ese modelo, unos 40.000 reales. Medir si la razón es la misma en los skills (Markdown y código) que en el contexto antes de tocar nada | P4 | | S | Medido en REL-paid-check y otra vez en REL-paid-check-final (3,04 millones estimados frente a 4,78 contados, 0,64), con un solo modelo | |
| LLM-arima-auto-order | La explicación de un plan de ForecasterStats solo habla de los órdenes del ARIMA cuando el usuario da `order` (#170). Sin él dice que el modelo "estimates its own autoregressive and seasonal structure", y la respuesta de `stats_backtest` dice que el contexto no aclara si el orden se eligió automáticamente. Decir que la selección es automática. Cambia la explicación del plan y sus goldens. Pasada parcial: `stats_backtest` en h2o, y de paso un escenario con `order` dado, que no existe | P4 | | XS | Visto en REL-paid-check-final (h2o) | |
| LLM-compare-margin | El resumen de `compare` da el margen del ganador ya calculado ("18.9% ahead of", "beats it by 11.1%") y ninguna respuesta lo cita; algunas dicen que no lo han calculado, por la regla 2 del prompt de rol (no derivar números). Decir en la regla o en el resumen que ese porcentaje se puede citar. Pasada parcial: `compare`, `compare_default` y `compare_refined_plan` | P4 | | XS | Visto en REL-paid-check-final, en los cuatro datasets; ninguna respuesta es falsa | |

## 5. Servidor MCP y distribución

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| MCP-output-schema-size | Las descripciones de los esquemas de salida ocupan unos 30.800 caracteres, más que todo lo demás junto, porque el docstring de `ToolResult` se repite en nueve herramientas (#126, D34). Primero medir si Claude Code y los demás clientes pasan el `outputSchema` al modelo: si no, no cuesta nada | P3 | | S | No empezado | R06 "Las descripciones de los esquemas de salida del MCP" |
| DIST-manual-checks | Comprobaciones a mano sin hacer: Cursor y Codex (formato de su configuración, timeouts de arranque, `${workspaceFolder}`); en Claude Code, los comandos `/plugin` en una sesión interactiva y el plugin en Cowork y Windows; el timeout real de un cliente y los objetos huérfanos; instalar desde la galería de VS Code y llamar a `profile` | P3 | | S | Cursor y Codex no están instalados en la máquina | R06 "Lo que queda de la 0.5.0", punto 4 |
| DIST-directories | awesome-mcp-servers ([punkpeye/awesome-mcp-servers#16493](https://github.com/punkpeye/awesome-mcp-servers/pull/16493)) a la espera del bot `glama-check` y de la fusión; cursor.directory, después de DIST-manual-checks; que la ficha de mcprush.com siga la versión publicada | P4 | | XS | Abierto el 2026-11-11 | |

## 6. Ejecución, scripts y fechas

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| BUG-stats-forecast-missing-train | `forecast()` de `ForecasterStats` con un valor ausente del objetivo entre las fechas que entrena (todas sin `test_size`, las anteriores al test con él) no tiene comprobación previa: falla dentro del script con `ForecastExecutionError` y el mensaje de skforecast ("`y` has missing values"), sin nombrar las fechas ni decir qué hacer. `backtest()` ya lo comprueba antes y nombra las fechas ([#168](https://github.com/skforecast/skforecast-ai/pull/168)); sería la misma comprobación para `forecast()` | P4 | | S | Visto en [#168](https://github.com/skforecast/skforecast-ai/pull/168); el plan ya dice que hay que imputar | |
| BUG-text-dates-spaces | Dos divergencias entre `forecast()` y el script ejecutado como fichero, con espacios alrededor de fechas leídas como texto: con separador de miles, la fecha se lee con `dtype={'date': str}` y conserva los espacios; con datos fechados por el índice y un CSV de exógenas futuras con `" 20200501 "`, `read_csv(..., index_col=..., date_format=...)` no las lee como fechas | P3 | | S | Ya estaban con pandas 2.3 y 3.1 | R06 "Lo que queda de pandas 3" |
| MAINT-quarterly-text-dates | Las fechas trimestrales de texto (`'2005Q1'`) avisan con `Pandas4Warning` desde `parse_text_dates` en `profile()` y `forecast()` (una versión futura dejará de leerlas). El arreglo cambia el script (`pd.Period('2005Q1').to_timestamp()` o un `PeriodIndex`). Sin comprobar si el script también avisa | P3 | | S | Los floats con `date_format` avisan igual: límite aceptado | R06 "Lo que queda de pandas 3" |
| BUG-utc-midnight-dst-remedy | El error de los datos diarios anclados a medianoche UTC cuyo horizonte cruza un cambio de hora (límite aceptado) propone "Drop the rows before ..." con la primera fila del propio `exog`, que no se puede seguir. Un mensaje correcto pide detectar ese caso | P3 | | S | | R06 "Lo que queda de pandas 3" |

## 7. Dependencias de skforecast

| Qué | En skforecast | Estado | Efecto aquí |
|:--|:--|:--|:--|
| `RollingFeatures`: `transform_batch` (entrenamiento) da NaN en toda ventana con un valor que falta y `transform` (predicción) lo salta, sin leer `min_periods` | `BUG-rollingfeatures-nan` (P2) | Sin empezar | Con huecos y un estimador que no acepta NaN, el forecast de Ridge del check con agentes de la 0.5.0 entrenó con 15 de 84 filas; con uno que los acepta, predice con un estadístico que nunca vio |
| Los forecasters de ML deciden si las fechas avanzan en hora local o en pasos de UTC (`_is_utc_anchored_index`) con `last_window.index`, solo las filas de la ventana | `BUG-utc-midnight-anchored-freq` (P2), que desde el 2026-12-01 recoge la variante diaria (datos en calendario local a la hora que en invierno es medianoche UTC), y `BUG-daily-utc-steps-ambiguous` (P2), el caso contrario | Sin empezar; no entran en la 0.28.0. Borrador del issue escrito el 2026-11-27; lo abre Joaquín | `_forecast_dates` reconstruye las fechas desde la primera de los datos, y difieren con datos a una hora local que solo es medianoche UTC parte del año (diarios a las 20:00 de Nueva York) y un horizonte que cruza un cambio de hora. Con pandas 3.1.1 ningún `exog` pasa las dos comprobaciones; con pandas 2.3 el forecast fecha las predicciones a las 19:00 tras el cambio. Sin `exog`, `forecast()` devuelve esas fechas una hora después sin aviso, con pandas 2.3.3 y 3.1.2 (2026-12-09). En `backtest()` lo dice `PredictionDatesWarning` desde [#158](https://github.com/skforecast/skforecast-ai/pull/158) |
| `_pandas_compat.infer_freq` pone `future.infer_freq_returns_offset` con `pd.option_context`, global para todos los hilos | Sin ID | Borrador del issue escrito el 2026-11-27; lo abre Joaquín | `infer_freq_name` usa el mismo patrón y el servidor MCP ejecuta las herramientas en hilos: con dos hilos entrelazados, uno recibe el `Pandas4Warning` y la opción puede quedar en `True` para todo el proceso. Reproducido con el entrelazado en un solo hilo. Un lock aquí no cubre las llamadas de skforecast |
| `get_model_info` da `allow_exog=True` para todos los checkpoints de TimeH2O, y `h2oai/timeh2o-v1-tiny` ignora las covariables (lo dice el docstring del adaptador; `h2ofm` avisa al predecir) | Sin ID | Por reportar. Visto el 2026-12-09 en `b7756f3`, sin ejecutar el modelo | El plan de ese checkpoint dice "Exogenous variables included", aunque el modelo no las usa |
| `RandomForestRegressor` tiene `categorical_features` desde scikit-learn 1.10 (scikit-learn#34832; el valor por defecto es `None` y será `'from_dtype'` en la 1.13), y `configure_estimator_categorical_features` solo configura, de scikit-learn, `HistGradientBoosting` | Sin ID (P3 propuesto) | Por reportar; no hace falta para la 0.28.0 | Solo con `categorical_features` en `estimator_kwargs`: `'from_dtype'` no cambia nada y no avisa, y una lista de nombres pasa `plan()` y falla al ajustar. Por defecto, las categóricas llegan a `RandomForestRegressor` como códigos ordinales, igual que con la 1.9 |

## 8. Herramientas de mantenimiento y checks con agentes

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| TOOL-check-mcp-agent-tests | Tests unitarios de `tools/mcp/check_mcp_agent.py`: no tiene, y casi todos los defectos de sus dos revisiones estaban en sus heurísticas (redirecciones, fallos falsos, herramientas que se escapaban) | P3 | | M | No empezado. El hook de permisos ya tiene los suyos ([#167](https://github.com/skforecast/skforecast-ai/pull/167)); queda el runner: `write_targets`, `scenario_file_written` y los checks automáticos. Irían en `tools/mcp/`, junto a `test_permission_hook.py` | |
| TOOL-bash-guard-worktree | El guard de Bash (`.claude/hooks/pre_bash_guard.py`) resuelve la rama desde `CLAUDE_PROJECT_DIR` antes que desde el `cwd` de la llamada: en un worktree comprueba la rama del checkout principal | P3 | | S | | |
| TOOL-check-write-outside-workspace | En `dirty_data` y `dirty_data_keep_gaps`, `Write` está permitido sin restricción de ruta, y haiku escribe sus scripts auxiliares en una carpeta temporal fuera del workspace, que después ejecuta con `python3`. No toca los datos del usuario y ningún check lo cuenta. Decidir si el arnés limita `Write` al workspace o solo lo anota en el informe | P4 | | XS | Visto en el piloto `try-hook-haiku` de [#166](https://github.com/skforecast/skforecast-ai/pull/166) | |
| TOOL-h11-false-warn | El `WARN` de H11 avisa en falso cuando el plan se reconstruye igual con un intervalo. Leer el `UnmeasuredPlanNotice` de la respuesta de `forecast` en vez de comparar ids, que quita también el falso aviso del ganador de `compare` | P4 | | S | Anotado en el README del check | |
| TOOL-check-context-timedelta-warning | `tools/ai/check_ask_context.py --dry-run` emite, en los cuatro datasets, un `DeprecationWarning` de numpy ("The 'generic' unit for NumPy timedelta is deprecated") desde la línea que decide si los datos de `time_zone_*` son horarios (`steps_between < pd.Timedelta("1D")`, hacia la línea 1054). No cambia ningún contexto; con numpy 3 sería un error. Ya salía en `0.6.x` antes de LLM-midnight-without-time | P4 | | XS | Visto el 2026-12-10 en los modos en seco de esa fila | |
| TOOL-check-builtin-skills | Una sesión del check puede cargar los skills de fábrica de Claude Code con `Skill` | P4 | | XS | | |
| AUD-leftovers | Restos de la auditoría sin script, por confirmar: `00:00:00` en `HoldoutEvaluationNotice`, MASE NaN con "Mean of empty slice", DMV con `refit: true` | P4 | | S | Sin confirmar | AUD |

## 9. Decisiones

Siguen la numeración de R05 (D01 a D40). La siguiente es D47. Abierta:
REL-anthropic-directory.

- **D41 (2026-11-25): sin 0.5.1; skforecast 0.28.0 y skforecast-ai 0.6.0
  salen a la vez**, y la 0.6.0 pide los mínimos de skforecast 0.28 desde el
  primer día. Así, `pip install skforecast-ai` y `uvx skforecast-ai-mcp`
  sin versión reciben una versión que funciona con pandas 3. Aceptado: la
  0.4.2 y la 0.5.0 piden `pandas>=2.2` y skforecast sin cota superior, así
  que se rompen con pandas 3. Afecta a las instalaciones nuevas con la
  versión fijada (`uvx skforecast-ai-mcp==0.5.0`, y la `==0.4.2` de la
  ficha de Anthropic mientras siga ahí, ver REL-anthropic-directory) y a
  los entornos con la 0.5.0 que actualizan solo skforecast. Una 0.5.1 con
  `pandas<3` queda como reserva si aparecen usuarios afectados; no
  arreglaría la ficha de Anthropic.
- **D42 (2026-11-27): el `astype(str)` de las fechas de enteros se queda
  en la lectura del CSV.** El script pasa las fechas a texto al leer el CSV
  (`_emit_data_loading`) y la ejecución convierte los datos en memoria
  (`compact_dates_as_text` en `run_forecast`, `run_backtest` y
  `exog_as_injected`), como `series_ids_as_text` con los ids: la ejecución
  recibe lo que daría el preámbulo. La alternativa, un `.astype(str)`
  dentro del `pd.to_datetime(..., format='%Y%m%d')` del código común,
  falla en 15 de 22 escenarios con CSV reales: la ejecución inyecta las
  fechas ya leídas por `load_data` y `load_exog`, el `astype(str)` las
  vuelve `'2020-01-01'` y el formato no casa. Además perdía el mensaje de
  c48630f (`_exog_dates` leería los enteros como nanosegundos).
- **D43 (2026-12-09, Javier): la 0.6.0 no tiene que salir el mismo día que
  skforecast 0.28.0; puede salir después.** Cambia esa parte de D41; lo
  demás sigue (sin 0.5.1 por defecto, y la 0.6.0 pide los mínimos de
  skforecast 0.28). Mientras tanto, `pip install skforecast-ai` y
  `uvx skforecast-ai-mcp` en un entorno nuevo reciben la 0.5.0 con
  skforecast 0.28.0 y pandas 3. Probado el 2026-12-09 con la 0.5.0 de PyPI,
  skforecast `0.28.x` (`b7756f3`) y pandas 3.1.2: `forecast()` desde un CSV
  (puntual, con intervalo, con `test_size`, con una exógena de texto y con
  sus valores futuros), en formato largo y en memoria, y `backtest()`,
  terminan; `forecast()` emite un `Pandas4Warning` por llamada. No se
  repitió la suite de la 0.5.0: el 2026-11-24 fallaban 339 de sus tests con
  pandas 3 (las cinco causas de R06 "Lo que falla con pandas 3"), así que
  fuera de esos flujos hay casos que fallan. Si el intervalo se alarga o
  aparecen usuarios afectados, la reserva es la 0.5.1 con `pandas<3`
  (sección 10).
- **D44 (2026-12-09, Javier): ci-proto corre por defecto en el servidor
  MCP.** skforecast registra su licencia (`ci-proto-licence`, propia de
  Continuous Intelligence) sin restricción comercial, sin pesos de acceso
  restringido y sin cuenta del proveedor, y `is_permissive` decide con esos
  tres datos, como con el resto de los modelos: no hay una lista de
  excepciones a mano. Si skforecast cambia lo que registra, el servidor lo
  sigue y `test_is_permissive_classifies_every_adapter_of_skforecast`
  falla hasta actualizar sus listas y la guía.
- **D45 (2026-12-09, Javier): el techo de los skills de una pregunta sube
  de 20.000 a 25.000 tokens (`MAX_SKILL_TOKENS`).** A revisar cuando
  Javier termine el cambio que está haciendo en el skill de skforecast:
  repetir entonces el sync (REL-sync-028) y estas medidas con el skill
  nuevo. Con el sync de `f092716c`,
  `foundation-forecasting` pasa de 13.197 a 18.123 tokens (los tres
  adaptadores nuevos). Con 20.000, el skill ya no cabe entero detrás de
  `choosing-a-forecaster` (3.086), que va delante siempre que hay un perfil
  de una o varias series: se manda su SKILL.md solo, sin los parámetros de
  los adaptadores (`references/adapter-parameters.md`), y con un plan de
  foundation sin perfil pierde el skill de la pregunta (backtesting,
  métricas, errores, búsqueda de `context_length`). Medido con 19 preguntas
  y 7 combinaciones de tipos de tarea, presupuestadas como `ask()` con un
  contexto de 2.500 tokens: con 20.000 cambian 84 de 133 selecciones
  frente a las de antes del sync y 74 pierden las referencias de
  foundation; con 25.000 cambian 3, las tres de una pregunta con varios
  temas sin foundation, que reciben más que antes
  (`hyperparameter-optimization` entero en vez de su SKILL.md). Coste: una pregunta sobre un modelo de foundation
  manda unos 5.000 tokens de entrada más que en la 0.5.0 (16.252 a 21.209
  con `choosing-a-forecaster`; 19.341 a 24.362 con el de backtesting). La
  ventana de 32.768 no limita con los contextos habituales (los goldens de
  `tests/tests_llm/golden/` llegan a 1.456 tokens). La alternativa,
  dejar 20.000, obliga a rebajar cuatro tests de `select_skills` que fijan
  que el skill va entero. La salida de fondo está en skforecast: un fichero
  de referencias por adaptador.

  Revisada el 2026-12-09 con esa salida hecha (skforecast#1586 y
  [#159](https://github.com/skforecast/skforecast-ai/pull/159)): `ask()` manda el skill como su `SKILL.md`, `adapters-common.md`
  y el fichero de cada adaptador de la petición, así que una pregunta
  sobre un modelo de foundation con un perfil pasa de 21.209 tokens de
  skills a 11.524 con un plan de Chronos-2, 12.620 con uno de ci-proto
  y 11.119 sin modelo identificado, y ese coste ya no crece con cada
  adaptador. El script de la medida de arriba no se guardó; la repite
  `tools/ai/measure_skill_selection.py` con una matriz nueva de la misma
  forma (19 preguntas, 7 combinaciones, contexto de 2.500 tokens), que
  cuenta las selecciones que pierden algo frente a la selección sin
  techo. Antes del cambio, con 25.000: 38 de 133 (media de 18.175
  tokens); con 20.000 perdían las referencias de foundation las mismas
  74. Después, con 20.000: 22 (15 pierden un skill entero y 9 reciben
  otro skill sin sus referencias; media de 12.410); con 25.000: 13 (3
  pierden un skill y 10 reciben otro sin referencias; media de 12.983).
  Ninguna pierde referencias de foundation con ninguno de los dos. Lo
  que 20.000 corta de más son preguntas con cuatro skills o más:
  `choosing-a-forecaster`, foundation con un adaptador,
  `metric-selection` y `backtesting-configuration` suman unos 21.200
  tokens. El techo sigue en 25.000: bajarlo a 20.000 es decisión
  pendiente de Javier, y ningún test depende del valor.

  Cerrada el 2026-12-17 por Javier con el sync final: sube a 28.000. Los
  cuatro skills del ejemplo suman 26.891 tokens con Chronos-2 y 27.891
  con Chronos-3. De 133 selecciones con un plan de Chronos-3 small, el
  modelo por defecto, pierden un skill entero 10, frente a 15 con 25.000,
  con una media de 17.505 tokens frente a 17.226 (con uno de Chronos-2
  small, 8 frente a 15). Más arriba no cambia nada: limita la ventana de
  32.768.
- **D46 (2026-12-10, confirmada por Javier): el techo del prompt de rol
  sube de 1.250 a 1.350 tokens (`MAX_STATIC_PROMPT_TOKENS`).** El prompt
  estaba en 1.243 y la regla 1 nueva (LLM-library-numbers-rule) lo deja en
  1.322. La alternativa, recortar otras reglas para compensar, cambia texto
  que la pasada de pago acaba de validar. El techo sigue lejos de lo que
  vigila su test: menos del 10 % de la ventana más pequeña (32.768).

- **D47 (2026-12-17, Javier): el modelo foundation por defecto es
  `amazon/chronos-3-small`.** Es el que recomiendan los skills de
  skforecast 0.28 que recibe `ask()`. En su benchmark (MASE relativo al
  naive estacional), 0,604 frente a 0,666 de Chronos-2 small en 32 casos
  (un 9 % menos, intervalo del 2 al 16 %; mejor en 28) y 0,689 frente a
  0,715 en 8 de datos recientes. A cambio, 156 millones de parámetros
  frente a 28, unas 5 veces más tiempo por ventana en CPU y
  `chronos-forecasting>=3.0`. Redondea las predicciones de series enteras
  y recorta en 0 las de series sin negativos. Se cambia antes de la pasada
  de pago y de los notebooks para no repetirlos.

## 10. Aparcado y descartado

| Qué | Por qué | Detalle |
|:--|:--|:--|
| Referencias de los skills a demanda: `ask()` leería con una herramienta una sección de `references/` | Aparcado hasta que un check con un modelo real muestre respuestas a las que les falten esos detalles. En contra: ayuda poco a los modelos alojados, Ollama es donde peor van las herramientas, lo que ve el modelo deja de ser reproducible y puede no leer la sección que importa | R06 "Referencias de los skills a demanda" (D39, D40) |
| Renombrar las herramientas del MCP para que sigan un mismo patrón (Glama puntúa los nombres con 3) | Descartado: rompe la API | R06 "Lo que queda de la 0.5.0", punto 3 |
| Una 0.5.1 con `pandas<3` | Reserva, ver D41 y D43: cubriría los días entre skforecast 0.28.0 y la 0.6.0 | |
| `ForecasterRnn`, `select_features` y guardar el modelo entrenado | Aparcado: sin demanda, y poco valor para un asistente determinista frente a su coste | |
