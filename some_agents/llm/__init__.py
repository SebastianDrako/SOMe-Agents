"""Common LLM module (System 2). One neutral interface; one adapter per API format.

Providers: "openai" (OpenAI and compatible APIs, e.g. SubQ Savant), "ollama", "anthropic".
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass
class Part:
    """Neutral content. Each adapter translates it to its own format."""

    kind: Literal["text", "image"]
    text: str | None = None
    image_bytes: bytes | None = None
    mime: str | None = None

    @staticmethod
    def of_text(text: str) -> "Part":
        return Part("text", text=text)

    @staticmethod
    def of_image(data: bytes, mime: str) -> "Part":
        return Part("image", image_bytes=data, mime=mime)

    def b64(self) -> str:
        return base64.standard_b64encode(self.image_bytes or b"").decode("ascii")


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    model: str

    def write(self, system: str, content: list[Part]) -> str: ...

    def extract(self, system: str, content: list[Part], schema: dict) -> dict: ...


def make_llm(cfg: dict) -> LLMClient:
    provider = cfg.get("provider", "openai")
    if provider == "openai":
        from .openai_compat import OpenAICompatClient
        return OpenAICompatClient(**_common(cfg))
    if provider == "ollama":
        from .ollama import OllamaClient
        return OllamaClient(**_common(cfg))
    if provider == "anthropic":
        from .anthropic_client import AnthropicClient
        return AnthropicClient(**_common(cfg), fallbacks=cfg.get("fallbacks", True), effort=cfg.get("effort"))
    raise ValueError(f"unknown LLM provider {provider!r}")


def _common(cfg: dict) -> dict:
    return {"model": cfg["model"], "base_url": cfg.get("base_url"), "api_key_env": cfg.get("api_key_env"),
            "timeout_s": cfg.get("timeout_s", 60), "max_tokens": cfg.get("max_tokens", 4096)}
