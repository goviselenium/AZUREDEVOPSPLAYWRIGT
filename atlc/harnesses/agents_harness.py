"""Autonomous Playwright Test Agents harness (Planner / Generator / Healer).

Bridges ATLC to the existing ``engine.runner.AutonomousTestRunner``:
the plan stage emits an Atomic Step Graph (plan-only), and the
generate/execute/heal stages drive the full agentic run against the live
application. All agent inference flows through the repo's existing
``BaseAgent`` provider plumbing.
"""

import time
from typing import Any

from atlc.lifecycle import RunContext, Stage, StageResult, StageStatus
from atlc.settings import ATLCSettings


def _load_runner() -> Any:
    """Import the existing autonomous runner lazily and symmetrical to v1."""
    from engine.runner import AutonomousTestRunner

    return AutonomousTestRunner()


class AgentPlanHarness:
    """PLAN stage: decompose the requirement into an Atomic Step Graph."""

    stage: Stage = Stage.PLAN

    def __init__(self, settings: ATLCSettings) -> None:
        self.settings = settings

    async def run(self, context: RunContext) -> StageResult:
        if not context.requirement:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="No requirement supplied; plan stage skipped",
            )
        try:
            runner = _load_runner()
            report = await runner.run(
                requirement_input=context.requirement,
                target_url=context.target_url,
                plan_only=True,
            )
        except ImportError as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="Agent runner not importable in this environment",
                error=str(exc),
            )
        except Exception as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                summary="Planning failed with an unexpected error",
                error=f"{type(exc).__name__}: {exc}",
            )

        steps = getattr(report, "total_steps", None) or len(
            getattr(getattr(report, "plan", None), "steps", []) or []
        )
        context.data["plan_report"] = report
        return StageResult(
            stage=self.stage,
            status=StageStatus.PASSED,
            summary=f"Atomic Step Graph produced with {steps} steps",
            metrics={"steps": steps},
        )


class AgentExecuteHarness:
    """GENERATE + EXECUTE + HEAL stages: full agentic run with self-healing."""

    stage: Stage = Stage.GENERATE

    def __init__(self, settings: ATLCSettings, stage: Stage = Stage.GENERATE) -> None:
        self.settings = settings
        self.stage = stage

    async def run(self, context: RunContext) -> StageResult:
        if not context.requirement:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="No requirement supplied; agent execution skipped",
            )
        started = time.time()
        try:
            runner = _load_runner()
            report = await runner.run(
                requirement_input=context.requirement,
                target_url=context.target_url,
            )
        except ImportError as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.SKIPPED,
                summary="Agent runner not importable in this environment",
                error=str(exc),
            )
        except Exception as exc:
            return StageResult(
                stage=self.stage,
                status=StageStatus.ERROR,
                summary="Agent execution failed with an unexpected error",
                error=f"{type(exc).__name__}: {exc}",
            )

        passed = int(getattr(report, "passed_steps", 0) or 0)
        failed = int(getattr(report, "failed_steps", 0) or 0)
        healed = int(getattr(report, "healed_steps", 0) or 0)
        total = passed + failed
        context.data["agent_report"] = report
        status = StageStatus.PASSED if failed == 0 and total > 0 else StageStatus.FAILED
        return StageResult(
            stage=self.stage,
            status=status,
            duration_seconds=round(time.time() - started, 3),
            summary=f"Agent run: {passed}/{total} steps passed, {healed} healed",
            metrics={
                "total_steps": total,
                "passed_steps": passed,
                "failed_steps": failed,
                "healed_steps": healed,
            },
        )


class HealStageHarness(AgentExecuteHarness):
    """HEAL stage marker: re-runs the agentic pipeline, reporting heal counts."""

    def __init__(self, settings: ATLCSettings) -> None:
        super().__init__(settings, stage=Stage.HEAL)
