# 06 — Roadmap

Phases are [PLAN.md](../PLAN.md)'s; [tasks.md](../tasks.md) is the task-level status of record.

## Phases

| # | Phase | Acceptance (MUST) | Evidence | State |
| --- | --- | --- | --- | --- |
| 0 | Foundations | Self-hosted Flagsmith; every API payload verified live; fixtures captured | [02](02-flagsmith-api.md) (all ✅/⚠️), `tests/fixtures/` | **Done** 2026-11-26 |
| 1 | Read path | `diff` correct on all four aspects against the live instance | `test_diff.py`, `test_model.py`; `evidence/live-run.txt` §1 | **Done** |
| 2 | Write path (v1) | Plan, apply, stale/CR refusal, backup, verify, audit | `test_plan.py`, `test_writers.py`, `test_apply.py`; `evidence/live-run.txt` §2–4 | **Done** |
| 3 | v2 + CI | v2 writer live; action fails on drift in a real GitHub run | `evidence/live-run.txt` §5; CI run `45848903069` | **Done** |
| 4 | Ship | README, demo video, public repo, submission | README ✅; video ⏳; public + submit ⏳ | **In progress** |

## PLAN.md "how we'll know it works", item by item

| Metric | Target | Result |
| --- | --- | --- |
| Correct diff | 100% of planted drifts, 0 false positives | 5/5 + 1 correctly ignored (`evidence/live-run.txt` §1) |
| Promote correctness | Re-diff = 0 on planned features | `No drift (1 ignored)` after §3 and §5 |
| Safety | Stale plan and CR environments refused with no writes | Stale: live §2 + test. CR: tests only ([04](04-evaluation.md)) |
| Time saved | Measured clicks vs 3 commands | **Not measured yet** |

## Next, if pursued

Ordered by value to a real team, not by effort:

1. **Per-aspect selection when planning** (`plan --interactive`): pick features and aspects
   from the diff, as a maintainer suggested on #542.
2. **PR comment mode** for the action: post the Markdown diff on the pull request that
   changes `.driftsmith.toml` or the plan.
3. **Multivariate weights on segment overrides** (the documented gap).
4. **Change requests:** open one instead of refusing, where `workflows_logic` is installed.
5. **Cross-project promotion** by feature and segment name.
6. **Pipelines:** `dev → staging → production` as one reviewed chain.
