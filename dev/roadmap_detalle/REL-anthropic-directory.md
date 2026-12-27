# REL-anthropic-directory

Detalle de la fila REL-anthropic-directory de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 1).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- La ficha del directorio de Anthropic sirve la 0.4.2, que con skforecast 0.28.0 y pandas 3 se rompe (D41). Nuestro marketplace, el registro de MCP y PyPI sirven la última versión.
- **Falta** decidir entre las opciones A, B y C (D48, Joaquín). Solo la A cambia código, y solo en `plugin/`: no pide otra versión en PyPI.
- El texto completo del rechazo está en R06 "Lo que queda de la 0.5.0", punto 2 (`git show 82a3b99:dev/roadmap-0.6.0.md`).

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La ficha del directorio de plugins de Anthropic rechazó la 0.5.0 por dos bloqueos: solo admite servidores MCP locales de organizaciones verificadas, y una versión de PyPI no cuenta como fijación (pide un wheel en el plugin, git con el commit completo o un `uv.lock` con `uv run --locked`). Sigue en la 0.4.2, que con skforecast 0.28.0 y pandas 3 se rompe (D41). Opciones: (A) pedir la verificación y fijar con el `uv.lock`; (B) dejarla en la 0.4.2; (C) quitar el servidor del plugin del directorio (no recomendado)

**Cuándo**: Ya: la A tarda lo que tarde Anthropic

**Esfuerzo**: S

**Estado**: Decisión pendiente (Joaquín)

**Detalle**: R06 "Lo que queda de la 0.5.0", punto 2
