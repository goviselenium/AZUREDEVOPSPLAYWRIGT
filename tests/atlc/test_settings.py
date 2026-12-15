"""Unit tests: env-driven ATLC settings."""


import pytest
from pydantic import ValidationError

from atlc.settings import ATLCSettings, LLMBackendKind


@pytest.fixture(autouse=True)
def _clean_atlc_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove ATLC_* environment variables so tests assert true defaults."""
    import os

    for key in list(os.environ):
        if key.upper().startswith("ATLC_"):
            monkeypatch.delenv(key, raising=False)


def test_defaults_are_ci_safe() -> None:
    settings = ATLCSettings(_env_file=None)
    assert settings.ATLC_LLM_BACKEND == "auto"
    assert settings.ATLC_LLM_TEMPERATURE == 0.1
    assert "gate" in settings.stages
    assert settings.stages[0] == "plan"


def test_stage_list_parsing() -> None:
    settings = ATLCSettings(_env_file=None, ATLC_STAGES="plan, execute , gate")
    assert settings.stages == ["plan", "execute", "gate"]


def test_invalid_backend_rejected() -> None:
    with pytest.raises(ValidationError):
        ATLCSettings(_env_file=None, ATLC_LLM_BACKEND="not a backend!")


def test_backend_credentials_blocks() -> None:
    settings = ATLCSettings(
        _env_file=None,
        ANTHROPIC_API_KEY="sk-ant-test",
        CLAUDE_MODEL="claude-sonnet-4-5",
        OLLAMA_BASE_URL="http://localhost:11434",
        OLLAMA_MODEL="llama3.2:latest",
    )
    claude = settings.backend_credentials(LLMBackendKind.CLAUDE)
    assert claude["api_key"] == "sk-ant-test"
    assert claude["model"] == "claude-sonnet-4-5"

    ollama = settings.backend_credentials(LLMBackendKind.OLLAMA)
    assert ollama["api_key"] is None
    assert ollama["model"] == "llama3.2:latest"
    assert ollama["base_url"] == "http://localhost:11434"


def test_temperature_bounds() -> None:
    with pytest.raises(ValidationError):
        ATLCSettings(_env_file=None, ATLC_LLM_TEMPERATURE=3.0)


def test_eval_threshold_bounds() -> None:
    settings = ATLCSettings(_env_file=None, ATLC_EVAL_THRESHOLD=0.95)
    assert settings.ATLC_EVAL_THRESHOLD == 0.95
    with pytest.raises(ValidationError):
        ATLCSettings(_env_file=None, ATLC_EVAL_THRESHOLD=1.5)
