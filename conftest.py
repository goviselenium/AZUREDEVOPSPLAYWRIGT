import os
import pytest
from config.settings import settings


def pytest_configure(config):
    """
    Ensure all required output and artifact directories exist prior to
    parallel test execution (pytest-xdist) and JUnit XML generation in CI/CD.
    """
    subdirs = ["reports", "traces", "videos", "screenshots", "junit"]
    os.makedirs("output", exist_ok=True)
    os.makedirs(settings.ARTIFACTS_DIR, exist_ok=True)
    for sub in subdirs:
        os.makedirs(os.path.join(settings.ARTIFACTS_DIR, sub), exist_ok=True)


@pytest.fixture(scope="session")
def ci_requirement_file() -> str:
    """Returns the requirement scenario file configured for CI or default SauceDemo scenario."""
    return os.getenv("TEST_REQUIREMENT_FILE", "tests/sample_requirements/saucedemo_checkout.md")


@pytest.fixture(scope="session")
def ci_target_url():
    """Returns optional target base URL override from CI environment."""
    url = os.getenv("TEST_TARGET_URL", "").strip()
    return url if url else None
