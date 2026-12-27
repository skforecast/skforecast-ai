# MCP-glama-tdqs-descriptions

Detalle de la fila MCP-glama-tdqs-descriptions de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 4).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- No empezado. Con la 0.6.0, el 2026-12-18: servidor A, 4,1; las 11 herramientas en A, con el mínimo en `get_code` (3,9). Techo estimado: 4,4.
- **Orden**: `get_code`, después `profile` y `create_cv`, y por último los parámetros. No se tocan los nombres (sección 11) ni se añaden herramientas.
- **Cómo se valida**: el check con agentes, porque las descripciones son lo que lee el modelo para elegir herramienta. Glama las ve con la versión siguiente.
- La fórmula de la nota es una deducción: reproduce las 12 notas.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: Subir la nota de Glama (TDQS) con las descripciones de las herramientas. La del servidor parece ser el 60 % de la media más el 40 % de la peor, y la de cada herramienta, propósito 25 %, cuándo usarla 20 %, comportamiento 20 %, parámetros 15 %, concisión 10 % y completitud 10 % (deducido: reproduce las 12 notas). Por orden: (1) `get_code`, que fija el mínimo: no dice cuándo usarla en vez de `describe_object`, no nombra `candidate` para una comparación y no dice nada de su comportamiento; (2) `profile` y `create_cv`: cuándo no usarlas, y qué hacen y qué no (coste, si ejecutan algo, qué pasa cuando fallan); (3) parámetros, en 3 en diez de once, la nota base cuando el esquema lo documenta todo: `describe_object` saca un 4 por decir de dónde sale el id. Techo estimado, 4,4. No tocar los nombres (sección 10) ni añadir herramientas para leer los CSV o borrar objetos. Las descripciones van en el paquete: Glama las ve con la versión siguiente

**Prioridad**: P4

**Requiere**: Repetir el check con agentes: es lo que lee el modelo para elegir herramienta

**Esfuerzo**: S

**Estado**: No empezado. El 2026-12-18, con la 0.6.0: servidor A, 4,1; las 11 herramientas en A, de 3,9 (`get_code`) a 4,6 (`describe_object`), media 4,23; `profile` y `create_cv` en 4,0. Mantenimiento B: el issue #14 (FEAT-classifier) lleva sin respuesta desde el 2026-07-17 y es el único dato malo de la ficha; contestarlo no depende de esta fila. Las notas y las críticas están en `/tools/<nombre>` de la ficha

**Detalle**: R06 "Lo que queda de la 0.5.0", punto 3 (las notas de la 0.5.0)
