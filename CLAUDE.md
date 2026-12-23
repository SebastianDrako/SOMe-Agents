# Traspaso: rama `browser`

Estado al 23 de diciembre de 2026. Léelo antes de tocar nada. Sirve también para una persona.

## Qué es el proyecto

Un agente doméstico cuya cabeza es un **System One** (SubQ Snap, Jev, Gemini Decision): un modelo que **solo elige** entre opciones o da una probabilidad. El código calcula,
busca y ejecuta. Todo son menús: `root → acción → datos → flow`. Diseño general: `docs/propuesta.md`.

**En esta rama** le damos internet. Ejemplo que lo guía: *"¿cuándo viene mi banda favorita a Colombia?"* (notas o correo → cuál es la banda → web → fecha).

| Modo | Qué es | Estado |
|---|---|---|
| **A** | El agente principal navega él mismo; cada página es un menú | **Hecho** (skill `browser`, solo lectura) |
| **B** | Despliega un segundo agente que navega y devuelve un resumen | No empezado |

## Decisiones de la persona dueña del proyecto (no las cambies sin preguntar)

1. **El System One elige, no el código.** Nada de filtrar opciones con regex, listas de palabras o recortes escondidos. Se le pasan **todas** las opciones y el texto completo,
   aunque baje la precisión. Primera decisión: cuáles son peligrosas. Después elige entre las demás. Lo que no quepa en una petición se reparte en varias.
2. **`previous_choices` es lo más importante al navegar.** Cada paso guarda el título de la página y lo elegido: `{"menu": título, "choice": texto visible}`. El contenido de
   las páginas anteriores no viaja, para no llenar el contexto.
3. **El System One también elige qué guardar** porque importa para la pregunta. Va en `context.findings.accepted` y viaja con él.
4. **No cambies los campos del `state` que ya funcionan** (`menu`, `choice`, `c0`…). Lo nuevo sigue el formato del motor, no uno propio.
5. **Debe servir con varios proveedores** mientras la API lo permita (`capacity` en `config.yaml`).
6. Importa navegar entre páginas con consistencia; Canvas y SVG son secundarios.
7. El ajuste `store` de SubQ lo revisa esa persona. No lo toques.

Al hablar: español, tuteo o usted (nunca voseo), corto y en palabras simples. Si algo lo hizo un programa de prueba o un modelo simulado, dilo así, no "el agente".

## Mapa del código

| Archivo | Qué hace |
|---|---|
| `some_agents/engine.py` | Motor: menús, investigación en fuentes, multi-hop, seguimientos |
| `some_agents/explore.py` | **Modo A**: qué guardar → ¿ya responde? → peligro → qué opción |
| `some_agents/core.py` | `Explore`, `Place`, `Page`, `PlaceOption` y las piezas de las skills |
| `some_agents/questions.py` | Todas las preguntas al System One |
| `some_agents/browser/place.py` | Convierte la página actual en texto y opciones, y ejecuta lo elegido |
| `some_agents/browser/{session,journey,translate,policy}.py` | Playwright, pestañas e historial, traducción, bloqueo de escrituras en la red |
| `SOMe-Skills/browser/` | La skill y los sitios donde puede empezar (`config.yaml`) |
| `some_agents/browser/research.py` | Ciclo **aparte, anterior** al modo A. El motor no lo usa. Se puede retirar si la persona dueña está de acuerdo |

Detalle: `docs/skill-navegador.md` (modo A), `docs/navegador-solo-lectura.md` (ciclo anterior, límites y costos), `docs/eval-browser.md` (pruebas del traductor).

## Correrlo en local

```bash
git clone -b browser https://github.com/SebastianDrako/SOMe-Agents.git && cd SOMe-Agents
python3 -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
export SUBQ_API_KEY=...                           # PowerShell: $env:SUBQ_API_KEY="..."

python -m pytest -q tests                         # no gasta créditos
```

Lo más rápido, sin calendario ni correos. Una pregunta cualquiera en un sitio cualquiera (la pregunta y el texto de las páginas se envían a SubQ):

```bash
python scripts/eval_explore_live.py --ask "¿Qué licencia tiene el paquete phoenix de Elixir?" --url https://hex.pm/ --log llamadas.json
```

`llamadas.json` guarda cada petición y respuesta literal. Sin `--ask` corre las 17 preguntas con respuesta conocida.

El agente completo (`python -m some_agents --debug`) necesita antes los datos de prueba y descarga ~320 MB; ver `README.md`. Para agregar sitios: `SOMe-Skills/browser/config.yaml`.

**La sesión en la nube tenía cosas que en local no hay:** un proxy ponía la clave de SubQ (en local hace falta la variable) y la red solo dejaba pasar algunos sitios.

## Lo aprendido

- **Resultado con Snap 1.3:** 14 de 17 en la última corrida completa. Esas preguntas ya sirvieron para corregir: no miden sitios nuevos.
- **Costo:** peticiones de 250 a 15.000 tokens; una página enorme (Node `fs`) llega a 75.000. Entre 5 y 20 segundos por pregunta.
- **Snap repite elecciones aunque estén en `previous_choices`.** Por eso la opción misma dice `ALREADY CHOSEN…`. Ayuda, no lo resuelve del todo.
- **Los votos se reparten.** Con muchas opciones buenas, `none` ganaba con 0,13; ahora necesita la mitad. Pasa igual al elegir pasajes parecidos.
- **El juicio de peligro funciona, con errores:** en la medición con el ciclo anterior marcó 53 de 1.222 opciones, algunas inofensivas, y 8 cambiaron de lado según la página.
- **Algunos sitios buscan por WebSocket** (hex.pm): bloquearlos rompía la búsqueda.
- **Una portada puede salir en blanco** si carga lento: se vuelve a mirar antes de darla por vacía.

### Prueba de vuelos (Bogotá → La Paz, 23 al 31 de diciembre)

Era para ver cómo se comportaba. **El agente no llegó a decidir nada**: se comprobó antes si los sitios abrían, y ninguno abrió desde la nube.

- Google Flights: captcha (429, "tráfico inusual").
- DuckDuckGo: 403 en `html.duckduckgo.com` y página de error en `duckduckgo.com`.
- Causa probable: la IP de servidor. **Sin confirmar**; repetirlo en local lo aclara. No se intentó evadir los bloqueos, y no hay que hacerlo.

Si en local abre, falta ver algo que nunca se ha probado: formularios de varios pasos (origen, destino, calendario), comparar precios entre fechas y "el más barato". El
System One es malo con números: **comparar precios debería hacerlo el código**, igual que ya hace con las fechas (`SELECTORS` en `types.py`). Además, "La Paz" es ambigua
(Bolivia, México…) y hoy el agente no pregunta cuál.

## Qué falta, en el orden sugerido

1. Correr en local las 17 preguntas y la de vuelos, y leer el `--log`.
2. Un buscador general como punto de partida. Ojo: el formulario de `html.duckduckgo.com` podría enviarse por POST, que la barrera de solo lectura bloquea; habría que
   abrir la dirección con `?q=`.
3. Unir fuentes con la web (notas → web): la web todavía no es una `Source` del multi-hop y lo guardado navegando no pasa a otras skills.
4. Modo B.
5. Una corrección ("no, esa no") vuelve a navegar, pero no excluye el hallazgo anterior.
6. Probar Jev y Gemini (el adaptador de Gemini nunca se ha usado de verdad) y calibrar los umbrales, que son provisionales.

## Al terminar un cambio

Corre `python -m pytest -q tests`. Si tocaste el navegador, también `python scripts/eval_browser.py`, `scripts/eval_journeys.py` y `scripts/eval_research.py` (locales, sin
créditos). Distingue siempre el resultado de la primera corrida del que sale después de corregir. Trabaja en `browser`; no abras un pull request sin que te lo pidan.
