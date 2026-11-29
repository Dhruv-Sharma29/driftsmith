# 06 — Roadmap

Phases are [PLAN.md](../PLAN.md)'s; [tasks.md](tasks.md) is the task-level status of record.

## Phases

| # | Phase | Acceptance (MUST) | Evidence | State |
| --- | --- | --- | --- | --- |
| 0 | Foundations | Self-hosted Flagsmith; every API payload verified live; fixtures captured | [02](02-flagsmith-api.md) (all ✅/⚠️), `tests/fixtures/` | **Done** 2026-11-26 |
| 1 | Read path | `diff` correct on all four aspects against the live instance | `test_diff.py`, `test_model.py`; `evidence/live-run.txt` §1 | **Done** |
| 2 | Write path (v1) | Plan, apply, stale/CR refusal, backup, verify, audit | `test_plan.py`, `test_writers.py`, `test_apply.py`; `evidence/live-run.txt` §2–4 | **Done** |
| 3 | v2 + CI | v2 writer live; action fails on drift in a real GitHub run | `evidence/live-run.txt` §5; CI job `e2e-self-hosted` | **Done** |
| 4 | Ship | README, demo video, public repo, submission | README ✅; [video](https://youtu.be/whrYX1nAGUg) ✅; public ✅; submit ⏳ | **In progress** |

## PLAN.md "how we'll know it works", item by item

| Metric | Target | Result |
| --- | --- | --- |
| Correct diff | 100% of planted drifts, 0 false positives | 6/6 + 1 correctly ignored (`evidence/live-run.txt` §1) |
| Promote correctness | Re-diff = 0 on planned features | `No drift (1 ignored)` after §3 and §5 |
| Safety | Stale plan and CR environments refused with no writes | Stale: live §2 and §6 (cached document) + tests. CR: tests only; open-source Flagsmith ignores the setting ([04](04-evaluation.md), Q9) |
| Time saved | Measured clicks vs 3 commands | 27 clicks, 1 drag, 6 typed values vs 3 commands ([04](04-evaluation.md)) |

Done after the phases: **per-aspect selection** (`plan --interactive`), as a maintainer
suggested on #542 ([08](08-implementation-notes.md) §11); the action's **PR comment** mode;
**multivariate weights on segment overrides**; and the review fixes in
[08](08-implementation-notes.md) §12–17 (cached-document check, exact rollback, CI evidence).

## Next, if pursued

Ordered by value to a real team, not by effort:

1. **Run against Flagsmith Cloud** and record it next to the self-hosted evidence.
2. **Segment-scoped ignore rules,** e.g. keep a QA-only override in staging out of every plan.
   Needs writers that merge overrides per segment instead of replacing the list.
3. **Change requests:** open one instead of refusing, where `workflows_logic` is installed.
4. **Cross-project and cross-instance promotion** by feature, segment and option name.
5. **Pipelines:** `dev → staging → production` as one reviewed chain.
6. **Faster applies** on large environments: write independent features concurrently.
