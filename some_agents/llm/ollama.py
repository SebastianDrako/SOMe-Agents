"""Ollama native chat API (/api/chat), for local models."""

from __future__ import annotations

import json

import httpx

from . import LLMError, Part


class OllamaClient:
    def __init__(self, model: str, base_url: str | None, api_key_env: str | None, timeout_s: float, max_tokens: int):
        self.model = model
        self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        self.max_tokens = max_tokens
        self._http = httpx.Client(timeout=timeout_s)

    def _chat(self, system: str, parts: list[Part], fmt: dict | None = None) -> str:
        text = "\n\n".join(p.text for p in parts if p.kind == "text")
        images = [p.b64() for p in parts if p.kind == "image"]
        user = {"role": "user", "content": text}
        if images:
            user["images"] = images
        body = {"model": self.model, "stream": False, "options": {"num_predict": self.max_tokens},
                "messages": [{"role": "system", "content": system}, user]}
        if fmt:
            body["format"] = fmt
        r = self._http.post(f"{self.base_url}/api/chat", json=body)
        if r.is_error:
            raise LLMError(f"{r.status_code}: {r.text[:300]}")
        return r.json()["message"]["content"]

    def write(self, system: str, content: list[Part]) -> str:
        return self._chat(system, content).strip()

    def extract(self, system: str, content: list[Part], schema: dict) -> dict:
        text = self._chat(system, content, fmt=schema)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON from model: {text[:200]}") from e
