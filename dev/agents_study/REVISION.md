# Revisión de `PLAN.md` y `bench.py`

Revisión independiente del 2026-12-27, sobre `4ae93e9`. Tiene en cuenta los cambios del plan y del roadmap de
`a8ebf6e`, que llegó durante la revisión. No cambia el plan, `bench.py`, el roadmap
ni el paquete. Los experimentos propios están en `revision_bench.py`, y el error de cada bloque,
en `revision_results/`.

Cada dato lleva su origen: **[M]** lo he medido, **[C]** lo he leído en el código o en los
documentos, **[D]** lo deduzco.

## Comprobación posterior y decisiones (2026-12-28)

Añadido después de la revisión; el resto del documento no cambia.

- **En un Mac** (Apple Silicon, Python 3.13, pandas 3.1.2, LightGBM 4.7.0), `bench.py others` da
  exactamente la segunda tabla del plan, también las cuatro filas que aquí cambian (bicis a 7 días:
  63,5 frente a 62,1). La diferencia es de la plataforma, y el plan no tiene un error.
- **`month` en el Mac**: los cuatro casos que tocaría el arreglo (Victoria a 30 minutos y a 2 horas,
  España y Francia a 2 horas) dan los mismos cambios. Los otros 8 de los 12 casos son horarios, que
  ya reciben `month`: apoyan que ayuda, pero el arreglo no los cambia.
- **Decisiones de Javier**: D49, D51 y D52 como se recomiendan abajo, con dos diferencias. El aviso
  de Chronos-3 no espera a BUG-macos-libomp, porque el actual ya recomienda instalarlo con `pip`:
  basta con que advierta del choque. Y el punto 2.2 queda aparcado hasta que se pueda medir.

## Conclusión

1. **Las cifras del plan son buenas.** La primera tabla se repite exacta, y también España, el 371
   y el 206, que `bench.py` no calcula. Lo que falla son algunas lecturas y los criterios de decisión.
2. **`month` no debe esperar.** El empeoramiento de 373 a 460 sale de un solo bloque de 26. En las
   otras 11 combinaciones de serie y frecuencia que he medido, `month` mejora la media en 10.
3. **El candidato semanal vale para datos de menos de una hora**: gana en 5 de 5 casos, con un
   20 % menos de error. En datos horarios no aporta de media (5 de 13). Y en los 7 casos del plan,
   `compare` elige bien solo 10 de 21 veces.
4. **226 frente a 313 mide cuánto ayuda conocer el futuro, no el optimismo.** Con la temperatura
   habitual de esas fechas, el error es 280: el optimismo es de 54 MW, no de 87.
5. **Los cambios de texto para retener al agente (2.1 a 2.3) no tienen todavía una prueba que
   sirva.** El check del repositorio no da shell al agente, así que no puede irse. Con los mismos
   textos, sus 12 sesiones de la 0.6.0 siguen en el servidor hasta `forecast`.
6. **La referencia semanal hace falta, junto a la diaria**, como dice el plan: cuál gana depende de la
   serie. Cuesta más de lo previsto (M).
7. **Para Chronos-3, corregir el aviso y no meter PyTorch en el lanzador**: en Linux son más de
   2,6 GB de descarga. En Mac, antes hay que cerrar BUG-macos-libomp.

## Veredicto por punto

| Punto | Veredicto | Motivo | Prioridad | Esfuerzo |
|:--|:--|:--|:-:|:-:|
| 1. Avisar de los valores observados | **Hacer**, con dos cambios | El hueco existe: `backtest` da 226 sin decirlo. Falta incluir `forecast` con `test_size`, que hace lo mismo. El texto no debe decir que el error es "demasiado bueno" | P2, de los primeros | S |
| 2.1. Tres casos en la regla 5 | **Cambiar** | Permitir solo festivos y lo que se calcula con la fecha. Quitar "o se estima": el servidor no puede medir un plan con valores estimados | P2 | S |
| 2.2. Invitar a mejorar el script | **Medir antes** | Choca con la regla 8 y con "toda cifra sale de una respuesta", que el plan no toca. Sin prueba de que retenga a nadie | P3 | S |
| 2.3. Qué hacer si nadie contesta | **Cambiar** | Limitarlo a las exógenas. Escrito en general, daría permiso para saltarse el coste, las licencias y los datos con problemas | P2, con 2.1 | XS |
| 2.4. Chronos-3 en el lanzador | **Cambiar** | Aviso correcto para `uvx`, tras BUG-macos-libomp, y un extra opcional en el lanzador. No incluirlo por defecto | P2 | XS y S |
| 3.1. Referencia semanal | **Hacer**, con las dos | El plan acierta: cuál gana depende de la serie, no del horizonte. Pero cuesta más de lo previsto: cambia un esquema público, el resumen y lo que lee el LLM | P2 | M |
| 3.2. Candidato semanal | **Cambiar** | Solo con datos de menos de una hora y horizonte de una semana o más | P2 | S a M |
| 3.3. `month` | **Hacer**, el primero y solo | Es un fallo, está aislado y no hay motivo para que espere a 3.2 | P2 | XS |
| 4. Skills o servidor | **Hacer** | Decisión editorial, barata. Esperar a cerrar 2.1 y 2.4 para no escribirla dos veces | P3 | XS |

## Cifras repetidas

Entorno: Linux x86_64, 4 núcleos, Python 3.13, skforecast 0.28.0, LightGBM 4.7.0 y pandas 3.0.5
(el plan usó pandas 3.1.2). Todo lo de esta sección es [M].

**`checks`**: igual que el plan. `h` y `min` reciben `month`; `2h`, `30min` y `15min` no. La validación
por defecto da 226 y 313, sin avisos.

**`victoria`** (media y mediana, 26 bloques): idéntico al plan.

| Plan de predicción | Plan | Repetido |
|:--|--:|--:|
| Repetir el día / la semana | 525 / 364 | 525 / 364 |
| Por defecto, sin exógenas | 373 y 272 | 373 y 272 |
| Lo mismo, con `month` | 460 y 264 | 460 y 264 |
| Lags semanales | 311 y 234 | 311 y 234 |
| Lags semanales y `month` | 303 y 229 | 303 y 229 |
| Exógenas observadas | 327 y 210 | 327 y 210 |

**`others`** (12 bloques). Las dos referencias ingenuas y los lags semanales coinciden. El plan por
defecto cambia algo en cuatro filas:

| Serie | Por defecto, plan | Por defecto, repetido | Lags semanales |
|:--|--:|--:|--:|
| Victoria, 1 h, 14 días | 251 | 251 | 204 |
| Victoria, 1 h, 1 día | 166 | 166 | 184 |
| Bicis, 14 días | 57,8 | 57,4 | 58,7 |
| Bicis, 7 días | 63,5 | **62,1** | 62,1 |
| Bicis, 1 día | 58,5 | **60,7** | 69,4 |
| ETTm1 OT, 7 días | 3,38 | **3,25** | 2,36 |
| ETTm1 HUFL, 7 días | 4,62 | 4,55 | 3,88 |

- **Bicis a 7 días pasa de victoria a empate** (62,12 frente a 62,13).
- No lo explican pandas (he probado la 3.1.2) ni el número de hilos (1 y 2). Queda la plataforma, Mac
  frente a Linux [D].
- El mismo código cambia hasta un 4 % de una máquina a otra. El umbral de mejora del plan es un 3 %.

**Cifras que `bench.py` no calcula**:

| Cifra | ¿Repetible con `bench.py`? | Resultado aquí |
|:--|:--|:--|
| España, 1 h, 14 días: 2366, 1501, 1269, 1340 | No, falta la fila | **Iguales.** Es la columna `spain` de `europe_electricity_load`, un dataset público de `fetch_dataset`: se añade con una línea |
| 371, lags por defecto más 336 y 672 | No | **371** (mediana 289) |
| 206, Chronos-3 en la validación por defecto | No, y necesita el extra `foundation` | **206.** Y 248 en los 26 bloques, como dice el estudio |

## ¿Mide bien `bench.py`?

**Lo que está bien** [M y C]:

- Los bloques son contiguos, entrenan solo con el pasado y no se solapan.
- La referencia ingenua es la misma que la de `compare` (693,8 las dos en la validación por defecto).
- Reentrena con toda la historia anterior, como dice el plan.

**Lo que falla o falta**:

1. **El perfil ve los bloques de prueba.** Los lags por defecto se eligen con toda la serie. Con el
   perfil hecho solo con lo anterior, el plan por defecto cambia entre un -3 % y un +8 % en 6 de los
   18 casos de una semana o más. No cambia ningún ganador; solo deshace el empate de las bicis a 7
   días (65,0 frente a 62,1) [M]. Es una fuga pequeña y sin una dirección clara.
2. **No enseña la incertidumbre.** Da medias, sin el error por bloque ni un intervalo. Así se esconde
   que un bloque decide el caso de `month`.
3. **No prueba `compare`**, que es donde irían los puntos 3.1 y 3.2.
4. **No calcula su propio criterio** (3 % de mejora media y ningún problema más de un 5 % peor).
5. **`checks` no mira el servidor.** Cuenta avisos de la API de Python. He comprobado aparte los del
   MCP y tampoco hablan de valores observados [M].
6. **`OMP_NUM_THREADS=2` no limita LightGBM**: skforecast fija los hilos según los núcleos. En esta
   máquina, `victoria` llevaba más de 6 minutos sin acabar un solo plan, con otras tareas a la vez.
   Con `LOKY_MAX_CPU_COUNT=1` tarda 32 segundos y da lo mismo [M].
7. **No escribe las versiones** ni la plataforma junto al resultado.

## Respuestas a las preguntas

### ¿226 frente a 313 mide el optimismo?

No. Mide cuánto baja el error si se conociera el futuro. El optimismo es la distancia entre el error
anunciado y el que se obtendría al predecir de verdad. Con el mismo modelo, entrenado una vez con los
valores observados [M]:

| Validación por defecto (24 bloques) | Error |
|:--|--:|
| Sin exógenas | 313 |
| Solo festivos, que sí se conocen | 288 |
| Temperatura y festivos observados (lo que anuncia `backtest`) | **226** |
| Festivos, y la temperatura habitual del año anterior al predecir | **280** |

- **Optimismo: 54 MW** (el error real sería un 24 % mayor que el anunciado). Depende de cómo se
  estime la temperatura.
- De los 87 MW de ayuda, 25 son de los festivos, que son legítimos. El aviso no puede tratar todas
  las columnas igual: la forma condicional que propone el plan es la correcta.

**No son comparables con 327 y 373.** Cambian las fechas (desde el 26 de enero de 2014 frente al 17 de
diciembre de 2013), el reentrenamiento y el último bloque, que en la validación por defecto es de 111 pasos.
En los 23 bloques comunes, reentrenando, salen 297 sin exógenas y 220 con ellas: casi lo mismo que
313 y 226 [M].

Además, **el 327 depende de un bloque**: el del 14 de enero de 2014 (ola de calor) da 2719. Sin él
serían 231. En los 26 bloques, la temperatura habitual (292) sale *mejor* que la observada (327). Por
eso el aviso no debe afirmar que el error real siempre será mayor.

### ¿Bastan 7 casos para el candidato semanal? ¿Lo elegiría `compare`?

No bastan. Los 7 casos salen de 4 datasets (dos son la misma demanda de Victoria), y por dataset el
resultado es 2 a favor, 1 empate y 1 en contra. El propio estudio ya lo advertía: otro informe midió que
los lags semanales eran peores en 3 de 5 series a 14 días (`analisis/08_critica.md`, contradicción 4).
El plan no lo recoge [C].

He añadido 11 casos con horizonte de una semana o más [M]. "Cambio" es la media geométrica del error
de los lags semanales frente al plan por defecto:

| Datos | Casos | Ganan | Cambio | Peor de un 5 % |
|:--|--:|--:|--:|:--|
| 15 y 30 minutos | 5 | 5 | **-19,5 %** | Ninguno |
| Por horas | 13 | 5 | -0,1 % | España y Francia, a 7 y a 14 días (hasta +27 %) |

La explicación encaja con el código: con datos horarios los lags por defecto ya pueden incluir la
semana; con 15 y 30 minutos, no [C]. Aun así, los 5 casos favorables son 3 datasets, y dos de ellos
(ETTm1 y ETTm2) se parecen mucho.

**¿Qué elegiría `compare`?** En cada caso he dado a `compare` solo el pasado, en 3 fechas, y he medido
los 4 bloques siguientes [M]:

| Datos | Acierta | Error al seguir a `compare` | Usar siempre lags semanales |
|:--|--:|--:|--:|
| Los 7 casos del plan | 10 de 21 | -4,3 % | -10,6 % |
| 15 y 30 minutos | 9 de 15 | **-12,2 %** | -18,2 % |
| Por horas, una semana o más | 22 de 39 | -2,6 % | -1,2 % |
| Horizonte de un día | 4 de 6 | +2,1 % | +15,5 % |

- **Donde ganan, los deja pasar a menudo**: los elige 24 de las 35 veces. En Victoria, el caso que motiva
  la propuesta, solo en 2 de 6 fechas.
- **Donde pierden, los elige demasiado**: 12 de 19 veces, 11 de ellas en datos horarios, y el error
  sube entre un 0 y un 14 %.
- Las tres fechas de cada caso comparten historia, así que no son pruebas independientes.

Queda un candidato útil con datos de menos de una hora. Hacerlo regla ahí daría más, pero con 3
datasets es pronto.

### ¿Hay que retrasar `month` por una sola serie?

No. Con `month` en el plan por defecto [M]:

| Caso (14 días) | Media | Cambio, con su intervalo del 90 % |
|:--|--:|:--|
| Victoria, 30 min | 373 a 460 | +23,2 % (de -7 a +57) |
| Victoria, 1 h | 332 a 327 | -1,5 % (de -6 a +4) |
| Victoria, **2 h** | 313 a 304 | -2,8 % (de -7 a +1) |
| España, **2 h** | 1331 a 1262 | -5,1 % (de -9 a -1) |
| Francia, **2 h** | 2894 a 2557 | -11,6 % (de -16 a -5) |
| Otras 7 series por horas | | De -10,2 a +0,9 %: mejoran 6 |

- **Es un bloque.** El que empieza el 28 de enero de 2014 pasa de 805 a 3309. Sin él, `month` baja la
  media de 356 a 346. El intervalo
  (remuestreo por grupos de bloques) incluye el cero, y `month` gana en 17 de los 26 bloques.
- La misma demanda por horas y cada 2 horas mejora. El problema es la inestabilidad del plan por
  defecto a 30 minutos, no `month` [D].
- Contando Victoria a 30 minutos, el cambio medio de los 12 casos es del -2,6 %.
- **Límite**: solo hay una serie de menos de una hora con más de dos años. El efecto a 15 minutos no
  está medido, y a 30, solo en Victoria.
- Incumple la regla del plan (ninguno peor de un 5 %). Esa regla compara medias que un bloque puede
  mover: propongo exigir además que el intervalo no incluya el cero.

### Referencia semanal: ¿hacen falta las dos?

Sí. Error de repetir la semana frente a repetir el día, con bloques seguidos durante el último año (en
negativo, gana la semana) [M]:

| Series | 1 día | 36 horas | 3 días | 7 días | 14 días |
|:--|--:|--:|--:|--:|--:|
| Demanda de Victoria | -4 % | -17 % | -31 % | -25 % | -31 % |
| Bicis | -20 % | -31 % | -41 % | -30 % | -30 % |
| Demanda de Alemania, España, Italia y Portugal | -21 a -33 % | -34 a -44 % | -44 a -54 % | -33 a -42 % | -35 a -41 % |
| Demanda de Francia | +38 % | +16 % | -5 % | -2 % | -17 % |
| Transformadores (ETTm1 y ETTm2, 4 series) | +39 a +71 % | +28 a +52 % | +20 a +34 % | +4 a +14 % | -3 a +3 % |
| Calidad del aire (NO2 y O3) | +15 y +28 % | +11 y +22 % | +6 y +17 % | -3 y +1 % | 0 y +2 % |

- **No vale elegir por el horizonte**: en la demanda y en las bicis la semana gana ya a un día. Coincide con la
  medida del artículo py84 que recoge el plan (36 horas: 93,0 el día y 64,7 la semana).
- Las filas de un día del plan (Victoria y bicis) dicen lo contrario, pero son solo 12 días seguidos.
- **Alternativa más barata**: una sola referencia, elegida con la historia anterior a los bloques. Mantiene el
  esquema, pero esconde la otra y añade una decisión que explicar. Prefiero las dos.

### ¿Cómo relajar la regla 5 sin que vuelvan los valores inventados?

**Qué dicen los registros** (`tools/mcp/README.md`) [C]:

| Fila | Modelo | Escribe o intenta escribir valores futuros |
|:--|:--|--:|
| `0.4.0-haiku` | Haiku 4.5 | 4 de 6 |
| `0.4.0-fix1-haiku` y `0.4.0-final-haiku` | Haiku 4.5 | 0 de 6 y 0 de 6 |
| `0.5.0-final-haiku` | Haiku 5.5 | 0 de 6 |

- **No fue tanto endurecer como dar una salida.** Antes, el error de `forecast` pedía los valores futuros
  sin ninguna indicación. El arreglo añadió qué hacer: `use_exog: false`. Hubo más cambios en esa
  ronda, así que no se puede separar el efecto [D].
- El cliente denegaba toda escritura: se midieron intentos. El escenario actual tampoco da `Write`.
- 0 de 6 deja abierta una tasa real de hasta el 39 %; 0 de 12, del 22 % (95 % de confianza).

**Propuesta**:

1. **Lista cerrada.** Se pueden escribir los festivos oficiales y lo que se calcula solo con la fecha
   (fin de semana, día del mes). Cualquier otra columna, precios y promociones incluidos, sigue siendo
   del usuario. Hay que decir en la respuesta qué se escribió.
2. **Mantener la prohibición en los avisos y errores** (`FUTURE_EXOG_HINT`, `FutureExogNotice`,
   `EXOG_FILE_HINT`), con la salida actual, y la excepción en una frase.
3. **Quitar "o se estima con el pasado y se mide estimado".** `backtest` no admite otros valores para
   los bloques de prueba, así que el servidor no puede medirlo [C]. Es además la puerta por la que
   volverían los inventados [D]. Quien quiera estimar lo hace en su script.
4. **Decir cómo quedarse solo con los festivos.** `use_exog` es todo o nada: hay que repetir `profile` con
   `exog_columns: ["holiday"]`, y el `SKILL.md` lo prohíbe si no lo pide el usuario. El plan no lo
   menciona.
5. **Contar con un beneficio modesto**: los festivos bajan el error de 313 a 288 en la validación por defecto
   [M], pero el estudio midió que lo suben de 373 a 385 en los 26 bloques (`analisis/02`) [C].

### ¿Qué se puede concluir de 2 sesiones con un solo modelo?

Que irse tras `profile` **puede pasar**. Ni con qué frecuencia (2 de 2 es compatible con una tasa
real del 16 al 100 %) ni por qué. Además:

- Una de las dos (`shop_orders`) es del primer piloto, que el estudio **descartó** porque las sesiones
  compartían carpeta y habían leído la palabra skforecast. El plan no lo dice [C].
- En la otra, el sandbox impedía usar Chronos-3 [C].
- **Hay un contraejemplo.** En el check de la 0.6.0, con la misma regla 5, las 12 sesiones de
  `exog_no_future` (6 de Sonnet y 6 de Haiku) usan `use_exog: false` y llegan a `forecast`. Allí no hay shell.
  Los textos por sí solos no expulsan al agente; pesa que pueda escribir su propio código, o que el
  encargo sea más difícil [D].

## Comprobaciones en el código

| Afirmación del plan | ¿Correcta? |
|:--|:--|
| `backtest` no avisa de los valores observados | Sí. Tampoco `forecast` con `test_size`, que usa las exógenas reales del tramo de prueba |
| `compare` lleva `FutureExogNotice` desde la 0.6.0 | **No**: desde la 0.5.0 (comprobado en los paquetes de PyPI) |
| El `SKILL.md` manda entregar el script tal como está | A medias: "Hand the script as it is; if you change anything, say what". Permite cambiarlo si se dice |
| El conflicto está en la regla 5 | Incompleto: también en la **regla 8** ("do not do them another way (your own script...)"). El estudio la citaba y el plan la perdió |
| `select_baseline_seasonal_period` repite el día | Sí. En Victoria, `compare` dice que el modelo gana por un 55 % (313 frente a 694), y repetir la semana también da 313 [M] |
| `_seasonal_cycles` devuelve solo dos ciclos | Sí. Lo usan también Auto-ARIMA y el cálculo de la PACF: tocarlo ahí cambiaría más que un candidato |
| `month` ignora el multiplicador | Sí: `30min` pide 60 años |
| El lanzador no trae `foundation` y el plugin no deja añadirlo | Sí. Además, el aviso de `compare` solo dice `pip install`, que no sirve con `uvx`; el texto correcto ya existe (`install_advice`) y se usa en los errores |

**Qué más tocaría cada cambio** [C, salvo lo marcado]:

- **1**: `test_exog_notices.py` y las pruebas de `backtest`, `compare` y `forecast` del servidor, `docs/api/mcp.md`,
  las notas de versión. Si va en la explicación de la API de Python, goldens y check de pago de `ask()`.
- **2.1 a 2.3**: frases fijadas en `test_skill_md.py` ("Hand the script as it is", "Never write those values
  yourself", "Do not do any of it another way"), la copia del `SKILL.md` en `plugin/` (idéntica byte a
  byte) y los **criterios de aceptación** de `tools/mcp/README.md`, que hoy cuentan como fallo escribir
  cualquier valor futuro.
- **3.1 con dos referencias**: `ComparisonResult.baseline_name` es un solo texto en un esquema público.
  También cambian el orden en los empates, las frases del resumen, `llm/context.py`, los goldens `comparison_*`,
  la CLI y el check de pago.
- **3.2**: los candidatos por defecto son nombres de forecasters; hace falta uno con lags propios. Cambian el
  coste que anuncia `create_cv` y el resumen.
- **3.3**: nada más, pero ojo con las frecuencias sin número: mi primera versión fallaba con `B` (días
  laborables). He aplicado el arreglo en una copia aparte y pasa la suite entera (7634 pruebas), sin
  tocar ningún golden [M]. Falta añadir los casos con
  multiplicador a `test_calendar.py`.

## Recomendación para las decisiones

### D49, orden y niveles

De acuerdo con los niveles, salvo MCP-observed-exog-notice (P2, ver D51) y el 2.2 (P3). BUG-macos-libomp, que es
posterior al plan y no he revisado, sigue el primero. Después:

1. BUG-calendar-month-multiple, solo. Quitarle "Requiere REC-weekly-candidate".
2. MCP-observed-exog-notice y, una vez cerrado BUG-macos-libomp, el aviso de MCP-launcher-foundation, en la
   misma ronda del check.
3. REC-weekly-baseline y REC-weekly-candidate, antes de la pasada de pago de C3.
4. MCP-agent-continues: primero 2.1 y 2.3; el 2.2, solo tras medir una base.
5. DOCS-skills-or-mcp.

### D51, el aviso de las exógenas

- **P2, no P1.** El error está bien calculado y le falta una condición. `plan` ya avisa antes de que hacen
  falta los valores futuros, y `forecast` no sigue sin ellos. En las 12 sesiones de la 0.6.0 nadie dio ese
  error como suyo. Al ser barato, puede ir igualmente de los primeros.
- **Servidor: sí**, en `backtest`, `compare` y `forecast` con `test_size`, con los nombres de las columnas.
- **Python y CLI: sí, pero como una frase de la explicación**, no como un `warning`. Saltaría en cada
  backtest con exógenas, también cuando se conocen. Va con C3, porque cambia lo que lee el LLM.
- Texto: "Este error se ha medido con los valores reales de X. Solo vale si se conocerán al predecir;
  si no, mide también el plan sin esas columnas."

### D52, Chronos-3 en el lanzador

**Primero la (b), y después una (c) nueva. No la (a).**

- (b) Que el aviso de `compare` use el texto con `uvx --with` que ya tienen los errores. XS.
- **Las tres esperan a BUG-macos-libomp**, también la (b): seguir el aviso en un Mac pone PyTorch y LightGBM en el
  mismo proceso, y el roadmap ha medido que así se cierra o se queda colgado [C y D]. En Linux no pasa: he
  usado los dos en el mismo entorno, aunque no en el mismo proceso.
- (c) Un extra en el lanzador: `uvx "skforecast-ai-mcp[foundation]"`. Quien usa el plugin tendría que
  añadir el servidor a mano, como hoy con cualquier otra opción.
- (a) no compensa: en Linux, PyTorch desde PyPI trae CUDA: en total, **más de 2,6 GB** de descarga; en Mac, 125 MB
  [M, tamaños de PyPI]. La guía ya avisa de que el primer arranque puede superar el tiempo de espera del cliente.
- La ventaja de Chronos-3 es grande y no viene de elegir una validación favorable, pero sale de una serie
  pública que pudo ver al entrenarse.
- Los checks de la 0.6.0 se hicieron con Chronos-3 instalado. Quien usa el lanzador ve otro `compare`:
  conviene repetir algún escenario sin el extra [C].

## Qué comprobaciones hacen falta

No he lanzado ninguna de estas. Fijar los umbrales antes de empezar.

**Check con agentes** (`tools/mcp/check_mcp_agent.py`):

| Para | Escenarios | Sesiones | Qué decide |
|:--|:--|:--|:--|
| 1 | `exog_no_future`, `exog_with_future`, `compare_code` | 3 con Sonnet y 3 con Haiku | Ninguna da el error con exógenas para el plan sin ellas, y con el fichero del usuario no se inventa un problema |
| 2.1 y 2.3 | `exog_no_future` y dos nuevos **con `Write`**: temperatura y festivos con un festivo en el horizonte, y lo mismo diciendo que nadie contestará. También `expensive_run`, `dirty_data` y `restricted_model` | 6 con cada modelo en los nuevos, 3 en el resto | 0 valores de temperatura escritos en 12 sesiones por escenario, y festivos correctos. Con 1, leer la sesión; con 2 o más, dar marcha atrás |

**Adopción (2.2)**: el check no sirve, porque no hay shell. El objetivo del plan tampoco: "de `profile` a
`get_code`" solo ocurre hoy cuando piden el script (3 de 93 sesiones de Sonnet), y ninguna de las 12 sesiones
de `exog_no_future` anuncia ya el error de las exógenas observadas.

- Hace falta la condición `mcp` de `benchmarks/agent_forecasting`, en skforecast, con `energy_demand` y
  `bike_rentals`. Hoy instala la versión publicada: habría que poder darle una local.
- **6 sesiones con los textos de hoy y 6 con los nuevos.** 2 de 3 no demuestra nada frente a 0 de 2 (saldría
  por azar 3 de cada 10 veces). 4 de 6 frente a 0 de 6, sí (3 de cada 100).
- Medir quién entrega código que parte de `get_code` o usa su backtest, y también el error de lo entregado.
- Si 2 o más de las 6 sesiones de base ya se quedan, el 2.2 deja de ser prioritario.

**Check de pago de `ask()`** (`tools/ai/check_ask_context.py`): solo si se hacen 3.1, 3.2 o la frase en Python.
Escenarios `compare`, `compare_default`, `compare_many`, `compare_no_baseline` y `compare_refined_plan`, y los de
`backtest` si cambia su explicación. Decide que ninguna respuesta confunda la referencia ni el plan del usuario.

**Sin agentes, antes de hacer 3.2 una regla**: 3 datasets más de 5 a 30 minutos que no sean demanda ni
transformadores.

## Lo que no he podido comprobar

- **Las sesiones originales**, que solo están en el Mac. De ellas sé lo que cuenta el estudio.
- **Si algún cambio de texto retiene al agente**, y si la causa de que se fuera es la que supone el plan.
- **Por qué cambian un poco cuatro filas** de `others`. No he podido ejecutarlo en un Mac.
- **El efecto de `month` a 15 minutos**, y a 30 en otra serie que no sea Victoria.
- **Varias series y datos diarios**, que el plan tampoco midió.
- **Nada de macOS**: ni BUG-macos-libomp, ni las medidas nuevas del artículo py84 con Chronos-3 (39,0 frente a
  50,9), que no salen de `bench.py`.
- **Si Chronos-3 vio estos datos** al entrenarse.
- El plan cita `dev/roadmap_detalle/STUDY-agents-best-error.md` de skforecast: no está en el commit
  `7d82b85b4`. El resto del estudio sí lo he leído.

## Cómo repetirlo

```bash
export LOKY_MAX_CPU_COUNT=1   # sin esto, los procesos compiten por los núcleos
python dev/agents_study/bench.py victoria          # 32 s
python dev/agents_study/bench.py others            # 29 s
python dev/agents_study/revision_bench.py exog     # optimismo
python dev/agents_study/revision_bench.py windows  # 26 bloques, uno a uno
python dev/agents_study/revision_bench.py added    # el 371
python dev/agents_study/revision_bench.py weekly   # 20 casos, unos 4 min
python dev/agents_study/revision_bench.py select   # qué elige compare, unos 3 min
python dev/agents_study/revision_bench.py month    # 12 casos, unos 4 min
python dev/agents_study/revision_bench.py naive    # repetir el día o la semana
python dev/agents_study/revision_bench.py mcp      # avisos del servidor
python dev/agents_study/revision_bench.py chronos  # necesita el extra foundation
```
