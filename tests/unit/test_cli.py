from unittest.mock import MagicMock

from jl_teacher import cli
from jl_teacher.config import ConfigError


def test_parse_args_defaults_to_localhost():
    args = cli.parse_args([])
    assert (args.host, args.port, args.debug) == ("127.0.0.1", 5001, False)


def test_main_runs_app_with_arguments(monkeypatch):
    app = MagicMock()
    monkeypatch.setattr(cli, "create_app", lambda: app)
    assert cli.main(["--port", "5077", "--debug"]) == 0
    app.run.assert_called_once_with(host="127.0.0.1", port=5077, debug=True)


def test_main_returns_2_on_invalid_config(monkeypatch, caplog):
    def broken():
        raise ConfigError("GEMINI_API_KEY is not set")

    monkeypatch.setattr(cli, "create_app", broken)
    assert cli.main([]) == 2
    assert "GEMINI_API_KEY is not set" in caplog.text
