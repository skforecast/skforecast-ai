# LLM-script-exog-file-read

Detalle de la fila LLM-script-exog-file-read de [`dev/ROADMAP.md`](../ROADMAP.md) (sección 3).
La prioridad, lo que requiere y el orden están en la fila. Este fichero se borra con la PR
que cierre la fila.

## Estado vigente

- Las respuestas de hoy son correctas: dicen que el contexto no lo da y remiten a `result.code`.
- **Por decidir**: si se quiere que `ask()` lo conteste. Solo entonces hay algo que cambiar.

## Texto de la fila hasta el 2026-12-27

Copiado sin cambios de `3355796:dev/ROADMAP.md`, sin repetir sus comprobaciones. Los números de
sección son los de aquel fichero.

**Qué**: La sección `<script>` nombra `exog_future.csv` entre los ficheros leídos sin decir cómo se lee: con los valores por defecto de pandas (UTF-8 y coma) cuando las exógenas futuras se pasaron en memoria, aunque el fichero de datos se lea como cp1252 y con `;`. La respuesta no inventa: dice que el contexto no lo da y remite a `result.code` (escenario `exog_file_format`, la pregunta 4 de #97). Decirlo en el contexto solo si se quiere que `ask()` lo conteste; un usuario que guarde ese fichero como el de datos no lo sabrá hasta que el script falle

**Prioridad**: P4

**Esfuerzo**: XS

**Estado**: Visto en REL-paid-check (bike_sharing): la respuesta es correcta
