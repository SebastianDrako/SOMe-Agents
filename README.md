# SOMe-Agents
System One Model Agents (SOMe Agents)

Un agente doméstico cuya "cabeza" es un modelo **System One** (un modelo de decisión compatible con la API de TypeSafe, como Jev o SubQ Snap) en vez de un LLM. El System One solo elige; el código calcula, busca y ejecuta.

La propuesta completa está en [`docs/propuesta.md`](docs/propuesta.md).

## Estado

Primera versión de punta a punta:

- Motor genérico (`some_agents/engine.py`): menús, menús tipados (fechas), investigación en fuentes, `NEXT_STEP`, respuesta con revisión `SUFFICIENT`.
- Skill `calendar` sobre un archivo `.ics` local, con búsqueda híbrida (filtro temporal + EmbeddingGemma 2).
- Redactor (Sistema 2) con SubQ Savant cuando la plantilla no basta; módulo común de LLM (OpenAI y compatibles, Ollama, Anthropic).
- Búsquedas encadenadas entre fuentes (multi-hop) y skill de notas como segunda fuente.
- Skill de correo: índice vectorial mínimo en la carpeta de la skill, fechas extraídas con Savant (también de imágenes), resumir, responder y escribir con confirmación, archivar.
- Memoria mínima: `REFERS_TO_PREVIOUS` + explicación del mensaje anterior.
- Log en árbol en SQLite.
- CLI.
- Skill `browser`: el agente principal navega él mismo por páginas web, de solo lectura ([cómo funciona](docs/skill-navegador.md)).
- Prototipo de navegador (`some_agents/browser/`): traduce páginas a texto y acciones. Incluye un ciclo de solo lectura para buscar un dato ([diseño](docs/navegador-solo-lectura.md)), probado con Snap en sitios reales. Resultados en [`docs/eval-browser.md`](docs/eval-browser.md).

## Uso

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# Datos de prueba: 20 eventos diarios, 2 años atrás y 10 adelante (~88.000 eventos), y notas con pistas y trampas
python scripts/generate_calendar.py
python scripts/generate_notes.py
python scripts/generate_mail.py

# Llaves (ver config.yaml): SUBQ_API_KEY (Snap y Savant) o JEV_API_KEY.
# Para el proveedor anthropic: pip install anthropic
export SUBQ_API_KEY=...

python -m some_agents --debug --now 2026-12-07T10:00
```

La primera ejecución descarga EmbeddingGemma 2 (ONNX, ~320 MB) y vectoriza los eventos; luego queda en caché en `data/some.db`.

Opciones: `--debug` muestra cada decisión, `--now` fija la fecha actual, `--role master|guest|agent`, `-m "mensaje"` envía un solo mensaje.

Para correr las evaluaciones con el System One real: `python scripts/eval.py` (calendario) y `python scripts/eval.py --cases tests/eval/email_cases.yaml` (correo).

## Pruebas

```bash
python -m pytest -q tests
```

Las pruebas usan un System One simulado y un embedder de hash: no gastan créditos ni descargan modelos.
