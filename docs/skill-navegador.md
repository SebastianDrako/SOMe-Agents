# Skill `browser`: el agente principal navega él mismo

El agente llega por sus menús de siempre (`root → browser → look_up → sitio`). Desde ahí **cada página es un menú**: el motor (`some_agents/explore.py`) pregunta y el System
One elige. El navegador (`some_agents/browser/place.py`) solo abre páginas y ejecuta. Es de solo lectura. No hay un segundo agente.

| Pregunta | Para qué |
|---|---|
| `KEEP_SOMETHING` → `PICK_TO_KEEP` | ¿Hay algo importante para la pregunta que aún no esté guardado? ¿Qué pasaje? Se repite hasta que no haya más (máximo 5 por página). |
| `ANSWERS` → `PICK_ANSWER` | ¿Lo guardado ya responde? ¿Cuál? |
| `IS_DANGEROUS` | Una por opción, todas las de la página. Las peligrosas no se ofrecen. |
| `PAGE_MENU` | ¿Qué opción lleva a la respuesta? Incluye `back` y `none`. |
| `PICK_TEXT` | Qué escribir en un buscador (solo palabras de la pregunta) o qué valor de una lista. |

## Qué lleva en el contexto

- **`previous_choices`**: el camino, con el formato de siempre: `{"menu": <título de la página>, "choice": <lo que eligió, como se veía>}`.
- **`context.findings.accepted`**: lo que el System One decidió guardar, textual, con página, dirección y sección. Viaja a las páginas siguientes.
- **`context.current_page`**: la página que tiene delante. Al salir de ella, su texto deja de viajar.

Una opción ya elegida desde esa página lo dice en su descripción (`ALREADY CHOSEN…`) y sigue disponible: con `previous_choices` solo, Snap repetía elecciones. `none` gana
únicamente si reúne la mitad de la probabilidad, porque varias opciones buenas se reparten los votos.

## Resultados con Snap 1.3 (23 de diciembre de 2026)

`scripts/eval_explore_live.py`, las mismas 17 preguntas del ciclo aparte ([diseño anterior](navegador-solo-lectura.md)): primera corrida 12/17 (dos de los fallos eran del
evaluador, que no reconocía un "no puedo" correcto); tras las correcciones, **14/17**. Estas preguntas ya sirvieron para corregir, así que no miden sitios nuevos.

- `ubuntu_support`: falló en esa corrida por una portada en blanco. Con el reintento añadido, 2 de 3. En la que falló repitió tres veces una página ya vista.
- `monolog_php`: el buscador de Packagist usa un servicio bloqueado en la red de prueba. Agota las 60 llamadas.
- `dio_license`: "¿Qué licencia tiene el paquete dio?" no dice de qué lenguaje; el agente pide reformular.

## Falta

- Un buscador general: hoy empieza solo en los sitios de `SOMe-Skills/browser/config.yaml`.
- Combinar fuentes (notas → web): la web todavía no es una `Source` del multi-hop, y lo guardado navegando no pasa a otras skills.
- El modo B: desplegar un segundo agente.
- Una corrección ("no, esa no") vuelve a navegar, pero no excluye el hallazgo anterior.
