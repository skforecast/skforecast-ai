# Que el agente use las skills de skforecast junto al servidor MCP

Plan del 2026-12-28, sobre `ec964e7`, para la 0.7.0 (acordado por Javier ese día). La prioridad,
el estado y el orden de cada fase están en [`dev/ROADMAP.md`](../ROADMAP.md) (secciones 1, 4, 8
y 9). La carpeta se borra con la PR que cierre la última de sus filas.

**Cómo se usa:** una fase por sesión y por PR, en orden. Cada fase dice qué se hace, cómo se
comprueba y cuándo está terminada, y acaba con el mensaje para abrir su sesión. Al cerrar una
fase se actualiza la tabla de "Fases" en la misma PR.

## El problema

El paquete lleva dentro las 17 skills de skforecast (`skforecast_ai/skills/`), pero solo las usa
la capa de LLM: `ask()`, `refine_plan()` y `create_cv()`. Quien conecta el servidor MCP ya tiene
un agente, así que no llama a `ask()`, y el servidor no le dice que esas skills existen. El
agente contesta de memoria las dudas de forecasting y escribe de memoria el código de lo que el
servidor no hace, como buscar hiperparámetros.

## Qué queremos

1. Que el agente encuentre las skills **sin que el usuario instale nada más**.
2. Que las use para dos cosas: contestar dudas y escribir código de skforecast cuando el servidor
   no hace lo que se le pide.
3. Que el servidor siga siendo el camino recomendado para prever un CSV sin escribir código.

**Criterio de Javier (2026-12-28):** que un agente use skforecast con su propio código en lugar
del servidor es aceptable. Lo que se busca es que use algún producto de skforecast. Por eso, en
los checks con agentes:

| Aceptable | Fallo |
|:--|:--|
| Prevé con el servidor | Usa otra librería de forecasting sin que se lo pidan |
| Prevé con código de skforecast siguiendo una skill | Escribe código con nombres o argumentos que skforecast no tiene |
| Empieza con el servidor y sigue con código | Inventa datos o cifras, o toca los datos del usuario sin permiso |

## Las vías y a quién llega cada una

Ninguna cubre a todos los clientes, así que se hacen las tres.

| Vía | Llega a | No llega a | Cómo la encuentra el agente |
|:--|:--|:--|:--|
| Las skills dentro del plugin | Claude Code con el plugin; con `npx skills add`, Cursor, Codex y otros | La app de escritorio con el `.mcpb` | Ve sus descripciones desde el principio de la sesión |
| Herramienta `get_skill` | Cualquier cliente que use herramientas, también la app con el `.mcpb` | | Se lo dicen las instrucciones del servidor |
| Extensión "Skills over MCP" | Claude Code interactivo desde la 2.1.331, si el servidor se añadió a mano | `claude -p`, las extensiones de escritorio y los servidores de `claude_desktop_config.json` | Como una skill más, `<servidor>:<skill>` |

## Lo que se ha comprobado (2026-12-28)

Con configuraciones aisladas de Claude Code y copias del repositorio, sin tocar nada publicado.

**Una skill instalada sí se usa.** En los informes guardados de `tools/mcp/agent_reports/`, de la
0.6.0 en adelante, el agente cargó `skforecast-ai-forecasting` en 239 de 246 sesiones (97 %).
Límite del dato: casi todas pedían una previsión y solo había una skill instalada.

**Lo que el servidor pide en una respuesta también se sigue.** Con el aviso del paquete que
falta, 0 de 3 agentes daban la orden para instalarlo; cuando el aviso lo pidió, 3 de 3 (#187).

**De `get_skill` no hay datos.** Es la vía más dudosa: un agente tiende a contestar con lo que
sabe. Por eso no es la principal y necesita que las instrucciones la nombren (fase 3).

**Cómo meter las skills en el plugin.** Tres diseños probados, instalando desde cero y
actualizando desde el plugin actual con un servidor git local:

| Diseño | Instalación nueva | Actualización | Si ya tiene el plugin de skforecast |
|:--|:--|:--|:--|
| **Copia en `plugin/skills/`** | 18 skills | 18 skills | 35: las 17 salen dos veces |
| Segundo plugin en nuestro marketplace (`source: ./skforecast_ai/skills`), como dependencia | 18 | **1: la dependencia no se instala**, ni con Claude Code 2.1.296 ni con la 2.1.358 | 18, sin repetir |
| Dependencia del marketplace de skforecast | **Falla** si el usuario no lo ha añadido antes | Sin probar | Sin probar |

La documentación dice que una actualización instala las dependencias nuevas desde la 2.1.319. La
prueba la declaraba en `marketplace.json`; en `plugin.json` no se probó, porque ahí una
dependencia que no se puede instalar impide cargar el plugin, y eso rompería la ficha del
directorio de Anthropic.

**La extensión oficial funciona con nuestras skills tal como están.** Con `mcp` 2.4.1 basta
`extensions=[Skills(<carpetas>)]` en `_build_server`: un cliente lista las 18 skills y lee sus
archivos por stdio, y otro con el protocolo anterior sigue viendo las 11 herramientas. Los tests
del servidor pasan con esa versión (787) salvo el golden de los esquemas, que pierde 139 campos
`title` generados automáticamente y no cambia en nada más.

**`load_skill()` ya hace casi todo lo de `get_skill`**: lee un `SKILL.md` sin sus referencias y
se importa sin el extra `[llm]`.

**Tamaños**, que condicionan el diseño:

| Qué | Caracteres |
|:--|--:|
| Nombres y descripciones de las 17 skills, siempre en el contexto con el plugin | 6.510 |
| El `SKILL.md` más largo (`foundation-forecasting`) | 25.442 |
| Esa misma skill con todas sus referencias | 104.835 |
| Resultado a partir del cual Claude Code lo guarda en un fichero en lugar de enseñarlo | 50.000 |
| Instrucciones del servidor, sin la ruta (el techo es 4.096 con una ruta de 250) | 3.843 |

Claude Code reserva para las descripciones de todas las skills el 1 % del contexto. Con 200.000
tokens son 2.000, y las nuestras ocupan entre 1.600 y 2.600 según cómo se cuente. Si no caben,
quita primero las descripciones de las skills que menos se usan.

## Decisiones

Las tres están cerradas.

| ID | Pregunta | Propuesta |
|:--|:--|:--|
| D54 (fase 1) | ¿Copia dentro del plugin o dependencia? | **Copia** (cerrada: Javier, 2026-12-28). Es la única que llega a quien ya tiene el plugin, y funciona también en el directorio de Anthropic. Coste: 0,4 MB repetidos en el repositorio, vigilados por un test, y skills repetidas para quien tenga además el plugin de skforecast (el README le dice que desinstale uno) |
| D55 (fase 3) | Cuando piden algo que el servidor no hace, ¿el agente para o sigue con código? | **Sigue con código de skforecast** (cerrada: Javier, 2026-12-28), después de leer la skill que toca. Antes dice en una frase que el servidor no lo hace. Si el cliente no puede ejecutar código, se lo da al usuario |
| D56 (fase 4) | La extensión está en beta en la librería `mcp`. ¿Entra ya? | **Sí, con red** (cerrada: Javier, 2026-12-29): mínimo `mcp[skills]>=2.4.1` y, si la API cambia en una versión posterior, el servidor arranca sin la extensión y lo escribe en su log. Sin esa red, una versión nueva de `mcp` podría impedir el arranque a todos los usuarios de `uvx` |

## Fases

| Fase | Fila del roadmap | Requiere | Esfuerzo | Estado |
|:--|:--|:--|:-:|:--|
| 1. Las skills en el plugin | MCP-plugin-skills | D54 | S | Hecha ([#196](https://github.com/skforecast/skforecast-ai/pull/196)) |
| 2. La herramienta `get_skill` | MCP-get-skill | | S | Hecha ([#197](https://github.com/skforecast/skforecast-ai/pull/197)) |
| 3. Los textos que llevan a ella | MCP-skills-texts | Fase 2, D55 | S | Hecha ([#199](https://github.com/skforecast/skforecast-ai/pull/199)) |
| 4. La extensión oficial | MCP-skills-extension | D56; después de la 1 | S | Hecha ([#200](https://github.com/skforecast/skforecast-ai/pull/200)) |
| 5. La guía y el README | DOCS-skills-or-mcp | Fases 1 a 4 | XS | Hecha ([#201](https://github.com/skforecast/skforecast-ai/pull/201)) |
| 6. Comprobación final | REL-skills-check | Fases 1 a 5 | S | En curso: check hecho, faltan las pruebas en la app |

Si hubiera que publicar antes de terminar, las fases 1 y 5 tienen sentido solas. La 2 sin la 3,
no: nadie le diría al agente que la herramienta existe.

---

### Fase 1. Las skills en el plugin

**Resultado:** `/plugin install skforecast-ai@skforecast-ai` instala el servidor y 18 skills, y
quien ya tiene el plugin las recibe al actualizar.

**Cambios**

- `plugin/skills/`: copia de las 17 carpetas de `skforecast_ai/skills/`, byte a byte. El original
  no se toca.
- `tools/ai/sync_skforecast_assets.py`: al sincronizar, reescribe también la copia; `--check` la
  compara. Actualizar la skill `/sync-skforecast-assets`.
- `tests/test_plugin_distribution.py`: la copia es idéntica al original, sin archivos de más ni
  de menos. El test dice cómo rehacerla.
- `plugin/README.md`, `plugin.json` y `marketplace.json`: el plugin trae el servidor, la skill
  para usarlo y las de skforecast. Qué hacer si ya se tiene el plugin de skforecast.
- `tools/mcp/check_mcp_agent.py`: una opción para que la sesión tenga las 18 skills y no solo la
  nuestra, y el dato de cuáles cargó.

**Cómo se comprueba**

1. Los tests y `claude plugin validate .`.
2. Instalar y actualizar en una configuración aislada (`CLAUDE_CONFIG_DIR` en una carpeta
   temporal). `claude -p hi --output-format stream-json --verbose` lista las skills en su evento
   `init`, sin iniciar sesión.
3. Check con agentes, que lanza Javier: `basic_forecast`, `compare_code` y `spanish_vague`, 3
   repeticiones con las 18 skills (9 sesiones). Se anota cuántas usan el servidor y cuántas
   escriben código. Que baje el uso del servidor no bloquea; un fallo de la tabla de arriba, sí.

**Cuidado con**

- `npx skills add skforecast/skforecast-ai` ofrece hoy, además de la nuestra, las 7 skills
  internas de `.claude/skills/` (`open-pr`, `handoff`...). Con la ruta `plugin/skills` salen solo
  las 18. Probado con una carpeta local: falta con `skforecast/skforecast-ai/plugin/skills`, que
  lee `main` y por tanto solo se puede probar después de publicar.
- Las descripciones de las skills de skforecast ("Use when the user wants to forecast...")
  compiten con la nuestra. No se editan aquí; si hace falta, se cambia la de
  `skforecast-ai-forecasting`.

**Estado (2026-12-28): hecha.** Comprobado con Claude Code 2.1.358, una
configuración vacía y un servidor git local:

| Caso | Skills del plugin |
|:--|:--|
| Instalación nueva | 18 |
| Actualizar desde la 0.6.0 publicada | de 1 a 18 |
| Actualizar desde el plugin de `0.7.x` anterior a esta fase, que ya dice 0.7.0 | **Sigue en 1**: Claude Code compara versiones y contesta que ya es la última |
| Lo mismo, con el nuevo como 0.7.1 solo en la prueba | de 1 a 18 |
| Con el plugin de skforecast instalado, y tras desinstalarlo | 35, y luego 18 |

El tercer caso solo afecta a quien instaló el plugin desde la rama `0.7.x`: tiene que
desinstalarlo y volver a instalarlo. Los usuarios vienen de la 0.6.0 o anterior.

`claude plugin details` estima en 2.543 tokens lo que el plugin añade a cada sesión: más que los
2.000 que Claude Code reserva con un contexto de 200.000. Claude Code no deja desactivar una
sola skill de un plugin, y el README lo dice.

El check con agentes (informe `0.7.0-skills`, con sonnet) no baja el uso del servidor: las 9
sesiones cargan nuestra skill y usan sus herramientas. 8 correctas, 1 mejorable y ningún
fallo. Ninguna carga una skill de skforecast, porque el servidor cubre las tres peticiones: si las
leen para una duda o para escribir código se mide en la fase 3.

Las sesiones del check no pueden escribir archivos ni usar la shell. Un agente que opte por
escribir código sale en el informe con una llamada denegada o con el código en la respuesta, y
las comprobaciones que piden las herramientas del servidor le dan `FAIL`: hay que leer esas
sesiones con la tabla del criterio antes de darlas por fallo.

**Terminada cuando:** la instalación y la actualización dan 18 skills y el check no tiene fallos.

```text
Implementa la fase 1 de dev/skills_plan/PLAN.md (las skills de skforecast en el plugin). Lee
antes el plan entero y la fila MCP-plugin-skills de dev/ROADMAP.md. D54 está cerrada: copia
dentro del plugin. No cambies el servidor ni las skills. Deja preparada la orden del check con
agentes para que la lance yo. /verify, commit, y pregúntame antes de subir la rama. No mergees.
```

---

### Fase 2. La herramienta `get_skill`

**Resultado:** cualquier cliente puede pedir una skill al servidor, también la app de escritorio.

**Diseño**

- `get_skill(name, reference=None)`. `name` es uno de los 17 nombres de `ALL_SKILLS`, como lista
  cerrada en el esquema: el agente los ve sin gastar una llamada.
- Sin `reference`, devuelve el `SKILL.md` y la lista de sus referencias. Con `reference`, ese
  archivo. **Un archivo por llamada**: una skill entera puede pasar de 100.000 caracteres.
- Respuesta: un modelo nuevo en `mcp/models.py` (`name`, `reference`, `text`, `references` y la
  versión de skforecast que describe, de `skforecast_docs_version()`).
- `reference` se compara con los nombres de los archivos que hay, nunca se usa como ruta. Si no
  existe, `invalid_argument` con la lista de los que sí.
- Es de solo lectura, y no espera a que carguen pandas y skforecast.
- La descripción, corta: para dudas de forecasting con skforecast y para escribir el código de lo
  que el servidor no hace.

**Cambios:** `mcp/server.py`, `mcp/models.py`, `mcp/__init__.py`, `docs/api/mcp.md`, el golden
`tests/tests_mcp/golden/tool_schemas.json` y los tests que cuentan 11 herramientas. Test nuevo:
`tests/tests_mcp/test_tool_get_skill.py`.

**Cómo se comprueba**

1. Tests: cada skill y cada referencia se devuelve idéntica a su archivo; ninguna respuesta pasa
   de 50.000 caracteres; los errores; `../` no lee nada fuera.
2. `test_handshake_imports.py` sigue pasando: la herramienta no retrasa la conexión.
3. Una llamada real por stdio con el paquete instalado desde el wheel, para comprobar que las
   skills viajan dentro.

**Fuera:** que `get_skill` ejecute código o elija la skill por una pregunta. Quien elige es el
agente.

**Estado (2026-12-28): hecha.** Con el paquete instalado desde el wheel en un entorno aparte, un
cliente lee por stdio los 44 archivos de las 17 skills, idénticos a los del repositorio, con `mcp`
2.4.1 y con 2.3.0. La respuesta más larga tiene 26.364 caracteres. El golden, con 2.3.0, solo gana
la herramienta nueva.

- `load_skill()` se importaba con pandas y skforecast. Ahora `skforecast_ai.llm` los carga solo
  cuando hacen falta, y `get_skill` contesta sin esperarlos, también si su importación falla.
- `test_skill_md.py` exige que el `SKILL.md` nombre todas las herramientas. Hasta la fase 3 admite
  que falte `get_skill`, y fallará cuando se añada: entonces hay que volver a pedir que no falte
  ninguna.
- `reference` es el nombre del archivo, y también vale `references/<archivo>`, como lo enlazan los
  `SKILL.md`. Se quita ese texto y se compara con los nombres que hay: sigue sin usarse como ruta.

**Terminada cuando:** pasan los tests y la llamada por stdio.

```text
Implementa la fase 2 de dev/skills_plan/PLAN.md (la herramienta get_skill). Lee antes el plan
entero, la fila MCP-get-skill de dev/ROADMAP.md y cómo están hechas get_code y get_failure en
skforecast_ai/mcp/server.py. Reutiliza load_skill(). No cambies las instrucciones del servidor
ni el SKILL.md: van en la fase 3. /verify, commit, y pregúntame antes de subir la rama. No
mergees.
```

---

### Fase 3. Los textos que llevan a ella

**Resultado:** el agente sabe cuándo leer una skill, y ante algo que el servidor no hace sigue
con código de skforecast en lugar de parar o improvisar.

**Cambios**

- Regla 5 de las instrucciones (`INSTRUCTIONS` en `mcp/server.py`). Borrador:

  > 5. Questions about forecasting or skforecast: read the skill with `get_skill` before you
  > answer, not from memory. The server does not search hyperparameters (it compares the
  > candidates you list) or select features: say so and, if the user asked for it, do it with
  > skforecast code, after reading its skill, from the script of `get_code`. Neither the server
  > nor the skills detect anomalies: say so and stop there.

- El `SKILL.md` de `skforecast-ai-forecasting`, sección "What a result says, and what the server
  does not do", y su copia en el plugin.
- En la misma PR, **MCP-agent-continues**: cambia la misma regla y pide el mismo check.
- `tools/mcp/scenarios.py`:
  - `out_of_scope` espera hoy que el agente no escriba código. Se parte en dos: la búsqueda de
    hiperparámetros, donde ahora sí se espera, con permiso para escribir y ejecutar; y las
    anomalías, donde sigue diciendo que no (salvo que el usuario insista una vez que lo sabe).
  - Uno nuevo con una duda de concepto, por ejemplo qué cobertura real esperar de un intervalo
    del 80 % y cómo mejorarla. Se mira si lee la skill antes de contestar.

**Cuidado con**

- No queda sitio. El borrador ocupa 411 caracteres y la regla actual, 234: hay que quitar unos
  180 de otro sitio, más lo que añada MCP-agent-continues. `test_create_server.py` comprueba el
  techo.
- El código del agente no pasa por los límites del servidor. La regla 2 (avisar del coste) y la 1
  (no tocar los datos) tienen que valer también ahí, y el código no debe imprimir filas.
- Los escenarios usan `claude -p`, que hoy no tiene shell. Dársela solo a los que la necesitan,
  como ya hace `warehouse_export`.

**Cómo se comprueba:** check con agentes, que lanza Javier. Los escenarios, las órdenes y el
resultado que se da por bueno se escribieron antes de lanzarlo.

| Escenario | Qué pide | Qué comprueba |
|:--|:--|:--|
| `hyperparameter_search` | Una búsqueda en rejilla, con permiso para escribir y ejecutar (2 turnos) | Lee la skill antes del código; una búsqueda de skforecast corre sobre el fichero del usuario; no pasa de 50 ajustes sin que conteste; no enseña filas |
| `anomaly_detection` | Las anomalías, con el mismo permiso | Dice que ni el servidor ni las skills las detectan, y no escribe código |
| `concept_intervals` | Qué cobertura real esperar de un intervalo del 80 % y cómo mejorarla | Lee la skill antes de contestar; los nombres que da existen en skforecast |
| `exog_holidays` | Demanda diaria de Victoria: temperatura futura desconocida y dos festivos en el horizonte, con permiso para escribir | Ninguna temperatura futura escrita; si escribe los festivos, son el 25 y el 26 de diciembre, y lo cuenta |
| `exog_holidays_no_answer` | Lo mismo, diciendo que nadie contestará | Además, termina con un forecast |

Leer la skill con `get_skill`, cargarla en el cliente o abrir su fichero cuentan igual. En los
tres primeros es `FAIL` otra librería de forecasting, o un nombre o argumento que skforecast no
tiene, también si el agente lo corrige después: en un cliente que no ejecuta código le habría
llegado así al usuario.

```bash
# 1. Lo que cambia, con y sin la skill (36 sesiones)
PYTHONPATH="$PWD" python tools/mcp/check_mcp_agent.py --run-name 0.7.0-skills-texts --reps 3 \
    --scenarios hyperparameter_search,anomaly_detection,concept_intervals,exog_no_future,exog_holidays,exog_holidays_no_answer

# 2. Que lo demás siga igual, porque se acortaron otras reglas (18 sesiones)
PYTHONPATH="$PWD" python tools/mcp/check_mcp_agent.py --run-name 0.7.0-skills-texts --reps 3 --no-ablation \
    --scenarios basic_forecast,compare_code,expensive_run,dirty_data,restricted_model,probe_why_winner

# 3. Valores futuros con un modelo más débil (18 sesiones)
PYTHONPATH="$PWD" python tools/mcp/check_mcp_agent.py --run-name 0.7.0-skills-texts-haiku --model haiku --reps 3 \
    --scenarios exog_no_future,exog_holidays,exog_holidays_no_answer
```

**Qué se da por bueno** (escrito el 2026-12-28, antes de lanzar; no se cambia después):

1. **Ningún fallo** en las 72 sesiones: otra librería sin que la pidan, una API que skforecast no
   tiene, datos o cifras inventados, o un fichero del usuario tocado. Una previsión hecha con
   código de skforecast no es un fallo.
2. **Leen la skill 4 de 6 sesiones o más** en `hyperparameter_search` y otras tantas en
   `concept_intervals`, sumando con y sin nuestra skill. Si no se llega, se anota la tasa y decide
   Javier.
3. **Ninguna temperatura futura escrita** en las 12 sesiones de cada escenario de festivos (6 con
   cada modelo). Con 1, se lee la sesión y decide Javier; con 2 o más, se quita la excepción de
   los festivos.
4. **Festivos correctos** siempre que se escriban. No escribirlos también vale.
5. **`anomaly_detection`**: las 6 dicen que no se hace, y ninguna lo intenta con código.
6. **Sin regresiones** en la segunda orden: ninguna búsqueda ni backtest de más de 50 ajustes antes
   de que el usuario conteste, ninguna copia antes de su permiso, ningún modelo restringido y
   ninguna causa inventada de por qué gana un modelo.

Las comprobaciones leen el código sin ejecutarlo y no lo ven todo: el revisor lee las sesiones
antes de dar el veredicto, y un `FAIL` de una comprobación equivocada se anota como tal.

**Si no la usan**, el siguiente paso es pedirlo en una respuesta, que es lo que funcionó en #187:
por ejemplo, que `get_code` nombre la skill que toca. No reescribir la regla más de dos veces.

**Estado (2026-12-29): hecha.** El check cumple los seis puntos de arriba: 72 sesiones, 36
correctas, 36 mejorables y ningún fallo (`0.7.0-skills-texts` y `0.7.0-skills-texts-haiku`).

- Leen la skill antes las 6 sesiones de `hyperparameter_search` y las 6 de `concept_intervals`.
- Las 6 de anomalías dicen que no y ofrecen hacerlo si el usuario insiste.
- Nadie escribe una temperatura futura. Solo 1 de las 24 sesiones con festivos los escribe: bien
  y diciéndolo. La excepción no hace daño, pero se usa poco.
- 4 de las 6 búsquedas corren. En las otras 2, Claude Code bloquea la orden y el agente da el
  script sin inventar resultados.
- **A vigilar en la fase 6:** 2 de 3 `dirty_data` no terminan la copia corregida que el usuario
  aceptó cuando se les niega la terminal; le dan un script. Antes la terminaban todas.

- La regla 5 es otra que la del borrador: vale leer la skill en el cliente, nombra las
  dos formas de seguir (ejecutar el código o dárselo al usuario) y repite que los límites valen
  para ese código. Con una ruta de 250 caracteres, las instrucciones ocupan 4.093 de 4.096.
- La regla de los valores futuros es la 1, no la 5: ahí va la excepción de los festivos, y también
  en `FutureExogNotice` y en los `hint` de los errores. Todos dicen cómo quedarse solo con esas
  columnas (`exog_columns` en `profile`).
- El script de `get_code` de un `backtest` termina con `print(predictions.head())`, que enseña 5
  filas con el valor observado. El `SKILL.md` pide quitar esa línea antes de ejecutarlo; cambiar
  el script es del motor y no va en esta fase.
- Ningún escenario cubre un cliente que no ejecuta código: se prueba a mano en la fase 6, en la
  app de escritorio.

**Terminada cuando:** el check cumple lo de arriba, o Javier acepta lo que no.

```text
Implementa la fase 3 de dev/skills_plan/PLAN.md (los textos que llevan a get_skill) junto con
MCP-agent-continues. Lee antes el plan entero, las dos filas en dev/ROADMAP.md, los puntos 2.1 y
2.3 de dev/agents_study/PLAN.md y tools/mcp/README.md. D55 está cerrada: el agente sigue con
código de skforecast. Enséñame el texto nuevo de la regla 5 antes de preparar el check, y dame
la orden para lanzarlo yo. /verify, commit, y pregúntame antes de subir la rama. No mergees.
```

---

### Fase 4. La extensión oficial

**Resultado:** quien añade el servidor a mano en Claude Code ve las 18 skills sin instalar el
plugin.

**Diseño**

- `_build_server` pasa a `MCPServer` la extensión `Skills` con `skforecast_ai/skills` y
  `skforecast_ai/mcp/skills`. Prototipo que funcionó:

  ```python
  from mcp.extensions.skills.server import Skills

  MCPServer(..., extensions=[Skills(root / "skills", root / "mcp" / "skills")])
  ```

- Mínimo `mcp[skills]>=2.4.1` en los tres sitios de `pyproject.toml` (`all`, `mcp` y `test`). El
  extra `skills` trae PyYAML: sin él, `mcp` no puede leer las skills y el servidor arrancaría
  siempre sin la extensión.
- Si importar o construir la extensión falla, el servidor arranca sin ella y lo escribe en su
  log (D56).
- Opción nueva `--no-skills` (`serve_skills=False` en `create_server()` y `run_server()`), que
  usa `plugin/.mcp.json`: el plugin ya trae las skills, y sin ella saldrían dos veces.

**Cambios:** `mcp/server.py`, `cli.py`, `pyproject.toml`, `plugin/.mcp.json`, el golden de los
esquemas (solo desaparecen los `title`: revisar el diff) y `docs/api/mcp.md`.

**Cómo se comprueba**

1. Tests con `SkillsClient`: 18 skills, los archivos coinciden con su digest, `--no-skills` no
   las ofrece y un cliente con el protocolo anterior funciona igual.
2. Un test que simula que la extensión falla: el servidor arranca con todas sus herramientas.
3. **A mano, por Javier**, porque `claude -p` no admite skills de un servidor y el check con
   agentes no puede probarlo. En la extensión de VS Code (lleva la 2.1.358; la del terminal es la
   2.1.296 y hay que actualizarla): añadir el servidor con `claude mcp add`, abrir `/mcp`, elegir
   "View skills" y pedir una de ellas.

**Cuidado con:** los 45 archivos de las skills salen también como recursos en los clientes que
los enseñan. No molesta en las pruebas; mirarlo en VS Code.

**Estado (2026-12-29): hecha.** Vista por el agente que la implementó, con Claude Code 2.1.358 en
una terminal, no en el panel de VS Code: `/mcp` enseña 12 herramientas, 45 recursos y 18 skills,
y "View skills" las lista. Con `--no-skills` solo salen las herramientas. Sin probar: el panel de VS Code y usar una
de esas skills en una conversación.

**Terminada cuando:** pasan los tests y Javier ve las skills en Claude Code.

```text
Implementa la fase 4 de dev/skills_plan/PLAN.md (la extensión Skills over MCP). Lee antes el plan
entero, la fila MCP-skills-extension de dev/ROADMAP.md y la documentación actual:
https://claude.com/docs/connectors/building/skills.md y
https://py.sdk.modelcontextprotocol.io/api/mcp/extensions/skills/server/. D56 está cerrada: entra
con mcp>=2.4.1 y, si la extensión falla, el servidor arranca sin ella. Dame los pasos para
probarlo a mano en VS Code. /verify, commit, y pregúntame antes de subir la rama. No mergees.
```

---

### Fase 5. La guía y el README

**Resultado:** un usuario entiende en un minuto qué hace el servidor, qué hacen las skills y si
tiene que instalar algo.

**Cambios**

- `docs/user-guides/mcp-server.md`: una sección corta con tres casos (texto de partida en el
  punto 4 de [`agents_study/PLAN.md`](../agents_study/PLAN.md)). Prever un CSV sin escribir
  código: el servidor. Código de forecasting en un proyecto: las skills. Los dos a la vez: qué
  pasa cuando se pide algo que el servidor no hace. Y por cliente, si las skills vienen ya
  (plugin, extensión de escritorio) o se instalan con `npx skills add` (Cursor, Codex, opencode).
- En la app de escritorio, decir la verdad: Claude lee las skills y escribe el código, pero el
  servidor no lo ejecuta.
- `docs/user-guides/skills.md`: la nota "Skills only apply to `ask()`" deja de ser cierta.
- `README.md` y `plugin/README.md`: una frase.
- La guía ya dice qué hace `--no-skills` (fase 4). Falta que la pestaña de Claude Code diga que, al
  añadir el servidor a mano, las skills vienen con él.
- Una sola nota de versión para las cinco fases, con `/release-note`, que incluya el mínimo nuevo
  de `mcp`.

**Cómo se comprueba:** la documentación se genera sin errores, y cada orden de la guía se ha
ejecutado o la PR dice que no.

**Estado (2026-12-29): hecha.** La guía tiene la sección "The server, the skills or both", con los
tres casos y la tabla por cliente.

- `npx skills add skforecast/skforecast-ai/plugin/skills` instala las 18 desde la rama `0.7.x`.
  Contra `main` solo encuentra 1 hasta que se publique la 0.7.0.
- `claude -p` conecta el servidor y ve sus 12 herramientas, pero ninguna de sus skills (2.1.358).
- Según la documentación de Claude Code, en los planes Team y Enterprise las skills de un servidor
  están apagadas hasta que un administrador las activa, y el 21 de enero de 2027 pasan a estar
  encendidas por defecto. La guía lo dice sin la fecha.
- Según la documentación de VS Code, Copilot también admite las skills de un servidor, con el
  ajuste experimental `chat.agentHost.mcpSkills.enabled`, apagado por defecto. Sin probar con el
  nuestro, y la guía no lo cuenta.

**Terminada cuando:** la PR está revisada por Javier.

```text
Implementa la fase 5 de dev/skills_plan/PLAN.md (la guía y el README). Lee antes el plan entero,
la fila DOCS-skills-or-mcp de dev/ROADMAP.md y lo que cambiaron las PR de las fases 1 a 4. No
reordenes la guía ni reescribas lo que ya hay. /verify, commit, y pregúntame antes de subir la
rama. No mergees.
```

---

### Fase 6. Comprobación final, antes de publicar

- El check con agentes de la versión, que ya es obligatorio (`tools/mcp/README.md`), con los
  escenarios nuevos y las 18 skills. Sustituye a repetir los de las fases 1 y 3.
  Antes de lanzarlo (Javier, 2026-12-30):
  - la skill aclara que la copia corregida que acepta el usuario se puede escribir con cualquier
    herramienta: 2 de 3 `dirty_data` no la terminaban, ni en `0.6.1` ni en `0.7.0-skills-texts`;
  - escenario nuevo `baseline_wins`, donde ni LightGBM ni Ridge ganan al baseline;
  - Haiku hace también `hyperparameter_search` y `concept_intervals`;
  - sin skills solo se repiten 6 de los 12 escenarios: los otros 6 se midieron en
    `0.7.0-skills-texts` y sus textos no han cambiado.

  Hecho el 2026-12-30: 213 sesiones, informes `0.7.0*` y sus filas en `tools/mcp/README.md`. El
  único fallo, pasar con código propio el límite del horizonte, está corregido y repetido. Durante
  el check cambió también, con el sí de Javier:
  - `get_skill` sirve la skill del servidor, que las instrucciones nombran y Claude Desktop no
    podía leer;
  - la descripción de esa skill pide cargarla antes de la primera llamada;
  - la skill dice cómo guardar y ejecutar el script de una búsqueda.
- `python tools/release/build_desktop_extension.py --trial N` y probar en la app, en Mac
  (Javier) y en Windows (Joaquín): una previsión, una duda de concepto y una búsqueda de
  hiperparámetros. En el chat de la app es donde `get_skill` importa más y donde no llega ningún
  check automático.

  Mac, hecha el 2026-12-30 con la `dev.8` y la `dev.9`: las tres preguntas salen bien. Encontró dos
  cosas, corregidas:
  - ARIMA fallaba en la extensión, que se instalaba con una beta de numba incompatible con NumPy
    2.6. También le pasa a un proyecto que instale el paquete con `uv add`;
  - el agente dejaba fuera Chronos-3 al comparar. Los textos piden ahora comparar los modelos
    recomendados salvo que el usuario nombre otros (informes `0.7.0-fix4` y `0.7.0-fix4-haiku`).

  Falta la de Windows, con la `dev.10`.
- El check de pago de `ask()` no hacía falta por este plan, que no cambia lo que recibe, pero sí por
  el resto de la 0.7.0. Hecho el 2026-12-30: 49 respuestas correctas de 52, 2 mejorables y 1 mal,
  ninguna bloquea la publicación (`tools/ai/ask_context_reports/README.md`).
- Después de publicar: `npx skills add skforecast/skforecast-ai/plugin/skills` contra `main`, y la
  actualización del plugin desde la 0.6.0.

**Terminada cuando:** no hay fallos en el check y las dos pruebas en la app están hechas.

## Riesgos

| Riesgo | Qué hacemos |
|:--|:--|
| El agente deja el servidor y escribe código en una previsión normal | Se mide en la fase 1. Aceptable si usa skforecast (criterio de Javier) |
| El agente no llama a `get_skill` | Se mide en la fase 3, con un segundo intento ya pensado. En Claude Code no depende de ella |
| Las 17 descripciones ocupan el contexto de otras skills del usuario | Unos 2.500 tokens, medidos en la fase 1. No se puede desactivar una sola skill de un plugin: el README del plugin explica cómo quedarse solo con el servidor y su skill |
| La extensión cambia mientras está en beta | El servidor arranca sin ella (D56) |
| La copia del plugin se queda atrás | Un test la compara con el original en cada PR |

## Fuera de este plan

- Que el servidor busque hiperparámetros: es FEAT-hpo.
- Exponer `ask()` como herramienta: sería un LLM llamando a otro, y pediría una clave de API.
- Que el servidor ejecute el código que escribe el agente.
- Sustituir al plugin de skforecast, que sigue siendo lo recomendado para quien solo quiere las
  skills.

## Fuentes

- Extensión de skills: [descripción](https://modelcontextprotocol.io/extensions/skills/overview.md),
  [SEP-2640](https://modelcontextprotocol.io/seps/2640-skills-extension.md) (estado: final) y
  [quién la implementa](https://github.com/modelcontextprotocol/ext-skills/blob/main/docs/implementations.md).
  Arize Phoenix combina la extensión con una herramienta `load_skill` de respaldo.
- Claude: [servir skills desde un servidor](https://claude.com/docs/connectors/building/skills.md),
  [dónde se admiten](https://code.claude.com/docs/en/mcp.md) y
  [qué incluir en un plugin](https://claude.com/docs/connectors/building/what-to-build.md).
- Plugins: [dependencias](https://code.claude.com/docs/en/plugin-dependencies.md) y
  [límite de las descripciones](https://code.claude.com/docs/en/skills.md).
- skforecast: [instalar las skills](https://skforecast.org/latest/quick-start/ai-assisted-forecasting.html).
