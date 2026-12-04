"""Runtime configuration.

Values come from environment variables, optionally loaded from a `.env` file at the
repository root. Nothing secret is ever hard-coded or committed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def find_repo_root(start: Path | None = None) -> Path:
    """Walk up from `start` until a directory containing pyproject.toml is found."""
    here = (start or Path(__file__)).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "pyproject.toml").is_file():
            return candidate
    raise FileNotFoundError("Could not locate repository root (no pyproject.toml found).")


@dataclass(frozen=True)
class Settings:
    root: Path
    llm_provider: str
    groq_api_key: str | None
    groq_model: str | None
    ollama_base_url: str
    ollama_model: str | None

    @property
    def data_raw(self) -> Path:
        return self.root / "data" / "raw"

    @property
    def data_curated(self) -> Path:
        return self.root / "data" / "curated"

    @property
    def db_path(self) -> Path:
        return self.root / "data" / "db" / "researchdesk.sqlite"

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def load_settings(root: Path | None = None) -> Settings:
    """Load settings from the environment (and `.env` if present)."""
    repo = root or find_repo_root()
    load_dotenv(repo / ".env", override=False)
    provider = (os.getenv("LLM_PROVIDER") or "ollama").strip().lower()
    if provider not in {"groq", "ollama"}:
        raise ValueError(f"LLM_PROVIDER must be 'groq' or 'ollama', got {provider!r}")
    return Settings(
        root=repo,
        llm_provider=provider,
        groq_api_key=_blank_to_none(os.getenv("GROQ_API_KEY")),
        groq_model=_blank_to_none(os.getenv("GROQ_MODEL")),
        ollama_base_url=(os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").rstrip("/"),
        ollama_model=_blank_to_none(os.getenv("OLLAMA_MODEL")),
    )
