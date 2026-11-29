import pytest

from driftsmith.diff import diff, has_drift
from helpers import flag, ov, snap


def kinds(changes):
    return [(c.feature, c.aspect, c.kind, c.segment) for c in changes]


def test_identical_environments_have_no_drift():
    f = flag("checkout", True, "Pay now", [(10, 50.0), (11, 50.0)], [ov(1, 0), ov(2, 1)])
    changes = diff(snap("staging", f), snap("production", f))
    assert changes == [] and not has_drift(changes)


def test_enabled_changed():
    [c] = diff(snap("s", flag("new_checkout", True)), snap("p", flag("new_checkout", False)))
    assert (c.aspect, c.kind, c.before, c.after) == ("enabled", "changed", False, True)


def test_value_changed():
    [c] = diff(snap("s", flag("btn", value="Pay now")), snap("p", flag("btn", value="Buy")))
    assert (c.aspect, c.before, c.after) == ("value", "Buy", "Pay now")


def test_value_type_difference_is_drift():
    # 1 vs True compare equal in Python; a flag value of 1 vs true is still drift.
    changes = diff(snap("s", flag("limit", value=1)), snap("p", flag("limit", value=True)))
    assert kinds(changes) == [("limit", "value", "changed", "")]


def test_variants_changed():
    [c] = diff(snap("s", flag("pricing", variants=[(10, 50.0), (11, 50.0)])),
               snap("p", flag("pricing", variants=[(10, 90.0), (11, 10.0)])))
    assert c.aspect == "variants"


def test_override_added_removed_changed():
    s = snap("s", flag("f", overrides=[ov(1, 0, True, "a"), ov(2, 1, True, "x")]))
    p = snap("p", flag("f", overrides=[ov(2, 0, False, "x"), ov(3, 1)]))
    assert kinds(diff(s, p)) == [
        ("f", "segment_overrides", "added", "vip_users"),
        ("f", "segment_overrides", "changed", "beta_testers"),
        ("f", "segment_overrides", "removed", "eu_users"),
    ]


def test_override_reordered():
    s = snap("s", flag("banner", overrides=[ov(2, 0), ov(1, 1)]))
    p = snap("p", flag("banner", overrides=[ov(1, 0), ov(2, 1)]))
    [c] = diff(s, p)
    assert (c.kind, c.before, c.after) == ("reordered", ["vip_users", "beta_testers"], ["beta_testers", "vip_users"])


def test_same_order_different_priority_numbers_is_not_drift():
    s = snap("s", flag("banner", overrides=[ov(1, 0), ov(2, 1)]))
    p = snap("p", flag("banner", overrides=[ov(1, 5), ov(2, 9)]))
    assert diff(s, p) == []


def test_added_override_does_not_also_report_reorder():
    s = snap("s", flag("f", overrides=[ov(3, 0), ov(1, 1), ov(2, 2)]))
    p = snap("p", flag("f", overrides=[ov(1, 0), ov(2, 1)]))
    assert [c.kind for c in diff(s, p)] == ["added"]


def test_feature_missing_on_one_side():
    changes = diff(snap("s", flag("a"), flag("b")), snap("p", flag("b"), flag("c")))
    assert kinds(changes) == [("a", "feature", "missing_in_target", ""), ("c", "feature", "missing_in_source", "")]


def test_aspect_filter():
    s, p = snap("s", flag("f", True, "x")), snap("p", flag("f", False, "y"))
    assert [c.aspect for c in diff(s, p, aspects=("value",))] == ["value"]


def test_unknown_aspect_rejected():
    with pytest.raises(ValueError, match="unknown aspects"):
        diff(snap("s"), snap("p"), aspects=("colour",))


def test_ignored_changes_are_kept_but_not_drift():
    s, p = snap("s", flag("api_url", value="staging")), snap("p", flag("api_url", value="prod"))
    changes = diff(s, p, ignore=lambda feature, aspect: feature == "api_url")
    assert len(changes) == 1 and changes[0].ignored and not has_drift(changes)


def test_output_sorted_by_feature_name():
    s = snap("s", flag("zeta", True), flag("alpha", True))
    p = snap("p", flag("zeta", False), flag("alpha", False))
    assert [c.feature for c in diff(s, p)] == ["alpha", "zeta"]


def test_override_weights_only_is_a_change():
    s = flag("pricing", overrides=[ov(1, 0, True, "control", [(10, 30.0), (11, 70.0)])])
    t = flag("pricing", overrides=[ov(1, 0, True, "control", [(10, 50.0), (11, 50.0)])])
    [c] = diff(snap("s", s), snap("p", t))
    assert (c.aspect, c.kind, c.segment) == ("segment_overrides", "changed", "vip_users")


def test_reorder_of_two_segments_with_the_same_name_is_drift():
    """Flagsmith allows duplicate segment names (checked live); order is compared by id."""
    from driftsmith.model import SegmentOverride
    a, b = SegmentOverride(10, "beta", 0, True, "variant-A"), SegmentOverride(11, "beta", 1, True, "variant-B")
    s = snap("s", flag("f", overrides=[a, b]))
    p = snap("p", flag("f", overrides=[SegmentOverride(11, "beta", 0, True, "variant-B"),
                                       SegmentOverride(10, "beta", 1, True, "variant-A")]))
    [c] = diff(s, p)
    assert (c.kind, c.before, c.after) == ("reordered", ["beta (#11)", "beta (#10)"], ["beta (#10)", "beta (#11)"])
