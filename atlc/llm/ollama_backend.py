"""Ollama backend for local/self-hosted models (env-configured)."""

from typing import Any

from atlc.llm.base import LLMBackend, LLMError, LLMResponse


class OllamaBackend(LLMBackend):
    """Ollama chat API via the ``ollama`` AsyncClient."""

    name = "ollama"

    def __init__(
        self,
        model: str = "llama3.2:latest",
        base_url: str = "http://127.0.0.1:11434",
        temperature: float = 0.1,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.model = model
        self.base_url = base_url
        self.temperature = temperature
        self.timeout_seconds = timeout_seconds

    def _client(self) -> Any:
        try:
            import ollama
        except ImportError as exc:  # pragma: no cover - depends on env
            raise LLMError(
                "The 'ollama' package is not installed. Install with: pip install ollama"
            ) from exc
        return ollama.AsyncClient(host=self.base_url, timeout=self.timeout_seconds)

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        client = self._client()
        messages: list = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        try:
            response = await client.chat(
                model=self.model,
                messages=messages,
                options={"temperature": self.temperature if temperature is None else temperature},
            )
        except Exception as exc:
            raise LLMError(f"Ollama backend call failed: {exc}") from exc
        return LLMResponse(
            text=response["message"]["content"],
            model=response.get("model", self.model),
            backend=self.name,
            finish_reason=response.get("done_reason"),
            usage={"eval_count": response.get("eval_count")},
        )

    async def health_check(self) -> bool:
        """Ping the Ollama host for the configured model."""
        try:
            client = self._client()
            await client.show(self.model)
        except Exception:
            return False
        return True
