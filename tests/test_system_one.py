"""The adapters, against a fake server: what is sent and what is understood."""
import json

import httpx
import pytest
import yaml

from some_agents import questions as Q
from some_agents.system_one import GeminiDecisionsClient, SystemOneError, TypeSafeClient, make_system_one


def client(provider, reply, status=200):
    c, sent = make_system_one(provider), []

    def handler(request):
        sent.append(request)
        return httpx.Response(status, json=reply)
    c._http = httpx.Client(transport=httpx.MockTransport(handler))
    return c, sent


GEMINI = {"api": "gemini", "base_url": "https://g/v1beta", "model": "gemini-decision-2", "api_key_env": "NO_SUCH_KEY", "capacity": {"questions": 1000}}


def test_gemini_speaks_its_own_format():
    c, sent = client(GEMINI, {"answers": {"q0": {"type": "noul", "noul": 0.9, "confidence": 0.9},
                                          "q1": {"type": "choice", "choice": "a", "probabilities": {"a": 0.8, "b": 0.2}, "confidence": 0.8}},
                              "usage": {"total_input_tokens": 10, "total_output_tokens": 0}})
    r = c.call({"question": "¿Sí?"}, {"is_mail:1/ñ": Q.noul("ok?", "yes", "no"), "pick": Q.choice("which?", {"a": None, "b": "B"})},
               [{"mediaType": "image/png", "base64": "AA=="}])
    body = json.loads(sent[0].content)
    assert sent[0].url == "https://g/v1beta/decisions" and "x-goog-api-key" in sent[0].headers and "authorization" not in sent[0].headers
    assert json.loads(body["input"][0]["text"]) == {"question": "¿Sí?"} and body["input"][1]["mime_type"] == "image/png"
    assert body["questions"]["q0"]["criteria"] == {"true_description": "yes", "false_description": "no"}
    assert body["questions"]["q1"]["criteria"] == {"a": "", "b": "B"}
    assert r.answers["is_mail:1/ñ"].probability == 0.9 and r.answers["pick"].choice == "a" and r.usage["input_tokens"] == 10


def test_gemini_errors_are_readable():
    c, _ = client(GEMINI, {"error": {"code": "safety", "message": "blocked"}}, 400)
    with pytest.raises(SystemOneError, match="400 safety: blocked"):
        c.call({}, {"q": Q.noul("?", "y", "n")})


def test_typesafe_format_is_unchanged():
    c, sent = client({"base_url": "https://t/v1", "model": "m"}, {"answers": {"x": {"type": "noul", "noul": 0.1}}})
    q = {"x": Q.noul("?", "y", "n")}
    assert c.call({"a": 1}, q).answers["x"].probability == 0.1
    assert sent[0].url == "https://t/v1/systemone" and json.loads(sent[0].content) == {"model": "m", "state": {"a": 1}, "questions": q}


def test_providers_of_the_configuration():
    from pathlib import Path
    cfg = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())["system_one"]["providers"]
    made = {k: make_system_one(v) for k, v in cfg.items()}
    assert {k: type(v) for k, v in made.items()} == {"jev": TypeSafeClient, "snap": TypeSafeClient, "gemini": GeminiDecisionsClient}
    assert made["jev"].capacity.options == 255 and made["snap"].capacity.options == 2500 and made["gemini"].capacity.questions == 1000
