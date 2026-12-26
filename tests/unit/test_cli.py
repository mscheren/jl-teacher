from unittest.mock import MagicMock

import pytest

from jl_teacher import cli
from jl_teacher.config import ConfigError
from jl_teacher.db import MigrationError


@pytest.fixture(autouse=True)
def start_reminders(monkeypatch):
    start = MagicMock()
    monkeypatch.setattr(cli, "start_reminders", start)
    return start


def test_parse_args_defaults_to_localhost():
    args = cli.parse_args([])
    assert (args.host, args.port, args.debug) == ("127.0.0.1", 5001, False)


def test_main_runs_app_with_arguments(monkeypatch):
    app = MagicMock()
    monkeypatch.setattr(cli, "create_app", lambda: app)
    assert cli.main(["--port", "5077", "--debug"]) == 0
    app.run.assert_called_once_with(host="127.0.0.1", port=5077, debug=True)


@pytest.mark.parametrize(
    ("arguments", "is_reloader", "is_started"),
    [([], False, True), (["--debug"], False, False), (["--debug"], True, True)],
)
def test_reminders_and_synchronization_run_in_one_process(
    monkeypatch, start_reminders, arguments, is_reloader, is_started
):
    synchronizer = MagicMock()
    monkeypatch.setattr(cli, "create_app", MagicMock())
    monkeypatch.setattr("jl_teacher.web.storage.synchronizer", lambda _app: synchronizer)
    monkeypatch.setattr(cli, "is_running_from_reloader", lambda: is_reloader)
    cli.main(arguments)
    assert start_reminders.called == synchronizer.request.called == is_started


@pytest.mark.parametrize(("host", "status"), [("127.0.0.1", 400), ("localhost", 400), ("192.168.1.5", 200)])
def test_other_host_names_are_accepted_only_in_the_network(monkeypatch, app, client, host, status):
    monkeypatch.setattr(cli, "create_app", lambda: app)
    monkeypatch.setattr(app, "run", MagicMock())
    assert cli.main(["--host", host]) == 0
    address = "http://192.168.1.5:5001"
    assert client.get("/", headers={"Host": "192.168.1.5:5001", "Origin": address}).status_code == status
    assert client.get("/", headers={"Host": "192.168.1.5:5001", "Origin": "https://example.com"}).status_code != 200


def test_help_warns_about_access_from_the_network(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["--help"])
    assert "everyone in the network can read the sessions" in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize(
    ("error", "exit_code"), [(ConfigError("DB_PATH must not be empty"), 2), (MigrationError("Disk full"), 1)]
)
def test_main_reports_why_the_app_does_not_start(monkeypatch, caplog, error, exit_code):
    monkeypatch.setattr(cli, "create_app", MagicMock(side_effect=error))
    assert cli.main([]) == exit_code
    assert str(error) in caplog.text
