"""Anthropic Messages API through the official SDK (optional dependency: `pip install anthropic`)."""

from __future__ import annotations

import json
import os

from . import LLMError, Part

# Models that accept server-side refusal fallbacks with the "default" routing.
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5", "claude-sonnet-5-5")


class AnthropicClient:
    def __init__(self, model: str, base_url: str | None, api_key_env: str | None, timeout_s: float,
                 max_tokens: int, fallbacks: bool = True, effort: str | None = None):
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise LLMError("provider 'anthropic' needs the SDK: pip install anthropic") from e
        key = os.environ.get(api_key_env) if api_key_env else None
        kwargs = {"timeout": timeout_s}
        if key:
            kwargs["api_key"] = key  # otherwise the SDK resolves credentials from the environment
        if base_url:
            kwargs["base_url"] = base_url
        self._client = anthropic.Anthropic(**kwargs)
        self.model = model
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks and model in _FALLBACK_MODELS
        self.effort = effort

    @staticmethod
    def _content(parts: list[Part]) -> list[dict]:
        blocks = [{"type": "image", "source": {"type": "base64", "media_type": p.mime, "data": p.b64()}}
                  for p in parts if p.kind == "image"]
        blocks += [{"type": "text", "text": p.text} for p in parts if p.kind == "text"]
        return blocks

    def _create(self, system: str, parts: list[Part], output_format: dict | None = None) -> str:
        output_config = {}
        if self.effort:
            output_config["effort"] = self.effort
        if output_format:
            output_config["format"] = output_format
        params = {"model": self.model, "max_tokens": self.max_tokens, "system": system,
                  "messages": [{"role": "user", "content": self._content(parts)}]}
        if output_config:
            params["output_config"] = output_config
        if self.fallbacks:
            resp = self._client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                     **params)
        else:
            resp = self._client.messages.create(**params)
        if resp.stop_reason == "refusal":
            raise LLMError("refusal")
        return next((b.text for b in resp.content if b.type == "text"), "")

    def write(self, system: str, content: list[Part]) -> str:
        return self._create(system, content).strip()

    def extract(self, system: str, content: list[Part], schema: dict) -> dict:
        text = self._create(system, content, {"type": "json_schema", "schema": schema})
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON from model: {text[:200]}") from e
