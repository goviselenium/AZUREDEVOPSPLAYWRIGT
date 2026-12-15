"""Google Gemini backend (lazy-imported, env-configured)."""

import asyncio
from typing import Any

from atlc.llm.base import LLMBackend, LLMError, LLMResponse, run_sync


class GeminiBackend(LLMBackend):
    """Gemini via the ``google-genai`` SDK."""

    name = "gemini"

    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-2.5-flash",
        base_url: str | None = None,
        temperature: float = 0.1,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.temperature = temperature
        self.timeout_seconds = timeout_seconds

    def _client(self) -> Any:
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set; cannot use the gemini backend")
        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover - depends on env
            raise LLMError(
                "The 'google-genai' package is not installed. "
                "Install with: pip install google-genai"
            ) from exc
        return genai.Client(api_key=self.api_key, http_options=self.base_url or None)

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        client = self._client()
        config: dict = {
            "temperature": self.temperature if temperature is None else temperature,
            "http_timeout": int(self.timeout_seconds * 1000),
        }
        if system:
            config["system_instruction"] = system
        try:
            response = await asyncio.wait_for(
                run_sync(client.models.generate_content, model=self.model, contents=prompt, config=config),
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            raise LLMError(f"Gemini backend call failed: {exc}") from exc
        return LLMResponse(
            text=response.text or "",
            model=self.model,
            backend=self.name,
            usage={},
        )
