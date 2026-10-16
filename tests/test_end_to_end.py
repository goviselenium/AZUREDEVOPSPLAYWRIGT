import os
import pytest
from engine.runner import AutonomousTestRunner
from schema.execution_result import StepStatus


@pytest.mark.asyncio
async def test_full_autonomous_pipeline_execution():
    runner = AutonomousTestRunner()
    requirement_file = os.getenv(
        "TEST_REQUIREMENT_FILE",
        "tests/sample_requirements/saucedemo_checkout.md"
    ).strip()
    target_url = os.getenv("TEST_TARGET_URL", "").strip() or None

    report = await runner.run(requirement_input=requirement_file, target_url=target_url)

    assert report is not None
    assert report.total_steps > 0
    assert report.overall_status == StepStatus.PASSED
    assert report.passed_steps + report.healed_steps == report.total_steps
