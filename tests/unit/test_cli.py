from unittest.mock import MagicMock

import pytest

from jl_teacher import cli
from jl_teacher.config import ConfigError
from jl_teacher.db import MigrationError


def test_parse_args_defaults_to_localhost():
    args = cli.parse_args([])
    assert (args.host, args.port, args.debug) == ("127.0.0.1", 5001, False)


def test_main_runs_app_with_arguments(monkeypatch):
    app = MagicMock()
    monkeypatch.setattr(cli, "create_app", lambda: app)
    assert cli.main(["--port", "5077", "--debug"]) == 0
    app.run.assert_called_once_with(host="127.0.0.1", port=5077, debug=True)


@pytest.mark.parametrize(
    ("error", "exit_code"), [(ConfigError("GEMINI_API_KEY is not set"), 2), (MigrationError("Disk full"), 1)]
)
def test_main_reports_why_the_app_does_not_start(monkeypatch, caplog, error, exit_code):
    monkeypatch.setattr(cli, "create_app", MagicMock(side_effect=error))
    assert cli.main([]) == exit_code
    assert str(error) in caplog.text
