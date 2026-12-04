from pathlib import Path

import pytest

from researchdesk.config import find_repo_root, load_settings


def test_find_repo_root_locates_pyproject() -> None:
    root = find_repo_root()
    assert (root / "pyproject.toml").is_file()


def test_defaults_without_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    for key in ("LLM_PROVIDER", "GROQ_API_KEY", "GROQ_MODEL", "OLLAMA_BASE_URL", "OLLAMA_MODEL"):
        monkeypatch.delenv(key, raising=False)
    s = load_settings(tmp_path)
    assert s.llm_provider == "ollama"
    assert s.groq_api_key is None
    assert s.ollama_base_url == "http://127.0.0.1:11434"
    assert s.db_path == tmp_path / "data" / "db" / "researchdesk.sqlite"


def test_blank_key_is_treated_as_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    assert load_settings(tmp_path).groq_api_key is None


def test_rejects_unknown_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError):
        load_settings(tmp_path)
