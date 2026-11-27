"""Changes -> reviewable Plan, plus the target fingerprint (01-architecture §3, ADR-003). Pure.

A plan file is user input on the way back in, so `from_json` validates everything.
Environment keys stored here are Flagsmith's client-side environment keys, never the
organisation API key (invariant I7).
"""

import dataclasses
import hashlib
import json
from dataclasses import dataclass

from .diff import ASPECTS, Change
from .model import FlagState, SegmentOverride, Snapshot

PLAN_VERSION = 1


@dataclass(frozen=True)
class PlannedFeature:
    feature_id: int
    feature_name: str
    aspects: tuple[str, ...]
    desired: FlagState  # copied from source at plan time; apply writes exactly this
    changes: tuple[dict, ...]  # for human review only; apply never reads it


@dataclass(frozen=True)
class Plan:
    source_env: str
    source_key: str
    target_env: str
    target_key: str
    target_fingerprint: str
    created_at: str
    features: tuple[PlannedFeature, ...]


def build(src: Snapshot, tgt: Snapshot, changes: list[Change], created_at: str,
          only: set[str] | None = None) -> Plan:
    """Plan every non-ignored, promotable change (optionally only for features in `only`).

    Features missing on one side are skipped: features are project-level, so they can't
    be created by promoting state. The caller should warn about them.
    """
    by_feature: dict[str, list[Change]] = {}
    for c in changes:
        if c.ignored or c.aspect not in ASPECTS or (only is not None and c.feature not in only):
            continue
        by_feature.setdefault(c.feature, []).append(c)

    features = []
    for name in sorted(by_feature):
        desired = src.flags[name]
        features.append(PlannedFeature(
            feature_id=tgt.flags[name].feature_id,  # write against the target's ids
            feature_name=name,
            aspects=tuple(a for a in ASPECTS if any(c.aspect == a for c in by_feature[name])),
            desired=desired,
            # JSON-normalised (tuples -> lists) so a plan loaded from disk equals the one built.
            changes=tuple(json.loads(json.dumps(dataclasses.asdict(c))) for c in by_feature[name]),
        ))
    return Plan(src.environment_name, src.environment_key, tgt.environment_name, tgt.environment_key,
                fingerprint(tgt, [f.feature_name for f in features]), created_at, tuple(features))


def fingerprint(snapshot: Snapshot, feature_names: list[str]) -> str:
    """SHA-256 over the canonical JSON of only the named flags (absent flags hash as null)."""
    state = {n: _flag_dict(snapshot.flags[n]) if n in snapshot.flags else None for n in sorted(feature_names)}
    blob = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()


def is_stale(plan: Plan, current_target: Snapshot) -> bool:
    return fingerprint(current_target, [f.feature_name for f in plan.features]) != plan.target_fingerprint


def to_json(plan: Plan) -> str:
    return json.dumps({
        "version": PLAN_VERSION,
        "source": {"env": plan.source_env, "key": plan.source_key},
        "target": {"env": plan.target_env, "key": plan.target_key},
        "target_fingerprint": plan.target_fingerprint,
        "created_at": plan.created_at,
        "features": [{
            "feature_id": f.feature_id,
            "feature_name": f.feature_name,
            "aspects": list(f.aspects),
            "desired": _flag_dict(f.desired),
            "changes": list(f.changes),
        } for f in plan.features],
    }, indent=2)


def from_json(text: str) -> Plan:
    """Parse and validate a plan file. Raises ValueError with a readable reason."""
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"plan file is not valid JSON: {e}") from None
    try:
        if d.get("version") != PLAN_VERSION:
            raise ValueError(f"unsupported plan version {d.get('version')!r} (expected {PLAN_VERSION})")
        if not str(d["target_fingerprint"]).startswith("sha256:"):
            raise ValueError("target_fingerprint must start with 'sha256:'")
        features = []
        for f in d["features"]:
            aspects = tuple(f["aspects"])
            if not aspects or set(aspects) - set(ASPECTS):
                raise ValueError(f"{f.get('feature_name')!r}: invalid aspects {list(aspects)}")
            desired = _flag_from_dict(f["desired"])
            if desired.feature_name != f["feature_name"]:
                raise ValueError(f"{f['feature_name']!r}: desired state is for {desired.feature_name!r}")
            features.append(PlannedFeature(int(f["feature_id"]), f["feature_name"], aspects, desired,
                                           tuple(f.get("changes", ()))))
        names = [f.feature_name for f in features]
        if len(names) != len(set(names)):
            raise ValueError("duplicate features in plan")
        return Plan(d["source"]["env"], d["source"]["key"], d["target"]["env"], d["target"]["key"],
                    d["target_fingerprint"], d["created_at"], tuple(features))
    except ValueError:
        raise
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"malformed plan file: {type(e).__name__}: {e}") from None


def _flag_dict(f: FlagState) -> dict:
    return dataclasses.asdict(f)


def _check(v, types, what):
    # Strict: bool("false") is True, so never coerce booleans or values from a plan file.
    if not isinstance(v, types) or (types is int and isinstance(v, bool)):
        raise ValueError(f"{what} has invalid type {type(v).__name__}")
    return v


_VALUE = (str, int, bool, type(None))


def _variants(rows, what) -> tuple:
    return tuple((_check(oid, int, f"{what}.variant id"), float(_check(pct, (int, float), f"{what}.variant %")))
                 for oid, pct in rows)


def _flag_from_dict(d: dict) -> FlagState:
    name = _check(d["feature_name"], str, "feature_name")
    return FlagState(
        feature_id=_check(d["feature_id"], int, f"{name}.feature_id"),
        feature_name=name,
        enabled=_check(d["enabled"], bool, f"{name}.enabled"),
        value=_check(d["value"], _VALUE, f"{name}.value"),
        variants=_variants(d["variants"], name),
        segment_overrides=tuple(SegmentOverride(
            segment_id=_check(o["segment_id"], int, f"{name}.segment_id"),
            segment_name=_check(o["segment_name"], str, f"{name}.segment_name"),
            priority=_check(o["priority"], int, f"{name}.priority"),
            enabled=_check(o["enabled"], bool, f"{name}.override enabled"),
            value=_check(o["value"], _VALUE, f"{name}.override value"),
            variants=_variants(o.get("variants", []), f"{name}.override"),
        ) for o in d["segment_overrides"]),
    )
