"""Safety invariants of `apply` (01-architecture §5) with a fake API. No network."""

import copy
import io
import json

import pytest

from driftsmith import cli, plan as planmod
from driftsmith.client import ApiError
from driftsmith.diff import diff
from driftsmith.model import Snapshot
from driftsmith.writers import typed

KEY, NOW = "env-key-production", "2026-11-27T10:00:00Z"


def doc(env, flags):
    """Minimal environment document. flags: {name: (fid, enabled, value)}."""
    return {"api_key": f"env-key-{env}", "name": env, "project": {"id": 1, "segments": []},
            "feature_states": [{"feature": {"id": fid, "name": n}, "enabled": en, "feature_state_value": v,
                                "multivariate_feature_state_values": []} for n, (fid, en, v) in flags.items()]}


STAGING = doc("staging", {"new_checkout": (1, True, None), "api_base_url": (2, True, "https://staging")})
PROD = doc("production", {"new_checkout": (1, False, None), "api_base_url": (2, False, "https://prod")})


class FakeApi:
    """`document` is the database (FakeWriter edits it). With cached=True the document endpoint
    keeps serving the copy it first returned, like CACHE_ENVIRONMENT_DOCUMENT_SECONDS > 0 (Q10),
    while the per-feature endpoints keep reading the database."""

    def __init__(self, document, env_cr=None, project_cr=None, cached=False):
        self.document = copy.deepcopy(document)
        self.cache, self.cached, self.live_reads = None, cached, []
        self.env = {"id": 3, "project": 1, "api_key": KEY, "name": document["name"],
                    "use_v2_feature_versioning": False, "minimum_change_request_approvals": env_cr}
        self.project = {"id": 1, "name": "Shop", "minimum_change_request_approvals": project_cr}

    def get(self, path):
        if not path.endswith("/document/"):
            return self.env
        if not self.cached:
            return copy.deepcopy(self.document)
        self.cache = self.cache or copy.deepcopy(self.document)
        return copy.deepcopy(self.cache)

    def get_all(self, path):
        if not path.startswith("/api/v1/features/"):
            return [self.project]
        self.live_reads.append(path)
        fid = int(path.rsplit("feature=", 1)[1])
        overrides = [(seg, fs) for seg in self.document["project"]["segments"]
                     for fs in seg["feature_states"] if fs["feature"]["id"] == fid]
        if "/feature-segments/" in path:
            return [{"id": 1000 + seg["id"], "segment": seg["id"], "segment_name": seg["name"],
                     "priority": fs["feature_segment"]["priority"]} for seg, fs in overrides]
        weights = lambda fs: [{"multivariate_feature_option": m["multivariate_feature_option"]["id"],
                               "percentage_allocation": m["percentage_allocation"]}
                              for m in fs["multivariate_feature_state_values"]]
        [default] = [fs for fs in self.document["feature_states"] if fs["feature"]["id"] == fid]
        return [{"feature_segment": None, "identity": None, "enabled": default["enabled"],
                 "feature_state_value": typed(default["feature_state_value"]),
                 "multivariate_feature_state_values": weights(default)},
                {"feature_segment": None, "identity": 7, "enabled": False,  # identity overrides are listed too
                 "feature_state_value": typed("someone"), "multivariate_feature_state_values": []},
                *({"feature_segment": 1000 + seg["id"], "identity": None, "enabled": fs["enabled"],
                   "feature_state_value": typed(fs["feature_state_value"]),
                   "multivariate_feature_state_values": weights(fs)} for seg, fs in overrides)]


class FakeWriter:
    """Stands in for V1/V2Writer: records calls; optionally really changes the fake target."""

    def __init__(self, api, effective=True, fail_on=None, exc=None):
        self.api, self.effective, self.fail_on, self.exc, self.calls = api, effective, fail_on, exc, []

    def apply(self, current, desired, aspects):
        self.calls.append((current.feature_name, tuple(aspects)))
        if current.feature_name == self.fail_on:
            raise self.exc or ApiError("PUT", "/x/", 500, "boom")
        if self.effective:
            for fs in self.api.document["feature_states"]:
                if fs["feature"]["name"] == current.feature_name:
                    for a in aspects:
                        fs["enabled" if a == "enabled" else "feature_state_value"] = getattr(desired, a)


def make_plan(only=None):
    src, tgt = Snapshot.from_document(STAGING), Snapshot.from_document(PROD)
    ignore = lambda f, a: f == "api_base_url" and a == "value"
    return planmod.build(src, tgt, diff(src, tgt, ignore=ignore), NOW, only)


@pytest.fixture
def run(monkeypatch, tmp_path):
    def _run(api, plan=None, confirm=True, **writer_kw):
        writer = FakeWriter(api, **writer_kw)
        monkeypatch.setattr(cli, "pick_writer", lambda *a: writer)
        out = io.StringIO()
        code = cli.run_apply(plan or make_plan(), api, None, lambda p: confirm, out, tmp_path)
        return code, writer, out.getvalue(), tmp_path
    return _run


def test_happy_path_verified_with_backup_and_audit(run):
    api = FakeApi(PROD)
    code, writer, out, state = run(api)
    assert code == 0 and "VERIFIED" in out
    assert writer.calls == [("api_base_url", ("enabled",)), ("new_checkout", ("enabled",))]
    assert api.document["feature_states"][1]["feature_state_value"] == "https://prod"  # I2: ignored value kept
    [backup] = (state / "backups").iterdir()
    assert json.loads(backup.read_text())["document"]["name"] == "production"       # I5
    audit = json.loads((state / "audit.jsonl").read_text())
    assert audit["result"] == "VERIFIED" and {f["status"] for f in audit["features"]} == {"applied"}


def test_stale_plan_refused_before_any_write_or_backup(run):  # I3
    changed = doc("production", {"new_checkout": (1, False, None), "api_base_url": (2, True, "https://prod")})
    with pytest.raises(cli.Refused, match="changed since"):
        run(FakeApi(changed))


def test_unrelated_change_does_not_make_plan_stale(run):
    p = make_plan(only={"new_checkout"})
    changed = doc("production", {"new_checkout": (1, False, None), "api_base_url": (2, True, "https://other")})
    code, writer, _, _ = run(FakeApi(changed), plan=p)
    assert code == 0 and writer.calls == [("new_checkout", ("enabled",))]


@pytest.mark.parametrize("kw", [{"env_cr": 1}, {"project_cr": 0}])
def test_change_request_environments_refused(run, kw, tmp_path):  # I4
    with pytest.raises(cli.Refused, match="change-request"):
        run(FakeApi(PROD, **kw))
    assert not (tmp_path / "backups").exists()


def test_not_confirmed_writes_nothing(run, tmp_path):
    with pytest.raises(cli.Refused, match="not confirmed"):
        run(FakeApi(PROD), confirm=False)
    assert not (tmp_path / "backups").exists()


def test_write_that_did_not_take_effect_is_a_mismatch(run):  # I6: a 200 is not proof
    code, _, out, state = run(FakeApi(PROD), effective=False)
    assert code == 1 and "MISMATCH" in out and "rollback.json" in out
    assert json.loads((state / "audit.jsonl").read_text())["result"] == "MISMATCH"


def test_stops_at_first_failure_and_reports_each_feature(run):
    code, writer, out, state = run(FakeApi(PROD), fail_on="api_base_url")
    assert code == 1 and "FAILED" in out
    assert writer.calls == [("api_base_url", ("enabled",))]  # new_checkout never attempted
    statuses = {f["name"]: f["status"] for f in json.loads((state / "audit.jsonl").read_text())["features"]}
    assert statuses == {"api_base_url": "failed", "new_checkout": "not attempted"}


def test_outputs_never_contain_the_api_key(run, monkeypatch):  # I7
    monkeypatch.setenv("FLAGSMITH_API_KEY", "ser.super-secret-org-key")
    _, _, out, state = run(FakeApi(PROD))
    files = [p.read_text() for p in state.rglob("*") if p.is_file()]
    assert all("super-secret" not in t for t in [out, *files, planmod.to_json(make_plan())])


def test_cli_exit_codes(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FLAGSMITH_API_KEY", raising=False)
    monkeypatch.delenv("FLAGSMITH_API_URL", raising=False)
    assert cli.main(["diff", "a", "b"]) == 2                     # missing config -> usage error
    monkeypatch.setenv("FLAGSMITH_API_URL", "http://x"); monkeypatch.setenv("FLAGSMITH_API_KEY", "k")
    assert cli.main(["diff", "a", "b", "--aspects", "colour"]) == 2
    (tmp_path / "p.json").write_text("{not json")
    assert cli.main(["apply", "p.json", "--yes"]) == 2           # malformed plan


def test_target_changed_while_the_prompt_was_open_is_refused(monkeypatch, tmp_path):  # I3 after confirming
    api = FakeApi(PROD)

    def colleague_edits_then_confirm(p):
        api.document["feature_states"][1]["enabled"] = True  # api_base_url, a planned feature
        return True

    writer = FakeWriter(api)
    monkeypatch.setattr(cli, "pick_writer", lambda *a: writer)
    with pytest.raises(cli.Refused, match="changed since"):
        cli.run_apply(make_plan(), api, None, colleague_edits_then_confirm, io.StringIO(), tmp_path)
    assert writer.calls == [] and not (tmp_path / "backups").exists()


def test_non_api_write_error_still_verifies_and_audits(run):
    code, _, out, state = run(FakeApi(PROD), fail_on="api_base_url", exc=TimeoutError("timed out"))
    assert code == 1 and "FAILED" in out and "TimeoutError: timed out" in out
    assert json.loads((state / "audit.jsonl").read_text())["result"] == "FAILED"


def test_two_applies_in_the_same_second_keep_both_backups(run, monkeypatch):  # I5
    monkeypatch.setattr(cli, "now", lambda: NOW)
    api = FakeApi(PROD)
    assert run(api, plan=make_plan(only={"new_checkout"}))[0] == 0
    code, _, _, state = run(api, plan=make_plan(only={"api_base_url"}))
    backups = sorted(b.name for b in (state / "backups").iterdir())
    assert code == 0 and backups == ["production-2026-11-27T100000Z-1.json", "production-2026-11-27T100000Z.json"]
    first = json.loads((state / "backups" / backups[1]).read_text())["document"]
    assert first["feature_states"][0]["enabled"] is False  # state before the first apply survived


def test_unexpected_crash_exits_2_not_1(monkeypatch, tmp_path):  # 1 would read as "drift" in CI
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FLAGSMITH_API_URL", "http://x"); monkeypatch.setenv("FLAGSMITH_API_KEY", "k")
    monkeypatch.setattr(cli, "cmd_diff", lambda *a: {}["missing"])
    assert cli.main(["diff", "a", "b"]) == 2


def test_plan_naming_another_environment_is_refused(run):
    """The confirmation asks for p.target_env; it must be the environment the key points at."""
    import dataclasses
    p = dataclasses.replace(make_plan(), target_env="staging")  # key is production's
    api = FakeApi(PROD)
    with pytest.raises(cli.Refused, match="belongs to 'production'"):
        run(api, plan=p)


def test_backup_stays_inside_the_state_dir_for_any_environment_name(run, tmp_path):
    odd = copy.deepcopy(PROD) | {"name": "../../prod/eu"}
    src, tgt = Snapshot.from_document(STAGING), Snapshot.from_document(odd)
    p = planmod.build(src, tgt, diff(src, tgt), NOW, {"new_checkout"})
    code, _, _, state = run(FakeApi(odd), plan=p)
    [backup] = (state / "backups").iterdir()
    assert code == 0 and backup.name.startswith("prod_eu-")


def test_changes_are_shown_before_confirming(monkeypatch, tmp_path):
    api, out, seen = FakeApi(PROD), io.StringIO(), {}
    monkeypatch.setattr(cli, "pick_writer", lambda *a: FakeWriter(api))
    cli.run_apply(make_plan(), api, None, lambda p: seen.setdefault("shown", out.getvalue()) or True, out, tmp_path)
    assert "new_checkout  enabled  changed  off" in seen["shown"] and "backup:" not in seen["shown"]


def test_preview_is_computed_from_desired_not_from_the_reviewed_changes(monkeypatch, tmp_path):
    """A hand-edited `desired` can't hide behind an unchanged `changes` list."""
    d = json.loads(planmod.to_json(make_plan(only={"new_checkout"})))
    d["features"][0]["desired"]["value"], d["features"][0]["aspects"] = "edited", ["enabled", "value"]
    api, out = FakeApi(PROD), io.StringIO()
    monkeypatch.setattr(cli, "pick_writer", lambda *a: FakeWriter(api))
    with pytest.raises(cli.Refused):
        cli.run_apply(planmod.from_json(json.dumps(d)), api, None, lambda p: False, out, tmp_path)
    assert '"edited"' in out.getvalue()


def test_ctrl_c_mid_apply_still_verifies_audits_and_prints_restore(run):
    code, _, out, state = run(FakeApi(PROD), fail_on="new_checkout", exc=KeyboardInterrupt())
    assert code == 1 and "interrupted (Ctrl-C)" in out and "FAILED" in out
    assert "--project Shop" in out  # the restore command works when the key sees several projects
    statuses = {f["name"]: f["status"] for f in json.loads((state / "audit.jsonl").read_text())["features"]}
    assert statuses == {"api_base_url": "applied", "new_checkout": "failed"}


def test_progress_is_printed_as_each_feature_is_written(run):
    _, _, out, _ = run(FakeApi(PROD))
    assert out.index("applied        api_base_url") < out.index("applied        new_checkout") < out.index("VERIFIED")


# --- a cached environment document (02-flagsmith-api Q10, invariant I8) ----------------------

def test_cached_document_cannot_hide_a_concurrent_edit(run, tmp_path):
    """Found live with CACHE_ENVIRONMENT_DOCUMENT_SECONDS=60: the cached document still showed the
    reviewed state, so the stale check passed and a colleague's edit was overwritten."""
    api = FakeApi(PROD, cached=True)
    api.get(f"/api/v1/environments/{KEY}/document/")         # `plan` filled the cache
    api.document["feature_states"][1]["enabled"] = True        # colleague edits api_base_url (planned)
    with pytest.raises(cli.Refused, match=r"doesn't match its live feature states \(api_base_url\)"):
        run(api)
    assert not (tmp_path / "backups").exists()


def test_verify_reads_past_a_cached_document(run):
    """Writes landed but the cached document still shows the old state: VERIFIED, with a note."""
    code, _, out, _ = run(FakeApi(PROD, cached=True))
    assert code == 0 and "VERIFIED" in out and "MISMATCH" not in out
    assert "still shows the old state of 2 feature(s)" in out


def test_uncached_document_gets_no_note(run):
    _, _, out, _ = run(FakeApi(PROD))
    assert "note:" not in out


def test_backup_records_what_the_apply_writes(run):
    _, _, _, state = run(FakeApi(PROD))
    [backup] = (state / "backups").iterdir()
    assert json.loads(backup.read_text())["planned"] == {"api_base_url": ["enabled"], "new_checkout": ["enabled"]}


def test_uncached_reads_cost_one_request_per_planned_feature(run):
    """300 features made the first version of the check take minutes; keep its cost bounded:
    one pass right before writing, no segment lookup without overrides, none to verify when the
    document already agrees."""
    api = FakeApi(PROD)
    code, _, _, _ = run(api)
    assert code == 0 and len(api.live_reads) == 2
    assert all("/featurestates/" in p for p in api.live_reads)
