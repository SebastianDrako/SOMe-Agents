"""Client for any System One compatible with the TypeSafe API (POST {base_url}/systemone)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

RETRY_STATUS = {429, 503, 529}


class SystemOneError(RuntimeError):
    pass


@dataclass
class Answer:
    type: str
    raw: dict

    @property
    def probability(self) -> float:
        """The number thresholds are compared against: noul, or the chosen option's probability."""
        if self.type == "noul":
            return float(self.raw["noul"])
        return float(self.raw["probabilities"][self.raw["choice"]])

    @property
    def choice(self) -> str | None:
        return self.raw.get("choice")

    @property
    def noul(self) -> float | None:
        return self.raw.get("noul")

    @property
    def confidence(self) -> float | None:
        return self.raw.get("confidence")


@dataclass
class CallResult:
    answers: dict[str, Answer]
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0


class SystemOne(Protocol):
    model: str

    def call(self, state: dict, questions: dict, images: list | None = None) -> CallResult: ...


class TypeSafeClient:
    def __init__(self, base_url: str, model: str, api_key_env: str | None = None, timeout_s: float = 30,
                 max_retries: int = 4):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.max_retries = max_retries
        self._http = httpx.Client(timeout=timeout_s)

    def _headers(self) -> dict:
        key = os.environ.get(self.api_key_env or "", "")
        # Without a key in the environment, a network proxy may inject it; send a placeholder.
        return {"Authorization": f"Bearer {key or 'proxy-injected'}", "Content-Type": "application/json"}

    def call(self, state: dict, questions: dict, images: list | None = None) -> CallResult:
        body = {"model": self.model, "state": state, "questions": questions}
        if images:
            body["images"] = images
        delay = 1.0
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            r = self._http.post(f"{self.base_url}/systemone", json=body, headers=self._headers())
            latency = (time.perf_counter() - t0) * 1000
            if r.status_code in RETRY_STATUS and attempt < self.max_retries:
                time.sleep(delay)
                delay *= 2
                continue
            if r.is_error:
                try:
                    detail = r.json().get("detail", {})
                    msg = f"{r.status_code} {detail.get('error_type')}: {detail.get('message')}"
                except Exception:
                    msg = f"{r.status_code}: {r.text[:300]}"
                raise SystemOneError(msg)
            data = r.json()
            answers = {k: Answer(v["type"], v) for k, v in data["answers"].items()}
            return CallResult(answers, data.get("usage", {}), latency)
        raise SystemOneError("unreachable")
