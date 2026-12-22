# Prototipo del navegador: ¿se puede leer una interfaz sin verla?

Traductor de páginas (`some_agents/browser/`): convierte lo que el navegador dibujó en líneas de texto y acciones numeradas.
**En estas pruebas no participa ningún modelo.** Un "decisor perfecto" busca en el texto la acción que necesita; el caso falla si no está o si
varias acciones encajan y nada las distingue. Que la acción ocurrió se comprueba aparte, preguntándole a la página.

Capturas junto a su traducción: `docs/browser-gallery.html`.

## Resultados

| Conjunto | Primer intento | Final |
|---|---|---|
| Páginas propias (bien hechas, mal hechas, con errores, reactivas, incrustadas, solo píxeles) | 56/70 | 72/72, tres pasadas iguales |
| Modales y elementos encima de la página (`browser_modal_cases.yaml`) | 2/11 | 11/11 |
| Elegir qué imagen mirar (`browser_image_cases.yaml`) | 9/12 | 13/13 |
| Páginas escritas después de congelar el traductor | 8/12 | 10/12 |
| Objetivos en sitios reales | 4/9 | 10/10 (se añadió cerrar el aviso de cookies de Discourse) |

- El resultado **final** no es una estimación de lo que pasará en un sitio nuevo: ya se corrigió contra esos casos. El primer intento es mejor guía.
- De los 5 fallos iniciales en sitios reales, 1 era del traductor (Packagist) y 4 de casos mal redactados, que se corrigieron.
- Dos casos se añadieron a los 70 a partir de fallos vistos en sitios reales (`app_shell`, `svg_icon_row`).
- Los 4 casos de `pixels` (canvas, WebGL, gráficos, PDF) pasan porque el traductor **admite** que no puede leerlos.

### Cobertura en sitios reales (`scripts/coverage_browser.py`)

Palabras visibles y controles nativos que sobreviven, medidos contra el propio navegador. 16 sitios medidos: **palabras 91,9–100 %** (las que
faltan son en buena parte palabras que `innerText` pega entre sí) y **controles 98,9–100 %**. Discourse quedó sin medir: un aviso de cookies tapaba la página y el
traductor lo anunció. No cargaron, por red o por el sitio: pypi.org, jsr.io, nixos.org, packages.ubuntu.com, help.ubuntu.com y sourceforge.net.

## Tecnologías probadas

React 19 (cliente y SSR con hidratación tardía), Vue 3, Svelte 5, Solid, Preact, Angular, Lit, shadow DOM cerrado, Alpine, petite-vue, Hyperapp,
Mithril, Knockout, Backbone, Stimulus/Turbo, htmx, jQuery y jQuery UI, Bootstrap, Material UI, react-select, AG Grid, flatpickr, Quill, Swiper, D3,
Leaflet, Chart.js, Three.js, WebAssembly, SSE, HTML por partes, iframes (anidados y de otro origen), listas virtuales y scroll infinito.

No probadas: Flutter web, Blazor, Qwik, Ember propio, WebSockets, applets o Flash, y sitios con inicio de sesión o captcha.

## Fallos generales que aparecieron (corregidos)

1. Un contenedor que escucha todos los clics (Svelte, delegación de eventos) se leía como un único botón.
2. Los enlaces dentro de títulos desaparecían sin aviso (Packagist: 65 % de los controles). Ahora se comprueba que toda acción leída se escriba.
3. En los paneles con scroll dentro de un marco fijo se perdía lo que estaba más abajo (GitLab: 49 % de las palabras).
4. Se leía antes de tiempo si los módulos de JavaScript seguían cargando (crates.io salía vacío).
5. Un botón pintado por el servidor no hace nada hasta que llega su JavaScript: ahora se marca `no handler` y se espera.
6. Una tarjeta podía heredar como contexto el título de otra (Discourse).

### Lo que está encima de la página

- Si algo tapa **toda** la página, lo de atrás no se ofrece, incluidos los iframes. Se ofrecen `[key:escape]` y, si hay fondo donde hacer clic,
  `[click:outside]`; pueden no hacer nada y eso se informa.
- Si tapa **una parte** (chat, barra de cookies), la acción se ofrece con `{covered by "…"}`: a veces basta con desplazar la página.
- Una acción rechazada dice qué la tapaba, y la página se vuelve a leer para decidir de nuevo.
- Los mensajes flotantes que desaparecen antes de la lectura se recuerdan: `(message that already disappeared: "…")`.

### Mirar una imagen

Las imágenes, fondos, dibujos SVG, canvas y videos de más de 80x80 px aproximadamente se listan con el texto que tienen al lado:

```
[e7] view image 200x150 — next to: Bogotá · 14 mar 2027
```

El System One elige cuál mirar (`Snapshot.views`) y `Browser.view()` devuelve solo ese recorte, en JPEG y de 1.024 px como máximo, listo para adjuntarlo como
imagen. No se ofrecen las que están tapadas; las que no cargaron y las que salen en blanco se informan. La prueba comprueba que el recorte sea
el correcto por su color, **no que un modelo sepa interpretarlo**. El visor de PDF no se puede capturar así.

## Límites conocidos

- **Fallan:** arrastrar y soltar (no hay acción para eso) y el nombre de un carrusel con clic propio, que incluye diapositivas ocultas.
- Los píxeles (canvas, WebGL, imágenes) no se leen como texto: hay que pedir la imagen. En un canvas, además, no se puede elegir un punto interno donde hacer clic.
- Un ícono sin ninguna pista se ofrece como `(unnamed)`.
- Las páginas grandes producen mucho texto (GitHub: ~27.000 caracteres; la API de Node: ~3.000 acciones). Falta elegir qué parte se le muestra al System One.
- Falta la intercepción de compras, envíos e inicios de sesión. Por ahora solo se rechazan los diálogos `confirm`/`prompt`.
- **Sin medir:** si Jev o Snap eligen bien a partir de este texto.

## Cómo repetirlo

```bash
pip install -r requirements.txt && python -m playwright install chromium
(cd tests/browser && npm ci && npm run build)
python scripts/eval_browser.py                                                # 72 páginas
python scripts/eval_browser.py --cases tests/eval/browser_modal_cases.yaml
python scripts/eval_browser.py --cases tests/eval/browser_image_cases.yaml
python scripts/eval_browser.py --cases tests/eval/browser_heldout_cases.yaml
python scripts/eval_browser.py --cases tests/eval/browser_live_cases.yaml     # necesita internet
python scripts/browser_gallery.py docs/browser-gallery.html
```
