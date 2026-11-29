# Build plan

## Progress (2026-11-28)

| Phase | State | Evidence |
| --- | --- | --- |
| 0 Foundations | Done | docs/02-flagsmith-api.md, tests/fixtures/ |
| 1 Read path | Done | docs/evidence/live-run.txt §1 |
| 2 Write path (v1) | Done | docs/evidence/live-run.txt §2–4, tests/test_apply.py |
| 3 v2 + CI | Done | docs/evidence/live-run.txt §5, CI job e2e-self-hosted |
| 4 Ship | README, video, public repo done; review fixes done; submission open | docs/tasks.md 020–029 |

Status by phase with evidence: [docs/06-roadmap.md](docs/06-roadmap.md). Where building
changed this plan: [docs/08-implementation-notes.md](docs/08-implementation-notes.md).

**Hard deadline: Sat Nov 29, 8:00 PM IST. Late submissions are rejected.**
**Our deadline: Nov 29, 4:00 PM IST.** That leaves 4 hours of buffer for upload problems.
Building before Nov 26 is allowed (rule 04).

Every phase has an **exit check**. Don't start the next phase until the current one passes.

## Phase 0: Foundations (Tue Nov 25, today)

| Task | Exit check |
|---|---|
| Start Docker Desktop, run self-hosted Flagsmith with docker compose | Dashboard opens at `http://localhost:8000` |
| Create org "Demo", project "Shop", environments dev / staging / production | Visible in the dashboard |
| Create an organisation API key and store it in `.env` (gitignored) | `curl -H "Authorization: Api-Key …" …/api/v1/projects/` returns 200 |
| Work through every ❓ in [docs/02-flagsmith-api.md](docs/02-flagsmith-api.md) | No ❓ left, or a fallback written next to each one |
| Save 3 environment documents to `tests/fixtures/` | Files committed |
| `git init`, `pyproject.toml`, empty package, pytest runs | `pytest` reports 0 tests, exit 0 |

## Phase 1: Read path (Wed Nov 26)

| Task | Exit check |
|---|---|
| `model.py`: `Snapshot.from_document` | Test: every fixture parses; segment overrides are sorted by priority |
| `diff.py`, covering all 4 aspects | Tests: one per aspect, plus override added/removed/changed/reordered, plus "identical environments give an empty diff" |
| `config.py`: ignore rules | Test: glob match; an aspect-scoped ignore still reports other aspects |
| `render.py`: table / md / json | Snapshot test of the Markdown output |
| `cli.py diff` against the live instance | Exits 1 on the seeded drift and 0 for an environment compared with itself |

## Phase 2: Write path, v1 (Thu Nov 27)

| Task | Exit check |
|---|---|
| `plan.py`: build, serialize, fingerprint | Test: the same target gives the same fingerprint; editing an unrelated flag doesn't change it |
| `V1Writer`: enabled + value | Live run: production matches staging for 1 flag |
| `V1Writer`: MV weights + segment overrides | Live run: reaches **zero drift** for every seeded feature |
| `apply`: stale check, change-request refusal, backup, verify, audit | Tests for invariants I1–I7 (01-architecture §5), using a fake transport |
| Stale-plan scenario, run live | Edit production in the dashboard after `plan`; `apply` refuses |

## Phase 3: Versioned envs and CI (Fri Nov 28)

| Task | Exit check |
|---|---|
| `V2Writer` | Live run: promote into an environment switched to v2; zero drift; one new version per feature in the dashboard history |
| `action.yml` + example workflow | A run in a public test repo fails on drift and shows the Markdown summary |
| `demo/seed.py` | From an empty instance to the full drift scenario with one command |
| **Feature freeze at 11:00 PM IST** | Only fixes after this point |

## Phase 4: Ship (Sat Nov 29)

| Task | Exit check |
|---|---|
| README: install, quickstart, how Flagsmith is used, screenshots | A teammate follows it on a clean machine without asking questions |
| Record the demo per [docs/09-demo.md](docs/09-demo.md) | Video ≤ 3 min, every claim shown on screen |
| Public GitHub repo (owner pushes; no pushes earlier) | Repo, README and video links all open in an incognito window |
| **Submit by 4:00 PM IST** | Confirmation received |

## Cut list (cut from the top when a phase slips by more than half a day)

1. Cross-project compare (it was only ever a stretch goal)
2. Creating change requests (we already refuse safely)
3. `V2Writer`. Fall back to refusing v2 environments with a clear message
4. MV weights. Document the gap
5. GitHub Action. Document the `diff` exit codes for CI instead

Never cut: the stale-plan check, verify-after-apply, backups, tests for the invariants.

## Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Admin endpoints reject `Api-Key` auth for some writes | Medium | Find out on Day 0 (docs/02-flagsmith-api.md); fall back to a user token |
| Environment document lacks segment overrides | Medium | ADR-004 fallback: per-feature reads |
| v2 versioning payload is fiddly | High | It's at position 3 on the cut list; capture a real dashboard request first |
| Docker is too heavy on the laptop | Low | Flagsmith Cloud free tier as backup for development; the demo still self-hosts |
| Another team builds #542 in the dashboard | Already happening | ADR-000: our angle is CLI, CI and reviewed plans. Say this in the video |

## How we'll know it works (success metrics)

| Metric | Target | How it's measured |
|---|---|---|
| Correct diff | 100% of planted drifts found, 0 false positives | `demo/seed.py` plants a known list; a test compares against it |
| Promote correctness | Re-diff after apply = 0 for planned features | Built into apply (ADR-010) |
| Safety | Stale plan and change-request environment both refused, with no writes | Live demo plus tests |
| Time saved | Clicks needed to promote the demo set by hand vs 3 commands | **Count the clicks for real** before claiming a number in the video |
