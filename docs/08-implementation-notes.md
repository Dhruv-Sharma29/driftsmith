# 08 — Implementation notes: where the code departs from the plan

[PLAN.md](../PLAN.md) and [01](01-architecture.md) are the plan. This page records where
building it changed things, and why. Each entry names its evidence.

## Corrections driven by measurement

### 1. v1 environment writes use PUT, not PATCH

The architecture first said `PATCH …/featurestates/{id}/`. Live, `PATCH` with multivariate
weights returned 200 and ignored them ([02](02-flagsmith-api.md) Q1). Writers now send a full-body
`PUT` (`test_v1_variants_use_full_put_with_mv_ids`).

### 2. Override order is compared by rank

The plan said overrides are "sorted by priority". Live data stored the same order as `0,1`
and later `1,2` (Q5). Diff compares relative order of shared segments, and writers set
priorities to rank `0..n-1` (`test_same_order_different_priority_numbers_is_not_drift`,
`test_v1_overrides_delete_create_update_then_reorder`).

### 3. Writers merge planned aspects onto the current target

Not in the original design. Found while reviewing `plan.py` against Q1: `desired` holds the
whole source flag, so a full-body write would leak unplanned aspects. Added `writers.merge`
and an architecture rule (01 §4) (`test_v1_enabled_only_plan_keeps_targets_ignored_value`).

## Departures from the plan, with reasons

### 4. `seed.py` makes a new org per run

The plan said one project with seeded drift. The self-hosted free plan allows one project
per org (`MAX_PROJECTS_IN_FREE_PLAN = 1`), and org API keys can't create projects (403). So
seeding logs in as the local demo admin, creates a fresh org, mints a key for it, and points
`.env` at it. Nothing is ever deleted.

### 5. Typed vs raw values

Not anticipated: the v1 environment-default `PUT` takes **raw** values and rejects typed
objects, while overrides and all v2 payloads require **typed** ones
(`{"type":"int","integer_value":…}`). `writers.typed()` encodes for the second case only
(`test_typed_values`).

### 6. Override IDs come from a second endpoint

The document has no feature-segment ids (Q6), and the environment's feature-state list leaves
out override states (Q4). The v1 writer looks both up at apply time. The v2 writer needs
neither, because it addresses overrides by segment id.

### 7. Read-only by type, not by convention

ADR-002 says diff and plan never write. `Client(read_only=True)` raises on any non-GET, and
only `apply` gets a write-capable client (`test_read_only_client_refuses_writes`).

## Added beyond the plan

### 8. `--from-snapshot` rollback

The plan mentioned rollback only as a manual idea. A backup file can now be the source of a
normal plan, so rollback goes through review, refusal and verification like any other
change (`evidence/live-run.txt` §4).

### 9. Readable multivariate output

The table first showed `#3=90%` (option ids). It now shows `variant_a=90%`, with labels from the
documents.

### 10. Evidence script

`demo/evidence.sh` regenerates [evidence/live-run.txt](evidence/live-run.txt), the full
story against a live instance in one command, so the claims in [04](04-evaluation.md) can be
reproduced, not just quoted.

### 11. Per-aspect selection (`plan --interactive`)

A Flagsmith maintainer commented on #542 that teams might want to apply only some aspects,
*"perhaps a list of checkboxes"* for value, enabled state, mv rules and segment overrides.
`plan -i` shows exactly that: one row per feature and aspect, all selected by default; you
toggle rows by number. The plan, and so the write and the verification, covers only the kept
rows. Live check: deselecting two of five rows left exactly those two drifts after apply.

Running it in a real terminal found a bug: Ctrl-D at a prompt raised `EOFError` with a
traceback, and `apply`'s confirmation prompt had the same flaw. Both now cancel cleanly and
write nothing (`test_ctrl_d_or_ctrl_c_cancels_instead_of_crashing`,
`test_apply_confirmation_ctrl_d_is_not_confirmed`).

## Found in a review against the live instance (2026-11-28)

A review replayed `demo/evidence.sh` from scratch (every result matched), then probed edge
cases live. Each fix below has a test; the live ones are in `evidence/live-run.txt` §6.

### 12. A cached document defeated the stale check (Q10)

With `CACHE_ENVIRONMENT_DOCUMENT_SECONDS=60`, a dashboard edit after `plan` was overwritten with
no refusal, the backup held the old state, and verify said MISMATCH after good writes. Apply now
checks planned features against `features/featurestates` + `feature-segments` right before
writing, and uses them to verify wherever the document disagrees (ADR-011). Those endpoints also
list identity overrides, which `flag_from_states` skips (`test_live_reads_ignore_identity_overrides`,
on a real capture). The first version also checked before the prompt and verified every feature
this way; at 300 features that quadrupled the requests and took minutes, so it was trimmed to one
pass (`test_uncached_reads_cost_one_request_per_planned_feature`).

### 13. The confirmation checked the plan file's name

`apply` resolved the target by key but asked for the name written in the plan, so a mixed-up
plan could ask for "staging" and write to production. It now refuses unless the names agree
(`test_plan_naming_another_environment_is_refused`). The same field named the backup file;
names are sanitised now (`test_backup_stays_inside_the_state_dir_for_any_environment_name`).

### 14. You see what will be written before confirming

The prompt only counted features. It now shows the change table, computed from `desired`
against the live target rather than from the plan's review-only `changes`
(`test_preview_is_computed_from_desired_not_from_the_reviewed_changes`).

### 15. Ctrl-C and long applies

`KeyboardInterrupt` isn't an `Exception`, so Ctrl-C after the first write skipped verify,
the audit record and the restore command. It is handled like a failure now, and each feature
is printed as it is written (`test_ctrl_c_mid_apply_still_verifies_audits_and_prints_restore`).
300 features take a few minutes, so progress matters.

### 16. Rollback restored too much, from anywhere

`plan --from-snapshot` planned every difference since the backup (reverting other people's
later edits) and accepted a backup of any environment. Backups now record what their apply
wrote, rollback is limited to that, and another environment's backup is refused
(`tests/test_rollback.py`; checked live).

### 17. Same-named segments hid a reorder (Q11)

Order was compared by segment name; Flagsmith allows duplicates. Compared by id now.

Smaller ones: `.env` quotes and `export`, a `User-Agent`, `setuptools>=77`, Markdown values as
code spans, `--redact-values`, the action's private venv, CI on Python 3.11–3.13 plus the
evidence run.

## How the work was split

Phase 0 (environment, API verification, fixtures) and the I/O layer (`client`, `writers`,
`cli`, apply) were written in the main session. A forked session wrote the pure core (`diff`,
`config`, `render`, `plan`) and `action.yml` in parallel, following [01](01-architecture.md)
and AGENTS.md, then handed the files back. Everything was reviewed and tested together before
the first commit of that code (`733e8fd`).
