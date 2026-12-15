"""LLM backend contracts for ATLC.

A backend turns a chat request into text. Backends are selected purely via
environment variables and resolved through :mod:`atlc.llm.registry`.
"""

import asyncio
import json
import re
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """A single chat message."""

    role: str = Field(default="user", description="system | user | assistant")
    content: str


class LLMResponse(BaseModel):
    """Normalized response from any backend."""

    text: str
    model: str
    backend: str
    finish_reason: str | None = None
    usage: dict[str, Any] = Field(default_factory=dict)

    def json_object(self) -> dict[str, Any]:
        """Extract the first JSON object embedded in the response text."""
        return extract_json_object(self.text)


class LLMError(RuntimeError):
    """Raised when a backend call fails irrecoverably."""


def extract_json_object(text: str) -> dict[str, Any]:
    """Best-effort extraction of a JSON object from raw model output."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    candidate = match.group(0) if match else cleaned
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Backend returned non-JSON output: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("Backend JSON output is not an object")
    return parsed


class LLMBackend(ABC):
    """Abstract chat-completion backend.

    Concrete backends must be fully configured from the constructor
    arguments supplied by the registry (never read os.environ directly).
    """

    name: str = "abstract"

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        """Return a single completion for ``prompt``."""

    async def complete_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Completion constrained to a JSON object response."""
        response = await self.complete(prompt, system=system, temperature=temperature)
        return response.json_object()

    async def health_check(self) -> bool:
        """Cheap liveness probe; default assumes healthy."""
        return True


def run_sync(func: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a blocking SDK call off the event loop."""
    return asyncio.to_thread(func, *args, **kwargs)
