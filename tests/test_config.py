import pytest

from driftsmith.config import IgnoreRule, matcher, parse

GOOD = """
[[ignore]]
feature = "api_base_url"
aspects = ["value"]

[[ignore]]
feature = "debug_*"
"""


def test_parse_rules():
    assert parse(GOOD) == [IgnoreRule("api_base_url", ("value",)), IgnoreRule("debug_*", ())]


def test_empty_config_has_no_rules():
    assert parse("") == []


def test_aspect_scoped_rule_still_reports_other_aspects():
    ignore = matcher(parse(GOOD))
    assert ignore("api_base_url", "value")
    assert not ignore("api_base_url", "enabled")


def test_glob_rule_matches_every_aspect():
    ignore = matcher(parse(GOOD))
    assert ignore("debug_panel", "enabled") and ignore("debug_panel", "feature")
    assert not ignore("new_debug", "enabled")


@pytest.mark.parametrize("text, msg", [
    ("[[ignore]]\naspects = ['value']", "'feature' must be"),
    ("[[ignore]]\nfeature = 'x'\naspects = ['colour']", "unknown aspects"),
    ("[[ignore]]\nfeature = 'x'\naspects = 'value'", "must be a list"),
    ("[[ignore]\nfeature = 'x'", "invalid TOML"),
])
def test_bad_config_rejected_with_reason(text, msg):
    with pytest.raises(ValueError, match=msg):
        parse(text)
