# Navegador: ciclo de solo lectura

Busca un dato en la web con un System One. **El modelo solo elige; el código hace todo lo demás.** No interviene ningún LLM.
Estado: construido y probado con un modelo simulado. Ni Jev ni Snap lo han usado todavía, y el motor no lo llama.

## El ciclo

```
pregunta → elegir sitio → leer → ¿hay notas nuevas? → ¿ya está respondido? → fin
                           ↑            │ no                  │ no
                           └────────── moverse ←──────────────┘
```

| Decisión | Pregunta | Cuántas |
|---|---|---|
| `WEB_SITE` | ¿Por qué sitio empezar? | 1 (ninguna si solo hay uno) |
| `WEB_USEFUL` | ¿Este fragmento responde lo que falta? | una por fragmento, hasta 20 en una llamada |
| `WEB_NEED` | ¿Cuál de las cosas pedidas responde? | solo si faltan varias |
| `WEB_ANSWERED` | ¿Las notas ya responden? | solo cuando hay notas nuevas |
| `WEB_NEXT` | ¿Qué opción lleva a lo que falta? | 1, con unas 23 opciones |
| `WEB_TEXT`, `WEB_VALUE` | ¿Qué escribir en el buscador? ¿Qué valor de la lista? | solo al buscar o filtrar |

Además de los enlaces y botones, `WEB_NEXT` puede ofrecer: volver, bajar, ver otras opciones, cerrar un diálogo, ir a otro sitio o parar.

## Lo que decide el código

- **Qué se muestra.** Los embeddings eligen los 20 fragmentos y las 20 opciones más cercanos a lo que falta. `more_options` pide los siguientes.
- **Qué se escribe.** Solo frases de la propia pregunta o palabras que se le entreguen (`words`), por ejemplo el nombre de la banda sacado de la memoria.
- **Qué se responde.** Citas literales con su dirección; si las fuentes de un mismo dato no coinciden, se dice. No se redacta nada.
- **Cuándo parar.** 40 decisiones, 20 pasos, 12 páginas, 120 segundos o 4 fallos seguidos. El tiempo se revisa entre decisiones: un paso lento puede pasarse.

## Solo lectura: dos barreras (`policy.py`)

1. **No se ofrece:** comprar, enviar, publicar, seguir, iniciar o cerrar sesión, descargar, campos que no son de búsqueda y formularios que envían datos.
2. **No sale:** si un botón de nombre inocente intenta enviar algo, la red lo rechaza. También se bloquean los WebSockets y que un sitio público lleve a la red de casa.

Los textos de la página viajan como datos, marcados `trusted: false`, y nunca dentro de una pregunta.

Lo que **no** cubre: una petición GET que cambie algo en el servidor bajo un nombre inocente; lo que la página envía por su cuenta al cargar; y un dominio
público que resuelva a una dirección privada. El navegador empieza sin cuentas ni cookies, y así debe usarse.

## Tamaño de cada decisión

Medido en GitHub, Node, Ubuntu y pub.dev, sumando preguntas y estado: 11.400–13.900 caracteres para leer y 2.500–3.300 para moverse.

## Límites

- No hay buscador general: necesita una lista de sitios.
- Los umbrales (0,5) son provisionales: hay que ajustarlos con Jev y con Snap.
- La documentación de `fs` de Node, enorme, tarda unos 10 segundos por paso.
- La preselección se probó con el embedder de pruebas, no con el real. Si descarta lo importante, el modelo no llega a verlo.
- `needs` (las partes de la pregunta) y `words` los entrega quien llama; el motor aún no lo hace.
