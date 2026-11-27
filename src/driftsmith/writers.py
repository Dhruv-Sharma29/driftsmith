"""Write a desired flag state into one target environment (01-architecture §4).

The only module that sends non-GET requests (AGENTS.md rule 3). Two strategies, chosen by
the target's `use_v2_feature_versioning`. Every payload is verified in docs/02-flagsmith-api.md.
"""

from dataclasses import replace

from .diff import ASPECTS
from .model import FlagState

_DEFAULT_ASPECTS = {"enabled", "value", "variants"}


def merge(current: FlagState, desired: FlagState, aspects) -> FlagState:
    """Target's current state with ONLY the planned aspects taken from `desired` (I2).

    A plan's `desired` is the whole source flag, but full-body writes (02-flagsmith-api Q1) would
    otherwise also push unplanned or ignored aspects, e.g. staging's api_base_url value.
    """
    bad = set(aspects) - set(ASPECTS)
    if bad:
        raise ValueError(f"unknown aspects: {sorted(bad)}")
    return replace(current, **{a: getattr(desired, a) for a in aspects})


def typed(v) -> dict:
    """Typed value object for override and v2 payloads (02-flagsmith-api: Value encoding)."""
    if isinstance(v, bool):
        return {"type": "bool", "boolean_value": v}
    if isinstance(v, int):
        return {"type": "int", "integer_value": v}
    return {"type": "unicode", "string_value": v}  # str or None


def _same(a, b) -> bool:
    return type(a) is type(b) and a == b


def _override_weights(want, have) -> dict:
    """`multivariate_feature_state_values` for an override write, or {} if neither side has any.

    Options the target has but the plan doesn't get 0%, so no stale weight survives (Q8).
    """
    weights = {oid: 0.0 for oid, _ in (have.variants if have else ())} | dict(want.variants)
    if not weights:
        return {}
    return {"multivariate_feature_state_values": [
        {"multivariate_feature_option": oid, "percentage_allocation": pct} for oid, pct in sorted(weights.items())]}


class V1Writer:
    """Non-versioned environments: several calls per feature, not atomic."""

    def __init__(self, client, env_id: int, env_key: str):
        self.c, self.env_id, self.env_key = client, env_id, env_key

    def apply(self, current: FlagState, desired: FlagState, aspects) -> None:
        want = merge(current, desired, aspects)
        if _DEFAULT_ASPECTS & set(aspects):
            self._write_default(want)
        if "segment_overrides" in aspects:
            self._write_overrides(current, want)

    def _write_default(self, want: FlagState) -> None:
        fid = want.feature_id
        states = self.c.get_all(f"/api/v1/environments/{self.env_key}/featurestates/?feature={fid}")
        fs = next(s for s in states if s["feature"] == fid and not s.get("feature_segment"))
        weights = dict(want.variants)
        mvs = [{**m, "percentage_allocation": weights.get(m["multivariate_feature_option"], m["percentage_allocation"])}
               for m in fs["multivariate_feature_state_values"]]
        # Full-body PUT with a RAW value; PATCH silently drops MV weights (02-flagsmith-api Q1).
        self.c.write("PUT", f"/api/v1/environments/{self.env_key}/featurestates/{fs['id']}/", {
            "feature": fid, "environment": self.env_id, "enabled": want.enabled,
            "feature_state_value": want.value, "multivariate_feature_state_values": mvs,
        })

    def _feature_segments(self, fid: int) -> dict[int, int]:
        """segment id -> feature-segment id (the document doesn't carry these, Q6)."""
        rows = self.c.get_all(f"/api/v1/features/feature-segments/?environment={self.env_id}&feature={fid}")
        return {r["segment"]: r["id"] for r in rows}

    def _write_overrides(self, current: FlagState, want: FlagState) -> None:
        fid = want.feature_id
        fsegs = self._feature_segments(fid)
        have = {o.segment_id: o for o in current.segment_overrides}
        wanted = {o.segment_id for o in want.segment_overrides}

        for sid in sorted(have.keys() - wanted):
            self.c.write("DELETE", f"/api/v1/features/feature-segments/{fsegs[sid]}/")

        states = None
        for rank, o in enumerate(want.segment_overrides):
            if o.segment_id not in have:
                self.c.write("POST", f"/api/v1/environments/{self.env_key}/features/{fid}/create-segment-override/", {
                    "feature_segment": {"segment": o.segment_id, "priority": rank},
                    "enabled": o.enabled, "feature_state_value": typed(o.value), **_override_weights(o, None),
                })
            elif (have[o.segment_id].enabled != o.enabled or not _same(have[o.segment_id].value, o.value)
                  or have[o.segment_id].variants != o.variants):
                if states is None:  # override states aren't in the env-scoped list (Q4)
                    states = {s["feature_segment"]: s["id"] for s in self.c.get_all(
                        f"/api/v1/features/featurestates/?environment={self.env_id}&feature={fid}")
                        if s.get("feature_segment")}
                fseg = fsegs[o.segment_id]
                # Full body; without `environment` this endpoint 500s (Q3).
                self.c.write("PUT", f"/api/v1/features/featurestates/{states[fseg]}/", {
                    "feature": fid, "environment": self.env_id, "feature_segment": fseg,
                    "enabled": o.enabled, "feature_state_value": typed(o.value),
                    **_override_weights(o, have[o.segment_id]),
                })

        if want.segment_overrides:  # set final order by rank; raw priorities drift (Q5)
            fsegs = self._feature_segments(fid)
            self.c.write("POST", "/api/v1/features/feature-segments/update-priorities/",
                         [{"id": fsegs[o.segment_id], "priority": rank}
                          for rank, o in enumerate(want.segment_overrides)])


class V2Writer:
    """Versioned environments: one published version per feature, atomic."""

    def __init__(self, client, env_id: int, env_key: str):
        self.c, self.env_id, self.env_key = client, env_id, env_key

    def payload(self, current: FlagState, desired: FlagState, aspects) -> dict:
        want = merge(current, desired, aspects)
        update, create, delete = [], [], []
        if _DEFAULT_ASPECTS & set(aspects):
            fs = {"feature_segment": None, "enabled": want.enabled, "feature_state_value": typed(want.value)}
            if want.variants:
                fs["multivariate_feature_state_values"] = [
                    {"multivariate_feature_option": oid, "percentage_allocation": pct} for oid, pct in want.variants]
            update.append(fs)
        if "segment_overrides" in aspects:
            have = {o.segment_id: o for o in current.segment_overrides}
            delete = sorted(have.keys() - {o.segment_id for o in want.segment_overrides})  # segment ids
            for rank, o in enumerate(want.segment_overrides):  # rank = priority; reorders too
                fs = {"feature_segment": {"segment": o.segment_id, "priority": rank},
                      "enabled": o.enabled, "feature_state_value": typed(o.value),
                      **_override_weights(o, have.get(o.segment_id))}
                (update if o.segment_id in have else create).append(fs)
        return {"publish_immediately": True, "feature_states_to_update": update,
                "feature_states_to_create": create, "segment_ids_to_delete_overrides": delete}

    def apply(self, current: FlagState, desired: FlagState, aspects) -> None:
        self.c.write("POST", f"/api/v1/environments/{self.env_id}/features/{current.feature_id}/versions/",
                     self.payload(current, desired, aspects))


def pick_writer(client, env_id: int, env_key: str, v2_versioning: bool):
    return (V2Writer if v2_versioning else V1Writer)(client, env_id, env_key)
