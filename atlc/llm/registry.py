"""Backend registry: resolves an :class:`LLMBackend` from environment config.

Plugin contract::

    from atlc.llm.base import LLMBackend
    from atlc.llm.registry import register_backend

    @register_backend("myvendor")
    class MyBackend(LLMBackend):
        ...
"""

from collections.abc import Callable

from atlc.llm.base import LLMBackend, LLMError
from atlc.settings import ATLCSettings, LLMBackendKind


_REGISTRY: dict[str, type[LLMBackend]] = {}


def register_backend(
    name: str,
) -> Callable[[type[LLMBackend]], type[LLMBackend]]:
    """Class decorator registering a backend implementation under ``name``."""

    def decorator(cls: type[LLMBackend]) -> type[LLMBackend]:
        _REGISTRY[name.strip().lower()] = cls
        return cls

    return decorator


def available_backends() -> list:
    """Names of all registered backends."""
    return sorted(_REGISTRY)


def _detect_backend(settings: ATLCSettings) -> str:
    """Auto-detect a backend from available credentials in the environment."""
    creds = settings.backend_credentials(LLMBackendKind.CLAUDE)
    if creds["api_key"]:
        return LLMBackendKind.CLAUDE.value
    creds = settings.backend_credentials(LLMBackendKind.GEMINI)
    if creds["api_key"]:
        return LLMBackendKind.GEMINI.value
    return LLMBackendKind.OLLAMA.value


def create_backend(
    settings: ATLCSettings,
    name: str | None = None,
) -> LLMBackend:
    """Instantiate the backend named by ``name`` (or ``settings.ATLC_LLM_BACKEND``).

    ``auto`` resolves by credential availability: claude -> gemini -> ollama.
    Unknown names raise :class:`LLMError`.
    """
    requested = (name or settings.ATLC_LLM_BACKEND).strip().lower()
    resolved = _detect_backend(settings) if requested == "auto" else requested

    if resolved not in _REGISTRY:
        raise LLMError(
            f"Unknown LLM backend {resolved!r}. Registered backends: {available_backends()}"
        )

    kind: LLMBackendKind | None
    try:
        kind = LLMBackendKind(resolved)
    except ValueError:
        # Plugin-registered backend: it owns its constructor defaults.
        return _REGISTRY[resolved]()

    if resolved == "echo":
        return _REGISTRY[resolved](
            temperature=settings.ATLC_LLM_TEMPERATURE,
        )

    creds = settings.backend_credentials(kind)
    if kind is LLMBackendKind.OLLAMA:
        return _REGISTRY[resolved](
            model=creds["model"],
            base_url=creds["base_url"],
            temperature=settings.ATLC_LLM_TEMPERATURE,
            timeout_seconds=settings.ATLC_LLM_TIMEOUT_SECONDS,
        )
    return _REGISTRY[resolved](
        api_key=creds["api_key"],
        model=creds["model"],
        base_url=creds["base_url"],
        temperature=settings.ATLC_LLM_TEMPERATURE,
        timeout_seconds=settings.ATLC_LLM_TIMEOUT_SECONDS,
    )


# Built-in registrations (import side effects, kept explicit and last).
from atlc.llm.claude_backend import ClaudeBackend  # noqa: E402
from atlc.llm.echo_backend import EchoBackend  # noqa: E402
from atlc.llm.gemini_backend import GeminiBackend  # noqa: E402
from atlc.llm.ollama_backend import OllamaBackend  # noqa: E402


register_backend("claude")(ClaudeBackend)
register_backend("gemini")(GeminiBackend)
register_backend("ollama")(OllamaBackend)
register_backend("echo")(EchoBackend)
