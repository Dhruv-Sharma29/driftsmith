# driftsmith

[![ci](https://github.com/Dhruv-Sharma29/driftsmith/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhruv-Sharma29/driftsmith/actions/workflows/ci.yml)

A command-line tool and GitHub Action that finds drift between Flagsmith environments,
promotes the flags you choose through a **reviewed plan**, and then **re-reads the target to
prove** the change took effect. Built for *Toggle Wars* (WeMakeDevs × Flagsmith),
**Track 03: Build on Open Source Flagsmith**.

Fixing the demo's drift by hand in the Flagsmith dashboard took **27 clicks, a drag and 6 typed
values**. With driftsmith it is `plan -i`, then `apply` and typing the environment name
([measured](docs/04-evaluation.md#time-saved-measured-2026-11-27), a lower bound for the dashboard).

**[Watch the demo video (2:36)](https://youtu.be/whrYX1nAGUg)**

![driftsmith: diff finds the drift, a stale plan is refused, then apply is VERIFIED and no drift remains](docs/img/demo.gif)

> **Status:** working end to end, with a [demo video](https://youtu.be/whrYX1nAGUg).
> It has been verified only on **self-hosted Flagsmith 2.295.2**; Flagsmith Cloud uses the same
> API but wasn't run. It compares two environments within one project, and identity overrides
> are out of scope. driftsmith is not affiliated with Flagsmith.

## How it uses Flagsmith

Flagsmith is both the input and the output: every flag driftsmith compares is read from
Flagsmith, and every change it makes is written back through Flagsmith's Admin API with an
organisation API key.

| Step | Flagsmith API |
| --- | --- |
| Find the project and environments | `GET /api/v1/projects/`, `GET /api/v1/environments/?project=` |
| Read an environment's full flag state (values, on/off, multivariate weights, segment overrides in priority order) | `GET /api/v1/environments/{key}/document/` |
| Respect Flagsmith's own controls | Refuses when the environment or project requires change-request approvals; picks the writer from the environment's `use_v2_feature_versioning` |
| Write, feature versioning on | One published version per feature: `POST /api/v1/environments/{id}/features/{id}/versions/` |
| Write, feature versioning off | Feature-state `PUT`, `create-segment-override`, `DELETE feature-segments/{id}/`, `update-priorities` |
| Don't trust a cached copy | Right before writing, re-reads each planned feature from `GET /api/v1/features/featurestates/` (and `/features/feature-segments/`), which bypass the document cache |
| Prove the write | Re-reads the document and diffs it against the plan; where they disagree, asks the uncached endpoints |

Every payload was checked against a running self-hosted Flagsmith first, and the quirks found
along the way are in [docs/02-flagsmith-api.md](docs/02-flagsmith-api.md). The demo and CI run
Flagsmith 2.295.2 from [`demo/docker-compose.yml`](demo/docker-compose.yml). It addresses
[Flagsmith/flagsmith#542](https://github.com/Flagsmith/flagsmith/issues/542), open since 2021: apply
the state of chosen features from one environment to another.

## Architecture

```mermaid
flowchart LR
    SRC[(Source env<br/>e.g. staging)] -->|"GET …/document/"| SNAP
    TGT[(Target env<br/>e.g. production)] -->|"GET …/document/"| SNAP
    subgraph CORE[Pure core, no I/O]
        direction LR
        SNAP[Snapshot<br/>flags, MV weights,<br/>overrides by rank] --> DIFF[diff<br/>4 aspects]
        IGN[.driftsmith.toml<br/>ignore rules] --> DIFF
        DIFF --> SEL[plan -i<br/>pick features + aspects]
        SEL --> PLAN[plan.json<br/>desired state +<br/>target fingerprint]
    end
    PLAN --> APPLY
    subgraph APPLY[apply]
        direction LR
        STALE{target changed?<br/>needs approvals?<br/>document stale?} -->|no| BAK[backup] --> W[V1 or V2 writer<br/>planned aspects only]
        W --> REREAD[re-read target<br/>bypassing caches] --> VER{zero drift?}
    end
    STALE -->|yes| REF[REFUSED<br/>nothing written]
    VER -->|yes| OK[VERIFIED + audit log]
    VER -->|no| MIS[MISMATCH + rollback command]
    DIFF --> CI[GitHub Action<br/>read-only drift check]
```

Components, the 7 safety rules and the data model: [docs/01-architecture.md](docs/01-architecture.md).
Plan and progress: [PLAN.md](PLAN.md) · Tasks: [docs/tasks.md](docs/tasks.md)

## What it shows (2026-11-27)

**On a live self-hosted Flagsmith, driftsmith found every planted kind of drift with no false
positives. It refused a plan that went stale after review, even when Flagsmith was serving a
cached copy of production. And it left production in exactly the reviewed state on both of
Flagsmith's write models, confirmed by reading production back.**

Building it showed why the read-back matters. Flagsmith's `PATCH` returns `200 OK` while
silently ignoring multivariate weights, so a tool that trusts the response would report a
success that never happened.

### Diff: seven planted differences, one per kind

`demo/seed.py` builds staging and production with one difference of each kind.
[`docs/evidence/live-run.txt`](docs/evidence/live-run.txt) §1 shows the real output:

![driftsmith diff output: six differences and one ignored](docs/img/diff.svg)

| Feature | Planted difference | `driftsmith diff` reports |
| --- | --- | --- |
| `new_checkout` | enabled on vs off | `enabled  changed  off → on` |
| `checkout_button_text` | value | `value  changed  "Buy" → "Pay now"` |
| `pricing_page` | multivariate weights | `variants  changed  variant_a=90% variant_b=10% → variant_a=50% variant_b=50%` |
| `pricing_page` | weights on the `vip_users` override only | `segment_overrides [vip_users]  changed  variant_a=50% variant_b=50% → variant_a=30% variant_b=70%` |
| `free_shipping` | segment override missing in prod | `segment_overrides [vip_users]  added` |
| `banner` | same overrides, **opposite evaluation order** | `segment_overrides  reordered  vip_users > beta_testers → beta_testers > vip_users` |
| `api_base_url` | value, intended per environment | `changed (ignored)` via `.driftsmith.toml` |

Result: **6 differences (1 ignored), exit 1.** Raw override priority numbers that differ
without the order changing are not reported as drift
(`test_same_order_different_priority_numbers_is_not_drift`).

### Promote: plan, refuse, apply, verify, roll back

The same evidence file, §2–5. Each run seeds a fresh org, so the steps are independent of
earlier runs.

**1. Choose what to promote.** Untick rows, and only the ticked ones go into the plan:

![driftsmith plan -i: checkbox list with two rows unticked](docs/img/interactive.svg)

**2. If production changes after review, nothing is written:**

![driftsmith apply refusing a stale plan](docs/img/refused.svg)

**3. Re-plan and apply. Success is reported only after reading production back:**

![driftsmith apply: five features applied, VERIFIED, then no drift](docs/img/verified.svg)

Every step:

| Step | Result |
| --- | --- |
| `plan`, then someone edits production in the dashboard, then `apply` | `REFUSED: target 'production' changed since this plan was made. Nothing was written.` exit 1 |
| Re-plan, `apply` on an unversioned (v1) environment | 5 features applied, **VERIFIED**; re-diff `No drift (1 ignored)`. The ignored `api_base_url` kept production's value |
| `plan --from-snapshot <backup>` + `apply` (rollback) | VERIFIED; re-diff shows the pre-apply state again, including the dashboard edit |
| `apply` on a v2 (versioned) environment | VERIFIED; each of the 5 planned features went from 1 to 2 published versions, and the unplanned `api_base_url` stayed at 1 |
| `plan -i`, untick 2 of 6 rows, `apply` (separate live check; also `test_plan_interactive_writes_only_the_chosen_aspects`) | VERIFIED; re-diff shows exactly the 2 unticked drifts remaining. On `pricing_page` the override weights were promoted and the unticked default weights were left alone |
| Flagsmith caching the document for 60 s (`CACHE_ENVIRONMENT_DOCUMENT_SECONDS`), someone edits production after `plan` | `REFUSED: … environment document … doesn't match its live feature states`; their edit survives. Without the cross-check this edit was silently overwritten |
| Same cache, no edit | VERIFIED from uncached reads, with a note that the cached document (what local-evaluation SDKs download) lags |
| 300 features, all drifted (`demo/seed_scale.py 300`) | `diff` 1.6 s; `apply` 4 min 29 s, VERIFIED; re-diff `No drift` |

**CI:** every push starts self-hosted Flagsmith inside the GitHub runner. The run seeds the
drift, the action fails on it, `apply` promotes it, and the action then passes. Then it runs
the whole evidence story above (`demo/evidence.sh`: stale plan, rollback, v2, cached document)
and checks every result line by line (`demo/check-evidence.sh`); the output is in the job
summary and an artifact ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)). Unit tests run
on Python 3.11, 3.12 and 3.13. On pull requests the first check also posts its report as one PR
comment (`pr-comment`).

### Four API behaviours that would have shipped as silent bugs

Every endpoint was verified against the live instance before code was written against it
([docs/02-flagsmith-api.md](docs/02-flagsmith-api.md), 11 quirks in total):

- **`PATCH` drops multivariate weights and still returns 200.** Writers send a full-body
  `PUT`, and `apply` always re-reads before saying VERIFIED.
- **Override priorities aren't normalized.** The same order can be stored as `0,1` or `1,2`.
  Comparing raw numbers would show false drift wherever an override was ever deleted, so
  driftsmith compares rank instead.
- **Full-body writes carry everything.** A plan holds the whole source flag, so a naive writer
  would push staging's *ignored* `api_base_url` into production. Writers merge only the planned
  aspects onto the target's current state
  (`test_v1_enabled_only_plan_keeps_targets_ignored_value`).
- **The document can be a cached copy.** With `CACHE_ENVIRONMENT_DOCUMENT_SECONDS` set, a
  documented setting for local-evaluation SDKs, Flagsmith keeps serving the old document after
  writes. Reproduced live: a colleague's edit after `plan` was overwritten with no refusal, the
  backup held the old state, and verify said MISMATCH although every write landed. Apply now
  checks planned features against uncached reads (`test_cached_document_cannot_hide_a_concurrent_edit`).

### Why the existing options don't cover it

| Option | Gap |
| --- | --- |
| Dashboard **Compare** page | Shows diffs; nothing to apply |
| Feature import/export | Whole environment; `SKIP` or `OVERWRITE_DESTRUCTIVE`; no segment overrides |
| `flagsmith environment clone` | Creates a *new* environment |
| Terraform provider | Only after all flag management moves into Terraform |

The request has been open since 2021 as
[Flagsmith/flagsmith#542](https://github.com/Flagsmith/flagsmith/issues/542). A maintainer
there suggested *"perhaps a list of checkboxes"* for value, enabled state, multivariate rules
and segment overrides; that is what `plan -i` does.

Other drift tools built on Flagsmith watch environments; driftsmith fixes drift
([comparison](docs/00-charter.md#other-drift-tools)).

## Commands

| Command | What it does |
| --- | --- |
| `diff SRC TGT` | Enabled state, value, multivariate weights and segment overrides, with override order compared by rank. Output as a table, `--format md` or `--format json`; `--redact-values` hides flag values (on/off, weights and order still show). Exit `1` on drift |
| `plan SRC TGT -o plan.json` | Saves the changes plus a SHA-256 fingerprint of the target. `--feature X` and `--aspects a,b` narrow it |
| `plan -i SRC TGT` | Checkbox list, one row per feature and aspect, all ticked; toggle by number; Enter writes the plan |
| `apply plan.json` | Refuses a stale plan, an environment that needs approvals, or a cached document that disagrees with live reads. Shows the changes it will write, then asks you to type the environment name. Backs up, writes only the planned aspects (printing each feature as it goes; Ctrl-C still verifies), re-reads, and reports VERIFIED, MISMATCH or FAILED. Appends to `.driftsmith/audit.jsonl` |
| `plan --from-snapshot BACKUP TGT` | Rollback, through the same review → apply → verify path. Restores only the features and aspects that apply wrote, so later edits by others survive; refuses a backup of another environment |
| GitHub Action (`action.yml`) | Read-only `diff` in CI, with a Markdown report in the job summary and output `drift=true/false`. With `pr-comment: "true"` it also posts the report on the PR as one comment that updates on each run; `redact-values: "true"` keeps flag values out of it. [Example workflow](docs/examples/drift-check.yml) |
| Agent skill ([`skills/driftsmith/SKILL.md`](skills/driftsmith/SKILL.md)) | Lets an AI agent run `diff` and `plan` and explain the drift; `apply` stays with a person |

Intended differences go in `.driftsmith.toml`:

```toml
[[ignore]]
feature = "api_base_url"
aspects = ["value"]   # still reported if the flag is off in one environment
```

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Python 3.11+ (not macOS's built-in 3.9); no runtime deps
.venv/bin/pytest -q                                          # unit tests, no network: diff, plan, writers, safety rules
docker compose -p driftsmith -f demo/docker-compose.yml up -d  # self-hosted Flagsmith 2.295.2 + Postgres
python3 demo/bootstrap.py                                    # local admin, org, API key -> .env (gitignored)
python3 demo/seed.py                                         # fresh org, project "Shop", 7 planted differences
.venv/bin/driftsmith diff staging production --project Shop --config demo/.driftsmith.toml
.venv/bin/driftsmith plan -i staging production --project Shop --config demo/.driftsmith.toml -o plan.json
.venv/bin/driftsmith apply plan.json                         # type "production" to confirm
bash demo/evidence.sh && bash demo/check-evidence.sh         # regenerate and check docs/evidence/live-run.txt
python3 demo/seed_scale.py 300                               # optional: 300 drifted features, project "Scale"
```

Troubleshooting and how to read the output: [start.md](start.md).

### On your own Flagsmith

```bash
pipx install git+https://github.com/Dhruv-Sharma29/driftsmith
export FLAGSMITH_API_URL=https://flagsmith.example.com   # or https://api.flagsmith.com
export FLAGSMITH_API_KEY=...                            # organisation API key (or put both in ./.env)
driftsmith diff staging production --project "Your Project"
```

### Safety rules

| Rule | How it's enforced |
| --- | --- |
| `diff` and `plan` can't write | The client is read-only by type |
| A stale plan is refused | The target fingerprint is checked before any write or backup |
| Approvals are never bypassed | Environments or projects that require change requests are refused |
| Only planned aspects are written | Merged onto the target's current state |
| A backup is taken before the first write | `.driftsmith/backups/` |
| Success means verified | Re-read; anything left over is `MISMATCH`, exit 1 |
| A cached copy can't fool it | Planned features are re-read from uncached endpoints right before writing; if the document disagrees, nothing is written |
| You confirm what will really be written | The change list shown before the prompt is computed from the plan's desired state and the live target, and the plan must name the environment its key points at |
| Keys never leak | Never in plans, backups, the audit log or error messages |

Each rule has a test in [`tests/test_apply.py`](tests/test_apply.py),
[`tests/test_writers.py`](tests/test_writers.py), [`tests/test_rollback.py`](tests/test_rollback.py)
or [`tests/test_interactive.py`](tests/test_interactive.py).

## Limitations

- Verified on self-hosted 2.295.2 only; Flagsmith Cloud wasn't run.
- The change-request refusal is unit-tested only: open-source Flagsmith ignores
  `minimum_change_request_approvals` (it answers 200 and keeps `null`), so it can't be switched on locally.
- `diff` and `plan` read the environment document. On a server that caches it
  (`CACHE_ENVIRONMENT_DOCUMENT_SECONDS`), they can be up to the cache age behind; `apply`
  catches that for planned features and refuses.
- Largest live run: 300 features (`demo/seed_scale.py`). `apply` writes one feature at a time.
- One project at a time. Identity overrides are out of scope.
- On unversioned environments a feature is written in several calls, so it isn't atomic. A
  partial failure (or Ctrl-C) is reported per feature, with the command to roll back.

## Docs

Start with [start.md](start.md) to run it. The design record is in [docs/](docs/README.md):

| # | Doc | What it settles |
| --- | --- | --- |
| 00 | [Charter](docs/00-charter.md) | Problem, scope, success criteria |
| 01 | [Architecture](docs/01-architecture.md) | Pure core, I/O shell, diff → plan → apply, safety rules |
| 02 | [Flagsmith API](docs/02-flagsmith-api.md) | Every endpoint, verified live; the 11 quirks |
| 03 | [Decisions](docs/03-decisions.md) | ADR-000 to ADR-011 |
| 04 | [Evaluation](docs/04-evaluation.md) | Tests, live and CI results, what they don't show |
| 05 | [Risks](docs/05-risks.md) | Product and delivery risks, claim hygiene |
| 06 | [Roadmap](docs/06-roadmap.md) | Phase status with evidence, what's next |
| 07 | [Learning checklist](docs/07-learning-checklist.md) | What each team member must be able to explain |
| 08 | [Implementation notes](docs/08-implementation-notes.md) | Where the code departs from the plan |
| 09 | [Demo script](docs/09-demo.md) | Seeded scenario and video shot list |

BSD-3-Clause, the same license as Flagsmith.
