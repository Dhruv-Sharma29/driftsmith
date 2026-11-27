import json

import pytest

from driftsmith import plan
from driftsmith.diff import diff
from helpers import flag, ov, snap

NOW = "2026-11-27T10:00:00Z"
SRC = snap("staging",
           flag("new_checkout", True, fid=1),
           flag("banner", overrides=[ov(2, 0, True, "x"), ov(1, 1)], fid=2),
           flag("api_url", value="staging", fid=3),
           flag("only_in_staging", fid=4))
TGT = snap("production",
           flag("new_checkout", False, fid=1),
           flag("banner", overrides=[ov(1, 0)], fid=2),
           flag("api_url", value="prod", fid=3),
           flag("untouched", fid=5))


def make(only=None, tgt=TGT):
    return plan.build(SRC, tgt, diff(SRC, tgt, ignore=lambda f, a: f == "api_url"), NOW, only)


def test_plans_only_promotable_non_ignored_features():
    p = make()
    assert [f.feature_name for f in p.features] == ["banner", "new_checkout"]  # not api_url (ignored), not missing ones
    assert p.features[0].aspects == ("segment_overrides",)
    assert p.features[0].desired == SRC.flags["banner"]


def test_only_filter():
    assert [f.feature_name for f in make(only={"banner"}).features] == ["banner"]


def test_fingerprint_is_deterministic():
    assert make().target_fingerprint == make().target_fingerprint


def test_unrelated_target_edit_keeps_plan_valid():
    edited = snap("production", *TGT.flags.values(), flag("untouched", False, fid=5))
    assert not plan.is_stale(make(), edited)


def test_planned_feature_edit_makes_plan_stale():
    edited = snap("production", *[f for n, f in TGT.flags.items() if n != "banner"],
                  flag("banner", overrides=[ov(1, 0), ov(3, 1)], fid=2))
    assert plan.is_stale(make(), edited)


def test_deleted_planned_feature_makes_plan_stale():
    edited = snap("production", *[f for n, f in TGT.flags.items() if n != "new_checkout"])
    assert plan.is_stale(make(), edited)


def test_json_round_trip():
    p = make()
    assert plan.from_json(plan.to_json(p)) == p


def test_json_round_trip_with_variant_change():
    s = snap("s", flag("pricing", variants=[(10, 50.0), (11, 50.0)], fid=7))
    t = snap("p", flag("pricing", variants=[(10, 90.0), (11, 10.0)], fid=7))
    p = plan.build(s, t, diff(s, t), NOW)
    assert plan.from_json(plan.to_json(p)) == p


def test_plan_never_contains_org_api_key_field():
    text = plan.to_json(make())
    assert "api_key" not in text.lower() and "Api-Key" not in text


def _mutate(fn):
    d = json.loads(plan.to_json(make()))
    fn(d)
    return json.dumps(d)


@pytest.mark.parametrize("mutate, msg", [
    (lambda d: d.update(version=2), "unsupported plan version"),
    (lambda d: d.update(target_fingerprint="md5:abc"), "sha256"),
    (lambda d: d["features"][0].update(aspects=["colour"]), "invalid aspects"),
    (lambda d: d["features"][0].update(aspects=[]), "invalid aspects"),
    (lambda d: d["features"][1]["desired"].update(enabled="false"), "enabled has invalid type"),
    (lambda d: d["features"][1]["desired"].update(value={"a": 1}), "value has invalid type"),
    (lambda d: d["features"][0]["desired"].update(feature_name="other"), "desired state is for"),
    (lambda d: d["features"].append(d["features"][0]), "duplicate features"),
    (lambda d: d.pop("target"), "malformed plan file"),
])
def test_tampered_or_broken_plan_rejected(mutate, msg):
    with pytest.raises(ValueError, match=msg):
        plan.from_json(_mutate(mutate))


def test_not_json_rejected():
    with pytest.raises(ValueError, match="not valid JSON"):
        plan.from_json("{nope")


def test_override_weights_round_trip_and_old_plans_still_parse():
    s = snap("s", flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 30.0), (11, 70.0)])], fid=9))
    t = snap("p", flag("pricing", overrides=[ov(1, 0, True, "c")], fid=9))
    p = plan.build(s, t, diff(s, t), NOW)
    back = plan.from_json(plan.to_json(p))
    assert back == p and back.features[0].desired.segment_overrides[0].variants == ((10, 30.0), (11, 70.0))
    d = json.loads(plan.to_json(p))
    del d["features"][0]["desired"]["segment_overrides"][0]["variants"]  # a plan written before override weights were compared
    assert plan.from_json(json.dumps(d)).features[0].desired.segment_overrides[0].variants == ()
