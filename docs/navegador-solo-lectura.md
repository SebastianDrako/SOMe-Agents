# Navegador: ciclo de solo lectura

Busca un dato en la web con un System One. **El modelo recibe la página completa y todas las opciones, y él elige.** No interviene ningún LLM.
Estado: construido y probado con un modelo simulado. Ni Jev, ni Snap ni Gemini lo han usado todavía, y el motor no lo llama.

## El ciclo

```
pregunta → elegir sitio → leer → ¿ya está respondido? → fin
                           ↑             │ no
                           │      ¿qué opciones son peligrosas?
                           │             ↓
                           └── ¿cuál de las demás lleva a lo que falta?
```

| Decisión | Pregunta |
|---|---|
| `WEB_SITE` | ¿Por qué sitio empezar? |
| `WEB_READ` | ¿Algún fragmento responde lo que falta? ¿Cuál? (se repite hasta que no quede ninguno) |
| `WEB_ANSWERED` | ¿Las notas ya responden? |
| `WEB_DANGER` | Por cada opción: ¿es peligroso usarla si solo quiero leer? |
| `WEB_NEXT` | ¿Alguna opción ayuda? ¿Cuál es la mejor? |
| `WEB_LEAVE` | Si ninguna ayuda: ¿bajar, volver, ir a otro sitio o parar? |
| `WEB_TEXT`, `WEB_VALUE` | ¿Qué escribir en el buscador? ¿Qué valor de la lista? |

"¿Alguna?" y "¿cuál?" van por separado porque un System One siempre elige algo, aunque nada sirva.

## Qué no decide el código

- **No preselecciona** textos ni opciones. No hay listas de palabras prohibidas: el peligro lo juzga el modelo viendo todas las opciones.
- **No recorta.** Si algo no cabe en una petición, se reparte en varias según los límites de cada proveedor (`capacity` en `config.yaml`).
  La página completa acompaña a cada grupo si cabe; si no, cada grupo lleva su parte. Entre los ganadores de cada grupo se vuelve a elegir.

## Qué sí hace el código

- Quita solo lo que **no se puede pulsar**: lo desactivado, lo tapado por un diálogo y lo que ya falló o no mostró nada nuevo. Queda anotado en `left_out`, igual
  que lo que el modelo llamó peligroso.
- Escribe solo la pregunta, frases suyas o palabras que se le entreguen (`words`), por ejemplo el nombre de la banda sacado de la memoria.
- Responde con citas literales y su dirección. Si faltó leer algo, lo dice.
- Se detiene a las 150 llamadas, 20 pasos, 12 páginas, 300 segundos o 4 fallos seguidos. Son valores provisionales, no medidos.

## La barrera de red (`policy.py`)

No elige ni esconde nada. Si el modelo toma por inofensivo un botón que envía datos, el envío no sale. También bloquea los WebSockets y que un sitio público lleve a
la red de casa. No cubre una petición GET que cambie algo en el servidor, lo que una página envía por su cuenta al cargar, ni un dominio público que resuelva a una
dirección privada. El navegador empieza sin cuentas ni cookies, y así debe usarse.

## Proveedores

| | Opciones por pregunta | Preguntas | Contexto (petición / pregunta) |
|---|---|---|---|
| [Jev](https://docs.typesafe.ai/models) | 255 | sin tope propio | 64.000 / 32.000 |
| [Snap 1.3](https://docs.subq.ai/endpoints/decisions-api/) | 2.500 | 256 | 384.000 |
| [Gemini Decision 2](https://aistudio.google.com/docs/decisions-api) | 255 | 1.000 | 262.144 |

El adaptador de Gemini se escribió a partir de su documentación y se probó contra un servidor falso, no contra el real.

## Costo de mostrarlo todo

Tokens estimados por exceso (3 caracteres por token) para leer una página entera, juzgar todas sus opciones y elegir:

| Página | Proveedor | Llamadas | Tokens | Costo aproximado |
|---|---|---|---|---|
| GitHub, Ubuntu (159–209 acciones) | cualquiera | 4–6 | 93.000–100.000 | $0,004 (Jev, Snap), $0,01 (Gemini) |
| `fs` de Node (2.997 acciones, caso extremo) | Jev | 45 | 1.220.000 | $0,05 |
| | Snap | 18 | 2.220.000 | $0,09 |
| | Gemini | 45 | 1.220.000 | $0,12 |

Juzgar el peligro es entre el 37 % y el 73 % del total: hay una pregunta por opción. El juicio se recuerda y no se repite si la misma página vuelve a mostrar la opción.

## Por medir

- Los tres proveedores aconsejan enviar solo lo necesario; Google y Jev advierten que lo que no viene al caso baja la precisión. Aquí se prefiere no perder nada.
- Jev puede inclinarse por la primera opción: falta comprobarlo mezclando el orden.
- Los umbrales (0,5) son provisionales, también el de peligro.
- No hay buscador general: necesita una lista de sitios.
- `needs` y `words` los entrega quien llama; el motor aún no lo hace.
