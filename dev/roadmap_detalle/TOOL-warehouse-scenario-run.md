# TOOL-warehouse-scenario-run

Detalle de la fila TOOL-warehouse-scenario-run de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 1).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- El escenario está escrito y probado solo con `--dry-run`.
- **Falta** lanzarlo tres veces: con sonnet, con haiku y sin el skill. Gasta cuota de la suscripción, así que lo lanza Javier. Cómo se lanza, en `tools/mcp/README.md`.
- Va antes de la próxima publicación porque las instrucciones del servidor y el `SKILL.md` ya han cambiado (MCP-warehouse-export, sección 12).

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Ejecutar el escenario `warehouse_export` del check con agentes (datos en una base de datos SQLite, 2 turnos), con sonnet, con haiku y sin el skill. Comprueba lo que MCP-warehouse-export solo supone: que el agente no se niega, pide permiso, y exporta sin pasar las filas por su contexto

**Prioridad**: P3

**Esfuerzo**: XS

**Estado**: Escrito el 2026-12-22 y probado solo con `--dry-run`. Gasta cuota de la suscripción: lo lanza Javier. Antes de la próxima publicación, porque cambian las instrucciones del servidor y el SKILL.md

**Detalle**: `tools/mcp/README.md`
