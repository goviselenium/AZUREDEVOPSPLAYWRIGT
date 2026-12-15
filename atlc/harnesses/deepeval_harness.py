"""DeepEval LLM/agent evaluation harness.

Evaluates the resolved LLM backend against the pytest test paths configured
by ``ATLC_EVAL_TESTPATHS``. Suites use ``deepeval`` metrics; when ``deepeval``
is not installed the stage is skipped with an explicit reason rather than
silently passing.
"""

import asyncio
import os
import time
import xml.etree.ElementTree as ET

from atlc.lifecycle import RunContext, Stage, StageResult, StageStatus
from atlc.llm.base import LLMBackend
from atlc.settings import ATLCSettings


def deepeval_available() -> bool:
    try:
        import deepeval  # noqa: F401
    except ImportError:
        return False
    return True


class DeepEvalHarness:
    """Runs DeepEval-backed evaluation suites and gates on pass ratio."""

    stage: Stage = Stage.EVALUATE

    def __init__(self, settings: ATLCSettings, backend: LLMBackend | None = None) -> None:
        self.settings = settings
        self.backend = backend

    async def run(self, context: RunContext) -> StageResult:
        if not self.settings.eval_testpaths:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="ATLC_EVAL_TESTPATHS is empty; evaluation skipped",
            )
        if not deepeval_available():
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="deepeval is not installed; evaluation skipped "
                "(pip install deepeval)",
            )

        junit_path = os.path.join(context.artifacts_dir, f"junit-eval-{context.run_id}.xml")
        command = ["python", "-m", "pytest", *self.settings.eval_testpaths, "-q", f"--junitxml={junit_path}"]
        # Export the resolved backend so eval suites target the same model
        # the lifecycle is exercising.
        env = {
            **os.environ,
            "ATLC_RUN_ID": context.run_id,
            "ATLC_LLM_BACKEND": context.backend_name,
        }
        started = time.time()
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=1800.0)
        except FileNotFoundError as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="python/pytest not available on PATH",
                error=str(exc),
            )
        except TimeoutError:
            return StageResult(
                stage=self.stage,
                status=StageStatus.FAILED,
                summary="DeepEval suite exceeded 1800s timeout",
            )
        duration = time.time() - started

        summary = self._parse_junit(junit_path)
        if summary is None:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                duration_seconds=duration,
                summary="Evaluation JUnit XML not produced",
                error=stderr.decode(errors="replace")[-500:] or None,
            )

        total, passed = summary["tests"], summary["passed"]
        executed = max(total - summary["skipped"], 1)
        ratio = passed / executed
        passed_gate = ratio >= self.settings.ATLC_EVAL_THRESHOLD and process.returncode == 0
        return StageResult(
            stage=self.stage,
            status=StageStatus.PASSED if passed_gate else StageStatus.FAILED,
            duration_seconds=duration,
            summary=f"DeepEval {passed}/{total} cases passed (ratio {ratio:.2f}, "
            f"threshold {self.settings.ATLC_EVAL_THRESHOLD:.2f})",
            metrics={
                "total": total,
                "passed": passed,
                "failed": summary["failed"],
                "pass_ratio": round(ratio, 4),
                "threshold": self.settings.ATLC_EVAL_THRESHOLD,
            },            artifacts=[junit_path],
        )

    @staticmethod
    def _parse_junit(path: str) -> dict[str, int] | None:
        if not os.path.exists(path):
            return None
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            return None
        suite = root if root.tag == "testsuite" else root.find(".//testsuite")
        if suite is None:
            return None
        failures = int(float(suite.get("failures", "0"))) + int(float(suite.get("errors", "0")))
        tests = int(float(suite.get("tests", "0")))
        skipped = int(float(suite.get("skipped", "0")))
        return {
            "tests": tests,
            "passed": tests - failures - skipped,
            "failed": failures,
            "skipped": skipped,
        }
