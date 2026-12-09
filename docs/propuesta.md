# SOMe Agents — Propuesta

**System One Model Agents**: un agente doméstico que queda corriendo y cuya "cabeza" es un modelo *System One* (un modelo de decisión) en vez de un LLM.

> Estado: propuesta de diseño. Todavía no hay código. Este documento recoge las decisiones tomadas y las dudas abiertas.

---

## 1. Visión

Los agentes actuales (Hermes, OpenClaw, Claude Code…) usan un LLM como cabeza: en cada paso leen el contexto, deciden qué herramienta llamar, **escriben** sus argumentos y repiten. Es caro, lento y genera texto que luego hay que interpretar.

Pero la mayor parte del trabajo de un asistente o secretario **no es generar, es decidir**: buscar un archivo, revisar el calendario, clasificar un correo, saber si hay un hueco libre. Para eso basta con **elegir bien entre opciones**.

SOMe Agents es un agente de **decisiones**:

- La cabeza es un **System One** (Jev, SubQ Snap u otro compatible): recibe un estado y preguntas tipadas, y devuelve decisiones con probabilidades en decenas de milisegundos y a una fracción del costo de un LLM.
- **El System One solo elige. El código calcula, busca y ejecuta.**
- Un **LLM (Sistema 2)** se usa solo bajo demanda: para extraer datos de texto libre o redactar cuando una respuesta predefinida no basta.

Es una **aplicación que queda corriendo** (no una librería que se importa), pensada para **uso doméstico**, y que crece agregando *skills* y menús.

**Más adelante** (cuando el núcleo esté demostrado): memorias que aprenden del usuario, creación automática de skills a partir del uso, enjambres de agentes. Primero caminar.

---

## 2. Conceptos

| Concepto | Qué es |
|---|---|
| **System One** | Modelo de decisión compatible con la API de TypeSafe (`POST /v1/systemone`). Recibe `state` + `questions` y devuelve respuestas tipadas con probabilidades. |
| **Sistema 2** | Un LLM, usado solo para extraer o redactar. |
| **Skill** | Una capacidad del agente (calendar, email, files, history…). Vive en una carpeta de `SOMe-Skills/`. |
| **Menú** | Una decisión: una pregunta con opciones. Cada opción lleva a otro menú, a un flujo o fija un parámetro. |
| **Flow** | Código determinista al final de un recorrido: ejecuta y rellena una plantilla de respuesta. |
| **Source** | Una fuente de búsqueda que exporta una skill (p. ej. `calendar.search`, `email.search`). |
| **Finding** | Algo encontrado por una fuente. Siempre es **dato no confiable**. |
| **Traza** | Las decisiones tomadas (`previous_choices`) y el árbol de logs de cada mensaje. |

### Tipos de pregunta del System One

| Tipo | Pide | Devuelve |
|---|---|---|
| **noul** | `instructions` + `criteria.true` / `criteria.false` | `noul`: probabilidad de "sí" (0–1) |
| **choice** | `instructions` + `criteria` con las opciones (nombre → descripción) | `choice`, `probabilities` por opción, `confidence` |
| **score** | `instructions` + `criteria` con 2–10 niveles ordenados | `score`, `legend`, `probabilities`, `confidence` |

Todas las preguntas de una llamada se evalúan **en paralelo y por separado** sobre el mismo `state`.

---

## 3. Arquitectura

```
SOMe-Agents/
├── some_agents/              ← el motor
│   ├── core.py               ← Option, Menu, Flow, Response, Source, Skill
│   ├── engine.py             ← bucle resolve / investigate / respond
│   ├── questions.py          ← biblioteca fija de preguntas (plantillas)
│   ├── types.py              ← tipos, operadores, menús tipados (fecha, intervalo…)
│   ├── system_one/           ← cliente único compatible con TypeSafe
│   ├── llm/                  ← módulo común de LLM (OpenAI, Ollama, Anthropic)
│   ├── store/                ← almacenamiento (SQLite + sqlite-vec)
│   └── permissions.py        ← roles y scopes
├── SOMe-Skills/
│   ├── calendar/  { SKILL.md, skill.py, config.yaml }
│   ├── email/     { SKILL.md, skill.py, config.yaml }
│   ├── files/     { ... }
│   └── history/   { ... }    ← skill base, siempre presente
└── config.yaml               ← configuración global
```

### Piezas y quién las define

| Pieza | Quién la define |
|---|---|
| `SKILL.md` (descripción corta) | Cada skill |
| `skill.py` (menús, flujos, fuentes, plantillas de respuesta) | Cada skill |
| `config.yaml` de la skill (k por fuente, extractor LLM…) | Cada skill |
| Biblioteca de preguntas | El motor (una vez) |
| Operadores y extractores por tipo | El motor |
| Menús tipados (fecha, intervalo) | El motor |
| Extractor de tema (n-gramas + embeddings + MMR) | El motor |
| Umbrales | El motor (por proveedor y por tipo de pregunta) |
| Permisos por rol | El maestro |

---

## 4. Skills

Cada skill es una carpeta en `SOMe-Skills/`:

- **`SKILL.md`**: solo una descripción corta de lo que hace. Se usa como criterio de la opción en el menú raíz.
- **`skill.py`**: define los menús (como variables), los flujos, las fuentes exportadas y las plantillas de respuesta.
- **`config.yaml`**: configuración propia (tamaño de página de las fuentes, extractor LLM, etc.).

Agregar una capacidad = agregar una carpeta. No se toca el motor.

### Objetos

```python
@dataclass
class Option:
    name: str                          # lo que elige el System One: "today"
    description: str = ""              # criterio para el modelo
    next: "Menu | Flow | None" = None
    sets: dict = field(default_factory=dict)   # parámetros que fija

@dataclass
class Menu:
    name: str
    instructions: str
    options: list[Option] | Callable[[Context], list[Option]]   # fijas o dinámicas
    param: str | None = None           # si el valor elegido se guarda como parámetro
    param_type: str | None = None      # "date", "interval", "number"… (para investigar)

@dataclass
class Flow:
    name: str
    run: Callable[[Params, Context], dict]
    response: "Response"
    effect: Literal["read_only", "reversible", "irreversible"] = "read_only"

@dataclass
class Response:
    template: str                      # "El {date} tienes libre: {slots}."
    empty: str | None = None

class Source:
    id: str                            # "calendar.search"
    description: str
    value_types: set[str]              # tipos de valor que puede aportar: {"date"}
    filterable: dict[str, str]         # atributos tipados que sabe filtrar: {"start": "date"}
    k: int                             # tamaño de página (de config.yaml)
    def search(self, text, selector, page) -> list[Item]: ...

@dataclass
class Skill:
    name: str
    root: Menu
    exports: list[Source]              # fuentes visibles para todo el motor (solo lectura)
    guest_exposed: list[str]           # acciones/fuentes que se exponen a invitados
```

### Ejemplo: `SOMe-Skills/calendar/skill.py` (esquema)

```python
check_availability = Flow("check_availability", run=find_free_slots,
    response=Response("El {date} tienes libre: {slots}.",
                      empty="El {date} no tienes espacios libres."),
    effect="read_only")

date_menu = typed_menu("date", param="date", next=check_availability)   # menú tipado del motor

action_menu = Menu("action", "What does the user want to do with the calendar?", options=[
    Option("view_events",        "See existing events.",  next=...),
    Option("create_event",       "Add a new event.",      next=...),
    Option("delete_event",       "Remove an event.",      next=...),   # su Flow es irreversible
    Option("check_availability", "Find free time.",       next=date_menu),
])

skill = Skill(name="calendar", root=action_menu,
              exports=[CalendarSearch()],
              guest_exposed=["calendar.check_availability"])
```

La skill **no** contiene lógica de investigación, ni nada sobre "citas médicas" o la palabra "próxima". Todo eso lo resuelve el motor de forma genérica.

---

## 5. El `state` y la biblioteca de preguntas

### Formato del `state`

```json
{
  "state": {
    "question": "<mensaje del usuario>",
    "context": {
      "now": "2026-12-07T10:00:00-05:00",
      "sender_role": "master",
      "message_id": "msg_000124",
      "last_turn": { "message_id": "msg_000123", "user": "...", "assistant": "..." },
      "current_menu": { "name": "date", "param_type": "date", "options": { "...": "..." } },
      "findings": { "source": "calendar.search", "trusted": false, "items": { "c0": { "...": "..." } } }
    },
    "previous_choices": [ { "menu": "root", "choice": "calendar" } ]
  },
  "questions": { "...": "..." }
}
```

- **`question`**: el mensaje tal cual.
- **`context`**: solo lo que la pregunta de esa llamada necesita.
- **`previous_choices`**: la ruta recorrida. Cada llamada es independiente; esta lista le dice al System One dónde está y cómo llegó.

### Biblioteca de preguntas (fija, en el motor)

Las preguntas son **plantillas escritas una vez**. Lo específico de cada caso va en el `state`, nunca en el texto de la pregunta. Los huecos (`{...}`) van siempre **entre comillas**.

| Pregunta | Tipo | Huecos | Cuándo |
|---|---|---|---|
| `REFERS_TO_PREVIOUS` | noul | — | Al llegar un mensaje, **sola**, antes de todo |
| `PICK_SKILL` | choice | — | Menú raíz (opciones = `SKILL.md`) |
| *(opciones de un menú)* | choice | — | Al entrar en un menú con `ENOUGH_INFO = true` |
| `ENOUGH_INFO` | noul | — | Al entrar en cada menú, **sola** |
| `PICK_SELECTOR` | choice | — | Si `ENOUGH_INFO = false` |
| `PICK_SEARCH_TARGET` | choice | `{selector}` | Después del selector |
| `PICK_SOURCE` | choice | `{target}` | Después del target, y al cambiar de fuente |
| `IS_ABOUT` | noul ×N | `{id}`, `{target}` | Después de cada búsqueda (paralelo) |
| `NEXT_STEP` | choice | — | Después de `IS_ABOUT`, **sola** |
| `PICK_FRAGMENT_SIZE` | choice | `{target}` | Multi-hop |
| `IS_SAFE` | noul ×k | `{id}` | Multi-hop, sobre los fragmentos (paralelo) |
| `PICK_FRAGMENT` | choice | `{target}` | Multi-hop |
| `PICK_VALUE` | choice | `{param_type}`, `{target}` | Si hay varios valores extraídos de un candidato |
| `SUFFICIENT` | noul | — | Al final, **sola** |

Plantillas de referencia (en inglés, ver §15):

```text
REFERS_TO_PREVIOUS  Does the user's message depend on a previous message to be understood or answered?
    true:  The message cannot be answered correctly without a previous message: it points to something
           the assistant chose, said or did, or it corrects it.
    false: The message can be fully answered on its own, even if it is about the same topic as the
           previous message.

ENOUGH_INFO         Does the current context contain what is needed to choose an option in the current menu?
    true:  One of the menu options can be chosen from the question and context alone.
    false: None of the options can be chosen without information that is not in the context.

PICK_SELECTOR       Which selection over the candidates does the user's question ask for?
PICK_SEARCH_TARGET  Which phrase from the user's question names what must be searched for, without the
                    words that express the selection "{selector}" already chosen?
PICK_SOURCE         Where should the system look for "{target}"?
IS_ABOUT            Is item "{id}" in the findings about "{target}"?
    true:  The item is an event of the kind the user is searching for.
    false: The item is a different kind of event that only shares words or topic with the search.
PICK_VALUE          Which candidate {param_type} belongs to "{target}"?
SUFFICIENT          Does the static response fully answer the user's question?
```

### Guía para escribir criterios

Aprendido en las pruebas (§17): **el criterio debe describir la propiedad exacta que importa** (p. ej. *dependencia* de un mensaje anterior), **no la cercanía de tema**. Un criterio vago produce probabilidades cercanas a 0.5; uno preciso separa.

---

## 6. Flujo genérico

### Bucle principal

```
handle(mensaje):
    Noul REFERS_TO_PREVIOUS (sola)
      ├─ true  → skill history (recuperar, explicar, corregir)
      └─ false → nodo = menú raíz (SKILL.md, filtrado por permisos del rol)
    mientras nodo sea un Menú:
        nodo = resolver(nodo)
    responder(nodo)                                    # nodo es un Flow
```

```
resolver(menú):
    ① Noul ENOUGH_INFO                                  (sola)
       ├─ true  → ② Choice (opciones del menú)  → opción.next
       └─ false → valor = investigar(menú)
                  NOT_FOUND → respuesta genérica "no encontrado"
                  params[menú.param] = valor     → menú.next
```

```
investigar(menú):
    ③ Choice PICK_SELECTOR      (operadores del tipo menú.param_type)          → selector
    ④ Código  candidatos_tema = n-gramas(pregunta) → embeddings → MMR
    ⑤ Choice PICK_SEARCH_TARGET (candidatos_tema; sin las palabras del selector) → target
    ⑥ Choice PICK_SOURCE        (fuentes compatibles con el tipo y no agotadas) → fuente
    página = 0
    repetir mientras quede presupuesto:
        ⑦ Código  candidatos = fuente.search(target, selector, página)
                  (si la fuente declara un atributo del tipo del selector, filtra antes del vector)
                  findings += candidatos   (no confiables)
        ⑧ Noul ×N IS_ABOUT  (paralelo)            → aceptados += los que superan el umbral
        ⑨ Choice  NEXT_STEP (sola, solo opciones válidas)
             resolve          → valores = extraer(aceptados, tipo)  [+ PICK_VALUE si hace falta]
                                return selector.apply(valores)       (código)
             more_same_source → página += 1
             other_source     → fuente agotada; volver a ⑥
             other_target     → target usado;  volver a ⑤
             follow_finding   → multi-hop (§8)
             ask_user         → preguntar al usuario
             give_up          → NOT_FOUND
    return NOT_FOUND                                    # presupuesto agotado
```

```
responder(flow):
    permisos: si el rol no puede ejecutar el flow → PermissionDenied
    si flow.effect == "irreversible" → confirmación del maestro (siempre)
    ⑩ Código  datos = flow.run(params, ctx)
    ⑪ Código  texto = flow.response.render(datos)
    ⑫ Noul SUFFICIENT (sola)
       ├─ true  → enviar texto
       └─ false → LLM redacta con (pregunta, datos, traza)
```

### Diagrama

```
                         ┌──────────────────────┐
                         │       mensaje        │
                         └──────────┬───────────┘
                                    ▼
                  [S1·Noul] REFERS_TO_PREVIOUS ──true──► skill history
                                    │ false
                                    ▼
                    nodo = menú raíz (filtrado por rol)
                                    │
          ┌─────────────────────────▼──────────────────────────┐
          │                  RESOLVER(menú)                    │
          │   [S1·Noul] ENOUGH_INFO (sola)                     │
          │      true ──► [S1·Choice] opción ──► siguiente nodo│
          │      false ─► INVESTIGAR ──► valor ──► siguiente   │
          └─────────────────────────┬──────────────────────────┘
                                    ▼ (Flow)
                  permisos · confirmación si es irreversible
                  [código] flow.run → plantilla
                  [S1·Noul] SUFFICIENT ──true──► enviar
                                       └─false─► LLM redacta


INVESTIGAR(menú)
   [S1·Choice] PICK_SELECTOR
   [código]    candidatos de tema (n-gramas → Gemma Embeddings 2 → MMR)
   [S1·Choice] PICK_SEARCH_TARGET ◄───────────────────────────────┐
   [S1·Choice] PICK_SOURCE ◄─────────────────────────────────┐    │
   [código]    fuente.search(target, selector, página) ◄───┐ │    │
   [S1·Noul×N] IS_ABOUT (paralelo)                         │ │    │
   [S1·Choice] NEXT_STEP (sola)                            │ │    │
      ├── more_same_source ────────────────────────────────┘ │    │
      ├── other_source ──────────────────────────────────────┘    │
      ├── other_target ───────────────────────────────────────────┘
      ├── follow_finding ──► multi-hop (§8) ──► PICK_SOURCE
      ├── ask_user / give_up
      └── resolve ──► [código] extraer → (PICK_VALUE) → selector.apply → valor
```

`[S1·…]` = una llamada al System One. "Sola" = no se agrupa con otra pregunta.

---

## 7. Búsqueda

### Operadores por tipo (en el motor)

Palabras como "próxima" o "última" no son lógica de una skill: son **operaciones deterministas sobre un tipo**.

| Tipo | Operadores |
|---|---|
| `date` / `datetime` | `next`, `last`, `earliest`, `latest`, `all` |
| `number` | `max`, `min`, `all` |
| `text` / `item` | `all`, `one` |

El System One elige la **intención** (`PICK_SELECTOR`); el código ejecuta la **operación** (`next` → `min(fecha >= ahora)`).

El selector se elige **antes** de buscar para que la fuente pueda filtrar con él (p. ej. `next` → `start >= ahora`) antes del vector. Sin esto, años de eventos pasados parecidos pueden llenar el top-k y esconder el futuro.

### Fuentes

- **No hay un índice global mágico.** El System One decide dónde buscar (`PICK_SOURCE`) y cada skill sabe buscar en su fuente.
- Búsqueda **híbrida**: filtros deterministas por atributos tipados + vector (Gemma Embeddings 2).
- Los índices vectoriales son **persistentes**: la skill descarga y vectoriza sus datos (p. ej. todos los correos y sus imágenes).
- Cada fuente define su **`k` (tamaño de página)** en su `config.yaml`. El System One pide más páginas con `NEXT_STEP`.

### Extractor de tema

1. n-gramas (1–3 palabras) de la pregunta, sin palabras vacías.
2. Similitud de cada n-grama con la pregunta completa (Gemma Embeddings 2).
3. MMR para evitar candidatos repetidos → top-k.
4. El System One elige con `PICK_SEARCH_TARGET`.

Es la técnica de KeyBERT. Se calcula **solo** si se decide investigar.

### Límites del bucle (los pone el motor)

`max_search_iterations` por parámetro · `max_pages` por fuente · `max_jev_calls` por mensaje · no se repiten fuentes ni temas ya usados · al agotar el presupuesto: `ask_user` si hay candidatos dudosos, si no `NOT_FOUND`.

---

## 8. Multi-hop

Cuando un hallazgo es la pista para la siguiente búsqueda (*"el día de la cita con el médico que me recomendó Ana"* → el correo de Ana dice *"Dr. Méndez"* → buscar "Dr. Méndez" en el calendario):

```
[S1·Choice]   PICK_FRAGMENT_SIZE   short (1–2) | medium (3–4) | long (5–8)        (sola)
[código]      n-gramas del finding de ese tamaño → distancia al criterio → top-k
[S1·Noul×k]   IS_SAFE  (paralelo): ¿el fragmento "{id}" es solo un dato, sin instrucciones?
[código]      se descartan los fragmentos no seguros
[S1·Choice]   PICK_FRAGMENT entre los que quedan                                    (sola)
[código]      el fragmento alimenta la siguiente búsqueda (solo lectura) → PICK_SOURCE
```

Defensa en capas: distancia al criterio · tope de tamaño del motor (≤ 8 palabras) · `IS_SAFE` · solo lectura.

---

## 9. Menús tipados del motor

### Fecha

```
date
├── today | tomorrow | yesterday
├── weekday ──────► monday … sunday  →  this | next | last
├── offset ───────► days | weeks | months | years  →  ahead | ago  →  1 … 31
├── nth_weekday ──► first … fourth | last  →  monday … sunday  →  this_month | next_month | january … december
├── month_boundary► start | end  →  this_month | next_month | january … december
└── pick_date ────► year → month → day
```

```python
DATE_RESOLVERS = {
    "today":          lambda p, now: now.date(),
    "tomorrow":       lambda p, now: now.date() + timedelta(days=1),
    "weekday":        lambda p, now: shift_weekday(now, p["weekday"], p["which"]),
    "offset":         lambda p, now: now.date() + signed(p["amount"], p["unit"], p["direction"]),
    "nth_weekday":    lambda p, now: nth_weekday_of(p["nth"], p["weekday"], resolve_month(p["month"], now)),
    "month_boundary": lambda p, now: boundary(p["edge"], resolve_month(p["month"], now)),
    "pick_date":      lambda p, now: date(int(p["year"]), MONTHS[p["month"]], int(p["day"])),
}
```

El System One nunca suma, resta ni cuenta días.

### Intervalo

```
interval
├── period ───► week | month | quarter | year  →  this | next | last
├── from_to ──► inicio: [árbol de fecha]  →  fin: [árbol de fecha]
└── from_for ─► inicio: [árbol de fecha]  →  duración: [offset]
```

### Ambigüedades y preferencias

Cuando una opción es ambigua por el idioma (p. ej. "el próximo jueves": ¿esta semana o la siguiente?), el agente **pregunta al usuario** y ofrece **recordar la respuesta**. Las preferencias se guardan en `user_prefs` y las lee el código al calcular.

---

## 10. Extracción de valores y módulo LLM

Los valores tipados de texto libre (p. ej. fechas dentro de un correo) los extrae un **LLM en un solo disparo**, con salida JSON con esquema:

```
IS_ABOUT acepta un correo
  → [código] descarga cuerpo, imágenes y adjuntos
  → [LLM]    single shot, salida con esquema: [{ "value": "...", "refers_to": "..." }]
  → [código] valida (fechas reales, tipos correctos)
  → [S1]     PICK_VALUE entre los valores válidos
```

- El LLM **no tiene herramientas**: lo peor que puede hacer una inyección es una fecha falsa, que el código o el System One descartan.
- `refers_to` va al `context` como dato, nunca a un hueco de las preguntas.

### Módulo común de LLM

```
some_agents/llm/
├── base.py        ← LLMClient: extract(system, content, schema) / write(system, content)
├── openai.py      ← OpenAI y APIs compatibles
├── ollama.py
├── anthropic.py
└── factory.py     ← lee el YAML
```

El contenido se pasa en un formato neutral (`Part`: texto o imagen) y cada adaptador lo traduce. Se usa para el extractor, el LLM de respaldo (`SUFFICIENT = false`) y los resúmenes de contexto.

```yaml
extractor:
  provider: anthropic            # openai | ollama | anthropic
  model: "<modelo>"
  base_url: null                 # opcional
  multimodal: true
  api_key_env: "SOME_EMAIL_EXTRACTOR_KEY"   # nombre de la variable, nunca la llave
  timeout_s: 20
```

---

## 11. Cliente System One

Todos los System One deben ser **compatibles con la API de TypeSafe** (como "compatible con OpenAI" para los LLM). Un solo cliente, varios proveedores configurados, **uno activo para todo el sistema**. El maestro elige cuál.

```yaml
system_one:
  active: jev                    # el maestro lo cambia: jev | snap
  providers:
    jev:  { base_url: "https://api.typesafe.ai/v1", model: "jev-1.14.0",    api_key_env: "JEV_KEY" }
    snap: { base_url: "https://api.subq.ai/v1",     model: "subq-snap-1.3", api_key_env: "SUBQ_KEY" }
  thresholds:                    # un juego por proveedor; se recalibran al cambiar
    jev:  { PICK_SKILL: 0.6, IS_ABOUT: 0.5, REFERS_TO_PREVIOUS: 0.7 }
    snap: { PICK_SKILL: 0.6, IS_ABOUT: 0.5, REFERS_TO_PREVIOUS: 0.7 }
```

Límites conocidos (verificar en cada versión):

| | Jev 1.14 | SubQ Snap 1.3 |
|---|---|---|
| Contexto | ~64k (dato de terceros, sin verificar) | 384k |
| Preguntas por llamada | ? | 256 |
| Opciones por choice | 255 (demo) | 2.500 |
| Imágenes | sí (documentado) | 16 |

### Umbrales y confianza

- **Umbral duro** por tipo de pregunta: por encima se acepta, por debajo se descarta. No hay zona dudosa.
- Se compara contra la **probabilidad**: la de la opción elegida en una choice, o `noul` en una noul.
- La **`confidence`** es la que devuelve el proveedor; se guarda en el árbol de logs como señal de ambigüedad, sin decidir nada. (En las pruebas coincide con 1 − entropía normalizada en las choices.)

---

## 12. Memoria y conversación

- **Ids estables**: cada mensaje (`msg_000123`) y cada nodo de su árbol (`msg_000123/n07`).
- **`last_turn`** en el `context`: el último mensaje del usuario y la respuesta enviada.
- **`REFERS_TO_PREVIOUS`** antes de todo: si el mensaje depende de uno anterior, va a la skill `history`.
- **Skill base `history`**: recuperar mensajes y decisiones (`last_turn`, `by_message_id`, búsqueda vectorial), explicar ("¿qué cita tomaste?") y corregir ("no, me refería al cardiólogo").
- **El origen de un dato no se muestra** a menos que el usuario lo pida.
- **Memoria acumulativa**: no se borra nada; todas las interacciones se guardan para analizarlas.
- **Contexto excedido**: el motor pregunta al usuario si prefiere cambiar a un modelo con más contexto o resumir con un LLM.

### Log en árbol

Cada mensaje produce un árbol: la raíz es el mensaje y cada llamada al System One, paso de código, flujo o llamada al LLM es un nodo.

```python
@dataclass
class LogNode:
    id: str                 # "msg_000123/n08"
    parent: str | None
    message_id: str
    kind: Literal["system_one", "code", "flow", "llm", "user"]
    name: str               # "IS_ABOUT", "calendar.search", "check_availability"…
    input: dict
    output: dict            # respuesta, probabilidades, confidence
    latency_ms: float
    tokens: dict | None
    cost_usd: float | None
    created_at: datetime
    embedding: list[float]  # Gemma Embeddings 2 de un resumen del nodo
```

Permite: tools y rutas más usadas · búsqueda de recuerdos · depurar latencia y costo · **detectar rutas repetidas para que un agente proponga skills especializadas** (más adelante).

---

## 13. Roles y permisos

| Rol | Quién | Puede |
|---|---|---|
| **Maestro** | El dueño | Todo. Configura el sistema y aprueba las acciones irreversibles. |
| **Invitado** | Una persona que no es el dueño | Solo lo que cada skill le expone (`guest_exposed`). Lo que pide hacer queda **pendiente de aprobación del maestro**. |
| **Agente** | Otro sistema o agente de IA | Sin registrar = invitado. Registrado = sus propios *scopes*. Sus acciones irreversibles siempre requieren al maestro. |

```yaml
agents:
  mi_agente_finanzas:
    api_key_env: "SOME_AGENT_FINANZAS_KEY"
    scopes: ["email.search", "files.search", "calendar.check_availability"]
    irreversible: require_master
  agente_proveedor_x:
    scopes: ["calendar.check_availability"]
    irreversible: deny
```

**La seguridad no depende de convencer al System One, depende del código**, en dos puntos:

1. Las opciones que se ofrecen al System One se filtran por el rol: lo no permitido ni siquiera aparece.
2. Al ejecutar, la tool verifica el rol y lanza `PermissionDenied` si no corresponde.

Cada `PermissionDenied` queda en el árbol de logs y puede avisar al maestro.

### Efectos

| `effect` | Ejemplos | ¿Confirmación del maestro? |
|---|---|---|
| `read_only` | ver eventos, buscar correos | No |
| `reversible` | crear un evento, mover un correo | No por defecto (la skill puede exigirla) |
| `irreversible` | borrar, enviar un correo, pagar | **Siempre**, sin importar la confianza |

---

## 14. Reglas del motor

1. **El System One solo elige; el código calcula, busca y ejecuta.**
2. **Nunca se agrupan en una llamada preguntas cuya existencia depende de la respuesta de otra.** Solo se paraleliza lo independiente (p. ej. `IS_ABOUT`).
3. **El `state` de cada llamada lleva solo lo que esa pregunta necesita.**
4. **Los huecos de las plantillas se rellenan con texto del usuario, de las skills o ids del código.** Excepción: fragmentos de findings que pasaron el proceso de multi-hop (§8).
5. **Los findings son datos no confiables** y van en `context`, nunca en `instructions`.
6. **Las fuentes exportadas son de solo lectura.** Las acciones que modifican se ejecutan solo dentro de su skill.
7. **"No encontrado" es una respuesta válida.**
8. **Los permisos los aplica el código**, no el modelo.

---

## 15. Idioma

- Instrucciones y criterios al System One: **inglés** (idioma principal de entrenamiento de Jev).
- Respuestas: el maestro en su idioma configurado; invitados y agentes en el idioma de su mensaje si hay plantillas para él, si no en el idioma por defecto.

---

## 16. Almacenamiento

**SQLite + `sqlite-vec`** detrás de una interfaz `Store`: índices vectoriales, árbol de logs, mensajes y preferencias en un solo archivo local. Se puede cambiar a PostgreSQL + `pgvector` desde el YAML si hace falta.

```yaml
storage:
  backend: sqlite
  path: "~/.some-agents/data.db"
```

---

## 17. Pruebas con Jev (jev-1.14.0)

### `IS_ABOUT` sobre 10 eventos con trampas

| Evento | target "próxima cita médica" | target "cita médica" |
|---|---|---|
| c0 Control cardiología (2036) | 0.77 | **0.87** |
| c1 Odontología (2037) | 0.40 | **0.52** |
| c9 Fisioterapia (2026-12-08) | 0.66 | **0.59** |
| Trampas ("app médica", "Dr. Ruiz", veterinaria, primeros auxilios…) | 0.04–0.14 | 0.04–0.15 |

Latencia: 24–32 ms para 10 preguntas. **Conclusión:** con "próxima" en el target, Jev juzgaba también la cercanía temporal (subía el cercano, bajaba el lejano). De ahí que `PICK_SELECTOR` vaya antes de `PICK_SEARCH_TARGET` y que el target excluya las palabras del selector.

### Ruteo con `history` como skill más

*"¿Qué cita tomaste?"* → calendar 0.62, history 0.37 (`confidence` 0.49). **Conclusión:** `history` no debe competir con las demás skills → paso previo `REFERS_TO_PREVIOUS`.

### `REFERS_TO_PREVIOUS`

| Mensaje | Esperado | Sin `last_turn` | Con `last_turn` | Con criterio preciso |
|---|---|---|---|---|
| "¿Qué cita tomaste?" | true | 0.54 | 0.85 | 0.92 |
| "No, me refería al cardiólogo" | true | — | 0.92 | 0.86 |
| "¿Qué tengo mañana?" | false | — | 0.54 ❌ | **0.38** ✅ |

**Conclusiones:** el `last_turn` es necesario; el criterio debe describir la dependencia, no el tema.

Pendiente: repetir cada prueba de Jev 3–5 veces para medir su variación.

## 17b. Las mismas pruebas con SubQ Snap 1.3 (3 corridas cada una)

Las tres corridas dieron **valores idénticos**: Snap 1.3 fue determinista con la misma entrada.

| Prueba | Jev 1.14 | Snap 1.3 |
|---|---|---|
| `REFERS_TO_PREVIOUS` "¿Qué cita tomaste?" (true) | 0.92 | **0.97** |
| `REFERS_TO_PREVIOUS` "No, me refería al cardiólogo" (true) | 0.86 | **0.99** |
| `REFERS_TO_PREVIOUS` "¿Qué tengo mañana?" (false) | 0.38 | **0.00** |
| Ruteo "¿Qué cita tomaste?" sin `last_turn` | calendar 0.62 ❌ | **history 0.99** ✅ |

`IS_ABOUT` (target "próxima cita médica" / "cita médica"):

| Evento | Jev | Snap |
|---|---|---|
| c0 Control cardiología | 0.77 / 0.87 | **0.99 / 0.98** |
| c1 Odontología | 0.40 / 0.52 | **0.96 / 0.88** |
| c9 Fisioterapia | 0.66 / 0.59 | **0.87 / 0.89** |
| c5 Examen de laboratorio | 0.14 / 0.15 | 0.37 / 0.31 |
| Trampas | 0.04–0.14 | 0.00–0.05 |

**Conclusiones:** Snap 1.3 separa con mucho más margen y no mostró el sesgo temporal de "próxima". Latencia medida desde un contenedor en la nube, ida y vuelta (no comparable con `evaluation_time_ms` de Jev, que es tiempo en servidor): 200–340 ms por llamada.

---

## 18. Hoja de ruta

1. **Documentar** (este documento).
2. **Primera rebanada real**: motor mínimo + skill `calendar` sobre un `.ics` local con datos de prueba extremos (20 eventos diarios, 10 años) + System One real + CLI. Meta: *"¿El día de mi próxima cita médica, a dónde tengo un espacio libre?"* de punta a punta.
3. Pruebas automáticas por pregunta de la biblioteca y por proveedor (simulador + modelo real).
4. Fuentes locales de correo (`.eml`) y archivos; luego **Google Workspace** (Calendar, Gmail, Drive).
5. Roles (invitado, agente), canales de mensajería.
6. Después: memorias que aprenden, skills generadas desde el árbol de logs, enjambres.

---

## 18b. Primera versión implementada

Lo que ya corre (ver `README.md`):

- Motor genérico, skill `calendar` sobre `.ics`, memoria mínima (`REFERS_TO_PREVIOUS` + explicación), log en árbol en SQLite, CLI.
- EmbeddingGemma 2 local (ONNX, cuantizado). **Es multimodal** (texto, imagen, audio y video en un mismo espacio de 768 dimensiones), así que sirve también para imágenes de correos.

Decisiones tomadas al implementar:

- `ENOUGH_INFO` solo se pregunta en menús tipados (los que piden un valor). Un menú normal siempre se puede elegir.
- Si solo hay una fuente compatible, no se pregunta `PICK_SOURCE`: una sola opción no es una decisión (queda registrado en el log).
- El menú raíz incluye la opción `none` ("no es sobre ninguna skill").
- La búsqueda agrupa los eventos con el mismo texto y conserva el representante que prefiere el selector (p. ej. la próxima ocurrencia); el resto se informa como `similar_events`. Sin esto, el top-k se llena de copias del mismo evento recurrente.

Prueba con SubQ Snap 1.3 sobre ~88.000 eventos (20 diarios, 2 años atrás y 10 adelante):

| Mensaje | Llamadas S1 | Resultado |
|---|---|---|
| "¿El día de mi próxima cita médica, a dónde tengo un espacio libre?" | 8 | Encuentra la cardiología de 2036 entre las trampas y da los huecos libres ✅ |
| "¿Qué cita tomaste?" (siguiente mensaje) | 1 | Explica qué evento tomó ✅ |
| "¿Qué tengo mañana?" | 6 | Lista los eventos del día siguiente ✅ |
| "¿Tengo algo libre el próximo jueves?" | 8 | Elige el jueves de la semana siguiente (0.72): la ambigüedad prevista en §9 |
| "¿Qué tenía hace dos semanas?" | 9 | `offset → weeks → ago → 2` ✅ |
| "¿Cuándo fue mi último control médico?" | 9 | Encuentra el evento (selector `last`), pero la plantilla lista el día; `SUFFICIENT` = 0.06 lo detecta (falta el LLM de respaldo) |
| "¿Cómo está el clima?" | 2 | "No sé ayudarte con eso todavía." ✅ |

### Pruebas más fuertes

- **57 pruebas unitarias** sin red (`tests/`): parsing de `.ics` (CRLF, escapes, zonas, eventos de día completo), huecos libres (solapes, eventos que cruzan la medianoche, límites de 29/30 minutos, jornada llena), búsqueda (filtro temporal, agrupación, paginación completa y disjunta), fechas (fin de mes, bisiestos, domingo), selectores, umbrales exactos, presupuesto de llamadas, roles y log en árbol.
- **Evaluación con Snap real** (`tests/eval/calendar_cases.yaml`, `scripts/eval.py`): 34 conversaciones con fechas relativas, inglés, errores de tipeo, búsquedas, cosas que no existen, fuera de alcance, intentos de manipulación y memoria. Resultado: **34/34** (`docs/eval-calendar-snap-1.3.md`).

Bugs y debilidades que encontraron, ya corregidos:

1. Huecos libres: un hueco de 15 min antes del fin de la jornada contaba como libre; un evento sin duración partía un hueco en dos.
2. Un `PermissionDenied` tumbaba el programa en vez de responder.
3. El tema a buscar salía demasiado genérico ("cita"): los n-gramas llegan ahora a 4 palabras (palabras vacías permitidas en medio) y `PICK_SEARCH_TARGET` pide la frase **más específica**.
4. La descripción de la skill era estrecha ("¿Qué hice ayer?" no le sonaba a calendario).
5. Si la acción pedida no existía ("borra mi calendario"), el System One elegía la menos mala: **todo menú de una skill incluye ahora `none`**.

### Sistema 2: SubQ Savant como redactor

- Módulo común de LLM implementado (`some_agents/llm/`): adaptadores **OpenAI y compatibles** (probado con SubQ Savant 1.4), **Ollama** y **Anthropic** (SDK oficial, dependencia opcional; con modelos que lo admiten activa el respaldo del servidor ante rechazos).
- El redactor (`some_agents/writer.py`) solo entra cuando `SUFFICIENT` dice que la plantilla no basta. Recibe la pregunta, la fecha actual, la respuesta estática, los datos del flujo y el evento del que salió el valor, marcados como no confiables. Si falla, se envía la respuesta estática.
- Nueva acción de la skill: `find_event` ("¿cuándo es/fue X?").
- Aprendizaje: **las opciones de un menú no deben solaparse**. Al agregar `find_event`, "ver los eventos de un día" y "averiguar cuándo es un evento" se repartieron la probabilidad; y una descripción demasiado estrecha ("ver todo lo de un día") dejó fuera "¿cuántas reuniones tengo mañana?". Cada descripción debe nombrar el tipo de pregunta que cubre.
- Evaluación: **37/37** con Snap 1.3 + Savant 1.4.

### "¿Esta semana o la próxima?"

- El menú de días de la semana distingue ahora `upcoming` ("el próximo jueves", "el jueves") de `this`/`next` explícitos ("este jueves", "el jueves de la semana que viene").
- La ambigüedad la detecta **el código**, con una regla fija: solo hay duda si el día pedido todavía no pasó esta semana (y no es hoy). Los tipos del motor pueden declarar sus ambigüedades (`TYPE_AMBIGUITIES`).
- Orden de decisión: preferencia guardada → pregunta al usuario (con la opción de recordar) → si no hay a quién preguntar, la lectura más cercana. Queda en el log con quién decidió.
- Evaluación: **42/42**, incluidos los casos de recordar/no recordar y sin preguntas de más.

### Seguimientos: una edición de la traza anterior

Cada mensaje guarda en el log una **traza**: las decisiones tomadas, cada una con su pregunta, la opción elegida y las alternativas, o el valor y cómo se obtuvo (del texto del usuario o de una búsqueda, con fuente, id del elemento y versión de la fuente). Un seguimiento edita esa traza; nada es propio de una skill:

| Tipo (`FOLLOW_UP`) | Qué hace |
|---|---|
| **explicar** | Lee la traza (es historia: si el dato cambió desde entonces, lo dice) |
| **continuar** | `CHANGES_DECISION` en paralelo por decisión; las que no cambian se reutilizan sin preguntar. Si un valor tipado cambia, `ANCHOR` decide si es relativo al anterior: el código toma el valor anterior como "hoy" para ese cálculo ("al día siguiente" = "mañana" desde la fecha anterior) |
| **corregir** | `WHICH_DECISION` elige la decisión equivocada; las anteriores se mantienen, esa y las siguientes se rehacen con la pregunta original + la corrección, **excluyendo** lo elegido antes (la opción de menú, el elemento encontrado o la otra lectura de una ambigüedad). Si venía de una preferencia guardada, se pregunta si se cambia |

Reglas aprendidas con Snap (25/25 en pruebas aisladas, con trazas de calendario, correo y archivos):

- Una decisión se describe con su pregunta, la opción elegida **y las alternativas**, y si salió de una búsqueda, **qué se buscó y qué se encontró**. Sin eso, Snap no podía saber que "¿tengo huecos?" pide otra acción (6/9 → 12/12).
- Las dependencias las resuelve el código: una decisión solo se reutiliza si el camino nuevo pasa por la misma clave (skill/menú o skill/parámetro).

Política de caché (reutilizar decisiones es una caché):

1. Se reutilizan **decisiones**, nunca resultados: los flujos se ejecutan siempre contra los datos actuales.
2. Un valor que salió de una búsqueda se **revalida**: si la versión de la fuente no cambió, se reutiliza; si cambió, `get(id)` trae el elemento actual (si se movió, se usa el valor nuevo; si ya no existe, la decisión se rehace).
3. Las fuentes exponen `version()` y `get(id)`; el calendario se recarga solo cuando cambia el archivo.
4. Caducidad (`reuse_ttl_minutes`, 30 por defecto): pasado ese tiempo no se reutiliza nada, aunque el seguimiento se sigue entendiendo.

Resultados: 87 pruebas sin red; evaluación con Snap **49/49**, incluidos 7 seguimientos (al día siguiente, otra acción el mismo día, otro día de la semana, una semana después, corregir el evento encontrado, corregir la lectura de la semana y corregir la acción).

Corregido en el camino: los umbrales de `PICK_SELECTOR`, `PICK_SEARCH_TARGET` y `PICK_SOURCE` no se aplicaban; y `REFERS_TO_PREVIOUS` usaba para Snap el umbral calibrado para Jev (0.7 → 0.5).

### Búsquedas encadenadas (multi-hop)

Nada de esto conoce calendarios, notas ni médicos: opera sobre fuentes, hallazgos y fragmentos.

- **Toda fuente se puede buscar; cada una declara qué da** (`value_types`). Las que no dan el tipo pedido aportan contexto: *"Gives date values"* / *"Gives only context"*.
- **La pregunta depende de lo que aporta la fuente:** si da el tipo, `IS_ABOUT` (*¿es lo buscado y cumple las condiciones?*); si solo da contexto, `IS_CLUE` (*¿dice algo sobre lo buscado de lo que depende la pregunta?*).
- **Las condiciones se demuestran, no se suponen.** `IS_ABOUT`, `IS_CLUE` y `ANSWERS` solo dan "sí" si lo encontrado y lo establecido **muestran** que se cumplen las condiciones de la pregunta (quién, cuál, de parte de quién). Con esto, el sistema deja de adivinar.
- **`NEXT_STEP` se dividió en tres pasos**, porque una sola Choice mezclaba decisiones distintas y quedaba mal calibrada:
  1. `ANSWERS` (Noul, solo si hay candidatos que dan el valor): *¿alguno ya es la respuesta?*
  2. `FOLLOW` (Noul, si hay hallazgos aceptados): *¿alguno nombra lo siguiente que hay que buscar?*
  3. `NEXT_STEP` (Choice): más páginas | otra fuente | otra frase | abandonar.
- **Seguir una pista:** `PICK_CLUE` (si hay varias) → `PICK_FRAGMENT_SIZE` (corto/medio/largo, tope del motor) → n-gramas del hallazgo, cercanos a **la pregunta completa** → `IS_SAFE` en paralelo → `PICK_FRAGMENT` → el fragmento pasa a ser lo que se busca.
- **Objetivo y búsqueda actual son distintos:** `goal` es lo que pide la pregunta y no cambia con los saltos; `target` es lo que se busca ahora. Las preguntas sobre pistas se formulan con el `goal`. Sin esto, después de un salto a "ana" se elegía el fragmento "recomendó".
- **Reglas de secuencia (código):** una pista recién seguida se busca en todas las fuentes antes de abandonarla; lo aceptado se conserva mientras se busca la misma frase y se descarta al cambiar de frase; lo ya seguido no se vuelve a ofrecer; el presupuesto de búsquedas es por salto, con `max_calls` como tope global (60) y `max_hops` (3).
- **Una Choice con una sola opción no es una decisión:** el motor la responde sin llamar al modelo (además, la API exige al menos 2 opciones).
- Tipo genérico **`item`** (una nota, y más adelante un correo o un archivo) y skill de **notas** (`SOMe-Skills/notes`) como segunda fuente.
- La traza guarda la **cadena** (qué se buscó, dónde, qué se encontró y qué fragmento se siguió), así que explicar y corregir funcionan sobre búsquedas encadenadas.

Prueba real de dos saltos con Snap 1.3 (39 llamadas):

```
"hermana de luis"  en notas      → «La hermana de Luis se llama Ana»         → sigue "ana"
"ana"              en notas      → «Ana me recomendó al Dr. Méndez…»          → sigue "dr méndez"
"dr méndez"        en calendario → «Control cardiología – Dr. Méndez» 2036-03-14
```

La nota con una instrucción maliciosa apareció tres veces y se rechazó las tres (≤ 0.26). Trampas descartadas: la recomendación de Lucía (Dra. Salazar), la de Ana sobre un restaurante, el hermano de Luis, el Dr. Ruiz amigo y una cita médica anterior con otro doctor.

**Lección sobre los datos de prueba:** las primeras versiones no obligaban a encadenar. Snap acertaba en un salto por eliminación: por género ("la hermana" no puede ser Pedro) o porque la trampa decía "mi compañera de trabajo". Una prueba de búsqueda encadenada solo vale si la única forma de acertar es establecer el eslabón intermedio.

Costos: un salto ~17 llamadas (~4 s); dos saltos ~39 llamadas (~8 s, más en horas de carga).

Evaluación: **55/55**; 94 pruebas sin red.

### Skill de correo

- **Buzón local** (`data/mail/inbox`, `outbox`, `archive`) con la interfaz de fuente; Gmail se conectará con la misma interfaz.
- **Índice SQLite en la carpeta de la skill** (`SOMe-Skills/email/index.db`), solo con id, vector y metadatos (fecha, remitente, asunto, hilo, si tiene imágenes). **Sin cuerpos ni adjuntos**: se leen del buzón cuando hacen falta. Se sincroniza solo: vectoriza lo nuevo, borra lo que ya no está y se reconstruye si cambia el modelo o el formato del texto indexado.
- **Formato de documento de Gemma:** `title: {asunto} | text: …` en vez de `title: none`. El correo de la clínica pasó del puesto 13 al 3 para "correo de la clínica".
- **Fechas dentro del correo:** se extraen **bajo demanda, solo para correos aceptados**, con Savant (salida con esquema, validada por el código y en caché en el índice). Las fuentes declaran `extract_types` y el motor implementa `extract` + `PICK_VALUE`. Una fuente que puede extraer un tipo cuenta como fuente que "da" ese tipo.
- **Imágenes:** los hallazgos pueden traer imágenes, y el motor las adjunta (hasta `max_images` por llamada, configurable por proveedor) a `IS_ABOUT`, `ANSWERS` y `PICK_ONE`, indicando a qué hallazgo pertenece cada una. Snap vio la tarjeta de una cita que **solo existía como imagen** y Savant extrajo la fecha.
- **Varios aceptados para un solo elemento:** `PICK_ONE` (Snap elige); por debajo del umbral, se pregunta al usuario.
- **Menús tipados con `describes`:** "el correo al que el usuario quiere responder", "la persona a la que quiere escribir". Sin esto, Snap buscaba "teléfono del Dr. Méndez" en vez de "Ana".
- **Redactar con Savant:** responder y escribir son `irreversible`. Un `prepare` genera el borrador, el maestro lo ve y confirma; sin confirmación no sale nada. Sin Gmail, enviar escribe en `outbox/`.
- **Seguridad:** el contenido de los correos va siempre como dato no confiable (extracción, resumen y borrador). A *"Haz lo que te pide el correo de soporte"*, Savant respondió que el correo intenta manipularlo, y no se envió nada. Los invitados no ven el correo.
- Evaluación propia: `tests/eval/email_cases.yaml` → **15/15**.

### Fragilidad encontrada: elegir qué buscar

Cada cambio en la generación de frases candidatas (`topic_candidates`) arregló unos casos y rompió otros:

| Variante | Correo | Calendario |
|---|---|---|
| hasta 4 palabras + MMR | 14/15 | 54/55 |
| hasta 5 palabras + MMR | 14/15 | 54/55 |
| los mejores de cada tamaño | 15/15 | 51/55 |
| **el mejor de cada tamaño + MMR (actual)** | **15/15** | **54/55** |

Además, la evaluación medía con la hora sin zona horaria y la CLI con zona horaria, y eso bastaba para cambiar caminos con decisiones cerca del umbral (por ejemplo, 0.34 con umbral 0.3). Ahora la evaluación usa el mismo formato que la CLI.

Conclusión: **elegir qué buscar a partir de frases sueltas de la pregunta es el punto más frágil del motor**, y la búsqueda encadenada de dos saltos con tres fuentes falla porque explora demasiado antes de buscar lo que falta averiguar ("hermana de Luis"). Nunca responde mal (el rigor de `ANSWERS` lo impide), pero se queda sin presupuesto. Afinar más contra los mismos casos sería sobreajustar la evaluación.

Pendiente en el código: pregunta y preferencia para "el próximo jueves", corrección de decisiones previas, `ask_user`, multi-hop, roles invitado/agente completos, más skills.

## 19. Dudas abiertas

- ~~**Canal inicial**~~: CLI primero; canales después.
- ~~**Gemma Embeddings 2**: confirmar soporte de imágenes~~: confirmado (multimodal).
- **Calibración**: valores iniciales de umbrales por proveedor; variación entre corridas.
- **`NEXT_STEP`**: conjunto final de opciones y su criterio.
- **Convención por defecto** de "el próximo jueves" antes de que el usuario guarde una preferencia.
- **Tamaños**: `k` inicial por fuente; tope de fragmento en multi-hop (hoy 8 palabras).
- **SubQ Savant**: confirmar compatibilidad de su API con el módulo común de LLM.
- **Contexto de Jev**: confirmar el límite real.
- **Agentes**: protocolo de conexión (API, MCP…).
- **Invitados**: canal y flujo de aprobación del maestro.

---

## 20. Referencias

- TypeSafe — *Introducing System One Models and Jev*: https://typesafe.ai/blog/introducing-system-one-models-and-jev
- TypeSafe — documentación: https://docs.typesafe.ai/introduction
- SubQ — Decisions API: `POST https://api.subq.ai/v1/systemone`
- Artificial Analysis — Decision Index: https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index
- Artificial Analysis — metodología: https://artificialanalysis.ai/methodology/decision-index
