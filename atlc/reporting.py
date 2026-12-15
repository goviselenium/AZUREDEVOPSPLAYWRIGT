"""Unified ATLC reporting: JSON artifact + markdown summary per run."""

import json
import os

from pydantic import BaseModel, Field

from atlc.lifecycle import ATLCRunResult, RunContext, Stage, StageResult, StageStatus
from atlc.settings import ATLCSettings


class QualityGateDecision(BaseModel):
    """Final gate verdict with per-check detail."""

    passed: bool = Field(default=False)
    checks: list = Field(default_factory=list)

    def add_check(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            self.passed = False


class QualityGate:
    """GATE stage logic: aggregates all prior stage results into a verdict.

    Gate policy (all configurable through settings):
      - E2E pass ratio >= ATLC_GATE_MIN_E2E_PASS_RATIO
      - DeepEval pass ratio >= ATLC_EVAL_THRESHOLD (when the stage ran)
      - Promptfoo red team has no failures (when ATLC_GATE_FAIL_ON_REDTEAM)
    """

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings

    def evaluate(self, result: ATLCRunResult) -> QualityGateDecision:
        decision = QualityGateDecision(passed=True)

        execute = result.stage(Stage.EXECUTE)
        if execute and execute.status is not StageStatus.SKIPPED:
            ratio = float(execute.metrics.get("pass_ratio", 0.0))
            decision.add_check(
                "e2e_pass_ratio",
                ratio >= self.settings.ATLC_GATE_MIN_E2E_PASS_RATIO,
                f"{ratio:.2f} >= {self.settings.ATLC_GATE_MIN_E2E_PASS_RATIO:.2f}",
            )

        if self.settings.ATLC_GATE_FAIL_ON_EVAL:
            evaluate_stage = result.stage(Stage.EVALUATE)
            if evaluate_stage and evaluate_stage.status is StageStatus.FAILED:
                decision.add_check("deepeval", False, evaluate_stage.summary)
            elif evaluate_stage:
                decision.add_check("deepeval", True, evaluate_stage.summary)

        if self.settings.ATLC_GATE_FAIL_ON_REDTEAM:
            redteam = result.stage(Stage.REDTEAM)
            if redteam and redteam.status is StageStatus.FAILED:
                decision.add_check("promptfoo_redteam", False, redteam.summary)
            elif redteam:
                decision.add_check("promptfoo_redteam", True, redteam.summary)

        blocking = [r for r in result.stage_results if r.blocking_failure]
        if blocking:
            names = ", ".join(r.stage.value for r in blocking)
            decision.add_check("no_blocking_failures", False, f"blocking failures: {names}")

        return decision


class ATLCReportWriter:
    """Writes the JSON run artifact and a human-readable markdown summary."""

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings

    def write(self, result: ATLCRunResult, gate: QualityGateDecision | None = None) -> dict:
        """Persist artifacts; returns the artifact paths."""
        self.settings.ensure_output_dir()
        payload = result.model_dump(mode="json")
        if gate is not None:
            payload["gate"] = gate.model_dump()

        json_path = os.path.join(self.settings.ATLC_OUTPUT_DIR, f"atlc-report-{result.run_id}.json")
        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, default=str)

        md_path = os.path.join(self.settings.ATLC_OUTPUT_DIR, f"atlc-report-{result.run_id}.md")
        with open(md_path, "w", encoding="utf-8") as handle:
            handle.write(self.render_markdown(result, gate))

        return {"json": json_path, "markdown": md_path}

    def render_markdown(self, result: ATLCRunResult, gate: QualityGateDecision | None) -> str:
        lines = [
            f"# ATLC Run Report: {result.run_id}",
            "",
            f"- Backend: `{result.backend_name}`",
            f"- Duration: {result.total_duration:.2f}s",
            f"- Verdict: **{result.verdict.upper()}**",
            "",
            "| Stage | Status | Duration | Summary |",
            "|---|---|---|---|",
        ]
        for stage_result in result.stage_results:
            lines.append(
                f"| {stage_result.stage.value} | {stage_result.status.value} "
                f"| {stage_result.duration_seconds:.2f}s | {stage_result.summary} |"
            )

        if gate is not None:
            lines += ["", "## Quality Gate", ""]
            for check in gate.checks:
                marker = "PASS" if check["passed"] else "FAIL"
                lines.append(f"- [{marker}] {check['name']}: {check['detail']}")
        return "\n".join(lines) + "\n"


class GateStageHarness:
    """GATE stage runner wrapper around :class:`QualityGate`."""

    stage: Stage = Stage.GATE

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings
        self._gate = QualityGate(settings)
        self.last_decision: QualityGateDecision | None = None
        self.last_run_result: ATLCRunResult | None = None

    def bind(self, run_result: ATLCRunResult) -> None:
        """Give the gate visibility over the aggregated run result."""
        self.last_run_result = run_result

    async def run(self, context: RunContext) -> StageResult:
        if self.last_run_result is None:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                summary="Gate harness not bound to a run result",
            )
        decision = self._gate.evaluate(self.last_run_result)
        self.last_decision = decision
        context.data["gate"] = decision
        return StageResult(
            stage=self.stage,
            status=StageStatus.PASSED if decision.passed else StageStatus.FAILED,
            summary="Quality gate passed" if decision.passed else "Quality gate failed",
            metrics={"checks": decision.checks},
        )
