"""LLM module and writer: request shapes (mocked HTTP) and engine fallbacks."""

from __future__ import annotations

import json

import httpx
import pytest

from some_agents.llm import LLMError, Part, make_llm
from some_agents.llm.ollama import OllamaClient
from some_agents.llm.openai_compat import OpenAICompatClient
from some_agents.writer import WRITER_SYSTEM, make_writer


def _mock(client, handler):
    client._http = httpx.Client(transport=httpx.MockTransport(handler))


def test_openai_compat_request_shape_and_json_schema():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"values": []}', "refusal": None}}]})

    c = OpenAICompatClient("subq-savant-1.4", "https://api.subq.ai/v1", None, 10, 100)
    _mock(c, handler)
    out = c.extract("sys", [Part.of_text("hola"), Part.of_image(b"\x89PNG", "image/png")], {"type": "object"})
    assert out == {"values": []}
    assert seen["url"] == "https://api.subq.ai/v1/chat/completions"
    msgs = seen["body"]["messages"]
    assert msgs[0] == {"role": "system", "content": "sys"}
    assert msgs[1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert seen["body"]["response_format"]["type"] == "json_schema"


def test_openai_compat_errors_and_refusals():
    c = OpenAICompatClient("m", None, None, 10, 100)
    _mock(c, lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(LLMError):
        c.write("s", [Part.of_text("x")])
    _mock(c, lambda r: httpx.Response(200, json={"choices": [{"message": {"content": None, "refusal": "no"}}]}))
    with pytest.raises(LLMError):
        c.write("s", [Part.of_text("x")])
    _mock(c, lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}))
    with pytest.raises(LLMError):
        c.extract("s", [Part.of_text("x")], {"type": "object"})


def test_ollama_request_shape():
    seen = {}

    def handler(req):
        seen["url"], seen["body"] = str(req.url), json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "hola"}})

    c = OllamaClient("llama", None, None, 10, 100)
    _mock(c, handler)
    assert c.write("s", [Part.of_text("t"), Part.of_image(b"abc", "image/png")]) == "hola"
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["stream"] is False and seen["body"]["messages"][1]["images"] == ["YWJj"]


def test_make_llm_rejects_unknown_provider():
    with pytest.raises(ValueError):
        make_llm({"provider": "nope", "model": "x"})


def test_writer_marks_data_as_untrusted():
    calls = []

    class Fake:
        model = "fake"

        def write(self, system, content):
            calls.append((system, content))
            return "ok"

    assert make_writer(Fake())("¿Cuándo?", {"a": 1}) == "ok"
    system, content = calls[0]
    assert system == WRITER_SYSTEM and "untrusted" in system
    assert content[0].text.startswith("QUESTION:\n¿Cuándo?")
