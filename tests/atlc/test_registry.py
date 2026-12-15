"""Unit tests: LLM backend registry and backends."""

import pytest

from atlc.llm.base import LLMError, extract_json_object
from atlc.llm.echo_backend import EchoBackend
from atlc.llm.registry import available_backends, create_backend, register_backend
from tests.atlc.helpers import make_settings


@pytest.mark.asyncio
async def test_echo_backend_is_deterministic() -> None:
    backend = EchoBackend()
    first = await backend.complete("hello", system="sys")
    second = await backend.complete("hello", system="sys")
    assert first.text == second.text
    assert first.backend == "echo"
    assert first.model == "echo-1"


@pytest.mark.asyncio
async def test_registry_creates_echo_backend() -> None:
    settings = make_settings(ATLC_LLM_BACKEND="echo")
    backend = create_backend(settings)
    assert backend.name == "echo"
    assert set(available_backends()) >= {"claude", "gemini", "ollama", "echo"}


def test_registry_rejects_unknown_backend() -> None:
    settings = make_settings(ATLC_LLM_BACKEND="doesnotexist")
    with pytest.raises(LLMError, match="Unknown LLM backend"):
        create_backend(settings)


@pytest.mark.asyncio
async def test_registry_auto_detect_prefers_claude(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(ATLC_LLM_BACKEND="auto", ANTHROPIC_API_KEY="sk-ant-x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    backend = create_backend(settings)
    assert backend.name == "claude"
    assert backend.model == "claude-sonnet-4-5"


def test_registry_auto_detect_falls_back_to_ollama() -> None:
    settings = make_settings(ATLC_LLM_BACKEND="auto")
    settings.ANTHROPIC_API_KEY = None
    settings.GEMINI_API_KEY = None
    backend = create_backend(settings)
    assert backend.name == "ollama"


def test_plugin_registration() -> None:
    from atlc.llm.base import LLMBackend

    @register_backend("unit-test-backend")
    class UnitTestBackend(LLMBackend):
        name = "unit-test-backend"

        async def complete(self, prompt, *, system=None, temperature=None):
            raise NotImplementedError

    settings = make_settings(ATLC_LLM_BACKEND="unit-test-backend")
    backend = create_backend(settings)
    assert backend.name == "unit-test-backend"


def test_extract_json_object_variants() -> None:
    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('prefix {"a": {"b": 2}} suffix') == {"a": {"b": 2}}
    with pytest.raises(LLMError):
        extract_json_object("not json at all")
