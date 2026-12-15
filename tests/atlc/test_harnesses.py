"""Unit tests: harness adapters (offline paths only, no paid APIs)."""

import os

import pytest

from atlc.harnesses.deepeval_harness import DeepEvalHarness, deepeval_available
from atlc.harnesses.playwright_harness import PlaywrightE2EHarness
from atlc.harnesses.promptfoo_harness import PromptfooHarness
from atlc.lifecycle import RunContext, Stage, StageStatus
from tests.atlc.helpers import make_settings


def _context(tmp_path, run_id: str = "h1") -> RunContext:
    return RunContext(run_id=run_id, artifacts_dir=str(tmp_path), backend_name="echo")


# --- PlaywrightE2EHarness ----------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_harness_runs_inline_pytest(tmp_path) -> None:
    test_file = tmp_path / "test_smoke_ok.py"
    test_file.write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n\n\ndef test_ok2():\n    assert True\n",
        encoding="utf-8",
    )
    settings = make_settings(
        ATLC_OUTPUT_DIR=str(tmp_path),
        ATLC_E2E_TESTPATHS=str(test_file),
    )
    harness = PlaywrightE2EHarness(settings)
    result = await harness.run(_context(tmp_path))

    assert result.stage is Stage.EXECUTE
    assert result.status is StageStatus.PASSED
    assert result.metrics["total"] == 2
    assert result.metrics["pass_ratio"] == 1.0
    assert any(os.path.exists(a) for a in result.artifacts)


@pytest.mark.asyncio
async def test_e2e_harness_fails_when_tests_fail(tmp_path) -> None:
    test_file = tmp_path / "test_smoke_bad.py"
    test_file.write_text("def test_bad():\n    assert False\n", encoding="utf-8")
    settings = make_settings(
        ATLC_OUTPUT_DIR=str(tmp_path),
        ATLC_E2E_TESTPATHS=str(test_file),
        ATLC_GATE_MIN_E2E_PASS_RATIO=1.0,
    )
    harness = PlaywrightE2EHarness(settings)
    result = await harness.run(_context(tmp_path))
    assert result.status is StageStatus.FAILED
    assert result.metrics["failed"] == 1


@pytest.mark.asyncio
async def test_e2e_harness_errors_without_collected_tests(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path), ATLC_E2E_TESTPATHS=str(tmp_path / "nope"))
    harness = PlaywrightE2EHarness(settings)
    result = await harness.run(_context(tmp_path))
    assert result.status is StageStatus.ERROR
    assert "No tests collected" in result.summary


# --- PromptfooHarness ---------------------------------------------------------


def test_promptfoo_provider_mapping(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path))
    harness = PromptfooHarness(settings)
    assert harness.provider_block("claude")["id"].startswith("anthropic:messages:")
    assert harness.provider_block("gemini")["id"].startswith("vertex:gemini:")
    assert harness.provider_block("ollama")["id"].startswith("ollama:chat:")
    assert harness.provider_block("echo")["id"] == "echo"


def test_promptfoo_config_generation(tmp_path) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path))
    harness = PromptfooHarness(settings)
    path = harness.write_config("claude", str(tmp_path / "pf" / "promptfooconfig.yaml"))
    assert os.path.exists(path)

    import yaml

    with open(path, encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    assert config["providers"] == [{"id": "anthropic:messages:claude-sonnet-4-5"}]
    assert "prompt-extraction" in config["redteam"]["plugins"]


@pytest.mark.asyncio
async def test_promptfoo_harness_skips_without_npx(tmp_path, monkeypatch) -> None:
    settings = make_settings(ATLC_OUTPUT_DIR=str(tmp_path), ATLC_PROMPTFOO_CMD="definitely-not-a-real-binary-xyz")
    monkeypatch.setattr(
        "atlc.harnesses.promptfoo_harness.shutil.which", lambda name: None
    )
    harness = PromptfooHarness(settings)
    result = await harness.run(_context(tmp_path))
    assert result.status is StageStatus.SKIPPED
    assert "not found on PATH" in result.summary
    # Config artifact is still produced for inspection.
    assert any(a.endswith(".yaml") for a in result.artifacts)


# --- DeepEvalHarness -----------------------------------------------------------


@pytest.mark.asyncio
async def test_deepeval_skips_gracefully_when_not_installed(tmp_path) -> None:
    settings = make_settings(
        ATLC_OUTPUT_DIR=str(tmp_path),
        ATLC_EVAL_TESTPATHS=str(tmp_path / "evals"),
    )
    harness = DeepEvalHarness(settings)
    if deepeval_available():
        pytest.skip("deepeval is installed in this environment")
    result = await harness.run(_context(tmp_path))
    assert result.status is StageStatus.SKIPPED
    assert "deepeval is not installed" in result.summary
