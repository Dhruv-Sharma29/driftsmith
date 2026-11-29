"""Snapshot.from_document against real captured documents (tests/fixtures/doc_*.json)."""

import json
from pathlib import Path

import pytest

from driftsmith.diff import diff
from driftsmith.model import Snapshot

FIX = Path(__file__).parent / "fixtures"


def load(name, **kw):
    return Snapshot.from_document(json.loads((FIX / f"doc_{name}.json").read_text()), **kw)


@pytest.mark.parametrize("name", ["dev", "staging", "production"])
def test_every_fixture_parses(name):
    s = load(name)
    assert s.environment_name == name and s.project_id == 1
    assert {"checkout_button_text", "pricing_page"} <= s.flags.keys()


def test_overrides_sorted_by_priority_with_raw_numbers_kept():
    banner = load("staging").flags["checkout_button_text"]
    # staging fixture stores beta_testers@1, vip_users@2 (not normalized, 02-flagsmith-api Q5)
    assert [(o.segment_name, o.priority) for o in banner.segment_overrides] == [("beta_testers", 1), ("vip_users", 2)]
    assert [o.value for o in banner.segment_overrides] == ["Beta pay", "VIP pay"]
    assert banner.segment_overrides[0].enabled is False


def test_variants_sorted_by_option_id_as_floats():
    assert load("staging").flags["pricing_page"].variants == ((1, 70.0), (2, 30.0))
    assert load("production").flags["pricing_page"].variants == ((1, 50.0), (2, 50.0))


def test_raw_values_keep_their_type():
    s = load("staging")
    assert s.flags["checkout_button_text"].value == "Pay now"
    assert s.flags["pricing_page"].value == "control"


def test_flags_passed_through():
    s = load("dev", v2_versioning=True, requires_change_requests=True)
    assert s.v2_versioning and s.requires_change_requests


def test_real_documents_diff_end_to_end():
    changes = diff(load("staging"), load("production"))
    got = {(c.feature, c.aspect, c.kind) for c in changes}
    assert ("pricing_page", "variants", "changed") in got
    assert ("checkout_button_text", "value", "changed") in got
    assert ("checkout_button_text", "segment_overrides", "added") in got


def test_variant_labels_from_document():
    from driftsmith.model import variant_labels
    d = json.loads((FIX / "doc_staging.json").read_text())
    assert variant_labels(d) == {1: "variant_a", 2: "variant_b"}


def test_override_weights_read_and_zero_rows_dropped():
    """Real captures: v2 override with 10/90 weights; v1 override whose rows a PUT [] zeroed (Q8)."""
    v2 = {o.segment_name: o for o in load("mv_v2").flags["pricing_page"].segment_overrides}
    assert v2["beta_testers"].variants == ((23, 10.0), (24, 90.0))
    assert v2["vip_users"].variants == ()  # rows deleted by a v2 version with []
    [v1] = load("mv_v1").flags["pricing_page"].segment_overrides
    assert v1.segment_name == "beta_testers" and v1.variants == ()  # 0% rows == no rows


def test_override_weight_drift_between_real_documents():
    changes = [c for c in diff(load("mv_v2"), load("mv_v1")) if c.feature == "pricing_page"]
    assert [(c.kind, c.segment) for c in changes] == [("added", "vip_users"), ("changed", "beta_testers")]
    [changed] = [c for c in changes if c.kind == "changed"]
    assert changed.before.variants == () and changed.after.variants == ((23, 10.0), (24, 90.0))


# --- live reads (apply's check on the document, 02-flagsmith-api Q10) ------------------------

def _results(page):
    return page["results"] if isinstance(page, dict) else page


@pytest.mark.parametrize("capture", ["live_reads_v1_staging", "live_reads_v2_production"])
def test_live_reads_build_the_same_flag_as_the_document(capture):
    """Real captures: a v1 environment with an identity override, and a v2 environment."""
    from driftsmith.model import flag_from_states
    data = json.loads((FIX / "api" / f"{capture}.json").read_text())
    snap = Snapshot.from_document(data["document"])
    for name, reads in data["features"].items():
        flag = snap.flags[name]
        built = flag_from_states(flag.feature_id, name, _results(reads["featurestates"]),
                                 _results(reads["feature_segments"]))
        assert built == flag, name


def test_live_reads_ignore_identity_overrides():
    from driftsmith.model import flag_from_states
    reads = json.loads((FIX / "api" / "live_reads_v1_staging.json").read_text())["features"]["checkout_button_text"]
    states = _results(reads["featurestates"])
    assert any(s["identity"] for s in states)  # the capture really has one
    built = flag_from_states(1, "checkout_button_text", states, _results(reads["feature_segments"]))
    assert built.value == "Pay now" and built.enabled is True


def test_typed_values_decoded_by_type_only():
    from driftsmith.model import _decode
    assert _decode({"type": "unicode", "string_value": "x", "integer_value": 42}) == "x"  # Q7 leftover
    assert _decode({"type": "int", "integer_value": 0, "string_value": None}) == 0
    assert _decode({"type": "bool", "boolean_value": False}) is False
    assert _decode({"type": "unicode", "string_value": None}) is None
