"""Command-line entrypoint: ``python -m atlc <command>``.

Commands:
  run       Execute the full ATLC lifecycle.
  backends  List registered LLM backends and the resolved selection.
  stages    List the configured stage order.
  validate  Verify environment configuration and tool availability.
"""

import argparse
import asyncio
import os
import sys
import time
import uuid

from atlc.harnesses.agents_harness import AgentPlanHarness
from atlc.harnesses.deepeval_harness import DeepEvalHarness, deepeval_available
from atlc.harnesses.playwright_harness import PlanOnlyE2EHarness, PlaywrightE2EHarness
from atlc.harnesses.promptfoo_harness import PromptfooHarness
from atlc.lifecycle import ATLCOrchestrator, Stage
from atlc.llm.base import LLMError
from atlc.llm.registry import available_backends, create_backend
from atlc.reporting import ATLCReportWriter, GateStageHarness
from atlc.settings import VALID_BACKENDS, load_settings


def build_orchestrator(use_agent_plan: bool = False):
    """Wire the default harness set into an orchestrator."""
    settings = load_settings()
    backend = create_backend(settings)

    orchestrator = ATLCOrchestrator(settings)
    orchestrator.register(PlaywrightE2EHarness(settings))
    orchestrator.register(DeepEvalHarness(settings, backend=backend))
    orchestrator.register(PromptfooHarness(settings))
    orchestrator.register(GateStageHarness(settings))
    if use_agent_plan:
        orchestrator.register(AgentPlanHarness(settings))
    else:
        orchestrator.register(PlanOnlyE2EHarness(settings))
    return settings, backend, orchestrator


def cmd_run(args: argparse.Namespace) -> int:
    settings, backend, orchestrator = build_orchestrator(use_agent_plan=args.agents)
    run_id = args.run_id or settings.ATLC_RUN_ID or f"run-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

    stages = [Stage(s) for s in args.stages.split(",")] if args.stages else None

    async def execute() -> int:
        result = await orchestrator.run(
            run_id=run_id,
            stages=stages,
            requirement=args.requirement or "",
        )
        result.finished_at = time.time()

        from atlc.reporting import QualityGate

        decision = QualityGate(settings).evaluate(result)
        paths = ATLCReportWriter(settings).write(result, decision)
        print(f"ATLC run {result.run_id}: verdict={result.verdict}")
        print(f"  JSON:     {paths['json']}")
        print(f"  Markdown: {paths['markdown']}")
        return 0 if decision.passed else 1

    return asyncio.run(execute())


def cmd_backends(_args: argparse.Namespace) -> int:
    settings = load_settings()
    print("Registered backends:", ", ".join(available_backends()))
    print("ATLC_LLM_BACKEND:", settings.ATLC_LLM_BACKEND)
    try:
        backend = create_backend(settings)
        print("Resolved backend:", backend.name, "| model:", getattr(backend, "model", "n/a"))
    except LLMError as exc:
        print("Backend resolution failed:", exc)
        return 1
    return 0


def cmd_stages(_args: argparse.Namespace) -> int:
    settings = load_settings()
    print("Configured stage order:", " -> ".join(settings.stages))
    print("Canonical stages:", ", ".join(stage.value for stage in Stage))
    return 0


def cmd_validate(_args: argparse.Namespace) -> int:
    settings = load_settings()
    failures = []

    if settings.ATLC_LLM_BACKEND not in VALID_BACKENDS + ["auto"]:
        failures.append(f"ATLC_LLM_BACKEND invalid: {settings.ATLC_LLM_BACKEND}")

    try:
        backend = create_backend(settings)
        print(f"Backend '{backend.name}' resolved from environment")
    except LLMError as exc:
        failures.append(str(exc))

    if not deepeval_available():
        print("NOTE: deepeval not installed -> evaluate stage will be skipped")
    try:
        import yaml  # noqa: F401
    except ImportError:
        print("NOTE: PyYAML not installed -> promptfoo config generation will fail")

    for path in settings.e2e_testpaths:
        if not os.path.exists(path):
            failures.append(f"E2E testpath does not exist: {path}")

    if failures:
        print("Validation failures:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("Validation passed")
    return 0


def main(argv: list = None) -> int:
    parser = argparse.ArgumentParser(prog="atlc", description="Automation Testing Life Cycle runner")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Execute the ATLC lifecycle")
    run_parser.add_argument("--requirement", default="", help="Requirement text for agent stages")
    run_parser.add_argument("--run-id", default=None, help="Stable run identifier")
    run_parser.add_argument("--stages", default=None, help="Comma-separated stage subset to run")
    run_parser.add_argument("--agents", action="store_true", help="Use agent Planner for the plan stage")
    run_parser.set_defaults(func=cmd_run)

    backends_parser = sub.add_parser("backends", help="List LLM backends")
    backends_parser.set_defaults(func=cmd_backends)

    stages_parser = sub.add_parser("stages", help="Show stage order")
    stages_parser.set_defaults(func=cmd_stages)

    validate_parser = sub.add_parser("validate", help="Validate environment configuration")
    validate_parser.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
