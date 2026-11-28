"""Snapshot x Snapshot -> [Change]. Pure (01-architecture §3)."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from .model import FlagState, Snapshot

ASPECTS = ("enabled", "value", "variants", "segment_overrides")


@dataclass(frozen=True)
class Change:
    feature: str
    aspect: str  # one of ASPECTS, or "feature" when a flag exists on one side only
    kind: str  # changed | added | removed | reordered | missing_in_target | missing_in_source
    before: object  # target's current state
    after: object  # source's state (what promotion would write)
    segment: str = ""  # segment name, for segment_overrides changes
    ignored: bool = False


IgnoreFn = Callable[[str, str], bool]


def diff(src: Snapshot, tgt: Snapshot, aspects=ASPECTS, ignore: IgnoreFn | None = None) -> list[Change]:
    """Changes needed to make `tgt` match `src`, sorted by feature name."""
    bad = set(aspects) - set(ASPECTS)
    if bad:
        raise ValueError(f"unknown aspects: {sorted(bad)}")
    out: list[Change] = []
    for name in sorted(src.flags.keys() | tgt.flags.keys()):
        s, t = src.flags.get(name), tgt.flags.get(name)
        if t is None:
            out.append(Change(name, "feature", "missing_in_target", None, s))
        elif s is None:
            out.append(Change(name, "feature", "missing_in_source", t, None))
        else:
            out += _flag_changes(s, t, aspects)
    if ignore:
        out = [replace(c, ignored=ignore(c.feature, c.aspect)) for c in out]
    return out


def _flag_changes(s: FlagState, t: FlagState, aspects) -> list[Change]:
    out = []
    name = s.feature_name
    if "enabled" in aspects and s.enabled != t.enabled:
        out.append(Change(name, "enabled", "changed", t.enabled, s.enabled))
    if "value" in aspects and not _same(s.value, t.value):
        out.append(Change(name, "value", "changed", t.value, s.value))
    if "variants" in aspects and s.variants != t.variants:
        out.append(Change(name, "variants", "changed", t.variants, s.variants))
    if "segment_overrides" in aspects:
        out += _override_changes(name, s, t)
    return out


def _override_changes(name: str, s: FlagState, t: FlagState) -> list[Change]:
    out = []
    src = {o.segment_id: o for o in s.segment_overrides}
    tgt = {o.segment_id: o for o in t.segment_overrides}
    for sid, o in src.items():
        if sid not in tgt:
            out.append(Change(name, "segment_overrides", "added", None, o, o.segment_name))
        elif (o.enabled != tgt[sid].enabled or not _same(o.value, tgt[sid].value)
              or o.variants != tgt[sid].variants):
            out.append(Change(name, "segment_overrides", "changed", tgt[sid], o, o.segment_name))
    for sid, o in tgt.items():
        if sid not in src:
            out.append(Change(name, "segment_overrides", "removed", o, None, o.segment_name))
    # Relative evaluation order of shared segments. Raw priority numbers may legitimately
    # differ between envs; only the order changes who sees what. Compared by id: Flagsmith
    # allows two segments with the same name (02-flagsmith-api Q11).
    s_order = [o for o in s.segment_overrides if o.segment_id in tgt]
    t_order = [o for o in t.segment_overrides if o.segment_id in src]
    if [o.segment_id for o in s_order] != [o.segment_id for o in t_order]:
        ids_by_name: dict[str, set[int]] = {}
        for o in (*s.segment_overrides, *t.segment_overrides):
            ids_by_name.setdefault(o.segment_name, set()).add(o.segment_id)
        label = lambda o: o.segment_name if len(ids_by_name[o.segment_name]) == 1 else f"{o.segment_name} (#{o.segment_id})"
        out.append(Change(name, "segment_overrides", "reordered", [label(o) for o in t_order], [label(o) for o in s_order]))
    return out


def _same(a, b) -> bool:
    # Python says 1 == True; a flag value of 1 vs true is still drift.
    return type(a) is type(b) and a == b


def has_drift(changes: list[Change]) -> bool:
    return any(not c.ignored for c in changes)
