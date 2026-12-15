"""Anthropic Claude backend (lazy-imported, env-configured)."""


from atlc.llm.base import LLMBackend, LLMError, LLMResponse


class ClaudeBackend(LLMBackend):
    """Claude via the ``anthropic`` SDK (AsyncAnthropic)."""

    name = "claude"

    def __init__(
        self,
        api_key: str | None,
        model: str = "claude-sonnet-4-5",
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
            raise LLMError("ANTHROPIC_API_KEY is not set; cannot use the claude backend")
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:  # pragma: no cover - depends on env
            raise LLMError(
                "The 'anthropic' package is not installed. "
                "Install with: pip install anthropic"
            ) from exc
        return AsyncAnthropic(api_key=self.api_key, base_url=self.base_url)

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        client = self._client()
        kwargs: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature if temperature is None else temperature,
        }
        if system:
            kwargs["system"] = system
        try:
            response = await client.messages.create(**kwargs)
        except Exception as exc:
            raise LLMError(f"Claude backend call failed: {exc}") from exc
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        return LLMResponse(
            text=text,
            model=getattr(response, "model", self.model),
            backend=self.name,
            finish_reason=getattr(response, "stop_reason", None),
            usage={"input_tokens": getattr(response.usage, "input_tokens", None),
                   "output_tokens": getattr(response.usage, "output_tokens", None)},
        )
