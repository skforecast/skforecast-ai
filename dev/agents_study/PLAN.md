# Qué cambiar en skforecast-ai tras el estudio de agentes

Plan del 2026-12-27, sobre `3355796`. **Nada empezado.** La prioridad, el estado y el orden de
cada cambio están en [`dev/ROADMAP.md`](../ROADMAP.md) (secciones 2, 4 y 9), que cita este
documento como "AGENTS punto N". La carpeta se borra con la PR que cierre la última de sus filas.

## De dónde viene

En skforecast se estudió qué hace un agente de código (Claude Code con Sonnet 5.6) cuando le
piden un forecast sin nombrar librería. El estudio está cerrado y sus cambios en las skills y la
documentación de skforecast van en
[skforecast#1638](https://github.com/skforecast/skforecast/pull/1638). Aquí queda la parte de
skforecast-ai, que no se tocó.

El problema de referencia: demanda eléctrica de Victoria cada 30 minutos, casi tres años, con
temperatura y festivos, y hay que predecir 14 días. La temperatura futura no se conoce y nadie
contesta preguntas.

**Lo que hizo el agente con el servidor MCP** (0.6.0): una llamada a `profile`, y siguió con su
propio script. Pasó en las 2 sesiones que hubo, una por problema. Los textos que había leído
encajan mal con ese encargo:

- La regla 5 de las instrucciones y el `SKILL.md` prohíben escribir valores futuros, también los
  festivos, que se deducen de la fecha.
- Mandan pedirlos al usuario, que en un encargo automático no contesta.
- Mandan entregar el script de `get_code` tal como está, y no invitan a mejorarlo.

Que esa sea la causa **es una inferencia**. El agente solo escribió "Only the holidays are known
in advance, so I'm building my own script". Quedarse tampoco le convenía: el plan por defecto
da más error que repetir la semana anterior (tabla de abajo).

**Papel propuesto para el servidor:** dar deprisa un primer modelo bueno con su código, y animar
al agente a mejorarlo sobre las mismas fechas. No intentar ser la herramienta completa.

## Las medidas

MAE en MW, 26 bloques de 14 días, entrenando en cada uno con toda la historia anterior. Repetido
el 2026-12-27 sobre `3355796` con skforecast 0.28.0, pandas 3.1.2 y LightGBM 4.7.0:

| Plan | Media | Mediana |
|:--|--:|--:|
| Repetir el día (la referencia de `compare`) | 525 | |
| Repetir la semana | 364 | |
| Por defecto, `use_exog: false` | 373 | 272 |
| Lo mismo, con `month` | 460 | 264 |
| Solo lags semanales (336 y 672) y media de una semana | 311 | 234 |
| Lags semanales y `month` | 303 | 229 |
| Con temperatura y festivos observados, que no se conocerán | 327 | 210 |

Con la validación por defecto de `create_cv` (24 bloques, sin volver a entrenar), `backtest`
anuncia **226 con las exógenas y 313 sin ellas**, y no avisa de la diferencia.

Lags semanales en otras series, 12 bloques, sin exógenas:

| Serie y horizonte | Repetir el día | Repetir la semana | Por defecto | Lags semanales |
|:--|--:|--:|--:|--:|
| Demanda de Victoria, 1 h, 14 días | 394 | 248 | 251 | **204** |
| Demanda de Victoria, 1 h, 1 día | 306 | 324 | **166** | 184 |
| Bicis, 1 h, 14 días | 90,6 | 63,2 | **57,8** | 58,7 |
| Bicis, 1 h, 7 días | 94,7 | 75,7 | 63,5 | **62,1** |
| Bicis, 1 h, 1 día | **45,7** | 96,0 | 58,5 | 69,4 |
| ETTm1 OT, 15 min, 7 días | 2,97 | 2,80 | 3,38 | **2,36** |
| ETTm1 HUFL, 15 min, 7 días | 4,03 | 4,64 | 4,62 | **3,88** |
| Demanda de España, 1 h, 14 días (medida el 2026-12-23) | 2366 | 1501 | **1269** | 1340 |

Contando la demanda de Victoria cada 30 minutos (tabla anterior), hay 7 casos con un horizonte
de una semana o más: los lags semanales ganan al plan por defecto en 5. Con un horizonte de un
día pierden en los dos casos. Valen como **candidato de `compare`, no como regla**.

```bash
python dev/agents_study/bench.py checks    # month, estacionalidad y aviso: menos de 1 minuto
python dev/agents_study/bench.py victoria  # la primera tabla
python dev/agents_study/bench.py others    # la segunda
```

## Qué hacer, en orden

### 1. Avisar de que el backtest usa los valores observados

- **Qué pasa**: con exógenas en el plan, `backtest` y `compare` miden cada bloque con sus valores
  reales. Si no se van a conocer al predecir, el error anunciado es demasiado bueno.
- **Lo que ya hay**: `FutureExogNotice` (`_exog_notices` en `skforecast_ai/mcp/server.py`), en
  `plan`, `refine_plan` y, desde la 0.6.0, en `compare`. Dice qué necesita `forecast`, no que el
  error sea optimista. `backtest` no lleva ese aviso y la API de Python tampoco avisa.
- **Cambio**: en `backtest` y `compare`, un aviso en forma de condición, porque a veces sí se
  conocen (festivos, precios): "el error se ha medido con los valores reales de estas columnas;
  solo vale si se conocerán al predecir". Decidir si va también en la API de Python y la CLI.
- **Hallazgo relacionado**: H11 del check de la 0.4.0 (dar el error del plan con exógenas para el
  forecast del plan sin ellas).

### 2. Que el servidor deje seguir al agente

1. **Separar tres casos** en la regla 5 de `INSTRUCTIONS`, `FUTURE_EXOG_HINT`,
   `FutureExogNotice`, `EXOG_FILE_HINT` y el `SKILL.md`:
   - lo que sale de la fecha (festivos, fin de semana) se puede escribir, y se dice;
   - lo desconocido (temperatura) se deja fuera, o se estima con el pasado y se mide también
     estimado;
   - lo inventado sigue prohibido.
2. **Cerrar con una invitación**: "este es el primer candidato: llama a `get_code` y mejóralo
   sobre las mismas fechas", en lugar de "Hand the script as it is".
3. **Decir qué hacer si nadie contesta**: seguir con la opción prudente y contarlo.
4. **Chronos-3 en el lanzador**: `skforecast-ai-mcp` instala `skforecast-ai[mcp]`, sin el extra
   `foundation`, así que `compare` deja fuera a Chronos-3. En la demanda ganaba con mucho: 206
   frente a 313, en su propio `compare`. Pesa más que cualquier ajuste de lags. La guía ya
   explica `uvx --with`, pero con el plugin no se puede usar. **Decisión de Javier**: incluirlo
   trae PyTorch y una descarga mucho mayor; la alternativa es que el aviso diga cómo añadirlo.

   Medido para el artículo py84 (bicis por horas, 147 bloques de 36 horas, MAE): Chronos-3 small
   sin exógenas da 39,0 y su banda del 80 % contiene el 85 %; el ganador de `compare`, LightGBM
   con el tiempo observado, da 50,9 y contiene el 62,5 %. Los datos son públicos, de 2011 y 2012,
   y Chronos-3 puede haberlos visto al entrenarse. El aviso actual propone
   `pip install skforecast-ai[foundation]`, que con el plugin no sirve.

**Riesgo**: relajar la regla 5 puede traer valores inventados. El escenario `exog_no_future` de
`tools/mcp/scenarios.py` da por bueno que el agente pregunte o use `use_exog: false`, y supone un
usuario que contesta: hay que repetirlo, y añadir uno en el que nadie contesta. Hay un
precedente medido: en el check de la 0.4.0, haiku escribió valores futuros en 4 de 6 sesiones, y
en 0 de 6 después de endurecer estos textos (fila `0.4.0-fix1-haiku` del registro de
`tools/mcp/README.md`). Repetirlo también con haiku.

### 3. El motor con datos de menos de una hora y horizontes largos

En este orden: arreglar `month` antes que los lags empeora la media (de 373 a 460).

1. **Referencia semanal** junto a la diaria. `select_baseline_seasonal_period`
   (`recommendation/baseline.py`) repite el día en datos de menos de un día, y `compare` anuncia
   que gana a esa referencia aunque pierda contra repetir la semana. Hacen falta las dos: en
   algunas series gana la diaria. En las medidas del artículo py84 (bicis por horas, 147 bloques
   de 36 horas, MAE), repetir el día da 93,0 y repetir la semana, 64,7.
2. **Candidato con lags semanales** en `compare` cuando el horizonte es de una semana o más. Con
   datos de 15 y 30 minutos la semana hoy no existe: `_seasonal_cycles`
   (`recommendation/autoregressive.py`) devuelve solo los dos ciclos más cortos (`seasons[:2]`:
   hora y día). Añadir la semana a los lags por defecto no basta (371): hay que quitar los
   cortos.
3. **`month` con frecuencias múltiples**. `select_calendar_features`
   (`recommendation/calendar.py`) compara el número de filas con `OBS_PER_YEAR` sin el
   multiplicador: `30min` pide 60 años de datos. Con tres años, `h` y `min` lo reciben; `15min`,
   `30min` y `2h` no. Dividir por el multiplicador.

Aplazado: calendario en hora local. Ahorra unos 13 MW en una serie y pide un argumento nuevo.

### 4. Decir cuándo usar las skills y cuándo este servidor

skforecast ya lo dice en su README, `llms.txt`, la guía de IA y la página de skforecast-ai. Falta
aquí, en el README y en `docs/user-guides/mcp-server.md`:

- **Quieres código de forecasting en tu proyecto, o el forecast depende de una variable cuyo
  futuro no conoces**: las
  [skills de skforecast](https://skforecast.org/latest/quick-start/ai-assisted-forecasting.html#install-skforecast-context-in-your-agent).
- **Quieres el forecast de un CSV sin escribir código**: el servidor MCP.

Revisar esta regla si se hace el punto 2, que mejora justo el segundo caso.

## Filas del roadmap

| Punto | Fila |
|:--|:--|
| 1 | MCP-observed-exog-notice |
| 2.1 a 2.3 | MCP-agent-continues |
| 2.4 | MCP-launcher-foundation |
| 3.1 | REC-weekly-baseline |
| 3.2 | REC-weekly-candidate |
| 3.3 | BUG-calendar-month-multiple |
| 4 | DOCS-skills-or-mcp |

`FEAT-foundation-past-only-exog` puede seguir en P4: dar la temperatura pasada a Chronos-3 no
bajaba su error en la demanda.

## Cómo saber si funciona

- **Puntos 1 y 2** (textos): `tools/mcp/check_mcp_agent.py`, como antes de una versión, con
  `exog_no_future` y el escenario nuevo. Objetivo fijado en el estudio: ninguna de 3 sesiones
  anuncia el error de las exógenas observadas como el suyo, y al menos 2 de 3 pasan de `profile`
  a `get_code`.
- **Punto 3** (motor): `dev/agents_study/bench.py`. Mejora media del 3 % o más, y ningún
  problema empeora más de un 5 %.
- Fijar el objetivo antes de lanzar y no cambiarlo después: con 3 sesiones solo se ven
  diferencias grandes.

## Lo que no se sabe

- Si los cambios de texto retendrán al agente: no se ha probado ninguno.
- Todo sale de 2 sesiones con el servidor, un solo modelo y la versión 0.6.0.
- No se midió el motor con varias series ni con datos diarios.
- La demanda de Victoria tiene pocos bloques muy malos (la ola de calor de enero de 2014) que
  mueven la media: mirar también la mediana.

## Evidencia

- Informe completo, con lo que dice y calla cada herramienta. En el repositorio skforecast:
  `git show 7d82b85b4:dev/agents_best_error/analisis/05_por_que_dejo_el_mcp.md`. Donde se
  contradiga con este documento, vale este.
- Resumen del estudio: `dev/roadmap_detalle/STUDY-agents-best-error.md`, en skforecast.
- Sesiones y scripts originales, solo en el Mac de Javier:
  `~/code/agents_study_2026-12/` (las sesiones con el MCP, en `runs/pilot` y `runs/pilot2`; los
  scripts, en `local/an/mcp`). Se puede borrar cuando se cierre este trabajo.
