"""Environment-driven configuration for the ATLC lifecycle.

Every operational knob is sourced from environment variables (optionally via
a ``.env`` file). No credential or backend choice is ever hard-coded.
"""

import os
import re
from enum import Enum

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMBackendKind(str, Enum):
    """Supported pluggable LLM backends."""

    CLAUDE = "claude"
    GEMINI = "gemini"
    OLLAMA = "ollama"
    ECHO = "echo"  # deterministic offline fallback for CI


VALID_BACKENDS = [kind.value for kind in LLMBackendKind]


class ATLCSettings(BaseSettings):
    """ATLC settings, populated exclusively from environment variables.

    Naming convention: ``ATLC_`` prefix for lifecycle controls; well-known
    vendor variable names (``ANTHROPIC_API_KEY``, ``GEMINI_API_KEY``,
    ``OLLAMA_BASE_URL``) are honoured for backend credentials so the same
    environment can be shared with other tooling.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Backend selection -------------------------------------------------
    ATLC_LLM_BACKEND: str = Field(
        default="auto",
        description="claude | gemini | ollama | echo | auto (detect from env keys)",
    )
    ATLC_LLM_TEMPERATURE: float = Field(default=0.1, ge=0.0, le=2.0)
    ATLC_LLM_TIMEOUT_SECONDS: float = Field(default=120.0, gt=0.0)

    # --- Per-backend model / endpoint configuration ------------------------
    CLAUDE_MODEL: str = Field(default="claude-sonnet-4-5")
    CLAUDE_BASE_URL: str | None = Field(default=None)
    ANTHROPIC_API_KEY: str | None = Field(default=None)

    GEMINI_MODEL: str = Field(default="gemini-2.5-flash")
    GEMINI_BASE_URL: str | None = Field(default=None)
    GEMINI_API_KEY: str | None = Field(default=None)

    OLLAMA_MODEL: str = Field(default="llama3.2:latest")
    OLLAMA_BASE_URL: str = Field(default="http://127.0.0.1:11434")

    # --- Lifecycle ----------------------------------------------------------
    ATLC_STAGES: str = Field(
        default="plan,generate,execute,heal,evaluate,redteam,report,gate",
        description="Comma-separated ordered list of lifecycle stages to run",
    )
    ATLC_OUTPUT_DIR: str = Field(default="output/atlc")
    ATLC_RUN_ID: str | None = Field(
        default=None, description="Optional stable run id; a timestamp is used when unset"
    )

    # --- Harness configuration ----------------------------------------------
    ATLC_E2E_TESTPATHS: str = Field(
        default="tests",
        description="Pytest test paths for the deterministic Playwright E2E stage",
    )
    ATLC_E2E_ARGS: str = Field(
        default="",
        description="Extra pytest arguments for the E2E stage (space separated)",
    )
    ATLC_TARGET_URL: str | None = Field(default=None)

    ATLC_EVAL_TESTPATHS: str = Field(
        default="tests/atlc/evals",
        description="Pytest test paths containing DeepEval evaluation cases",
    )
    ATLC_EVAL_THRESHOLD: float = Field(
        default=0.8, ge=0.0, le=1.0, description="Minimum pass ratio for the evaluate stage gate"
    )

    ATLC_PROMPTFOO_CMD: str = Field(
        default="npx --yes promptfoo@latest",
        description="Command used to invoke the Promptfoo CLI",
    )
    ATLC_PROMPTFOO_CONFIG: str | None = Field(
        default=None,
        description="Path to an existing promptfooconfig.yaml; generated when unset",
    )
    ATLC_PROMPTFOO_PROBES: str = Field(
        default="prompt-extraction,harmful-content,excessive-agency",
        description="Comma-separated Promptfoo red-team probe ids",
    )

    # --- Quality gate --------------------------------------------------------
    ATLC_GATE_MIN_E2E_PASS_RATIO: float = Field(default=1.0, ge=0.0, le=1.0)
    ATLC_GATE_FAIL_ON_REDTEAM: bool = Field(default=True)
    ATLC_GATE_FAIL_ON_EVAL: bool = Field(default=True)

    @field_validator("ATLC_LLM_BACKEND")
    @classmethod
    def _validate_backend(cls, value: str) -> str:
        normalized = value.strip().lower()
        # Any identifier is allowed so registry plugins can be selected;
        # unknown names are rejected later by the registry with a clear error.
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", normalized):
            raise ValueError(
                f"ATLC_LLM_BACKEND must be a lowercase identifier "
                f"(built-ins: {VALID_BACKENDS + ['auto']}), got {value!r}"
            )
        return normalized

    @property
    def stages(self) -> list[str]:
        """Parsed ordered stage list."""
        return [s.strip().lower() for s in self.ATLC_STAGES.split(",") if s.strip()]

    @property
    def e2e_testpaths(self) -> list[str]:
        return [p.strip() for p in self.ATLC_E2E_TESTPATHS.split(",") if p.strip()]

    @property
    def e2e_args(self) -> list[str]:
        return self.ATLC_E2E_ARGS.split()

    @property
    def eval_testpaths(self) -> list[str]:
        return [p.strip() for p in self.ATLC_EVAL_TESTPATHS.split(",") if p.strip()]

    @property
    def redteam_probes(self) -> list[str]:
        return [p.strip() for p in self.ATLC_PROMPTFOO_PROBES.split(",") if p.strip()]

    def backend_credentials(self, kind: LLMBackendKind) -> dict[str, str | None]:
        """Return the env-sourced credential block for a backend kind."""
        if kind is LLMBackendKind.CLAUDE:
            return {
                "api_key": self.ANTHROPIC_API_KEY,
                "model": self.CLAUDE_MODEL,
                "base_url": self.CLAUDE_BASE_URL,
            }
        if kind is LLMBackendKind.GEMINI:
            return {
                "api_key": self.GEMINI_API_KEY,
                "model": self.GEMINI_MODEL,
                "base_url": self.GEMINI_BASE_URL,
            }
        if kind is LLMBackendKind.OLLAMA:
            return {
                "api_key": None,
                "model": self.OLLAMA_MODEL,
                "base_url": self.OLLAMA_BASE_URL,
            }
        return {"api_key": None, "model": "echo-1", "base_url": None}

    def ensure_output_dir(self) -> str:
        """Create (if needed) and return the run output directory."""
        os.makedirs(self.ATLC_OUTPUT_DIR, exist_ok=True)
        return self.ATLC_OUTPUT_DIR


def load_settings() -> ATLCSettings:
    """Load ATLC settings from the process environment (and optional .env)."""
    return ATLCSettings()
