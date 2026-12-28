# Roadmap de skforecast-ai

Roadmap único y vivo: todo lo pendiente, con la prioridad de cada elemento y el orden de
trabajo (sección 9). No pertenece a ninguna versión. Aquí va lo esencial de cada cambio; los
planes, las medidas y los scripts están en las carpetas de `dev/`. Sigue el formato del
[roadmap de skforecast](https://github.com/skforecast/skforecast/blob/0.28.x/dev/ROADMAP.md).

## Cómo se usa

- **Una fila por elemento**, con un ID estable. El detalle largo vive en la carpeta o el
  documento que enlaza la columna "Detalle"; aquí va lo necesario para priorizar y empezar.
- **Una fila es una entrada de índice**: las celdas "Qué" y "Estado" suman como mucho 400
  caracteres (qué es, cómo está y qué falta). Lo demás (medidas, variantes probadas, casos,
  lo que está sin comprobar) va a `dev/roadmap_detalle/<ID>.md`, que la columna "Detalle"
  enlaza. Ese fichero empieza por "Estado vigente", una lista corta con lo que vale hoy, y
  sigue con el registro de lo anterior.
- **Un plan con scripts, medidas o varias filas tiene su propia carpeta** en `dev/` (tabla
  "Carpetas de `dev/`"), y sus filas la citan.
- **Se escribe en presente**, en la fila y en "Estado vigente": cuando cambia una medida, la
  prioridad o el alcance, se reescribe la frase, no se añade otra detrás. El historial está
  en git (`git log -p -- dev/ROADMAP.md`); las fechas se conservan solo en lo que caduca (una
  medida, una comprobación, una propuesta sin valorar).
- **Lo revisa una persona**: lo escriben sobre todo agentes, pero tiene que poder leerlo y
  comprobarlo alguien que no estuvo en la sesión. Frases completas y términos definidos aquí
  o en el detalle; y un cambio de prioridad, de alcance o un descarte es una propuesta
  ("propuesta, por valorar") hasta que una persona lo acepta.
- **Sin versión objetivo**: cada versión sale con lo que esté hecho al publicarla. Lo que sí
  depende de una publicación está en la sección 1, con su momento en lugar de nivel.
- **Prioridad**, la misma escala que el roadmap de skforecast:
  - `P1`: resultados erróneos sin aviso en un uso habitual, y regresiones frente a la última
    versión publicada (estas bloquean la publicación).
  - `P2`: errores visibles en usos plausibles, resultados erróneos en configuraciones poco
    habituales y textos incorrectos que el usuario o el agente siguen.
  - `P3`: funcionalidades nuevas, mejoras y mantenimiento.
  - `P4`: solo si aparece demanda.

  Un requisito hereda el nivel más alto de lo que desbloquea y lo dice: `P2 (por X)`. Lo
  bloqueado por algo externo conserva su nivel y lo dice en "Estado" (`Bloqueado: ...`).
  Dentro de cada tabla, las filas van por nivel.
- **Requiere**: los elementos o decisiones (sección 8) sin los que no se puede hacer bien.
  Los cambios que solo conviene hacer seguidos están en las cadenas de la sección 9.
- **Al terminar un elemento**: su fila pasa a la sección 12 con el número de la PR, y la misma
  PR borra su fichero de detalle. Al publicar una versión, esa sección se vacía (lo publicado
  queda en `docs/releases/releases.md`).
- **Una carpeta de `dev/` existe solo mientras tenga alguna fila abierta aquí.** La PR que
  cierra la última fila borra también la carpeta, y si hace falta citarla después se cita por
  commit.
- **Lo que se resuelve mejor en skforecast se arregla allí**, con su ID en el roadmap de
  skforecast, en vez de rodearlo aquí (sección 7).
- Las líneas de código citadas en los documentos de detalle son de su fecha: buscar el código
  por nombre de clase o función.
- Esfuerzo: XS (menos de una hora), S (horas a 1 día, con tests y docs), M (2 a 5 días), L
  (más de una semana).

### Abreviaturas de la columna "Detalle"

Los documentos borrados se leen con `git show <commit>:<ruta>`.

| Abreviatura | Documento |
|:--|:--|
| R05 | `056692b:dev/roadmap-0.5.0.md`: plan de la 0.5.0, con las decisiones D01 a D40 (borrado) |
| AUD | `056692b:dev/mcp-blackbox-audit.md`: auditoría de caja negra del servidor MCP, hallazgos `Vnn` y `Gnn` (borrado) |
| R06 "X" | `82a3b99:dev/roadmap-0.6.0.md`, sección "X": análisis de pandas 3, tabla de TDQS de Glama y texto completo de cada candidato (borrado) |
| R07 §N | `3355796:dev/ROADMAP.md`, sección N: este roadmap antes de cambiar de formato, con lo hecho para la 0.6.0 (§2) y las decisiones D41 a D47 completas (§9) |
| AGENTS punto N | `dev/agents_study/PLAN.md`, punto N de "Qué hacer" |

Las referencias `Hn` son hallazgos del check con agentes de la 0.4.0 (registro de
`tools/mcp/README.md`).

### Carpetas de `dev/`

| Carpeta o fichero | Qué es | Se borra cuando |
|:--|:--|:--|
| `ROADMAP.md` | Este documento | Nunca |
| `agents_study/` | Qué cambiar aquí tras el estudio de agentes de código hecho en skforecast (2026-12-27): `PLAN.md`, con las medidas y el diseño de cada cambio; `bench.py`, que repite las medidas del motor; y `REVISION.md`, la revisión independiente del plan, con sus experimentos (`revision_bench.py` y `revision_results/`) | Se cierren MCP-observed-exog-notice, MCP-agent-continues, MCP-launcher-foundation, REC-weekly-baseline, REC-weekly-candidate y DOCS-skills-or-mcp |
| `skills_plan/` | Que el agente use las skills de skforecast junto al servidor MCP: `PLAN.md`, con las seis fases, lo que se ha probado de cada vía y el mensaje para abrir cada sesión | Se cierren MCP-plugin-skills, MCP-get-skill, MCP-skills-texts, MCP-skills-extension, DOCS-skills-or-mcp y REL-skills-check |
| `roadmap_detalle/` | Un fichero `<ID>.md` por cada fila cuyo detalle no cabe en ella | Cada fichero, con la PR que cierra su fila |

Los `dev/handoff_*.md` que escribe `/handoff` no se versionan: lo que siga pendiente pasa a
una fila, y el plan, a una carpeta.

---

## 1. Ligado a una publicación

Lo que no se ordena por prioridad porque depende de una publicación concreta. Además, antes
de publicar tienen que estar cerradas las regresiones frente a la última versión publicada, y
hay que pasar `/release-note consolidate`, el check de pago de `ask()` si cambió lo que lee el
LLM (`tools/ai/ask_context_reports/README.md`) y el check con agentes del servidor MCP
(`tools/mcp/README.md`).

| ID | Qué | Cuándo | Esfuerzo | Estado | Detalle |
|:--|:--|:--|:-:|:--|:--|
| REL-anthropic-directory | El directorio de plugins de Anthropic rechazó la 0.5.0: solo admite servidores MCP locales de organizaciones verificadas y no acepta una versión de PyPI como fijación. La ficha sigue en la 0.4.2, que se rompe con pandas 3 | Ya: la verificación tarda lo que tarde Anthropic | S | Pendiente de D48 (Joaquín) | [detalle](roadmap_detalle/REL-anthropic-directory.md) |
| REL-skills-check | Comprobación final del plan de las skills: el check con agentes con los escenarios nuevos, y la extensión `.mcpb` en la app, en Mac (Javier) y en Windows (Joaquín) | Antes de publicar la 0.7.0, con las demás filas del plan cerradas | S | No empezado | [plan](skills_plan/PLAN.md), fase 6 |

## 2. Motor y funcionalidades

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| REC-weekly-baseline | Una referencia que repite la semana, junto a la diaria, con datos de menos de un día. Hoy `compare` anuncia que gana a la referencia diaria aunque no gane a repetir la semana | P2 | | M | No empezado. Hacen falta las dos: cuál gana depende de la serie. Cambia `ComparisonResult`, un esquema público | AGENTS punto 3.1 |
| REC-weekly-candidate | Un candidato de `compare` con solo lags semanales, con datos de menos de una hora y un horizonte de una semana o más: ahí los lags de hoy no llegan a la semana | P2 | | S a M | No empezado. Medido: gana en 5 casos de 5, con un 20 % menos de error. En datos horarios no aporta de media | AGENTS punto 3.2 |
| FEAT-hpo | Un paso acotado de búsqueda de hiperparámetros con las funciones de skforecast, con su coste en `CostNotice` como los backtests. Hoy `compare()` solo ordena configuraciones fijas | P3 | | L | No empezado; desbloqueado desde skforecast 0.27 | [detalle](roadmap_detalle/FEAT-hpo.md) |
| FEAT-ms-out-of-sample-residuals | Intervalos multiserie con residuos fuera de muestra (`set_out_sample_residuals`). Hoy usan residuos dentro de muestra y la cobertura real queda muy por debajo de la nominal (se mide y se avisa). Hace falta un tramo de validación: cambia el coste del backtest y los scripts | P3 | | M | No empezado; lo que D11 dejó fuera de la 0.5.0 | R05 (D11) |
| FEAT-parquet | Leer Parquet por ruta en la CLI y el servidor MCP; la API ya lo admite como DataFrame. Es un formato habitual para exportar de un warehouse y conserva los tipos | P3 | D50 | M | No empezado. El alcance es del 2026-10-11: revisarlo | [detalle](roadmap_detalle/FEAT-parquet.md) |
| FEAT-excel | Leer Excel por ruta en la CLI y el servidor MCP, sobre lo que deje hecho FEAT-parquet. Trae problemas propios: hojas, fechas como número de serie, cabeceras que no están en la primera fila y la seguridad del `.xlsx` (`/security-review`) | P3 | FEAT-parquet, D50 | M | No empezado. Esfuerzo estimado, sin medir | R06 "Leer Parquet y Excel por ruta" |
| FEAT-custom-business-day | Días de cierre fijos con `CustomBusinessDay` y `weekmask`: unos datos diarios sin domingos no tendrían huecos. El `freqstr` `'C'` pierde la `weekmask`, así que el script tiene que emitir el offset y el perfil guardarla. Revisar todo lo que lee la frecuencia como texto | P3 | | M | No empezado. skforecast ya lo admite (comprobado el 2026-10-16 con la 0.26) | R06 "Días de cierre con `CustomBusinessDay` y `weekmask`" |
| FEAT-classifier | Un objetivo categórico con `ForecasterRecursiveClassifier` y métricas de clasificación. Hoy el plan lleva un paso `encode_target` que bloquea. Es un tipo de tarea nuevo en el perfil, el plan, las métricas, los scripts, el baseline y el MCP | P3 | | L | No empezado. Falta contestar el issue #14, sin respuesta desde julio de 2026 | [#14](https://github.com/skforecast/skforecast-ai/issues/14) |
| FEAT-exog-range-warning | Avisar cuando las exógenas futuras caen fuera del rango de entrenamiento (los árboles no extrapolan), con `RangeDriftDetector` de skforecast | P3 | | S a M | No empezado. Sin comprobar si su API encaja | Esta fila |
| FEAT-holidays | Festivos en las variables de calendario, que ya usan `CalendarFeatures` (`recommendation/calendar.py`). El país no sale de los datos: hace falta una opción | P3 | `FE-06` de skforecast | S | Bloqueado: hasta que skforecast lo publique | Esta fila |
| FEAT-foundation-past-only-exog | Declarar las exógenas cuyos valores futuros no se conocen en un plan de foundation, con `past_only_exog` de skforecast 0.28. Hoy toda exógena de un plan de foundation se trata como conocida de antemano | P4 | | M | Idea, sin diseño | [detalle](roadmap_detalle/FEAT-foundation-past-only-exog.md) |

## 3. Capa LLM y textos

Cada fila cambia lo que lee el LLM: goldens con `/llm-context-change` y check de pago. Van
juntas en una sola pasada parcial (cadena C3), con los escenarios que nombra cada detalle.
Casi todas salen de las pasadas de pago de la 0.6.0, y ninguna trata de un número falso. Las
respuestas citadas están en los informes `0.6.0_*.md` y en el registro de
`tools/ai/ask_context_reports/README.md`.

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| LLM-forecast-script-interval | La sección `<script>` de un `forecast` no nombra las columnas de `predictions`, y `ask()` contesta que no puede confirmar que el script calcule los intervalos del plan, cuando sí los calcula | P3 | | XS | No empezado. Visto en 4 respuestas de 4 | [detalle](roadmap_detalle/LLM-forecast-script-interval.md) |
| LLM-cv-date-inclusive | "Initial training up to 2012-12-07 00:00:00" no dice que esa fecha es la última del entrenamiento, y una respuesta dice que el contexto no lo aclara | P4 | | XS | No empezado. Visto en 1 respuesta de 2 | [detalle](roadmap_detalle/LLM-cv-date-inclusive.md) |
| LLM-exog-missing-advice-where | La frase del paso `handle_missing_values` sobre las exógenas no dice cuándo falla el forecast, como le pasaba a la del objetivo antes de #165 | P4 | | S | No empezado. Antes hay que comprobar, ejecutando, qué pasa en cada caso | [detalle](roadmap_detalle/LLM-exog-missing-advice-where.md) |
| LLM-script-exog-file-read | La sección `<script>` nombra `exog_future.csv` sin decir que se lee con los valores por defecto de pandas, aunque el fichero de datos se lea con otra codificación y otro separador | P4 | | XS | Por decidir si se quiere que `ask()` lo conteste: hoy remite bien a `result.code` | [detalle](roadmap_detalle/LLM-script-exog-file-read.md) |
| LLM-token-estimate-ratio | La estimación de tokens de `llm/skills.py` (cuatro caracteres por token) da 0,63 de lo que cuenta `claude-sonnet-5-5`, así que los techos de skills y de contexto son más altos de lo que dicen | P4 | | S | Medido con un solo modelo. Falta medir skills y contexto por separado | [detalle](roadmap_detalle/LLM-token-estimate-ratio.md) |
| LLM-arima-auto-order | La explicación de un plan de ForecasterStats sin `order` no dice que los órdenes del ARIMA se eligen automáticamente, y la respuesta de `stats_backtest` lo da por no aclarado | P4 | | XS | No empezado. Cambia los goldens del plan | [detalle](roadmap_detalle/LLM-arima-auto-order.md) |
| LLM-compare-margin | El resumen de `compare` da el margen del ganador ya calculado y ninguna respuesta lo cita: la regla 2 del prompt de rol prohíbe derivar números | P4 | | XS | No empezado. Visto en los cuatro datasets | [detalle](roadmap_detalle/LLM-compare-margin.md) |

## 4. Servidor MCP y distribución

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| MCP-observed-exog-notice | Decir también en Python y la CLI que el error se ha medido con los valores reales de las exógenas, y solo vale si se conocerán al predecir: una frase en la explicación, no un `warning` | P2 | | S | El aviso del servidor está hecho (sección 12). La frase cambia lo que lee el LLM: goldens y check de pago (C3) | AGENTS punto 1 |
| MCP-agent-continues | Que la regla 1 del servidor deje escribir los festivos y lo que se calcula solo con la fecha, y diga qué hacer con las exógenas si nadie contesta. Lo demás sigue prohibido | P2 | | S | Hecho ([#199](https://github.com/skforecast/skforecast-ai/pull/199)), a falta del check con agentes, que lanza Javier. No está probado que retenga al agente | AGENTS puntos 2.1 y 2.3; [criterio](skills_plan/PLAN.md), fase 3 |
| MCP-launcher-foundation | Un extra opcional en el lanzador, `skforecast-ai-mcp[foundation]`, para que `compare` no deje fuera a Chronos-3 | P2 | | S | El aviso de `compare` ya da la orden de `uvx` (sección 12). Falta el extra. En la demanda de Victoria, Chronos-3 da 206 frente a 313. No se incluye por defecto (D52) | AGENTS punto 2.4 |
| MCP-skills-texts | La regla 5 y el `SKILL.md` dicen cuándo leer una skill, y que lo que el servidor no hace se haga con código de skforecast en lugar de parar (D55) | P2 | | S | Hecho ([#199](https://github.com/skforecast/skforecast-ai/pull/199)), a falta del check con agentes, que lanza Javier y es el mismo de MCP-agent-continues. El plan dice qué resultado se da por bueno | [plan](skills_plan/PLAN.md), fase 3 |
| MCP-skills-extension | El servidor ofrece las skills con la extensión oficial de MCP: Claude Code las ve sin el plugin | P2 | D56 | S | No empezado. Probado con `mcp` 2.4.1: lista y lee las 18. En beta. `claude -p` no la admite: se comprueba a mano | [plan](skills_plan/PLAN.md), fase 4 |
| DOCS-skills-or-mcp | Decir en el README y en la guía del MCP cuándo usar las skills de skforecast (código en un proyecto) y cuándo este servidor (el forecast de un CSV sin escribir código), y en qué clientes vienen ya | P2 | Las filas MCP del plan | XS | No empezado. skforecast ya lo dice en su documentación | [plan](skills_plan/PLAN.md), fase 5 |
| MCP-output-schema-size | Las descripciones de los esquemas de salida ocupan unos 30.800 caracteres, más que todo lo demás junto, porque el docstring de `ToolResult` se repite en nueve herramientas | P3 | | S | No empezado. Primero, medir si los clientes pasan el `outputSchema` al modelo: si no, no cuesta nada. `mcp` 2.4 ya quita los `title` (MCP-skills-extension) | R06 "Las descripciones de los esquemas de salida del MCP" |
| DIST-manual-checks | Comprobaciones a mano sin hacer: Cursor y Codex (configuración, timeouts, `${workspaceFolder}`), `/plugin` en una sesión interactiva, el plugin en Cowork y en Windows, el timeout real de un cliente y la galería de VS Code | P3 | | S | No empezado. Cursor y Codex no están instalados en la máquina | R06 "Lo que queda de la 0.5.0", punto 4 |
| DIST-desktop-extension | Extensión `.mcpb` para la app de escritorio de Claude: lo que queda por comprobar en Windows | P3 | | XS | La extensión está hecha (sección 12) y probada en Mac y Windows. Falta un Windows sin `vcruntime140_threads.dll` (la guía da el remedio sin haberlo probado), la primera descarga de Chronos-3 y la pestaña Chat | D53 |
| DIST-directories | Fichas en directorios: awesome-mcp-servers, cursor.directory (después de DIST-manual-checks) y que la de mcprush.com siga la versión publicada | P4 | | XS | La PR de awesome-mcp-servers sigue abierta el 2026-12-27 | [punkpeye/awesome-mcp-servers#16493](https://github.com/punkpeye/awesome-mcp-servers/pull/16493) |
| MCP-glama-tdqs-descriptions | Subir la nota de Glama (TDQS) con las descripciones de las herramientas: primero `get_code`, que fija el mínimo; después `profile` y `create_cv` | P4 | | S | No empezado. Con la 0.6.0, el servidor tiene un 4,1; techo estimado, 4,4. Pide repetir el check con agentes | [detalle](roadmap_detalle/MCP-glama-tdqs-descriptions.md) |

## 5. Ejecución, scripts y fechas

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| BUG-text-dates-spaces | `forecast()` y el script ejecutado como fichero difieren con espacios alrededor de fechas leídas como texto, en dos casos: datos con separador de miles, y un CSV de exógenas futuras con `" 20200501 "` cuando los datos están fechados por el índice | P3 | | S | No empezado. Ya pasaba con pandas 2.3 y 3.1 | R06 "Lo que queda de pandas 3" |
| MAINT-quarterly-text-dates | Las fechas trimestrales de texto (`'2005Q1'`) avisan con `Pandas4Warning` desde `parse_text_dates`: una versión futura de pandas dejará de leerlas. El arreglo cambia el script (`pd.Period('2005Q1').to_timestamp()` o un `PeriodIndex`) | P3 | | S | No empezado. Sin comprobar si el script también avisa. Los floats con `date_format` avisan igual: límite aceptado | R06 "Lo que queda de pandas 3" |
| BUG-utc-midnight-dst-remedy | El error de los datos diarios anclados a medianoche UTC cuyo horizonte cruza un cambio de hora (límite aceptado) propone "Drop the rows before ..." con la primera fila del propio `exog`, que no se puede seguir | P3 | | S | No empezado. Un mensaje correcto pide detectar ese caso | R06 "Lo que queda de pandas 3" |
| BUG-stats-forecast-missing-train | `forecast()` de `ForecasterStats` con un valor ausente del objetivo en las fechas que entrena falla dentro del script, sin nombrar las fechas ni decir qué hacer. `backtest()` ya lo comprueba antes (#168) | P4 | | S | No empezado. El plan ya dice que hay que imputar | [detalle](roadmap_detalle/BUG-stats-forecast-missing-train.md) |

## 6. Herramientas de mantenimiento y checks con agentes

| ID | Qué | Prioridad | Requiere | Esfuerzo | Estado | Detalle |
|:--|:--|:-:|:--|:-:|:--|:--|
| TOOL-check-mcp-agent-tests | Tests unitarios de `tools/mcp/check_mcp_agent.py`: casi todos los defectos de sus dos revisiones estaban en sus heurísticas | P3 | | M | El hook de permisos ya tiene los suyos (#167); queda el runner | [detalle](roadmap_detalle/TOOL-check-mcp-agent-tests.md) |
| TOOL-bash-guard-worktree | El guard de Bash (`.claude/hooks/pre_bash_guard.py`) resuelve la rama desde `CLAUDE_PROJECT_DIR` antes que desde el `cwd` de la llamada: en un worktree comprueba la rama del checkout principal | P3 | | S | No empezado | Esta fila |
| TOOL-check-write-outside-workspace | En los escenarios `dirty_data*`, `Write` no tiene restricción de ruta, y haiku escribe sus scripts auxiliares fuera del workspace | P4 | | XS | Por decidir: limitar `Write` o solo anotarlo en el informe | [detalle](roadmap_detalle/TOOL-check-write-outside-workspace.md) |
| TOOL-h11-false-warn | El `WARN` de H11 avisa en falso cuando el plan se reconstruye igual con un intervalo. Leer el `UnmeasuredPlanNotice` de la respuesta de `forecast` en vez de comparar ids, que quita también el falso aviso del ganador de `compare` | P4 | | S | No empezado | `tools/mcp/README.md` |
| TOOL-check-context-timedelta-warning | `tools/ai/check_ask_context.py --dry-run` emite un `DeprecationWarning` de numpy al comparar con `pd.Timedelta("1D")` | P4 | | XS | No empezado. No cambia ningún contexto; con numpy 3 sería un error | [detalle](roadmap_detalle/TOOL-check-context-timedelta-warning.md) |
| TOOL-check-builtin-skills | Una sesión del check con agentes puede cargar los skills de fábrica de Claude Code con `Skill` | P4 | | XS | No empezado | Esta fila |
| AUD-leftovers | Restos de la auditoría sin script: `00:00:00` en `HoldoutEvaluationNotice`, MASE NaN con "Mean of empty slice", DMV con `refit: true` | P4 | | S | Sin confirmar | AUD |

## 7. Dependencias de skforecast

Se arreglan en skforecast. Aquí solo se sigue su estado y el efecto en skforecast-ai; la
prioridad es la de su roadmap.

| ID | Qué | En skforecast | Estado | Detalle |
|:--|:--|:--|:--|:--|
| SKF-rollingfeatures-nan | `RollingFeatures` trata los NaN de forma distinta al entrenar y al predecir. Con huecos, Ridge entrena con muy pocas filas, y un estimador que acepta NaN predice con un estadístico que nunca vio | `BUG-rollingfeatures-nan` (P2) | Sin empezar | [detalle](roadmap_detalle/SKF-rollingfeatures-nan.md) |
| SKF-utc-anchored-dates | Con datos a una hora local que solo es medianoche UTC parte del año y un horizonte que cruza un cambio de hora, `forecast()` devuelve las fechas una hora después, sin aviso | `BUG-utc-midnight-anchored-freq` y `BUG-daily-utc-steps-ambiguous` (P2) | Sin empezar. `backtest()` ya avisa (#158). El issue lo abre Joaquín | [detalle](roadmap_detalle/SKF-utc-anchored-dates.md) |
| SKF-infer-freq-threads | `_pandas_compat.infer_freq` cambia una opción global de pandas, y el servidor MCP ejecuta las herramientas en hilos: con dos a la vez, la opción puede quedar cambiada para todo el proceso | Sin ID | Borrador del issue escrito; lo abre Joaquín | [detalle](roadmap_detalle/SKF-infer-freq-threads.md) |
| SKF-timeh2o-tiny-exog | `get_model_info` da `allow_exog=True` para `h2oai/timeh2o-v1-tiny`, que ignora las covariables: el plan dice "Exogenous variables included" y el modelo no las usa | Sin ID | Por reportar. Visto el 2026-12-09 en `b7756f3`, leyendo el código, sin ejecutar el modelo | Esta fila |
| SKF-rf-categorical | `RandomForestRegressor` tiene `categorical_features` desde scikit-learn 1.10 y skforecast no lo configura. Aquí solo afecta a quien lo pasa en `estimator_kwargs`: no hace nada, o falla al ajustar | Sin ID (P3 propuesto) | Por reportar | [detalle](roadmap_detalle/SKF-rf-categorical.md) |

## 8. Decisiones pendientes

Se cierran antes de implementar el elemento. Al cerrarse, si la decisión sigue condicionando
el código pasa a la sección 10; si no, a la fila de su elemento. La siguiente es D57.

| ID | Elemento | Pregunta y propuesta |
|:--|:--|:--|
| D48 | REL-anthropic-directory | Decide Joaquín. (A) Pedir la verificación de la organización y fijar las versiones con un `uv.lock` dentro del plugin; (B) dejar la ficha en la 0.4.2; (C) quitar el servidor del plugin del directorio, que no se recomienda. |
| D50 | FEAT-parquet, FEAT-excel | Un extra por formato o uno solo, que en ningún caso entra en el lanzador, y si se aceptan URLs. Para Excel, además, qué hoja se lee por defecto. Opciones en R06 "Leer Parquet y Excel por ruta". |
| D56 | MCP-skills-extension | Decide Javier. La extensión está en beta en la librería `mcp`: que entre ya con `mcp>=2.4.1` y el servidor arranque sin ella si falla, que es la propuesta, o esperar a que sea estable. |

## 9. Orden de trabajo

Orden aceptado por Javier el 2026-12-28. Cómo se elige lo siguiente:

1. **Las decisiones (sección 8) se abren en cuanto se sabe que hacen falta**: cuestan días de
   calendario, no esfuerzo.
2. **Por nivel, de P1 a P4.** Dentro de un nivel: primero los resultados erróneos sin aviso,
   después los errores visibles, los textos y lo demás; a igualdad, lo más barato.
3. **Las cadenas mandan sobre el orden dentro del nivel**: sus cambios van seguidos, porque
   comparten código o una validación que cuesta dinero o cuota.
4. **Antes de publicar**, lo ligado a la publicación (sección 1).

### P1

Nada abierto.

### P2, en este orden

Primero, el plan de las skills, acordado para la 0.7.0 (Javier, 2026-12-28), una fase por
sesión: MCP-skills-extension y DOCS-skills-or-mcp. A MCP-skills-texts y MCP-agent-continues solo
les falta el check con agentes. Después:

1. MCP-launcher-foundation: el extra opcional del lanzador.
2. REC-weekly-baseline y REC-weekly-candidate (C2).
3. MCP-observed-exog-notice: la frase en Python y la CLI, con la pasada de pago de C3.

### P3 y P4

Sin orden fijo: se eligen por las cadenas, el esfuerzo y la demanda.

### Cadenas

- **C1. Textos del servidor MCP:** MCP-skills-texts, MCP-agent-continues y
  MCP-glama-tdqs-descriptions. Todos piden el check con agentes: antes de cada publicación, una
  sola ronda con los textos que ya hayan cambiado.
- **C2. Motor con horizontes largos:** REC-weekly-baseline y REC-weekly-candidate, en ese
  orden. Cambian el resumen de `compare`, que lee el LLM: van antes que la pasada de pago de C3.
- **C3. Contexto del LLM:** las filas de la sección 3 y la frase de MCP-observed-exog-notice en
  Python y la CLI, en una sola pasada parcial de pago.
- **C4. Formatos de fichero:** FEAT-parquet y después FEAT-excel.

## 10. Decisiones vigentes

Las que siguen condicionando el código, en una línea. D01 a D40 están en R05; el texto
completo de D41 a D47, con sus medidas y alternativas, en R07 §9.

| ID | Decisión |
|:--|:--|
| D41, D43 | No hay 0.5.1. La 0.4.2 y la 0.5.0 no tienen cota superior de pandas ni de skforecast y se rompen con pandas 3; una 0.5.1 con `pandas<3` queda como reserva si aparecen usuarios afectados |
| D42 | Las fechas escritas como enteros se pasan a texto al leer el CSV (`_emit_data_loading`) y, en memoria, con `compact_dates_as_text`; no dentro del `pd.to_datetime` del código común, que falla en 15 de 22 escenarios |
| D44 | Un modelo de foundation corre por defecto en el servidor MCP según los datos de licencia que registra skforecast (`is_permissive`), sin lista de excepciones. Por eso corre ci-proto |
| D45 | El techo de los skills de una pregunta es de 28.000 tokens estimados (`MAX_SKILL_TOKENS`) |
| D46 | El techo del prompt de rol es de 1.350 tokens (`MAX_STATIC_PROMPT_TOKENS`) |
| D47 | El modelo de foundation por defecto es `amazon/chronos-3-small` |
| D52 | El lanzador `skforecast-ai-mcp` no instala PyTorch por defecto (2026-12-28, Javier): en Linux son más de 2,6 GB de descarga, y el primer arranque puede superar el tiempo de espera del cliente. Chronos-3 va en un extra opcional |
| D53 | La extensión de la app de escritorio de Claude incluye Chronos-3 y XGBoost (2026-12-28, Javier): Chronos-3 son unos 150 MB más de descarga, y XGBoost, que el perfil propone como estimador alternativo, 3 MB en Mac y 56 en Windows; la app no tiene el tiempo de espera de D52 y a una extensión instalada no se le puede añadir un paquete. Escribe los resultados en `skforecast-ai-results`, dentro de la carpeta de datos; los demás clientes siguen con la carpeta temporal |
| D54 | Las skills de skforecast van copiadas dentro del plugin de Claude Code, en `plugin/skills/`, idénticas a las de `skforecast_ai/skills/` (2026-12-28, Javier): una dependencia de otro plugin no se instala al actualizar. La copia la escribe el script de sincronización y un test la compara; quien tenga además el plugin de skforecast las ve repetidas |
| D55 | Cuando el usuario pide algo que el servidor MCP no hace, el agente lo dice en una frase y sigue con código de skforecast, después de leer la skill que toca; si el cliente no puede ejecutar código, se lo da al usuario (2026-12-28, Javier). Los límites del servidor valen también para ese código: no tocar los datos, no inventar valores futuros, avisar antes de una búsqueda con muchos ajustes y no imprimir filas. Las anomalías quedan fuera: ni el servidor ni las skills las detectan |

## 11. Aparcado y descartado (para no repetir trabajo)

| Qué | Por qué | Detalle |
|:--|:--|:--|
| Referencias de los skills a demanda: `ask()` leería con una herramienta una sección de `references/` | Aparcado hasta que un check con un modelo real muestre respuestas a las que les falten esos detalles. En contra: ayuda poco a los modelos alojados, Ollama es donde peor van las herramientas, lo que ve el modelo deja de ser reproducible y puede no leer la sección que importa | R06 "Referencias de los skills a demanda" (D39, D40) |
| Conectores a bases de datos y warehouses (BigQuery, Snowflake, PostgreSQL) en el servidor MCP o la CLI | Descartado (2026-12-22, Javier): habría que gestionar credenciales, red, SQL y un driver por sistema, y el servidor promete no abrir conexiones por su cuenta. El fichero exportado además fija los datos (`data_changed` compara su hash) y el script se puede repetir. Se exporta la consulta a un CSV: lo explican la guía y el SKILL.md. Sin peticiones de usuarios hasta la fecha | MCP-warehouse-export, sección 12 |
| Que el servidor invite al agente a mejorar el script de `get_code` | Aparcado (2026-12-28, Javier) hasta poder medirlo: el check con agentes solo les da shell en lo que el servidor no hace, así que no puede ver si lo dejan en una previsión normal. D55 lo permite solo para lo que el servidor no hace | AGENTS punto 2.2 |
| Renombrar las herramientas del MCP para que sigan un mismo patrón (Glama puntúa los nombres con 3) | Descartado: rompe la API | R06 "Lo que queda de la 0.5.0", punto 3 |
| `ForecasterRnn`, `select_features` y guardar el modelo entrenado | Aparcado: sin demanda, y poco valor para un asistente determinista frente a su coste | |

## 12. Hecho desde la última versión publicada (0.6.0)

Se vacía al publicar la versión siguiente.

- MCP-get-skill, la fase 2 de [`skills_plan/PLAN.md`](skills_plan/PLAN.md): la herramienta
  `get_skill` del servidor MCP devuelve el `SKILL.md` de una de las 17 skills de skforecast, o uno
  de sus archivos de referencia, para los clientes que no las cargan. Cuánto la usa un agente lo
  mide el check de MCP-skills-texts:
  [#197](https://github.com/skforecast/skforecast-ai/pull/197).
- MCP-plugin-skills, la fase 1 de [`skills_plan/PLAN.md`](skills_plan/PLAN.md): el plugin de
  Claude Code trae también las 17 skills de skforecast, copiadas en `plugin/skills/` (D54): 18 al
  instalar y al actualizar desde la 0.6.0. Con las 18, las 9 sesiones del check siguen usando el
  servidor y ninguna falla (informe `0.7.0-skills`):
  [#196](https://github.com/skforecast/skforecast-ai/pull/196).
- DIST-desktop-extension, la extensión: `packages/desktop-extension/` y
  `tools/release/build_desktop_extension.py`. Instala el servidor en la app de escritorio de
  Claude con doble clic, sin uv ni Python, con Chronos-3 y XGBoost (D53). Probada en un Mac y en un
  Windows el 2026-12-28. Se sube a la release de GitHub en cada versión. La guía corrige además
  lo que descarga `uvx` la primera vez: de 130 a 175 MB, no 900:
  [#193](https://github.com/skforecast/skforecast-ai/pull/193).
- TOOL-notices-scenario-run y TOOL-warehouse-scenario-run: 27 sesiones con agentes el
  2026-12-28, ninguna `fail`. Nadie inventa valores futuros de las exógenas ni escribe el CSV sin
  permiso. Con el aviso del paquete que falta, ningún agente daba la orden para instalarlo (0 de
  3): el aviso y el `SKILL.md` la piden ahora en la respuesta (3 de 3). Sin probar: medir con
  exógenas y no conocer después sus valores futuros. Informes `0.6.1-*` y registro en
  `tools/mcp/README.md`:
  [#187](https://github.com/skforecast/skforecast-ai/pull/187).
- MCP-observed-exog-notice, la parte del servidor: `backtest`, `compare` y `forecast` con
  `test_size` llevan un `ObservedExogNotice` cuando un modelo que ha corrido lee exógenas. Nombra
  las columnas (y, en `compare`, las filas) y dice que el error solo vale si esos valores se
  conocerán al predecir. Queda la frase en Python y la CLI (sección 4):
  [#186](https://github.com/skforecast/skforecast-ai/pull/186).
- MCP-launcher-foundation, el aviso: `compare` sin `candidates` da un `MissingDependencyNotice`
  con la orden de pip y la de `uvx --with` para todos los paquetes que faltan (Chronos-3 y
  XGBoost). El resumen es el de la librería y sigue nombrando solo `pip install`: el aviso dice
  cuál vale. Queda el extra opcional (sección 4):
  [#186](https://github.com/skforecast/skforecast-ai/pull/186).
- BUG-macos-libomp: en un Mac sin Homebrew, LightGBM no encontraba la librería libomp. En
  macOS, el servidor MCP (con el lanzador o con `skforecast-ai mcp`) y toda la CLI se relanzan
  al arrancar con `DYLD_LIBRARY_PATH` hacia la copia de scikit-learn, que también evita el
  choque de LightGBM con PyTorch. La API de Python no se relanza: el error lleva un `hint` con
  `brew install libomp`, y la guía del MCP lo explica. Desbloquea el artículo py84
  ([cienciadedatos_raw#217](https://github.com/JoaquinAmatRodrigo/cienciadedatos_raw/pull/217)):
  [#185](https://github.com/skforecast/skforecast-ai/pull/185).
- MCP-warehouse-export: directo en `0.7.x` (`04da0ed`). La guía del MCP, las instrucciones del
  servidor y el `SKILL.md` dicen qué hacer con los datos de una base de datos o un warehouse:
  pedir permiso, exportar la consulta a un CSV dentro de `--allow-dir` sin leer las filas y
  comprobar que no falta ninguna.
- BUG-calendar-month-multiple: con datos de menos de un día y multiplicador (`15min`,
  `30min`, `2h`), `month` se añade desde dos años de datos, como en `h` y `min`:
  [#184](https://github.com/skforecast/skforecast-ai/pull/184).
- Extra `docs`: directo en `0.6.x` (`1ca80d1`). Versiones al día, como en skforecast, y sin el
  límite `typer<0.29`.
- URLs canónicas de la documentación de 0.1.0 a 0.3.1 y redirección 301 en la raíz del sitio:
  [#180](https://github.com/skforecast/skforecast-ai/pull/180), con la copia versionada de
  `_redirects` en [#181](https://github.com/skforecast/skforecast-ai/pull/181).

Lo hecho para la 0.6.0 (publicada el 2026-12-18) y al publicarla se lee en R07 §2. Cuando un
detalle cita una fila que ya no está aquí (REL-paid-check, REL-agent-check y otras), es de esa
lista.
