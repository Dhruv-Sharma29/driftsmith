# 04 — Evaluation

## The question

Does driftsmith (a) find every real difference between two environments without inventing
any, (b) refuse to act when acting would be unsafe, and (c) leave the target in exactly the
planned state on both Flagsmith write models?

## How it's tested

| Layer | What | Where |
| --- | --- | --- |
| Pure core | diff, ignore rules, plan building and strict parsing, rendering (incl. redaction), model parsing of **real captured documents and live reads** | `tests/test_diff.py`, `test_config.py`, `test_plan.py`, `test_render.py`, `test_model.py` |
| Writers and client | Exact request sequences and bodies for v1 and v2, using a fake transport; pagination, errors, User-Agent | `tests/test_writers.py`, `test_client.py` |
| Apply pipeline | Safety rules I2–I8 against a fake API that can make writes "not take effect" or serve a cached document | `tests/test_apply.py` |
| Rollback | Only what the apply wrote; never another environment's backup | `tests/test_rollback.py` |
| Per-aspect selection | `plan --interactive`: grouping, toggling, cancel (including Ctrl-D and Ctrl-C), and that the plan file holds exactly the chosen aspects | `tests/test_interactive.py` |
| CLI | `.env` loading | `tests/test_cli.py` |
| Live, local | The whole story against self-hosted 2.295.2 | `demo/evidence.sh` → [evidence/live-run.txt](evidence/live-run.txt), checked by `demo/check-evidence.sh` |
| Live, CI | Self-hosted Flagsmith inside the GitHub runner: action → apply → action, then `demo/evidence.sh` + `demo/check-evidence.sh`; unit tests on Python 3.11–3.13 | `.github/workflows/ci.yml` (job summary and `evidence-live-run` artifact on every run) |

All tests pass (`pytest -q`); none of them touch the network.

## The seeded scenario

`demo/seed.py` builds a fresh organisation with project `Shop` and plants seven differences
between staging and production, each a different kind:

| Feature | Kind |
| --- | --- |
| `new_checkout` | enabled |
| `checkout_button_text` | value |
| `pricing_page` | multivariate weights (50/50 vs 90/10) |
| `pricing_page` | weights on the `vip_users` override only (30/70 vs 50/50) |
| `free_shipping` | segment override added |
| `banner` | segment overrides **reordered** |
| `api_base_url` | value, **intended**, ignored by `demo/.driftsmith.toml` |

## Results (from [evidence/live-run.txt](evidence/live-run.txt))

| Step | Expected | Observed |
| --- | --- | --- |
| §1 `diff` | 6 drifts + 1 ignored, exit 1 | 6 + 1 ignored, exit 1; every row matches the planted kind |
| §2 dashboard edit after `plan`, then `apply` | Refused, nothing written | `REFUSED: target 'production' changed since this plan was made`, exit 1 |
| §3 re-plan + `apply` (v1) | VERIFIED; `api_base_url` keeps prod's value | VERIFIED, 5 features; re-diff: `No drift (1 ignored)` |
| §4 rollback from backup | Exact pre-apply state, including the §2 edit | VERIFIED; re-diff shows the §2 state again (`"Buy today"`) |
| §5 apply into v2 production | VERIFIED; one version per planned feature | VERIFIED; versions 1 → 2 for the 5 planned features; `api_base_url` stays at 1 |
| §6 document cached for 60 s; dashboard edit after `plan`, then `apply` | Refused, the edit survives | `REFUSED: … doesn't match its live feature states (checkout_button_text)`; read back live: `'Colleague edit'` |
| §6 same cache, no edit | VERIFIED from uncached reads | VERIFIED, with `note: the environment document still shows the old state of 5 feature(s)` |

CI runs all of this on every push and fails if any row above isn't in the output
(`demo/check-evidence.sh`).

## Scale (measured 2026-11-28)

`demo/seed_scale.py 300`: 300 features, each drifted in enabled state and value (600
differences), on an unversioned production, local Docker.

| Step | Result |
| --- | --- |
| `diff` | 1.6 s, 600 differences |
| `plan` | 1.5 s, 300 features |
| `apply --yes` | 4 min 29 s, VERIFIED (every planned feature re-read from the uncached endpoints before writing) |
| `diff` again | `No drift` |

## Time saved (measured 2026-11-27)

On a fresh seed, the 5 drifted features were fixed by hand in the production dashboard
(Flagsmith 2.295.2), counting every action, until `driftsmith diff` reported
`No drift (1 ignored)`:

| Feature | Dashboard actions |
| --- | --- |
| `new_checkout` | 2 clicks (toggle, confirm) |
| `checkout_button_text` | 4 clicks, 1 value typed |
| `free_shipping` | 8 clicks (override tab, pick segment, enable, value, save), 1 value typed |
| `pricing_page` weights | 4 clicks, 2 weights typed |
| `pricing_page` `vip_users` override weights | 5 clicks, 2 weights typed |
| `banner` override order | 4 clicks, 1 drag |
| **Total** | **27 clicks, 1 drag, 6 values typed**, across 5 feature panels |

With driftsmith: `diff`, `plan -i` (Enter), `apply` (type the environment name). This is a lower
bound for the dashboard: it leaves out finding the differences in the first place.

## Findings that changed the design

Verifying payloads against the live instance before writing code ([02](02-flagsmith-api.md))
found eight quirks (Q1–Q8); a later review against the live instance found three more
(Q9–Q11). Four would have shipped as silent bugs:

1. **Q1:** `PATCH` with multivariate weights returns 200 and changes nothing. A writer that
   trusted the response would report success. Fix: full-body `PUT`, plus re-reading after apply.
2. **Q5:** override priorities aren't normalized (`0,1` vs `1,2` for the same order). A diff on
   raw priority would show false drift in every environment that ever had an override deleted.
   Fix: compare rank (`test_same_order_different_priority_numbers_is_not_drift`).
3. **Plan/writer interaction:** a plan's `desired` holds the whole source flag. Combined with
   Q1's full-body writes, a naive writer would push the *ignored* staging `api_base_url` into
   production. Fix: merge only planned aspects onto the current target state
   (`test_v1_enabled_only_plan_keeps_targets_ignored_value`).
4. **Q10:** with `CACHE_ENVIRONMENT_DOCUMENT_SECONDS` set, the document is a cached copy. The
   stale check passed on it and a colleague's edit was overwritten; verify said MISMATCH after
   good writes. Fix: check and verify planned features against uncached reads (ADR-011,
   `test_cached_document_cannot_hide_a_concurrent_edit`, `evidence/live-run.txt` §6).

## What the results do not show

- **Scale beyond 300 features, or many segments.** The scale run has no segment overrides;
  `apply` writes one feature at a time.
- **Flagsmith Cloud.** Every live run was self-hosted 2.295.2. The API is the same code, but
  Cloud wasn't run, including whether its document endpoint is cached there. **[verify]**
- **Change-request environments, live.** The refusal is unit-tested on both the environment
  and project fields. Open-source Flagsmith ignores the setting (Q9), so it can't be tried locally.
- **`PERSISTENT` cache mode and read replicas.** §6 uses the `EXPIRING` cache. The other two
  cases go through the same cross-check but weren't reproduced.
- **Partial-failure recovery, live.** Stopping at the first failure is unit-tested
  (`test_stops_at_first_failure_and_reports_each_feature`). A real network failure halfway
  through a v1 feature was not reproduced.
- **Time to find the drift by hand.** The click count above assumes you already know what
  differs; comparing environments in the dashboard first would add to it.
