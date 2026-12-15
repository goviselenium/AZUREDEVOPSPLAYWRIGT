"""ATLC lifecycle contracts and orchestrator.

The lifecycle is a fixed, ordered set of stages. Each stage is executed by a
harness implementing :class:`StageRunner`; the orchestrator owns ordering,
short-circuit policy, timing, and result aggregation.
"""

import time
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from atlc.settings import ATLCSettings


class Stage(str, Enum):
    """Canonical ATLC stages, in default execution order."""

    PLAN = "plan"
    GENERATE = "generate"
    EXECUTE = "execute"
    HEAL = "heal"
    EVALUATE = "evaluate"
    REDTEAM = "redteam"
    REPORT = "report"
    GATE = "gate"


class StageStatus(str, Enum):
    """Terminal state of a single stage."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


class RunContext(BaseModel):
    """Shared state passed through every stage of one ATLC run."""

    run_id: str
    requirement: str = Field(default="", description="Requirement / user-story input")
    target_url: str | None = None
    artifacts_dir: str
    backend_name: str = Field(default="echo", description="Resolved LLM backend name")
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Free-form scratchpad exchanged between stages (plans, reports, paths)",
    )


class StageResult(BaseModel):
    """Outcome of one lifecycle stage."""

    stage: Stage
    status: StageStatus
    duration_seconds: float = 0.0
    summary: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[str] = Field(default_factory=list)
    error: str | None = None

    @property
    def blocking_failure(self) -> bool:
        """True when the stage failed in a way that must stop the run."""
        return self.status in (StageStatus.FAILED, StageStatus.ERROR)


@runtime_checkable
class StageRunner(Protocol):
    """Contract every harness must satisfy.

    Implementations receive the run context and return a :class:`StageResult`.
    They must not raise for expected failure modes; raising signals a
    framework bug and is converted to an ``ERROR`` result by the orchestrator.
    """

    stage: Stage

    async def run(self, context: RunContext) -> StageResult: ...


class ATLCRunResult(BaseModel):
    """Aggregated outcome of one full lifecycle run."""

    run_id: str
    backend_name: str
    started_at: float
    finished_at: float = 0.0
    stage_results: list[StageResult] = Field(default_factory=list)
    verdict: str = Field(default="pending", description="pending | pass | fail")

    @property
    def total_duration(self) -> float:
        return self.finished_at - self.started_at

    def stage(self, stage: Stage) -> StageResult | None:
        for result in self.stage_results:
            if result.stage is stage:
                return result
        return None


class ATLCOrchestrator:
    """Executes an ordered list of stage runners against one run context.

    Short-circuit policy: the run stops at the first stage whose result is a
    blocking failure. ``report`` and ``gate`` stages are still executed when
    explicitly included, because they must witness and record the failure.
    """

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings
        self._runners: dict[Stage, StageRunner] = {}

    def register(self, runner: StageRunner) -> "ATLCOrchestrator":
        """Register (or replace) the runner for a stage. Returns self for chaining."""
        self._runners[runner.stage] = runner
        return self

    def registered_stages(self) -> list[Stage]:
        return [stage for stage in Stage if stage in self._runners]

    async def run(
        self,
        run_id: str,
        stages: list[Stage] | None = None,
        requirement: str = "",
        target_url: str | None = None,
    ) -> ATLCRunResult:
        """Execute the lifecycle and return the aggregated result."""
        ordered = stages or [Stage(s) for s in self.settings.stages]
        self.settings.ensure_output_dir()
        context = RunContext(
            run_id=run_id,
            requirement=requirement,
            target_url=target_url or self.settings.ATLC_TARGET_URL,
            artifacts_dir=self.settings.ATLC_OUTPUT_DIR,
        )

        result = ATLCRunResult(run_id=run_id, backend_name=context.backend_name, started_at=time.time())

        short_circuited_at: Stage | None = None
        for stage in ordered:
            if short_circuited_at is not None and stage not in (Stage.REPORT, Stage.GATE):
                result.stage_results.append(
                    StageResult(
                        stage=stage,
                        status=StageStatus.SKIPPED,
                        summary=f"Short-circuited after blocking failure in '{short_circuited_at.value}'",
                    )
                )
                continue

            runner = self._runners.get(stage)
            if runner is None:
                stage_result = StageResult(
                    stage=stage,
                    status=StageStatus.SKIPPED,
                    summary=f"No runner registered for stage '{stage.value}'",
                )
            else:
                # Gate runners see the aggregated results of all prior stages.
                if stage is Stage.GATE and hasattr(runner, "bind"):
                    runner.bind(result)
                stage_result = await self._execute_stage(runner, context)

            result.stage_results.append(stage_result)

            if stage_result.blocking_failure and stage not in (Stage.REPORT, Stage.GATE):
                short_circuited_at = stage

        result.finished_at = time.time()
        result.verdict = self._verdict(result)
        return result

    async def _execute_stage(self, runner: StageRunner, context: RunContext) -> StageResult:
        started = time.time()
        try:
            stage_result = await runner.run(context)
        except Exception as exc:  # framework bug or unexpected harness crash
            stage_result = StageResult(
                stage=runner.stage,
                status=StageStatus.ERROR,
                summary=f"Unhandled exception in stage '{runner.stage.value}'",
                error=f"{type(exc).__name__}: {exc}",
            )
        stage_result.duration_seconds = round(time.time() - started, 3)
        if not stage_result.stage:
            stage_result.stage = runner.stage
        return stage_result

    @staticmethod
    def _verdict(result: ATLCRunResult) -> str:
        blocking = [r for r in result.stage_results if r.blocking_failure]
        if blocking:
            return "fail"
        gate = result.stage(Stage.GATE)
        if gate is not None:
            return "pass" if gate.status is StageStatus.PASSED else "fail"
        return "pass"
