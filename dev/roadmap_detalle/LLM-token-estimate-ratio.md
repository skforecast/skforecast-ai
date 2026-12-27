# LLM-token-estimate-ratio

Detalle de la fila LLM-token-estimate-ratio de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- La estimación (cuatro caracteres por token) da 0,63 de los tokens que cuenta `claude-sonnet-5-5`, y 0,64 en la medida del 2026-12-17.
- El techo de los skills es hoy de 28.000 tokens estimados (D45); el texto de abajo se escribió con el de 25.000.
- **Falta** medir si la razón es la misma en los skills que en el contexto, y con otro modelo, antes de cambiar nada.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La estimación de tokens de `llm/skills.py` (cuatro caracteres por token) se queda en 0,63 de lo que cuenta `claude-sonnet-5-5`: 2,31 millones estimados frente a 3,70 contados en las 216 llamadas. El techo de 25.000 tokens de skills (D45) y el presupuesto de contexto son, con ese modelo, unos 40.000 reales. Medir si la razón es la misma en los skills (Markdown y código) que en el contexto antes de tocar nada

**Prioridad**: P4

**Esfuerzo**: S

**Estado**: Medido en REL-paid-check y otra vez en REL-paid-check-final (3,04 millones estimados frente a 4,78 contados, 0,64), con un solo modelo
