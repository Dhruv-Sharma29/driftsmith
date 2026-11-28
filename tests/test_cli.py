"""CLI helpers that touch the local machine: .env loading."""

import os

import pytest

from driftsmith import cli


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("FLAGSMITH_API_URL", "FLAGSMITH_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def test_dotenv_accepts_export_quotes_and_spaces(tmp_path, clean_env):
    (tmp_path / ".env").write_text('export FLAGSMITH_API_URL = "http://x"\nFLAGSMITH_API_KEY=\'ser.abc\'\n# c\n')
    cli.load_dotenv(tmp_path / ".env")
    assert os.environ["FLAGSMITH_API_URL"] == "http://x" and os.environ["FLAGSMITH_API_KEY"] == "ser.abc"


def test_dotenv_never_overrides_the_environment(tmp_path, clean_env, monkeypatch):
    monkeypatch.setenv("FLAGSMITH_API_KEY", "from-env")
    (tmp_path / ".env").write_text("FLAGSMITH_API_KEY=from-file\nOTHER=1\n")
    cli.load_dotenv(tmp_path / ".env")
    assert os.environ["FLAGSMITH_API_KEY"] == "from-env" and "OTHER" not in os.environ
