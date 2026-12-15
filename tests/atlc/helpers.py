"""Shared test helpers for ATLC unit tests."""


from atlc.settings import ATLCSettings


def make_settings(**overrides: object) -> ATLCSettings:
    """Build ATLCSettings from explicit kwargs only (ignores .env / env vars).

    Guarantees unit tests are hermetic regardless of developer or CI env.
    """
    overrides.setdefault("ATLC_LLM_BACKEND", "echo")
    overrides.setdefault("ATLC_OUTPUT_DIR", "output/atlc-test")
    return ATLCSettings(_env_file=None, **overrides)
