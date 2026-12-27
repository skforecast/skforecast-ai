# TOOL-check-mcp-agent-tests

Detalle de la fila TOOL-check-mcp-agent-tests de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 6).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- El hook de permisos ya tiene sus tests (#167).
- **Faltan** los del runner: `write_targets`, `scenario_file_written` y los checks automáticos. Van en `tools/mcp/`, junto a `test_permission_hook.py`.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Tests unitarios de `tools/mcp/check_mcp_agent.py`: no tiene, y casi todos los defectos de sus dos revisiones estaban en sus heurísticas (redirecciones, fallos falsos, herramientas que se escapaban)

**Prioridad**: P3

**Esfuerzo**: M

**Estado**: No empezado. El hook de permisos ya tiene los suyos ([#167](https://github.com/skforecast/skforecast-ai/pull/167)); queda el runner: `write_targets`, `scenario_file_written` y los checks automáticos. Irían en `tools/mcp/`, junto a `test_permission_hook.py`
