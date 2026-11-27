# 04 — Evaluation

## The question

Does driftsmith (a) find every real difference between two environments without inventing
any, (b) refuse to act when acting would be unsafe, and (c) leave the target in exactly the
planned state on both Flagsmith write models?

## How it's tested

| Layer | What | Where |
| --- | --- | --- |
| Pure core | diff, ignore rules, plan building and strict parsing, rendering, model parsing of **real captured documents** | `tests/test_diff.py` (14), `test_config.py` (8), `test_plan.py` (19), `test_render.py` (6), `test_model.py` (9) |
| Writers | Exact request sequences and bodies for v1 and v2, using a fake transport | `tests/test_writers.py` (14) |
| Apply pipeline | Safety rules I2–I7 against a fake API that can make writes "not take effect" | `tests/test_apply.py` (10) |
| Per-aspect selection | `plan --interactive`: grouping, toggling, cancel (including Ctrl-D and Ctrl-C), and that the plan file holds exactly the chosen aspects | `tests/test_interactive.py` (15) |
| Live, local | The whole story against self-hosted 2.295.2 | `demo/evidence.sh` → [evidence/live-run.txt](evidence/live-run.txt) |
| Live, CI | Self-hosted Flagsmith inside the GitHub runner; action → apply → action | `.github/workflows/ci.yml`, run `45851881770` |

108 tests total, all passing (`pytest -q`). None of them touch the network.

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

CI (run `45851881770`): unit job 96 passed; the e2e job's first action step reported
`drift=true` (5 differences), apply reported VERIFIED, and the second action step reported
`drift=false`.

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
found seven quirks. Three of them would have shipped as silent bugs:

1. **Q1:** `PATCH` with multivariate weights returns 200 and changes nothing. A writer that
   trusted the response would report success. Fix: full-body `PUT`, plus re-reading after apply.
2. **Q5:** override priorities aren't normalized (`0,1` vs `1,2` for the same order). A diff on
   raw priority would show false drift in every environment that ever had an override deleted.
   Fix: compare rank (`test_same_order_different_priority_numbers_is_not_drift`).
3. **Plan/writer interaction:** a plan's `desired` holds the whole source flag. Combined with
   Q1's full-body writes, a naive writer would push the *ignored* staging `api_base_url` into
   production. Fix: merge only planned aspects onto the current target state
   (`test_v1_enabled_only_plan_keeps_targets_ignored_value`).

## What the results do not show

- **Scale.** The largest live run has 6 features and 2 segments. Pagination is implemented
  (`Client.get_all` follows `next`; `test_get_all_follows_next_links`) but hasn't been tried
  against a project with hundreds of flags. **[verify]**
- **Flagsmith Cloud.** Every live run was self-hosted 2.295.2. The API is the same code, but
  Cloud wasn't run. **[verify]**
- **Change-request environments, live.** The refusal is unit-tested on both the environment
  and project fields. No live instance had `workflows_logic` installed to try it end to end.
- **Partial-failure recovery, live.** Stopping at the first failure is unit-tested
  (`test_stops_at_first_failure_and_reports_each_feature`). A real network failure halfway
  through a v1 feature was not reproduced.
- **Time to find the drift by hand.** The click count below assumes you already know what
  differs; comparing environments in the dashboard first would add to it.
