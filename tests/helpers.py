"""Hand-built snapshots for pure-core tests. (API-shaped fixtures live in tests/fixtures/.)"""

from driftsmith.model import FlagState, SegmentOverride, Snapshot

SEGMENTS = {1: "vip_users", 2: "beta_testers", 3: "eu_users"}


def ov(segment_id, priority, enabled=True, value=None, variants=()):
    return SegmentOverride(segment_id, SEGMENTS[segment_id], priority, enabled, value, tuple(variants))


def flag(name, enabled=True, value=None, variants=(), overrides=(), fid=0):
    return FlagState(fid, name, enabled, value, tuple(variants), tuple(overrides))


def snap(name, *flags):
    return Snapshot(1, f"key-{name}", name, {f.feature_name: f for f in flags})
