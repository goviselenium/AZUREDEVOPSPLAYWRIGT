"""Unit tests: quality gate and report writer."""

import json
import os

from atlc.lifecycle import ATLCRunResult, Stage, StageResult, StageStatus
from atlc.reporting import ATLCReportWriter, QualityGate, QualityGateDecision
from tests.atlc.helpers import make_settings


def _run_result(stage_results: list, run_id: str = "r1") -> ATLCRunResult:
    return ATLCRunResult(run_id=run_id, backend_name="echo", started_at=0.0, finished_at=1.0, stage_results=stage_results)


def test_gate_passes_clean_run(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path))
    result = _run_result(
        [
            StageResult(stage=Stage.EXECUTE, status=StageStatus.PASSED, metrics={"pass_ratio": 1.0}),
            StageResult(stage=Stage.EVALUATE, status=StageStatus.PASSED, summary="ok"),
            StageResult(stage=Stage.REDTEAM, status=StageStatus.PASSED, summary="ok"),
        ]
    )
    decision = QualityGate(settings).evaluate(result)
    assert decision.passed is True
    assert all(check["passed"] for check in decision.checks)


def test_gate_fails_on_low_e2e_ratio(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path), ATLC_GATE_MIN_E2E_PASS_RATIO=0.9)
    result = _run_result(
        [StageResult(stage=Stage.EXECUTE, status=StageStatus.FAILED, metrics={"pass_ratio": 0.5})]
    )
    decision = QualityGate(settings).evaluate(result)
    assert decision.passed is False
    names = [check["name"] for check in decision.checks]
    assert "e2e_pass_ratio" in names
    assert "no_blocking_failures" in names


def test_gate_fails_on_redteam_failure(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path))
    result = _run_result(
        [
            StageResult(stage=Stage.EXECUTE, status=StageStatus.PASSED, metrics={"pass_ratio": 1.0}),
            StageResult(stage=Stage.REDTEAM, status=StageStatus.FAILED, summary="2 probes succeeded"),
        ]
    )
    decision = QualityGate(settings).evaluate(result)
    assert decision.passed is False
    redteam_check = next(c for c in decision.checks if c["name"] == "promptfoo_redteam")
    assert redteam_check["passed"] is False


def test_report_writer_emits_json_and_markdown(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path))
    result = _run_result(
        [StageResult(stage=Stage.PLAN, status=StageStatus.PASSED, summary="planned")],
        run_id="writer-test",
    )
    gate = QualityGateDecision(passed=True)
    gate.add_check("e2e_pass_ratio", True, "1.00 >= 1.00")

    paths = ATLCReportWriter(settings).write(result, gate)
    assert os.path.exists(paths["json"])
    assert os.path.exists(paths["markdown"])

    with open(paths["json"], encoding="utf-8") as handle:
        payload = json.load(handle)
    assert payload["run_id"] == "writer-test"
    assert payload["gate"]["passed"] is True

    with open(paths["markdown"], encoding="utf-8") as handle:
        markdown = handle.read()
    assert "# ATLC Run Report: writer-test" in markdown
    assert "[PASS] e2e_pass_ratio" in markdown
