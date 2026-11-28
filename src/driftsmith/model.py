"""Normalized, frozen view of one Flagsmith environment (01-architecture §2).

Pure: no I/O. `Snapshot.from_document` is the only code allowed to know Flagsmith's JSON
shape (verified in docs/02-flagsmith-api.md, "Document shape").
"""

from collections.abc import Mapping
from dataclasses import dataclass

Value = str | int | bool | None


@dataclass(frozen=True)
class SegmentOverride:
    segment_id: int
    segment_name: str
    priority: int  # lower = evaluated first
    enabled: bool
    value: Value
    variants: tuple[tuple[int, float], ...] = ()  # (mv_option_id, percentage), sorted, no 0% rows


@dataclass(frozen=True)
class FlagState:
    feature_id: int
    feature_name: str
    enabled: bool
    value: Value
    variants: tuple[tuple[int, float], ...] = ()  # (mv_option_id, percentage), sorted
    segment_overrides: tuple[SegmentOverride, ...] = ()  # sorted by priority


@dataclass(frozen=True)
class Snapshot:
    project_id: int
    environment_key: str
    environment_name: str
    flags: Mapping[str, FlagState]  # keyed by feature name
    v2_versioning: bool = False
    requires_change_requests: bool = False

    @classmethod
    def from_document(cls, doc: dict, *, v2_versioning: bool = False,
                      requires_change_requests: bool = False) -> "Snapshot":
        """Build from GET /environments/{key}/document/. The two flags come from the
        environment detail and project, which the document doesn't carry."""
        overrides: dict[int, list[SegmentOverride]] = {}
        for seg in doc["project"]["segments"]:
            for fs in seg["feature_states"]:
                overrides.setdefault(fs["feature"]["id"], []).append(SegmentOverride(
                    seg["id"], seg["name"], fs["feature_segment"]["priority"],
                    fs["enabled"], fs["feature_state_value"],
                    # v1 can't delete an override's weight rows, only zero them (02-flagsmith-api Q8);
                    # a 0% option is never served, so it is the same as no row.
                    tuple(sorted((m["multivariate_feature_option"]["id"], float(m["percentage_allocation"]))
                                 for m in fs["multivariate_feature_state_values"]
                                 if float(m["percentage_allocation"])))))
        flags = {}
        for fs in doc["feature_states"]:
            f = fs["feature"]
            flags[f["name"]] = FlagState(
                feature_id=f["id"], feature_name=f["name"], enabled=fs["enabled"],
                value=fs["feature_state_value"],
                variants=tuple(sorted((m["multivariate_feature_option"]["id"], float(m["percentage_allocation"]))
                                      for m in fs["multivariate_feature_state_values"])),
                segment_overrides=tuple(sorted(overrides.get(f["id"], ()),
                                               key=lambda o: (o.priority, o.segment_id))),
            )
        return cls(doc["project"]["id"], doc["api_key"], doc["name"], flags,
                   v2_versioning, requires_change_requests)


def _decode(typed: dict) -> Value:
    # By `type` only: a stale field of another type can linger on a state (02-flagsmith-api Q7).
    return {"int": typed.get("integer_value"), "bool": typed.get("boolean_value")}.get(
        typed.get("type"), typed.get("string_value"))


def _weights(state: dict, keep_zero: bool) -> tuple[tuple[int, float], ...]:
    return tuple(sorted((m["multivariate_feature_option"], float(m["percentage_allocation"]))
                        for m in state["multivariate_feature_state_values"]
                        if keep_zero or float(m["percentage_allocation"])))


def flag_from_states(feature_id: int, feature_name: str, states: list[dict],
                     feature_segments: list[dict]) -> FlagState:
    """One flag from GET /features/featurestates/?environment=&feature= (TYPED values) and
    GET /features/feature-segments/?environment=&feature=.

    Both read the database directly. The document may come from a cache (02-flagsmith-api Q10),
    so apply uses this to check it. Normalised exactly like `from_document`.
    """
    segs = {s["id"]: s for s in feature_segments}
    own = [s for s in states if s.get("identity") is None]  # the list includes identity overrides
    [default] = [s for s in own if not s.get("feature_segment")]
    overrides = [SegmentOverride(segs[s["feature_segment"]]["segment"], segs[s["feature_segment"]]["segment_name"],
                                 segs[s["feature_segment"]]["priority"], s["enabled"],
                                 _decode(s["feature_state_value"]), _weights(s, keep_zero=False))
                 for s in own if s.get("feature_segment")]
    return FlagState(feature_id, feature_name, default["enabled"], _decode(default["feature_state_value"]),
                     _weights(default, keep_zero=True),
                     tuple(sorted(overrides, key=lambda o: (o.priority, o.segment_id))))


def variant_labels(doc: dict) -> dict[int, str]:
    """Multivariate option id -> its value, for readable output ("variant_a=50%")."""
    return {m["multivariate_feature_option"]["id"]: str(m["multivariate_feature_option"]["value"])
            for fs in doc["feature_states"] for m in fs["multivariate_feature_state_values"]}
