"""Deterministic Playwright E2E stage: pytest-driven, no LLM in the loop.

Runs the configured pytest test paths in an isolated subprocess with a
JUnit XML report, parses the pass ratio, and gates against
``ATLC_GATE_MIN_E2E_PASS_RATIO``.
"""

import asyncio
import os
import time
import xml.etree.ElementTree as ET

from atlc.lifecycle import RunContext, Stage, StageResult, StageStatus
from atlc.settings import ATLCSettings


class PlaywrightE2EHarness:
    """Executes deterministic E2E suites via pytest in a subprocess."""

    stage: Stage = Stage.EXECUTE

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings

    def build_command(self, junit_path: str) -> list[str]:
        command: list[str] = ["python", "-m", "pytest"]
        command.extend(self.settings.e2e_testpaths)
        command.extend(self.settings.e2e_args)
        command.extend(["-q", f"--junitxml={junit_path}"])
        return command

    async def run(self, context: RunContext) -> StageResult:
        junit_path = os.path.join(context.artifacts_dir, f"junit-e2e-{context.run_id}.xml")
        command = self.build_command(junit_path)

        started = time.time()
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=os.getcwd(),
                env={**os.environ, "ATLC_RUN_ID": context.run_id},
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=3600.0)
        except TimeoutError:
            return StageResult(
                stage=self.stage,
                status=StageStatus.FAILED,
                summary="E2E pytest run exceeded 3600s timeout",
                error="timeout",
            )
        except FileNotFoundError as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="python/pytest not available on PATH",
                error=str(exc),
            )
        duration = time.time() - started

        summary = self._parse_junit(junit_path)
        if summary is None:
            tail = stderr.decode(errors="replace")[-500:]
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                duration_seconds=duration,
                summary="JUnit XML report not produced; pytest likely failed to collect",
                error=tail or None,
                artifacts=[junit_path] if os.path.exists(junit_path) else [],
            )

        total = summary["tests"]
        if total == 0:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                duration_seconds=duration,
                summary="No tests collected; check ATLC_E2E_TESTPATHS",
                error=None,
                artifacts=[junit_path],
            )
        passed = summary["passed"]
        # Skipped tests are not gate failures: ratio is over executed tests.
        executed = max(total - summary["skipped"], 1)
        ratio = passed / executed
        status = (
            StageStatus.PASSED
            if ratio >= self.settings.ATLC_GATE_MIN_E2E_PASS_RATIO and process.returncode == 0
            else StageStatus.FAILED
        )
        return StageResult(
            stage=self.stage,
            status=status,
            duration_seconds=duration,
            summary=f"E2E {passed}/{executed} passed (ratio {ratio:.2f}, exit {process.returncode})",
            metrics={
                "total": total,
                "passed": passed,
                "failed": summary["failed"],
                "errors": summary["errors"],
                "skipped": summary["skipped"],
                "pass_ratio": round(ratio, 4),
            },
            artifacts=[junit_path],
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
        return {
            "tests": int(float(suite.get("tests", "0"))),
            "passed": int(float(suite.get("tests", "0")))
            - int(float(suite.get("failures", "0")))
            - int(float(suite.get("errors", "0")))
            - int(float(suite.get("skipped", "0"))),
            "failed": int(float(suite.get("failures", "0"))),
            "errors": int(float(suite.get("errors", "0"))),
            "skipped": int(float(suite.get("skipped", "0"))),
        }


class PlanOnlyE2EHarness(PlaywrightE2EHarness):
    """Alias harness mapping the plan stage onto a collection-only dry run.

    Validates that the deterministic suite collects cleanly before any agent
    or LLM work happens (fail fast on imports/fixture errors).
    """

    stage: Stage = Stage.PLAN

    def build_command(self, junit_path: str) -> list[str]:
        command: list[str] = ["python", "-m", "pytest"]
        command.extend(self.settings.e2e_testpaths)
        command.extend(["--collect-only", "-q"])
        return command
