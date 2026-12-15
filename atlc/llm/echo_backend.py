"""Deterministic echo backend: zero-network fallback for CI and unit tests."""


from atlc.llm.base import LLMBackend, LLMResponse


class EchoBackend(LLMBackend):
    """Returns a deterministic, structured echo of the prompt.

    Guarantees the entire lifecycle (orchestrator, harness wiring, gating,
    reporting) is exercisable in CI with no API keys and no network access.
    """

    name = "echo"

    def __init__(self, temperature: float = 0.0, **_: object) -> None:
        self.temperature = temperature

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        system_part = f"{system}\n\n" if system else ""
        return LLMResponse(
            text=f"{system_part}{prompt}",
            model="echo-1",
            backend=self.name,
            finish_reason="stop",
            usage={"deterministic": True},
        )
