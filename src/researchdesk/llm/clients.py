"""Minimal hand-written chat clients for Groq (OpenAI-compatible API) and Ollama.

Each call returns the text plus what the evaluations need: latency measured by our own
client, token counts as reported by the server, and the exact model ID. Keys are read
from settings and never logged.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import requests

from researchdesk.config import Settings

MAX_ATTEMPTS = 5
BACKOFF_S = 2.0  # waits 2, 4, 8, 16 s between attempts
MAX_RETRY_WAIT_S = 120.0


class DailyQuotaError(RuntimeError):
    """Raised when the provider asks us to wait longer than a single-run window."""


@dataclass(frozen=True)
class ChatResult:
    provider: str
    model: str
    text: str
    latency_s: float
    prompt_tokens: int | None
    completion_tokens: int | None
    raw_usage: dict[str, Any]


class TokenRateLimiter:
    """Keeps the tokens sent in any 60-second window under `tokens_per_minute`."""

    def __init__(self, tokens_per_minute: int) -> None:
        self.tpm = tokens_per_minute
        self.window: deque[tuple[float, int]] = deque()

    def wait(self, tokens: int) -> None:
        while True:
            now = time.monotonic()
            while self.window and now - self.window[0][0] > 60:
                self.window.popleft()
            if sum(t for _, t in self.window) + tokens <= self.tpm or not self.window:
                self.window.append((now, tokens))
                return
            time.sleep(max(0.5, 60 - (now - self.window[0][0])))


class GroqClient:
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, settings: Settings, model: str | None = None, tpm: int = 7000) -> None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not set in .env")
        self._key = settings.groq_api_key
        self.model = model or settings.groq_model or ""
        self.limiter = TokenRateLimiter(tpm)

    def chat(self, system: str, user: str, json_mode: bool = True,
             est_tokens: int = 800) -> ChatResult:
        self.limiter.wait(est_tokens)
        body: dict[str, Any] = {"model": self.model, "temperature": 0,
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(MAX_ATTEMPTS):
            t = time.perf_counter()
            try:
                r = requests.post(self.URL, json=body, timeout=120,
                                  headers={"Authorization": f"Bearer {self._key}"})
            except (requests.ConnectionError, requests.Timeout):
                if attempt == MAX_ATTEMPTS - 1:
                    raise
                time.sleep(BACKOFF_S * 2 ** attempt)  # dropped connection: back off, retry
                continue
            latency = time.perf_counter() - t
            if r.status_code == 429:
                wait = float(r.headers.get("retry-after", "10"))
                if wait > MAX_RETRY_WAIT_S:
                    raise DailyQuotaError(f"Groq rate limit requires waiting {wait:.0f}s")
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(wait)
                    continue
            if r.status_code >= 500 and attempt < MAX_ATTEMPTS - 1:
                time.sleep(BACKOFF_S * 2 ** attempt)
                continue
            r.raise_for_status()
            j = r.json()
            u = j.get("usage", {})
            return ChatResult("groq", j.get("model", self.model),
                              j["choices"][0]["message"]["content"] or "", round(latency, 3),
                              u.get("prompt_tokens"), u.get("completion_tokens"), u)
        raise RuntimeError("Groq request failed after retries")


class OllamaClient:
    def __init__(self, settings: Settings, model: str | None = None) -> None:
        self.base = settings.ollama_base_url
        self.model = model or settings.ollama_model or ""

    def chat(self, system: str, user: str, json_schema: dict[str, Any] | None = None,
             est_tokens: int = 0, max_tokens: int = 1024) -> ChatResult:
        body: dict[str, Any] = {"model": self.model, "stream": False, "think": False,
                                "options": {"temperature": 0, "seed": 0,
                                            "num_ctx": 8192, "num_predict": max_tokens},
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": user}]}
        if json_schema is not None:
            body["format"] = json_schema
        t = time.perf_counter()
        r = requests.post(f"{self.base}/api/chat", json=body, timeout=600)
        latency = time.perf_counter() - t
        r.raise_for_status()
        j = r.json()
        usage = {k: j.get(k) for k in ("prompt_eval_count", "eval_count", "total_duration",
                                        "load_duration", "eval_duration")}
        return ChatResult("ollama", self.model, j["message"]["content"], round(latency, 3),
                          j.get("prompt_eval_count"), j.get("eval_count"), usage)
