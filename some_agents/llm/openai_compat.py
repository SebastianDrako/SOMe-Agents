"""OpenAI Chat Completions format. Works with OpenAI and compatible APIs (e.g. SubQ Savant)."""

from __future__ import annotations

import json
import os

import httpx

from . import LLMError, Part


class OpenAICompatClient:
    def __init__(self, model: str, base_url: str | None, api_key_env: str | None, timeout_s: float, max_tokens: int):
        self.model = model
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key_env = api_key_env
        self.max_tokens = max_tokens
        self._http = httpx.Client(timeout=timeout_s)

    def _headers(self) -> dict:
        key = os.environ.get(self.api_key_env or "", "") or "proxy-injected"
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    @staticmethod
    def _content(parts: list[Part]) -> list[dict]:
        out = []
        for p in parts:
            if p.kind == "text":
                out.append({"type": "text", "text": p.text})
            else:
                out.append({"type": "image_url", "image_url": {"url": f"data:{p.mime};base64,{p.b64()}"}})
        return out

    def _chat(self, system: str, parts: list[Part], **extra) -> str:
        body = {"model": self.model, "max_tokens": self.max_tokens,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": self._content(parts)}], **extra}
        r = self._http.post(f"{self.base_url}/chat/completions", json=body, headers=self._headers())
        if r.is_error:
            raise LLMError(f"{r.status_code}: {r.text[:300]}")
        msg = r.json()["choices"][0]["message"]
        if msg.get("refusal"):
            raise LLMError(f"refusal: {msg['refusal']}")
        return msg.get("content") or ""

    def write(self, system: str, content: list[Part]) -> str:
        return self._chat(system, content).strip()

    def extract(self, system: str, content: list[Part], schema: dict) -> dict:
        text = self._chat(system, content, response_format={
            "type": "json_schema", "json_schema": {"name": "extraction", "strict": True, "schema": schema}})
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON from model: {text[:200]}") from e
