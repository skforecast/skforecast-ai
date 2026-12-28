# BUG-macos-libomp

Detalle de la fila BUG-macos-libomp de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 4).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- **Qué pasa**: en un Mac sin Homebrew, LightGBM no encuentra libomp, la librería de OpenMP
  que necesita para cargarse. El servidor MCP arranca, y `profile`, `plan` y `create_cv`
  funcionan, pero `backtest` falla y en `compare` fallan los dos candidatos con LightGBM.
- **Arreglo probado a mano, sin implementar**: arrancar el servidor con `DYLD_LIBRARY_PATH`
  apuntando a `sklearn/.dylibs`, donde scikit-learn trae su propia copia de libomp. Evita
  también el choque de LightGBM con PyTorch.
- **Falta**:
  1. Que el lanzador (`packages/skforecast-ai-mcp/skforecast_ai_mcp/__init__.py`) se relance a
     sí mismo con la variable, solo en macOS, porque macOS la lee al arrancar el proceso. Sin
     probar. macOS borra las variables `DYLD_*` al pasar por `/bin/sh` o `/usr/bin/env`. El
     relanzamiento va antes de importar `skforecast_ai.cli`, que hoy es lo primero que hace el
     lanzador: después, esa importación se pagaría dos veces.
  2. Decidir si se cubren también `skforecast-ai mcp`, la CLI y la API de Python, o solo el
     lanzador. El lanzador solo lo usan el plugin y la galería de VS Code: las configuraciones
     manuales de la guía (Claude Code, Cursor, VS Code, Codex y Claude Desktop) ejecutan
     `skforecast-ai mcp`. Propuesta, por valorar: cubrir al menos los dos; el esfuerzo S puede
     quedarse corto.
  3. Para los scripts que el usuario ejecute con su propio Python, que el arreglo no cubre:
     una nota en la guía con `brew install libomp`, y un `hint` en el error de `backtest`.
  4. Una prueba que detecte el fallo aunque la máquina tenga Homebrew.
  5. Comprobar XGBoost sin Homebrew. La versión 3.3.0 de PyPI también busca libomp solo en
     `/opt/homebrew/opt/libomp/lib` (leído en la librería instalada, sin ejecutarla así).
     skforecast-ai no la instala, pero admite `XGBRegressor`.
- **Prioridad**: P1 por decisión de Javier (2026-12-27), como excepción a la escala. El fallo es
  visible (`backtest` da error, y `compare` dice cuántas configuraciones fallaron), así que por
  la escala sería P2.
- **A quién bloquea**: al artículo py84
  ([cienciadedatos_raw#217](https://github.com/JoaquinAmatRodrigo/cienciadedatos_raw/pull/217)),
  escrito para gente que no programa.

## Causa

El paquete de LightGBM para macOS no trae libomp: lo busca en `/opt/homebrew/opt/libomp/lib` y
en `/opt/local/lib/libomp`, y su documentación pide `brew install libomp`. En un equipo de
desarrollo no se ve, porque Homebrew suele estar instalado.

Es la misma librería que en el choque de LightGBM con PyTorch, pero al revés: allí se cargan
varias copias de libomp en el proceso, y aquí LightGBM no encuentra ninguna.

## Medidas (2026-12-27)

**Condiciones**: `uvx skforecast-ai-mcp==0.6.0` con la caché de uv vacía y el Python de uv, y
`sandbox-exec` impidiendo leer `/opt/homebrew`, `/usr/local/opt` y `/opt/local`. Datos: bicis por
horas, con un horizonte de 36.

| Herramienta | Sin Homebrew | Sin Homebrew y con `DYLD_LIBRARY_PATH` |
|:--|:--|:--|
| `profile`, `plan`, `create_cv` | Funcionan | |
| `backtest` | `execution_failed`: "The generated script failed with OSError", con el `hint` vacío | Funciona |
| `compare` | Fallan los dos LightGBM y gana la referencia (repetir el día) | Funciona: LightGBM, 51,2; referencia, 93,0 |

**LightGBM 4.7.0 y PyTorch 2.16.0 en el mismo proceso**, en un script aparte:

- Con Homebrew y sin la variable, el proceso se cierra (código 139) o se queda colgado.
- Con la variable funcionan los cuatro casos: con y sin Homebrew, importando primero uno u otro.
