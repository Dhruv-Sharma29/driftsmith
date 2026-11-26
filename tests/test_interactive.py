"""plan --interactive: per-aspect selection, as asked for on Flagsmith #542."""

import argparse
import io
import json

import pytest

from driftsmith import cli
from driftsmith.diff import diff
from driftsmith.model import Snapshot
from helpers import flag, ov, snap
from test_apply import PROD, STAGING


def scripted(*answers):
    it = iter(answers)
    return lambda prompt: next(it)


SRC = snap("staging", flag("a", True, "x", fid=1), flag("b", overrides=[ov(1, 0), ov(2, 1)], fid=2),
           flag("c", value="keep-me", fid=3))
TGT = snap("production", flag("a", False, "y", fid=1), flag("b", overrides=[ov(2, 0), ov(3, 1)], fid=2),
           flag("c", value="prod", fid=3))
CHANGES = diff(SRC, TGT, ignore=lambda f, a: f == "c")
GROUPS = cli.promotable_groups(CHANGES)


def test_one_row_per_feature_aspect_and_ignored_left_out():
    assert [(f, a) for f, a, _ in GROUPS] == [("a", "enabled"), ("a", "value"), ("b", "segment_overrides")]
    assert [c.kind for c in GROUPS[2][2]] == ["added", "removed"]  # several override changes -> one row


def test_enter_keeps_everything():
    assert cli.choose(GROUPS, scripted(""), io.StringIO()) == {("a", "enabled"), ("a", "value"), ("b", "segment_overrides")}


def test_toggle_off_one_aspect_of_a_feature():
    assert cli.choose(GROUPS, scripted("2", ""), io.StringIO()) == {("a", "enabled"), ("b", "segment_overrides")}


def test_none_then_pick():
    assert cli.choose(GROUPS, scripted("n", "3", ""), io.StringIO()) == {("b", "segment_overrides")}


def test_quit_returns_none():
    assert cli.choose(GROUPS, scripted("q"), io.StringIO()) is None


def test_bad_input_is_rejected_and_selection_unchanged():
    out = io.StringIO()
    assert cli.choose(GROUPS, scripted("x", "9", ""), out) == {r[:2] for r in GROUPS}
    assert "Didn't understand 'x'" in out.getvalue() and "No row 9" in out.getvalue()


def test_rows_show_what_would_change():
    out = io.StringIO()
    cli.choose(GROUPS, scripted(""), out)
    text = out.getvalue()
    assert '[x] a  enabled            off -> on' in text
    assert "segment_overrides  added vip_users; removed eu_users" in text


def test_reorder_row_shows_both_orders():
    src = snap("s", flag("banner", overrides=[ov(2, 0), ov(1, 1)], fid=1))
    tgt = snap("t", flag("banner", overrides=[ov(1, 0), ov(2, 1)], fid=1))
    out = io.StringIO()
    cli.choose(cli.promotable_groups(diff(src, tgt)), scripted(""), out)
    assert "order vip_users > beta_testers -> beta_testers > vip_users" in out.getvalue()


class PlanApi:
    """Serves projects, environments and documents for cmd_plan."""

    def get_all(self, path):
        if path == "/api/v1/projects/":
            return [{"id": 1, "name": "Shop", "minimum_change_request_approvals": None}]
        return [{"id": 2, "name": "staging", "api_key": "env-key-staging"},
                {"id": 3, "name": "production", "api_key": "env-key-production"}]

    def get(self, path):
        return {"env-key-staging": STAGING, "env-key-production": PROD}[path.split("/")[4]]


def plan_args(tmp_path, **kw):
    return argparse.Namespace(project="Shop", envs=["staging", "production"], from_snapshot=None,
                              aspects=("enabled", "value", "variants", "segment_overrides"), config=None,
                              feature=None, output=str(tmp_path / "plan.json"), interactive=True, **kw)


def test_plan_interactive_writes_only_the_chosen_aspects(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no ./.driftsmith.toml
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    # rows: 1 api_base_url enabled, 2 api_base_url value, 3 new_checkout enabled -> keep only 2
    monkeypatch.setattr("builtins.input", scripted("1 3", ""))
    assert cli.cmd_plan(plan_args(tmp_path), PlanApi(), io.StringIO()) == 0
    plan = json.loads((tmp_path / "plan.json").read_text())
    assert [(f["feature_name"], f["aspects"]) for f in plan["features"]] == [("api_base_url", ["value"])]


def test_plan_interactive_quit_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", scripted("q"))
    assert cli.cmd_plan(plan_args(tmp_path), PlanApi(), io.StringIO()) == 1
    assert not (tmp_path / "plan.json").exists()


def test_plan_interactive_needs_a_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(ValueError, match="terminal"):
        cli.cmd_plan(plan_args(tmp_path), PlanApi(), io.StringIO())


@pytest.mark.parametrize("exc", [EOFError, KeyboardInterrupt])
def test_ctrl_d_or_ctrl_c_cancels_instead_of_crashing(exc):
    def ask(prompt):
        raise exc
    assert cli.choose(GROUPS, ask, io.StringIO()) is None


@pytest.mark.parametrize("exc", [EOFError, KeyboardInterrupt])
def test_apply_confirmation_ctrl_d_is_not_confirmed(tmp_path, monkeypatch, exc):
    from driftsmith import plan as planmod
    p = planmod.build(Snapshot.from_document(STAGING), Snapshot.from_document(PROD),
                      diff(Snapshot.from_document(STAGING), Snapshot.from_document(PROD)), "2026-11-27T10:00:00Z")
    (tmp_path / "p.json").write_text(planmod.to_json(p))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: (_ for _ in ()).throw(exc))
    seen = {}
    monkeypatch.setattr(cli, "run_apply", lambda p, api, w, confirm, out: seen.setdefault("ok", confirm(p)))
    monkeypatch.setattr(cli, "make_client", lambda read_only: None)
    cli.cmd_apply(argparse.Namespace(plan=str(tmp_path / "p.json"), yes=False), None, io.StringIO())
    assert seen["ok"] is False
