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
        "| banner | segment_overrides | reordered | `vip_users > beta_testers` | `beta_testers > vip_users` |",
        '| btn | value | changed | `"Buy"` | `"Pay \\| now"` |',
        "| new_checkout | enabled | changed | `off` | `on` |",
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
    assert (render.fmt(ov(1, 0, True, "c", [(10, 30.0), (11, 70.0)]), {10: "a", 11: "b"})
            == 'vip_users: on, "c" (a=30% b=70%)')


def test_variant_labels_used_when_given():
    assert render.fmt(((10, 50.0), (11, 50.0)), {10: "variant_a"}) == "variant_a=50% #11=50%"


def test_changed_override_row_shows_only_what_differs():
    s = snap("s", flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 30.0), (11, 70.0)])]))
    t = snap("p", flag("pricing", overrides=[ov(1, 0, True, "c", [(10, 50.0), (11, 50.0)])]))
    row = render.markdown(diff(s, t), "s", "p", labels={10: "a", 11: "b"}).splitlines()[4]
    assert row == "| pricing | segment_overrides [vip_users] | changed | `a=50% b=50%` | `a=30% b=70%` |"
    s = snap("s", flag("x", overrides=[ov(1, 0, False, 1)]))
    t = snap("p", flag("x", overrides=[ov(1, 0, True, True)]))  # 1 vs true is a value change too
    row = render.markdown(diff(s, t), "s", "p").splitlines()[4]
    assert row == "| x | segment_overrides [vip_users] | changed | `on, on` | `off, 1` |"


def test_markdown_values_are_code_spans_so_html_and_links_stay_text():
    s, t = snap("s", flag("note", value="<b>hi</b> [x](http://e) `a` ``b``")), snap("p", flag("note", value=None))
    row = render.markdown(diff(s, t), "s", "p").splitlines()[4]
    assert row == '| note | value | changed | - | ```"<b>hi</b> [x](http://e) `a` ``b``"``` |'
    assert render._code("`x`") == "`` `x` ``"  # padded when the value itself starts with a backtick


def test_redact_values_hides_values_but_not_state_weights_or_order():
    s = snap("s", flag("btn", True, "secret-staging", overrides=[ov(1, 0, True, "vip-secret")]),
             flag("banner", overrides=[ov(2, 0), ov(1, 1)]))
    t = snap("p", flag("btn", False, "secret-prod", overrides=[ov(1, 0, False, "vip-secret")]),
             flag("banner", overrides=[ov(1, 0), ov(2, 1)]))
    text = render.table(diff(s, t), redact=True) + render.markdown(diff(s, t), "s", "p", redact=True)
    assert "secret" not in text and "(hidden)" in text
    assert "off" in text and "vip_users > beta_testers" in text  # enabled state and order still shown
    added = diff(snap("s", flag("f", overrides=[ov(1, 0, True, "x-secret")])), snap("p", flag("f")))
    assert render.table(added, redact=True).count("vip_users: on, (hidden)") == 1
