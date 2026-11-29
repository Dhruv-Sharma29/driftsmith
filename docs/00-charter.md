# 00 — Charter

## The problem

Flagsmith teams usually run at least three environments. A feature is tuned in staging
across four aspects: enabled state, value, multivariate weights, and segment overrides,
including their **order**, since the first matching override wins. Then a person repeats all
of it in production by hand. That step goes wrong quietly. A missed override or a reversed
order changes who sees what, and nothing flags the mistake.

What exists today, checked in Flagsmith's source on 2026-11-25 ([02](02-flagsmith-api.md) §
Prior art):

| Option | Gap |
| --- | --- |
| Dashboard **Compare** (`frontend/web/components/CompareEnvironments`) | Shows differences only |
| Feature import/export | Whole environment at once; `SKIP` or `OVERWRITE_DESTRUCTIVE`; the mapper has no segment-override handling |
| `flagsmith environment clone` | Creates a new environment |
| Terraform `flagsmith_feature_state` | Works only after all flag management moves into Terraform |

[Flagsmith/flagsmith#542](https://github.com/Flagsmith/flagsmith/issues/542), *"apply the state
of one or more features from 1 environment to another"*, has been open since 2021-12-04. A
maintainer comment on it asks for per-aspect selection: value, enabled, multivariate rules and
segment overrides. `plan --interactive` does exactly that.

## What it does

`diff` → `plan` → `apply`, plus rollback and a read-only CI check. Details are in
[01](01-architecture.md); the commands are in the [README](../README.md).

## Scope

### In

- Two environments **in one project**: environment defaults, multivariate weights, segment
  overrides and their rank order.
- Both Flagsmith write models: v1 (unversioned) and v2 (feature versioning).
- Ignore rules for intended differences.
- Self-hosted and Cloud (any instance that accepts an organisation API key).

### Out (deliberately, not from running out of time)

| Not built | Why |
| --- | --- |
| Identity overrides | They belong to individual users in one environment; promoting them makes no sense |
| Creating change requests | Needs the optional `workflows_logic` package; we refuse safely instead ([03](03-decisions.md) ADR-006) |
| Web UI | The dashboard already shows diffs; the missing pieces are apply, CI and verification ([03](03-decisions.md) ADR-008) |
| Cross-project compare | Needs name matching for features and segments; the model keys by name, so this could be added later |
| Segment definitions | Project-level, so every environment already shares them |

## Non-goals

- **Not a replacement for Flagsmith's dashboard or Terraform.** driftsmith works on the live
  state a team already has.
- **Not autonomous.** Nothing is written without a plan file a person reviewed. The CI action
  never applies.
- **Not a bypass.** Environments that require change-request approvals are refused.

## Success criteria

| # | Criterion (MUST) | Where it's shown |
| --- | --- | --- |
| S1 | `diff` finds every planted drift with no false positives, including an override reorder and multivariate weight changes (environment default and per-override) | `evidence/live-run.txt` §1: 6 found + 1 ignored, which matches the 7 planted in `demo/seed.py` |
| S2 | Raw priority numbers that differ without an order change are not drift | `test_same_order_different_priority_numbers_is_not_drift` |
| S3 | A plan made before someone else edits the target is refused, with nothing written | `test_stale_plan_refused_before_any_write_or_backup`; `evidence/live-run.txt` §2 |
| S4 | Apply writes only planned aspects; an ignored value never reaches the target | `test_v1_enabled_only_plan_keeps_targets_ignored_value`, `test_happy_path_verified_with_backup_and_audit` |
| S5 | Success is reported only after re-reading the target and finding zero drift | `test_write_that_did_not_take_effect_is_a_mismatch`; `evidence/live-run.txt` §3 |
| S6 | Works on v1 and v2 environments; v2 publishes one version per planned feature | `evidence/live-run.txt` §5: 1 → 2 versions for each planned feature; `api_base_url` (unplanned) stays at 1 |
| S7 | Rollback restores the exact pre-apply state through the same reviewed path | `evidence/live-run.txt` §4: the post-rollback diff equals the §2 state, including the dashboard edit |
| S8 | Runs unattended in CI against self-hosted Flagsmith | `.github/workflows/ci.yml` job `e2e-self-hosted`: the action, `apply`, then `demo/evidence.sh` checked by `demo/check-evidence.sh` |
| S9 | No API key in plans, backups, audit log, errors or fixtures | `test_outputs_never_contain_the_api_key`, `test_api_error_never_contains_key`; fixtures scrubbed |
| S10 | A cached environment document can't hide a concurrent edit or fake a result | `test_cached_document_cannot_hide_a_concurrent_edit`, `test_verify_reads_past_a_cached_document`; `evidence/live-run.txt` §6 |

## Other drift tools

[FlagLens](https://github.com/mrjack-star/FlagLens), another tool built on self-hosted
Flagsmith, *watches* drift. Based on its README as of 2026-11-26 (it may have changed since):

| | FlagLens | driftsmith |
| --- | --- | --- |
| Enabled state and value; flags in only one environment | ✓ | ✓ |
| Multivariate weights; segment overrides and their order | — | ✓ |
| Ignore rules for intended differences | — | ✓ |
| Fixes drift (plan → apply → verify, backup, rollback) | — (read-only by design) | ✓ |
| Choose what to promote, per aspect | — | ✓ `plan -i` |
| CI check | — | ✓ GitHub Action |
| Live dashboard with change history | ✓ refreshes every 30 s | — (CLI) |
| Credentials | Public SDK keys only | Organisation API key |

Choose FlagLens to *watch* two environments with the least access, and driftsmith to *fix*
drift safely.

## The honest risk to the thesis

The thesis is that teams want **reviewed, verified promotion** and not just visibility. If
most teams are happy clicking through Compare, driftsmith only saves time. It doesn't
prevent incidents. We have no user research to settle this. The evidence for demand is #542's
age, a user comment saying it would save manual work and errors, a maintainer asking for
per-aspect selection, and other hackathon teams independently building drift *detection*. [05](05-risks.md) R1 covers how not to oversell this.
