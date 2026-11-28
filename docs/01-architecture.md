# 01 — Architecture

> **Rules:** Reads are cheap and pure. Writes happen only through a reviewed plan.
> Every write is checked afterwards.

## 1. Shape: functional core, imperative shell

All I/O sits in a thin outer layer. Everything that makes a decision is a pure function over
plain data, so the risky logic (what differs, what to change) can be tested without a server.

```mermaid
flowchart LR
    subgraph Shell["Imperative shell (I/O)"]
        CLI[cli.py<br/>argparse, exit codes]
        HTTP[client.py<br/>urllib + Api-Key auth]
        W[writers.py<br/>V1Writer / V2Writer]
        FS[(.driftsmith/<br/>backups, audit.jsonl)]
    end
    subgraph Core["Functional core (pure)"]
        M[model.py<br/>document → Snapshot]
        D[diff.py<br/>Snapshot × Snapshot → Changes]
        P[plan.py<br/>Changes → Plan + fingerprint]
        R[render.py<br/>table / md / json]
        C[config.py<br/>ignore rules]
    end
    API[(Flagsmith API<br/>self-hosted or cloud)]

    CLI --> HTTP --> API
    HTTP --> M --> D --> P
    C --> D
    D --> R
    P --> W --> API
    W --> FS
```

## 2. Data model (`model.py`)

Inside one Flagsmith project, **features and segments are defined at project level**, so the
same feature ID and segment ID mean the same thing in every environment. What differs between
environments is the *state*. That means the core matching problem is a key lookup, not a fuzzy
match.

```python
@dataclass(frozen=True)
class SegmentOverride:
    segment_id: int
    segment_name: str
    priority: int                 # lower number = evaluated first
    enabled: bool
    value: str | int | bool | None
    variants: tuple[tuple[int, float], ...]   # this segment's own MV weights; 0% rows dropped

@dataclass(frozen=True)
class FlagState:
    feature_id: int
    feature_name: str
    enabled: bool
    value: str | int | bool | None
    variants: tuple[tuple[int, float], ...]   # (mv_option_id, percentage), sorted
    segment_overrides: tuple[SegmentOverride, ...]  # sorted by priority

@dataclass(frozen=True)
class Snapshot:
    project_id: int
    environment_key: str
    environment_name: str
    v2_versioning: bool
    requires_change_requests: bool
    flags: Mapping[str, FlagState]   # keyed by feature name
```

`Snapshot.from_document(doc)` and `flag_from_states(...)` (the same `FlagState` built from the
uncached per-feature endpoints, used by apply's checks) are the **only** code that knows the
shape of Flagsmith's JSON. If Flagsmith changes its format, only `model.py` changes.

Identity overrides are deliberately left out of the model. They belong to individual users in
one environment and are not something you promote (see ADR-007).

## 3. The three flows

### diff (read-only)

```
fetch(src) ─┐
            ├─► Snapshot × 2 ─► diff(aspects, ignore) ─► [Change] ─► render
fetch(tgt) ─┘
```

`Change = (feature_name, aspect, before, after)`, where `aspect` is one of
`enabled | value | variants | segment_overrides`. Segment overrides are compared by segment
ID, and each one is reported as `added`, `removed`, `changed`, or `reordered`. Order is
compared by **rank** (0, 1, 2… after sorting by priority), never by the raw `priority`
number, which Flagsmith doesn't normalize (02-flagsmith-api Q5).

Exit codes: `0` no drift · `1` drift found · `2` usage or API error.

### plan (read-only, writes a local file)

```json
{
  "version": 1,
  "source": {"env": "staging", "key": "…"},
  "target": {"env": "production", "key": "…"},
  "target_fingerprint": "sha256:…",
  "created_at": "2026-11-27T10:00:00Z",
  "features": [
    {"feature_id": 12, "feature_name": "new_checkout",
     "aspects": ["enabled", "segment_overrides"],
     "desired": { "...FlagState as JSON..." },
     "changes": [ "...human-readable Change list..." ]}
  ]
}
```

- `desired` is copied from the source **when the plan is created**. Apply writes exactly what
  was reviewed, even if the source changes afterwards.
- `target_fingerprint` is the SHA-256 of the canonical JSON of the target's *planned features
  only*. If someone edits an unrelated flag, the plan stays valid.

### apply (writes)

```
1. load plan, check version; the plan's target name must be the name of the environment its
   key points at                                    ──► REFUSE otherwise (the prompt asks for it)
2. fetch target ──► fingerprint ≠ plan's?        ──► REFUSE (stale plan, re-run plan)
3. target requires change requests?              ──► REFUSE (would bypass approvals)
4. print the changes that will be written: diff(merge(current, desired), current)
5. confirm: type the target env name, or pass --yes
6. repeat 2-3                                      (the target may have changed while the prompt was open),
   then re-read the planned features from the uncached endpoints; document disagrees?
                                                 ──► REFUSE (cached or lagging document, Q10)
7. write backup: .driftsmith/backups/<env>-<ts>.json   (full document + the planned features and
   aspects; the name is sanitised; -1, -2 ... if taken)
8. writer = V2Writer if snapshot.v2_versioning else V1Writer
   for feature in plan (sorted by name):
       writer.apply(feature, desired)   ── print its status; stop at the first error of any kind,
                                           Ctrl-C included; 9-10 still run
9. re-read the document; for applied features where it disagrees with the plan, re-read them
   from the uncached endpoints ──► diff(expected, actual) must be empty ──► VERIFIED / MISMATCH / FAILED
   (and a note if the document still shows the old state: SDKs get it when the cache refreshes)
10. append one record to .driftsmith/audit.jsonl
```

If a run fails partway, the report shows `applied / failed / not attempted` for each feature,
plus the command to restore. `driftsmith plan --from-snapshot <backup> production` produces a
rollback plan that covers only the features and aspects that apply wrote, and only for the
environment the backup came from. Rollback goes through the same reviewed path, with no special
code.

## 4. Writers (`writers.py`): Strategy pattern, two implementations

Flagsmith has two incompatible write models, chosen per environment by
`use_v2_feature_versioning`. Both writers take the same input:
`apply(feature_id, desired: FlagState, aspects)`.

| | `V1Writer` | `V2Writer` |
|---|---|---|
| Used when | `use_v2_feature_versioning = false` | `true` |
| Environment default | full-body `PUT /environments/{key}/featurestates/{id}/` with a RAW value (PATCH silently drops MV weights, Q1) | one `POST /environments/{env_id}/features/{feature_id}/versions/` with `feature_states_to_create`, `feature_states_to_update`, `segment_ids_to_delete_overrides`, `publish_immediately=true`, TYPED values |
| Segment overrides | create via `…/features/{id}/create-segment-override/`, update via full-body `PUT /features/featurestates/{id}/`, reorder via `feature-segments/update-priorities/`, delete via `DELETE feature-segments/{id}/` (TYPED values) | inside the same version payload |
| Atomic per feature? | **No.** Several calls; a failure can leave a feature half-applied (the backup and verify steps cover this) | **Yes.** One version per feature |

**Writers write only planned aspects (I2).** `desired` in a plan is the *whole* source
`FlagState`, but a feature's `aspects` may be a subset: aspect filters, or ignore rules such
as `api_base_url` value. v1 needs full-body PUTs (Q1), so a writer must build each request
from the **current target state** and replace only the planned aspects from `desired`.
Sending `desired` as it is would, for example, push staging's `api_base_url` into production
when only `enabled` was planned. Test this case explicitly.

`pick_writer(snapshot)` is a plain `if`. There is no registry or factory, because there are
exactly two writers.

## 5. Safety invariants (each one has a test)

| # | Invariant | Enforced in |
|---|---|---|
| I1 | `diff` and `plan` never send a non-GET request | `client.py` (a read-only client type) |
| I2 | `apply` writes only features listed in the plan | `apply` loop |
| I3 | A stale plan is refused | fingerprint check |
| I4 | Change-request environments are refused | `apply` step 3 |
| I5 | A backup exists before the first write | `apply` step 5 |
| I6 | Success is reported only after re-reading the target and finding zero drift | `apply` step 7 |
| I7 | API keys are never logged, written to the plan, the audit log, or a backup | `client.py`, `plan.py` |
| I8 | Safety decisions never rest on a cached document: planned features are checked against uncached reads right before writing, and a document that disagrees after writing is checked against them too | `apply` steps 6 and 9 (`live_flags`, `flag_from_states`) |

## 6. Ignore rules (`.driftsmith.toml`)

Environments are *supposed* to differ in some places. Without ignore rules, CI drift checks
would fire on every run and people would stop reading them.

```toml
[[ignore]]
feature = "api_base_url"
aspects = ["value"]            # still report if it's disabled in one env

[[ignore]]
feature = "debug_*"            # fnmatch glob
```

Parsed with the stdlib `tomllib`. Ignored differences still appear in `--show-ignored` output,
so they are visible when needed.

## 7. GitHub Action (`action.yml`)

A composite action: installs driftsmith from the action's own checkout into a private venv
(setup-python with `update-environment: false`, so the caller's Python is untouched), then
`driftsmith diff $SOURCE $TARGET --format md` written to `$GITHUB_STEP_SUMMARY`. The job fails
on exit code `1`. Inputs: `api-url`, `api-key` (from repo secrets), `source`, `target`,
`project`, `config`, `pr-comment`, `redact-values`. **The action never runs apply.** Promotion
stays a step a person runs on purpose.

## 8. Repo layout

```
driftsmith/
├── pyproject.toml            # no runtime deps; pytest as a dev dependency
├── action.yml
├── src/driftsmith/
│   ├── cli.py  client.py  model.py  diff.py
│   ├── plan.py writers.py render.py config.py
├── tests/
│   ├── fixtures/             # real env documents captured from the local instance
│   └── test_*.py             # writers tested against a fake transport
└── demo/
    ├── docker-compose.yml    # self-hosted Flagsmith
    └── seed.py               # creates dev/staging/prod with planted drift
```

## 9. Out of scope (and why)

| Not built | Reason |
|---|---|
| Web UI | The dashboard's Compare page already shows diffs. Our value is applying them, CI checks, and an audit trail |
| Identity overrides | They belong to individual users in one environment; promoting them makes no sense |
| Creating change requests | Change-request workflows ship in the optional `workflows_logic` package, which open-source self-hosted installs may not have. We refuse safely instead |
| Cross-project compare (#3751) | Needs name-based matching of features and segments. Stretch goal; the model already keys by name |
| Editing segment *definitions* | Segments are project-level and already shared by all environments |
