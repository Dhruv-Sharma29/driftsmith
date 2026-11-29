"""[Change] -> text. Pure: returns strings, prints nothing."""

import dataclasses
import json
import re

from .diff import Change
from .model import FlagState, SegmentOverride

HEADERS = ("feature", "aspect", "change", "target now", "source has")
HIDDEN = "(hidden)"  # --redact-values: flag values are hidden; on/off, weights and order still show


def fmt(v: object, labels: dict[int, str] | None = None, redact: bool = False) -> str:
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, SegmentOverride):
        weights = f" ({fmt(v.variants, labels)})" if v.variants else ""
        return f"{v.segment_name}: {fmt(v.enabled)}, {HIDDEN if redact else json.dumps(v.value)}{weights}"
    if isinstance(v, FlagState):
        return "present"
    if isinstance(v, list):  # reordered: segment names in evaluation order
        return " > ".join(v) or "-"
    if isinstance(v, tuple):  # variants: (option_id, percentage)
        labels = labels or {}
        return " ".join(f"{labels.get(oid, f'#{oid}')}={pct:g}%" for oid, pct in v) or "none"
    return json.dumps(v)


def _rows(changes: list[Change], show_ignored: bool, labels=None, redact=False) -> list[tuple[str, ...]]:
    rows = []
    for c in changes:
        if c.ignored and not show_ignored:
            continue
        aspect = f"{c.aspect} [{c.segment}]" if c.segment else c.aspect
        kind = f"{c.kind} (ignored)" if c.ignored else c.kind
        if c.kind == "changed" and isinstance(c.after, SegmentOverride):
            rows.append((c.feature, aspect, kind, *_override_delta(c.before, c.after, labels, redact)))
        elif redact and c.aspect == "value":
            rows.append((c.feature, aspect, kind, *(HIDDEN if v is not None else "-" for v in (c.before, c.after))))
        else:
            rows.append((c.feature, aspect, kind, fmt(c.before, labels, redact), fmt(c.after, labels, redact)))
    return rows


def _override_delta(before: SegmentOverride, after: SegmentOverride, labels, redact=False) -> tuple[str, str]:
    """Only the fields that differ; the segment is already in the aspect column."""
    fields = [f for f in ("enabled", "value", "variants")
              if (getattr(before, f), type(getattr(before, f))) != (getattr(after, f), type(getattr(after, f)))]
    cell = lambda o, f: HIDDEN if redact and f == "value" else fmt(getattr(o, f), labels)
    return tuple(", ".join(cell(o, f) for f in fields) for o in (before, after))


def summary(changes: list[Change]) -> str:
    ignored = sum(c.ignored for c in changes)
    real = len(changes) - ignored
    head = f"{real} difference{'s' if real != 1 else ''}" if real else "No drift"
    return head + (f" ({ignored} ignored)" if ignored else "")


def table(changes: list[Change], show_ignored: bool = False, labels=None, redact: bool = False) -> str:
    rows = _rows(changes, show_ignored, labels, redact)
    if not rows:
        return summary(changes)
    widths = [max(len(r[i]) for r in [HEADERS, *rows]) for i in range(len(HEADERS))]
    line = lambda r: "  ".join(cell.ljust(w) for cell, w in zip(r, widths, strict=True)).rstrip()
    return "\n".join([line(HEADERS), line(tuple("-" * w for w in widths)), *map(line, rows), "", summary(changes)])


def _code(s: str) -> str:
    """A Markdown code span, so `<b>`, links or backticks inside a flag value show as text."""
    if s == "-":
        return s
    ticks = "`" * (1 + max((len(m) for m in re.findall(r"`+", s)), default=0))  # longer than any run inside
    pad = " " if s.startswith("`") or s.endswith("`") else ""
    return f"{ticks}{pad}{s}{pad}{ticks}"


def markdown(changes: list[Change], source: str, target: str, show_ignored: bool = False, labels=None,
             redact: bool = False) -> str:
    out = [f"### Flag drift: `{source}` → `{target}`", ""]
    rows = _rows(changes, show_ignored, labels, redact)
    if rows:
        esc = lambda s: s.replace("|", "\\|")
        out += ["| " + " | ".join(h.capitalize() for h in HEADERS) + " |", "|" + "---|" * len(HEADERS)]
        out += ["| " + " | ".join(esc(cell) for cell in (*r[:3], *map(_code, r[3:]))) + " |" for r in rows]
        out.append("")
    out.append(f"**{summary(changes)}**")
    return "\n".join(out)


def to_json(changes: list[Change]) -> str:
    # asdict recurses into nested FlagState / SegmentOverride values.
    return json.dumps([dataclasses.asdict(c) for c in changes], indent=2)
