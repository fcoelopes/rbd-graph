"""O sistema padrão da CLI vem do ambiente, sem mudar a prioridade de -s."""

from typer.testing import CliRunner

from rbd import cli


runner = CliRunner()


def test_gate_add_uses_rbd_system_when_s_is_omitted(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append((method, path, kwargs)))

    result = runner.invoke(cli.app, ["gate", "add", "G_ROOT", "--type", "series"], env={"RBD_SYSTEM": "RBD"})

    assert result.exit_code == 0, result.output
    assert calls[0][0:2] == ("POST", "/systems/RBD/gates")


def test_block_add_uses_rbd_system_when_s_is_omitted(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append((method, path, kwargs)))

    result = runner.invoke(cli.app, ["block", "add", "Bomba", "--ttf", "400,800"], env={"RBD_SYSTEM": "RBD"})

    assert result.exit_code == 0, result.output
    assert calls[0][0:2] == ("POST", "/systems/RBD/blocks")


def test_explicit_s_overrides_rbd_system(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append((method, path, kwargs)))

    result = runner.invoke(cli.app, ["gate", "add", "G_ROOT", "-s", "OUTRO", "--type", "series"], env={"RBD_SYSTEM": "RBD"})

    assert result.exit_code == 0, result.output
    assert calls[0][0:2] == ("POST", "/systems/OUTRO/gates")


def test_s_still_required_without_environment_or_flag(monkeypatch):
    monkeypatch.delenv("RBD_SYSTEM", raising=False)
    result = runner.invoke(cli.app, ["gate", "add", "G_ROOT", "--type", "series"], env={"RBD_SYSTEM": ""})
    assert result.exit_code != 0
    assert "--system" in result.output


def test_positional_system_uses_rbd_system_when_omitted(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append(path) or {})

    result = runner.invoke(cli.app, ["system", "topology", "--raw"], env={"RBD_SYSTEM": "RBD"})

    assert result.exit_code == 0, result.output
    assert calls == ["/systems/RBD/topology"]


def test_explicit_positional_system_overrides_environment(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append(path) or {})

    result = runner.invoke(cli.app, ["system", "topology", "OUTRO", "--raw"], env={"RBD_SYSTEM": "RBD"})

    assert result.exit_code == 0, result.output
    assert calls == ["/systems/OUTRO/topology"]


def test_positional_system_still_required_without_environment(monkeypatch):
    monkeypatch.delenv("RBD_SYSTEM", raising=False)

    result = runner.invoke(cli.app, ["system", "topology", "--raw"], env={"RBD_SYSTEM": ""})

    assert result.exit_code == 2
    assert "missing argument 'system'" in result.output.casefold()


def test_list_commands_use_rbd_system(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_req", lambda method, path, **kwargs: calls.append(path) or [])

    for command in ("block", "gate"):
        result = runner.invoke(cli.app, [command, "list"], env={"RBD_SYSTEM": "RBD"})
        assert result.exit_code == 0, result.output

    assert calls == ["/systems/RBD/blocks", "/systems/RBD/gates"]
