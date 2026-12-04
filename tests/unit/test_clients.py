from pathlib import Path
from typing import Any

import pytest
import requests

from researchdesk.config import Settings
from researchdesk.llm import clients


class Resp:
    def __init__(self, code: int, body: dict[str, Any] | None = None) -> None:
        self.status_code, self._body, self.headers = code, body or {}, {}

    def json(self) -> dict[str, Any]:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


OK = {"model": "m", "choices": [{"message": {"content": "{}"}}],
      "usage": {"prompt_tokens": 3, "completion_tokens": 1}}
S = Settings(Path("."), "groq", "k", "m", "http://x", None)


def test_groq_retries_dropped_connection_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def post(*a: Any, **k: Any) -> Resp:
        calls.append(1)
        if len(calls) < 3:
            raise requests.ConnectionError("remote closed")
        return Resp(200, OK)

    monkeypatch.setattr(clients.requests, "post", post)
    monkeypatch.setattr(clients.time, "sleep", lambda s: None)
    r = clients.GroqClient(S).chat("sys", "user")
    assert len(calls) == 3 and r.prompt_tokens == 3


def test_groq_gives_up_after_max_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    def post(*a: Any, **k: Any) -> Resp:
        raise requests.ConnectionError("down")

    monkeypatch.setattr(clients.requests, "post", post)
    monkeypatch.setattr(clients.time, "sleep", lambda s: None)
    with pytest.raises(requests.ConnectionError):
        clients.GroqClient(S).chat("sys", "user")


def test_groq_retries_server_error(monkeypatch: pytest.MonkeyPatch) -> None:
    seq = [Resp(503), Resp(200, OK)]
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: seq.pop(0))
    monkeypatch.setattr(clients.time, "sleep", lambda s: None)
    assert clients.GroqClient(S).chat("sys", "user").model == "m"
