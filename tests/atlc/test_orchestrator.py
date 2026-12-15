"""Unit tests: lifecycle orchestrator ordering, short-circuit, verdicts."""

import pytest

from atlc.lifecycle import (
    ATLCOrchestrator,
    RunContext,
    Stage,
    StageResult,
    StageStatus,
)
from tests.atlc.helpers import make_settings


class FakeHarness:
    def __init__(self, stage: Stage, status: StageStatus, metrics: dict = None):
        self.stage = stage
        self.status = status
        self.metrics = metrics or {}
        self.calls = 0

    async def run(self, context: RunContext) -> StageResult:
        self.calls += 1
        context.data[self.stage.value] = True
        return StageResult(
            stage=self.stage,
            status=self.status,
            summary=f"fake {self.stage.value}",
            metrics=self.metrics,
        )


@pytest.mark.asyncio
async def test_all_passing_run() -> None:
    settings = make_settings()
    orchestrator = ATLCOrchestrator(settings)
    for stage in (Stage.PLAN, Stage.GENERATE, Stage.GATE):
        orchestrator.register(FakeHarness(stage, StageStatus.PASSED))

    result = await orchestrator.run("t-pass", stages=[Stage.PLAN, Stage.GENERATE, Stage.GATE])
    assert result.verdict == "pass"
    assert [r.status for r in result.stage_results] == [StageStatus.PASSED] * 3
    assert result.total_duration >= 0.0


@pytest.mark.asyncio
async def test_blocking_failure_short_circuits_but_reports_gate() -> None:
    settings = make_settings()
    orchestrator = ATLCOrchestrator(settings)
    failing = FakeHarness(Stage.EXECUTE, StageStatus.FAILED)
    orchestrator.register(FakeHarness(Stage.PLAN, StageStatus.PASSED))
    orchestrator.register(failing)
    orchestrator.register(FakeHarness(Stage.EVALUATE, StageStatus.PASSED))
    orchestrator.register(FakeHarness(Stage.REDTEAM, StageStatus.PASSED))
    orchestrator.register(FakeHarness(Stage.GATE, StageStatus.PASSED))

    result = await orchestrator.run(
        "t-fail",
        stages=[Stage.PLAN, Stage.EXECUTE, Stage.EVALUATE, Stage.REDTEAM, Stage.GATE],
    )
    statuses = {r.stage: r.status for r in result.stage_results}
    assert statuses[Stage.PLAN] is StageStatus.PASSED
    assert statuses[Stage.EXECUTE] is StageStatus.FAILED
    assert statuses[Stage.EVALUATE] is StageStatus.SKIPPED
    assert statuses[Stage.REDTEAM] is StageStatus.SKIPPED
    # Gate still ran and recorded the failure.
    assert statuses[Stage.GATE] is StageStatus.PASSED
    assert result.verdict == "fail"


@pytest.mark.asyncio
async def test_unregistered_stage_is_skipped() -> None:
    settings = make_settings()
    orchestrator = ATLCOrchestrator(settings)
    orchestrator.register(FakeHarness(Stage.PLAN, StageStatus.PASSED))

    result = await orchestrator.run("t-skip", stages=[Stage.PLAN, Stage.REDTEAM])
    statuses = {r.stage: r.status for r in result.stage_results}
    assert statuses[Stage.REDTEAM] is StageStatus.SKIPPED
    assert "No runner registered" in result.stage(Stage.REDTEAM).summary


@pytest.mark.asyncio
async def test_raising_harness_becomes_error_result() -> None:
    class ExplodingHarness:
        stage = Stage.REDTEAM

        async def run(self, context: RunContext) -> StageResult:
            raise RuntimeError("boom")

    settings = make_settings()
    orchestrator = ATLCOrchestrator(settings)
    orchestrator.register(ExplodingHarness())

    result = await orchestrator.run("t-error", stages=[Stage.REDTEAM])
    stage_result = result.stage(Stage.REDTEAM)
    assert stage_result.status is StageStatus.ERROR
    assert "boom" in stage_result.error
    assert result.verdict == "fail"
