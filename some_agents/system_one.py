"""Client for any System One compatible with the TypeSafe API (POST {base_url}/systemone)."""

from __future__ import annotations

import json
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


@dataclass
class Capacity:
    """What a provider accepts in one request (its documentation, December 2026). Used to split, never to discard."""
    options: int = 255                 # per choice question
    questions: int = 10_000            # per request; Jev has no limit of its own
    request_tokens: int = 64_000       # state and all the questions
    question_tokens: int = 32_000      # state and any one question


class SystemOne(Protocol):
    model: str

    def call(self, state: dict, questions: dict, images: list | None = None) -> CallResult: ...


class TypeSafeClient:
    def __init__(self, base_url: str, model: str, api_key_env: str | None = None, timeout_s: float = 30,
                 max_retries: int = 4, capacity: Capacity | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.max_retries = max_retries
        self.capacity = capacity or Capacity()
        self._http = httpx.Client(timeout=timeout_s)

    def _headers(self) -> dict:
        key = os.environ.get(self.api_key_env or "", "")
        # Without a key in the environment, a network proxy may inject it; send a placeholder.
        return {"Authorization": f"Bearer {key or 'proxy-injected'}", "Content-Type": "application/json"}

    path = "/systemone"

    def _body(self, state: dict, questions: dict, images: list | None) -> dict:
        body = {"model": self.model, "state": state, "questions": questions}
        if images:
            body["images"] = images
        return body

    def _error(self, r: httpx.Response) -> str:
        detail = r.json().get("detail", {})
        return f"{r.status_code} {detail.get('error_type')}: {detail.get('message')}"

    def _result(self, data: dict, questions: dict, latency: float) -> CallResult:
        return CallResult({k: Answer(v["type"], v) for k, v in data["answers"].items()}, data.get("usage", {}), latency)

    def call(self, state: dict, questions: dict, images: list | None = None) -> CallResult:
        body = self._body(state, questions, images)
        delay = 1.0
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            r = self._http.post(f"{self.base_url}{self.path}", json=body, headers=self._headers())
            latency = (time.perf_counter() - t0) * 1000
            if r.status_code in RETRY_STATUS and attempt < self.max_retries:
                time.sleep(delay)
                delay *= 2
                continue
            if r.is_error:
                try:
                    msg = self._error(r)
                except Exception:
                    msg = f"{r.status_code}: {r.text[:300]}"
                raise SystemOneError(msg)
            return self._result(r.json(), questions, latency)
        raise SystemOneError("unreachable")


class GeminiDecisionsClient(TypeSafeClient):
    """Google's Decisions API: the same questions and answers, written another way."""

    path = "/decisions"

    def _headers(self) -> dict:
        return {"x-goog-api-key": os.environ.get(self.api_key_env or "", "") or "proxy-injected", "Content-Type": "application/json"}

    def _body(self, state: dict, questions: dict, images: list | None) -> dict:
        out = {}
        for i, q in enumerate(questions.values()):  # its keys only admit [A-Za-z0-9_-]; ours may hold any id
            c = q.get("criteria")
            if q["type"] == "noul" and c:
                c = {"true_description": c["true"], "false_description": c["false"]}
            elif q["type"] == "choice":
                c = {k: v or "" for k, v in c.items()}
            out[f"q{i}"] = {"type": q["type"], "instructions": q["instructions"], **({"criteria": c} if c else {})}
        blocks = [{"type": "text", "text": json.dumps(state, ensure_ascii=False)}]
        blocks += [{"type": "image", "data": i["base64"], "mime_type": i["mediaType"]} for i in images or []]
        return {"model": self.model, "input": blocks, "questions": out}

    def _error(self, r: httpx.Response) -> str:
        e = r.json().get("error", {})
        return f"{r.status_code} {e.get('code')}: {e.get('message')}"

    def _result(self, data: dict, questions: dict, latency: float) -> CallResult:
        answers = {k: Answer(data["answers"][f"q{i}"]["type"], data["answers"][f"q{i}"]) for i, k in enumerate(questions)}
        u = data.get("usage", {})
        return CallResult(answers, {"input_tokens": u.get("total_input_tokens"), "output_tokens": u.get("total_output_tokens"), **u}, latency)


def make_system_one(provider: dict) -> TypeSafeClient:
    """A provider of config.yaml. `api`: typesafe (Jev, Snap and compatible ones) or gemini."""
    kind = {"typesafe": TypeSafeClient, "gemini": GeminiDecisionsClient}[provider.get("api", "typesafe")]
    return kind(provider["base_url"], provider["model"], provider.get("api_key_env"), capacity=Capacity(**provider.get("capacity", {})))
