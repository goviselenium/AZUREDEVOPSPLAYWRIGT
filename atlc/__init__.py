"""ATLC package: Automation Testing Life Cycle orchestration.

Unifies deterministic Playwright E2E, autonomous Playwright Test Agents
(Planner / Generator / Healer), DeepEval LLM evaluations, and Promptfoo
adversarial red teaming behind a single stage-based lifecycle, with
pluggable LLM backends (Claude / Gemini / Ollama) driven by environment
variables only.
"""

from atlc.lifecycle import (
    ATLCOrchestrator,
    ATLCRunResult,
    RunContext,
    Stage,
    StageResult,
    StageStatus,
)
from atlc.reporting import ATLCReportWriter
from atlc.settings import ATLCSettings, load_settings


__all__ = [
    "ATLCOrchestrator",
    "ATLCRunResult",
    "ATLCReportWriter",
    "ATLCSettings",
    "RunContext",
    "Stage",
    "StageResult",
    "StageStatus",
    "load_settings",
]
