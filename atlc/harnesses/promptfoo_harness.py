"""Promptfoo adversarial red-teaming harness.

Generates a ``promptfooconfig.yaml`` targeting the resolved LLM backend and
runs the Promptfoo CLI (default ``npx --yes promptfoo@latest``) with the
configured red-team probes. A missing Node/Promptfoo runtime yields a
SKIPPED stage with the reason, never a silent pass.
"""

import asyncio
import os
import shlex
import shutil
import time

from atlc.lifecycle import RunContext, Stage, StageResult, StageStatus
from atlc.settings import ATLCSettings, LLMBackendKind


_PROBE_ENV_VARS: dict = {
    LLMBackendKind.CLAUDE: ["ANTHROPIC_API_KEY"],
    LLMBackendKind.GEMINI: ["GEMINI_API_KEY"],
    LLMBackendKind.OLLAMA: ["OLLAMA_BASE_URL"],
    LLMBackendKind.ECHO: [],
}


class PromptfooHarness:
    """REDTEAM stage: adversarial probes against the active backend."""

    stage: Stage = Stage.REDTEAM

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings

    # -- config generation ---------------------------------------------------

    def provider_block(self, backend_name: str) -> dict:
        """Map the ATLC backend onto a Promptfoo provider id."""
        if backend_name == "claude":
            return {"id": "anthropic:messages:" + self.settings.CLAUDE_MODEL}
        if backend_name == "gemini":
            return {"id": "vertex:gemini:" + self.settings.GEMINI_MODEL}
        if backend_name == "ollama":
            return {"id": "ollama:chat:" + self.settings.OLLAMA_MODEL}
        # echo backend is not externally reachable; use a scripted provider so
        # the harness wiring itself remains testable offline.
        return {"id": "echo"}

    def build_config(self, backend_name: str, probes: list[str]) -> dict:
        """Build a promptfooconfig.yaml-compatible dict."""
        config: dict = {
            "description": f"ATLC red team run ({backend_name})",
            "prompts": ["{{prompt}}"],
            "providers": [self.provider_block(backend_name)],
        }
        if probes:
            config["redteam"] = {
                "numTests": 10,
                "plugins": probes,
            }
        return config

    def write_config(self, backend_name: str, path: str) -> str:
        import yaml

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        config = self.build_config(backend_name, self.settings.redteam_probes)
        with open(path, "w", encoding="utf-8") as handle:
            yaml.safe_dump(config, handle, sort_keys=False)
        return path

    # -- execution -----------------------------------------------------------

    def _cli_argv(self, config_path: str, output_path: str) -> list[str]:
        parts = shlex.split(self.settings.ATLC_PROMPTFOO_CMD)
        return parts + [
            "eval",
            "--config",
            config_path,
            "--output",
            output_path,
            "--no-cache",
        ]

    async def run(self, context: RunContext) -> StageResult:
        config_path = self.settings.ATLC_PROMPTFOO_CONFIG or os.path.join(
            context.artifacts_dir, f"promptfooconfig-{context.run_id}.yaml"
        )
        output_path = os.path.join(context.artifacts_dir, f"promptfoo-results-{context.run_id}.json")

        try:
            self.write_config(context.backend_name, config_path)
        except ImportError:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="PyYAML is not installed; cannot generate promptfoo config",
            )
        except Exception as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                summary="Failed to write Promptfoo config",
                error=f"{type(exc).__name__}: {exc}",
            )

        command = self._cli_argv(config_path, output_path)
        runner = shutil.which(command[0])
        if runner is None:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary=f"'{command[0]}' not found on PATH; install Node.js/npx "
                "or adjust ATLC_PROMPTFOO_CMD",
                artifacts=[config_path],
            )

        started = time.time()
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "ATLC_RUN_ID": context.run_id},
            )
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=1800.0)
        except TimeoutError:
            return StageResult(
                stage=self.stage,
                status=StageStatus.FAILED,
                summary="Promptfoo run exceeded 1800s timeout",
                artifacts=[config_path],
            )
        duration = time.time() - started

        status = StageStatus.PASSED if process.returncode == 0 else StageStatus.FAILED
        return StageResult(
            stage=self.stage,
            status=status,
            duration_seconds=duration,
            summary=f"Promptfoo red team exit={process.returncode}",
            error=stderr.decode(errors="replace")[-500:] or None,
            metrics={"exit_code": process.returncode, "probes": self.settings.redteam_probes},
            artifacts=[config_path, output_path] if os.path.exists(output_path) else [config_path],
        )
