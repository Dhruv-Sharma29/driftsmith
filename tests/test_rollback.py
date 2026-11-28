"""plan --from-snapshot: rollback from a backup only restores what that apply wrote."""

import argparse
import copy
import io
import json

import pytest

from driftsmith import cli
from test_apply import PROD, STAGING
from test_interactive import PlanApi


def backup_of(doc, planned=None):
    data = {"taken_at": "2026-11-27T100000Z", "environment": doc["name"], "document": doc}
    return data | ({"planned": planned} if planned is not None else {})


def rollback(tmp_path, monkeypatch, backup):
    monkeypatch.chdir(tmp_path)  # no ./.driftsmith.toml
    (tmp_path / "backup.json").write_text(json.dumps(backup))
    args = argparse.Namespace(project="Shop", envs=["production"], from_snapshot=str(tmp_path / "backup.json"),
                              aspects=("enabled", "value", "variants", "segment_overrides"), config=None,
                              feature=None, output=str(tmp_path / "rollback.json"), interactive=False)
    code = cli.cmd_plan(args, PlanApi(), io.StringIO())
    plan = json.loads((tmp_path / "rollback.json").read_text())
    return code, [(f["feature_name"], f["aspects"]) for f in plan["features"]]


# Before the apply: new_checkout was on, api_base_url had another value. Production is PROD now.
OLD = copy.deepcopy(PROD)
OLD["feature_states"][0]["enabled"] = True
OLD["feature_states"][1]["feature_state_value"] = "https://old"


def test_rollback_restores_only_what_the_apply_wrote(tmp_path, monkeypatch):
    # The apply wrote new_checkout's enabled state; api_base_url changed later, by someone else.
    code, planned = rollback(tmp_path, monkeypatch, backup_of(OLD, {"new_checkout": ["enabled"]}))
    assert code == 0 and planned == [("new_checkout", ["enabled"])]


def test_backup_without_a_record_restores_everything_with_a_warning(tmp_path, monkeypatch, capsys):
    _, planned = rollback(tmp_path, monkeypatch, backup_of(OLD))
    assert planned == [("api_base_url", ["value"]), ("new_checkout", ["enabled"])]
    assert "covers every difference" in capsys.readouterr().err


def test_backup_of_another_environment_is_refused(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="backup is of environment 'staging', not 'production'"):
        rollback(tmp_path, monkeypatch, backup_of(STAGING, {"new_checkout": ["enabled"]}))
