"""Unit tests: CLI commands (validate / stages / backends)."""


from atlc import cli


def test_cli_stages_command(capsys) -> None:
    assert cli.main(["stages"]) == 0
    out = capsys.readouterr().out
    assert "plan" in out
    assert "gate" in out


def test_cli_backends_resolves_backend(capsys) -> None:
    exit_code = cli.main(["backends"])
    out = capsys.readouterr().out
    # .env may select any backend; only assert the command structure works.
    assert "Registered backends" in out
    assert exit_code in (0, 1)


def test_cli_validate_runs(capsys) -> None:
    exit_code = cli.main(["validate"])
    out = capsys.readouterr().out
    assert "Validation" in out
    assert exit_code in (0, 1)
