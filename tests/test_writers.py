import io
import urllib.error

import pytest

from driftsmith.client import ApiError, Client
from driftsmith.writers import V1Writer, V2Writer, merge, pick_writer, typed
from helpers import flag, ov


class FakeClient:
    """Canned GETs by path; records every write. Never touches the network."""

    def __init__(self, gets=None):
        self.gets, self.writes = gets or {}, []

    def get_all(self, path):
        return self.gets[path]

    def write(self, method, path, body=None):
        self.writes.append((method, path, body))


ENV_ID, KEY = 3, "env-key-production"


# --- merge (invariant I2) -----------------------------------------------------------------

def test_merge_takes_only_planned_aspects():
    cur = flag("api_base_url", enabled=False, value="https://api.shop.test", fid=6)
    src = flag("api_base_url", enabled=True, value="https://staging.api.shop.test", fid=6)
    want = merge(cur, src, ["enabled"])
    assert want.enabled is True and want.value == "https://api.shop.test"


def test_merge_rejects_unknown_aspect():
    with pytest.raises(ValueError):
        merge(flag("x"), flag("x"), ["colour"])


def test_typed_values():
    assert typed(True) == {"type": "bool", "boolean_value": True}  # bool before int: True is an int
    assert typed(7) == {"type": "int", "integer_value": 7}
    assert typed("a") == {"type": "unicode", "string_value": "a"}
    assert typed(None) == {"type": "unicode", "string_value": None}


# --- V1 ----------------------------------------------------------------------------------

def default_state(fid, value, mvs=()):
    return [{"id": 40 + fid, "feature": fid, "feature_segment": None, "enabled": False,
             "feature_state_value": value, "multivariate_feature_state_values": list(mvs)}]


def test_v1_enabled_only_plan_keeps_targets_ignored_value():
    """The api_base_url case: enabled planned, value ignored -> prod URL must survive."""
    fc = FakeClient({f"/api/v1/environments/{KEY}/featurestates/?feature=6": default_state(6, "https://api.shop.test")})
    cur = flag("api_base_url", enabled=False, value="https://api.shop.test", fid=6)
    src = flag("api_base_url", enabled=True, value="https://staging.api.shop.test", fid=6)
    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["enabled"])
    [(method, path, body)] = fc.writes
    assert (method, path) == ("PUT", f"/api/v1/environments/{KEY}/featurestates/46/")
    assert body["enabled"] is True and body["feature_state_value"] == "https://api.shop.test"
    assert body["environment"] == ENV_ID and body["feature"] == 6


def test_v1_variants_use_full_put_with_mv_ids():
    mvs = [{"id": 9, "multivariate_feature_option": 1, "percentage_allocation": 90.0},
           {"id": 10, "multivariate_feature_option": 2, "percentage_allocation": 10.0}]
    fc = FakeClient({f"/api/v1/environments/{KEY}/featurestates/?feature=3": default_state(3, "control", mvs)})
    cur = flag("pricing_page", value="control", variants=[(1, 90.0), (2, 10.0)], fid=3)
    src = flag("pricing_page", value="control", variants=[(1, 50.0), (2, 50.0)], fid=3)
    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["variants"])
    [(method, _, body)] = fc.writes
    assert method == "PUT"  # PATCH silently drops weights (02-flagsmith-api Q1)
    assert body["multivariate_feature_state_values"] == [
        {"id": 9, "multivariate_feature_option": 1, "percentage_allocation": 50.0},
        {"id": 10, "multivariate_feature_option": 2, "percentage_allocation": 50.0}]


def test_v1_overrides_delete_create_update_then_reorder():
    fsegs = f"/api/v1/features/feature-segments/?environment={ENV_ID}&feature=5"
    fc = FakeClient({
        fsegs: [{"id": 70, "segment": 1}, {"id": 71, "segment": 3}],
        f"/api/v1/features/featurestates/?environment={ENV_ID}&feature=5": [
            {"id": 80, "feature_segment": None}, {"id": 81, "feature_segment": 70}],
    })
    # target: vip(1) "old", eu(3).  wanted: beta(2) first, vip(1) "new" second; eu removed.
    cur = flag("banner", overrides=[ov(1, 0, True, "old"), ov(3, 1)], fid=5)
    src = flag("banner", overrides=[ov(2, 0, True, "beta"), ov(1, 1, True, "new")], fid=5)

    def after_create(method, path, body=None):  # re-read sees the new feature segment
        fc.writes.append((method, path, body))
        if path.endswith("create-segment-override/"):
            fc.gets[fsegs] = [{"id": 70, "segment": 1}, {"id": 72, "segment": 2}]
    fc.write = after_create

    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["segment_overrides"])
    calls = [(m, p) for m, p, _ in fc.writes]
    assert calls == [
        ("DELETE", "/api/v1/features/feature-segments/71/"),
        ("POST", f"/api/v1/environments/{KEY}/features/5/create-segment-override/"),
        ("PUT", "/api/v1/features/featurestates/81/"),
        ("POST", "/api/v1/features/feature-segments/update-priorities/"),
    ]
    create, update, prio = fc.writes[1][2], fc.writes[2][2], fc.writes[3][2]
    assert create == {"feature_segment": {"segment": 2, "priority": 0}, "enabled": True,
                      "feature_state_value": {"type": "unicode", "string_value": "beta"}}
    assert update["environment"] == ENV_ID and update["feature_segment"] == 70  # Q3: full body
    assert prio == [{"id": 72, "priority": 0}, {"id": 70, "priority": 1}]


def test_v1_unchanged_overrides_only_reorder():
    fsegs = f"/api/v1/features/feature-segments/?environment={ENV_ID}&feature=5"
    fc = FakeClient({fsegs: [{"id": 70, "segment": 1}, {"id": 71, "segment": 2}]})
    cur = flag("banner", overrides=[ov(1, 0), ov(2, 1)], fid=5)
    src = flag("banner", overrides=[ov(2, 0), ov(1, 1)], fid=5)
    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["segment_overrides"])
    assert fc.writes == [("POST", "/api/v1/features/feature-segments/update-priorities/",
                          [{"id": 71, "priority": 0}, {"id": 70, "priority": 1}])]


def test_v1_overrides_not_touched_when_not_planned():
    fc = FakeClient({f"/api/v1/environments/{KEY}/featurestates/?feature=5": default_state(5, None)})
    cur = flag("banner", enabled=False, overrides=[ov(1, 0)], fid=5)
    src = flag("banner", enabled=True, overrides=[], fid=5)
    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["enabled"])
    assert [m for m, _, _ in fc.writes] == ["PUT"]


# --- V2 ----------------------------------------------------------------------------------

def test_v2_one_version_with_rank_priorities_and_segment_id_deletes():
    cur = flag("banner", enabled=True, value="x", overrides=[ov(1, 4, True, "old"), ov(3, 9)], fid=5)
    src = flag("banner", enabled=False, value="y", overrides=[ov(2, 0, True, 1), ov(1, 1, False, "new")], fid=5)
    fc = FakeClient()
    V2Writer(fc, ENV_ID, KEY).apply(cur, src, ["value", "segment_overrides"])
    [(method, path, body)] = fc.writes
    assert (method, path) == ("POST", f"/api/v1/environments/{ENV_ID}/features/5/versions/")
    assert body["publish_immediately"] is True
    assert body["feature_states_to_update"] == [
        {"feature_segment": None, "enabled": True,  # enabled NOT planned -> target's value kept
         "feature_state_value": {"type": "unicode", "string_value": "y"}},
        {"feature_segment": {"segment": 1, "priority": 1}, "enabled": False,
         "feature_state_value": {"type": "unicode", "string_value": "new"}}]
    assert body["feature_states_to_create"] == [
        {"feature_segment": {"segment": 2, "priority": 0}, "enabled": True,
         "feature_state_value": {"type": "int", "integer_value": 1}}]
    assert body["segment_ids_to_delete_overrides"] == [3]


def test_v2_variants_in_payload():
    cur = flag("pricing_page", value="control", variants=[(1, 90.0), (2, 10.0)], fid=3)
    src = flag("pricing_page", value="control", variants=[(1, 50.0), (2, 50.0)], fid=3)
    body = V2Writer(FakeClient(), ENV_ID, KEY).payload(cur, src, ["variants"])
    assert body["feature_states_to_update"][0]["multivariate_feature_state_values"] == [
        {"multivariate_feature_option": 1, "percentage_allocation": 50.0},
        {"multivariate_feature_option": 2, "percentage_allocation": 50.0}]
    assert body["feature_states_to_create"] == [] and body["segment_ids_to_delete_overrides"] == []


def test_pick_writer():
    assert isinstance(pick_writer(None, 1, "k", True), V2Writer)
    assert isinstance(pick_writer(None, 1, "k", False), V1Writer)


# --- client (I1, I7) ---------------------------------------------------------------------

def test_read_only_client_refuses_writes():
    with pytest.raises(PermissionError):
        Client("http://x", "secret-key").write("PUT", "/api/v1/anything/", {})


def test_api_error_never_contains_key():
    def opener(req, timeout):
        assert req.get_header("Authorization") == "Api-Key secret-key"
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b'{"detail":"denied"}'))

    with pytest.raises(ApiError) as e:
        Client("http://x", "secret-key", opener=opener).get("/api/v1/projects/")
    assert "secret-key" not in str(e.value) and "403" in str(e.value)


def test_get_all_follows_next_links():
    pages = {"http://x/a": {"results": [1], "next": "http://x/a?page=2"},
             "http://x/a?page=2": {"results": [2], "next": None}}

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass

    import json
    opener = lambda req, timeout: Resp(json.dumps(pages[req.full_url]).encode())
    assert Client("http://x", "k", opener=opener).get_all("/a") == [1, 2]


# --- override weights (02-flagsmith-api Q8) ------------------------------------------------

def test_v1_override_weights_on_create_and_weights_only_update_zero_fills():
    fsegs = f"/api/v1/features/feature-segments/?environment={ENV_ID}&feature=3"
    fc = FakeClient({fsegs: [{"id": 70, "segment": 1}],
                     f"/api/v1/features/featurestates/?environment={ENV_ID}&feature=3": [
                         {"id": 81, "feature_segment": 70}]})
    # target: vip 50/50 over options 10+11.  wanted: vip 30% on option 10 only; beta new, 20/80.
    cur = flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 50.0), (11, 50.0)])], fid=3)
    src = flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 30.0)]),
                                     ov(2, 1, True, "c", [(10, 20.0), (11, 80.0)])], fid=3)

    def after_create(method, path, body=None):
        fc.writes.append((method, path, body))
        if path.endswith("create-segment-override/"):
            fc.gets[fsegs] = [{"id": 70, "segment": 1}, {"id": 72, "segment": 2}]
    fc.write = after_create

    V1Writer(fc, ENV_ID, KEY).apply(cur, src, ["segment_overrides"])
    put = next(b for m, p, b in fc.writes if m == "PUT")
    assert put["multivariate_feature_state_values"] == [
        {"multivariate_feature_option": 10, "percentage_allocation": 30.0},
        {"multivariate_feature_option": 11, "percentage_allocation": 0.0}]  # not left at 50
    create = next(b for m, p, b in fc.writes if p.endswith("create-segment-override/"))
    assert create["multivariate_feature_state_values"] == [
        {"multivariate_feature_option": 10, "percentage_allocation": 20.0},
        {"multivariate_feature_option": 11, "percentage_allocation": 80.0}]


def test_v2_override_weights_cleared_and_absent_for_plain_overrides():
    cur = flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 50.0), (11, 50.0)]), ov(2, 1)], fid=3)
    src = flag("pricing", overrides=[ov(1, 0, True, "c"), ov(2, 1)], fid=3)
    vip, beta = V2Writer(FakeClient(), ENV_ID, KEY).payload(cur, src, ["segment_overrides"])["feature_states_to_update"]
    assert vip["multivariate_feature_state_values"] == [
        {"multivariate_feature_option": 10, "percentage_allocation": 0.0},
        {"multivariate_feature_option": 11, "percentage_allocation": 0.0}]
    assert "multivariate_feature_state_values" not in beta
