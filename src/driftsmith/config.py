"""Ignore rules from .driftsmith.toml (01-architecture §6). Pure: parses text, never reads files."""

import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase

from .diff import ASPECTS


@dataclass(frozen=True)
class IgnoreRule:
    feature: str  # fnmatch glob
    aspects: tuple[str, ...] = ()  # empty = every aspect


def parse(text: str) -> list[IgnoreRule]:
    """Parse and validate config text. Raises ValueError with a readable message."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"invalid TOML: {e}") from None
    rules = []
    for i, raw in enumerate(data.get("ignore", []), 1):
        if not isinstance(raw, dict) or not isinstance(raw.get("feature"), str) or not raw["feature"]:
            raise ValueError(f"[[ignore]] #{i}: 'feature' must be a non-empty string")
        aspects = raw.get("aspects", [])
        if not isinstance(aspects, list) or not all(isinstance(a, str) for a in aspects):
            raise ValueError(f"[[ignore]] #{i}: 'aspects' must be a list of strings")
        bad = set(aspects) - set(ASPECTS)
        if bad:
            raise ValueError(f"[[ignore]] #{i}: unknown aspects {sorted(bad)}; valid: {list(ASPECTS)}")
        rules.append(IgnoreRule(raw["feature"], tuple(aspects)))
    return rules


def matcher(rules: list[IgnoreRule]):
    """Return an `ignore(feature, aspect) -> bool` for diff()."""

    def ignore(feature: str, aspect: str) -> bool:
        return any(
            fnmatchcase(feature, r.feature) and (not r.aspects or aspect in r.aspects) for r in rules
        )

    return ignore
