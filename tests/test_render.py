import json

from driftsmith import render
from driftsmith.diff import diff
from helpers import flag, ov, snap

SRC = snap("staging",
           flag("new_checkout", True),
           flag("btn", value="Pay | now"),
           flag("banner", overrides=[ov(2, 0), ov(1, 1)]),
           flag("api_url", value="staging"))
TGT = snap("production",
           flag("new_checkout", False),
           flag("btn", value="Buy"),
           flag("banner", overrides=[ov(1, 0), ov(2, 1)]),
           flag("api_url", value="prod"))
CHANGES = diff(SRC, TGT, ignore=lambda f, a: f == "api_url")


def test_markdown_exact():
    assert render.markdown(CHANGES, "staging", "production") == "\n".join([
        "### Flag drift: `staging` → `production`",
        "",
        "| Feature | Aspect | Change | Target now | Source has |",
        "|---|---|---|---|---|",
        "| banner | segment_overrides | reordered | vip_users > beta_testers | beta_testers > vip_users |",
        '| btn | value | changed | "Buy" | "Pay \\| now" |',
        "| new_checkout | enabled | changed | off | on |",
        "",
        "**3 differences (1 ignored)**",
    ])


def test_show_ignored_includes_marked_row():
    assert "changed (ignored)" in render.table(CHANGES, show_ignored=True)
    assert "api_url" not in render.table(CHANGES)


def test_no_drift_message():
    assert render.table([]) == "No drift"
    assert render.markdown([], "a", "b").endswith("**No drift**")


def test_json_round_trips_nested_values():
    data = json.loads(render.to_json(CHANGES))
    banner = next(c for c in data if c["feature"] == "banner")
    assert banner["after"] == ["beta_testers", "vip_users"]
    assert {c["feature"] for c in data if c["ignored"]} == {"api_url"}


def test_fmt_override_and_variants():
    assert render.fmt(ov(1, 0, False, "x")) == 'vip_users: off, "x"'
    assert render.fmt(((10, 50.0), (11, 50.0))) == "#10=50% #11=50%"


def test_variant_labels_used_when_given():
    assert render.fmt(((10, 50.0), (11, 50.0)), {10: "variant_a"}) == "variant_a=50% #11=50%"
