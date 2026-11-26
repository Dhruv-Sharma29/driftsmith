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
