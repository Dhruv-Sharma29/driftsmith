# driftsmith: documentation

A CLI and GitHub Action that finds drift between Flagsmith environments and promotes chosen
flags through a reviewed plan. Afterwards it re-reads the target to prove the write took effect.
Built and verified against self-hosted Flagsmith 2.295.2 for Toggle Wars, Track 03.

These docs are the plan and the design record. Read them in order the first time; after that,
use them as reference. To run things, start with [start.md](../start.md).

## Reading order

| # | Doc | What it settles |
| --- | --- | --- |
| 00 | [Charter](00-charter.md) | The problem, scope and non-goals, success criteria mapped to tests and evidence |
| 01 | [Architecture](01-architecture.md) | Pure core and I/O shell, data model, diff → plan → apply, writers, the 8 safety rules |
| 02 | [Flagsmith API](02-flagsmith-api.md) | Every endpoint used, verified live, and the 11 quirks that shaped the design |
| 03 | [Decisions](03-decisions.md) | ADR-000 to ADR-011: what was chosen, why, what would change it |
| 04 | [Evaluation](04-evaluation.md) | What was tested and how, live and CI results, what the results do not show |
| 05 | [Risks](05-risks.md) | Product and delivery risks, claim hygiene, the question to have an answer for |
| 06 | [Roadmap](06-roadmap.md) | Phase status with evidence, definition of done item by item, what's next |
| 07 | [Learning checklist](07-learning-checklist.md) | What each team member must be able to explain (rule 07), mapped to code and tests |
| 08 | [Implementation notes](08-implementation-notes.md) | Where the build departed from the plan, and why |
| 09 | [Demo script](09-demo.md) | Seeded scenario and shot list for the video |

Plan and progress: [PLAN.md](../PLAN.md) · Tasks: [tasks.md](tasks.md) ·
Live evidence: [evidence/live-run.txt](evidence/live-run.txt)

## The one-paragraph version

Teams tune a flag in staging, including its value, multivariate weights and segment overrides
in a specific evaluation order. Then they repeat each of those settings by hand in production,
where mistakes are easy and hard to see. Flagsmith's dashboard can *show* the differences but
can't *apply* them; the request has been open since 2021 as
[#542](https://github.com/Flagsmith/flagsmith/issues/542).

driftsmith compares two environments through the same document SDKs use for local evaluation.
It freezes the chosen changes into a plan file with a fingerprint of the target. It refuses
to apply that plan if the target changed after review. It writes through whichever API the
environment's versioning mode needs, and reports success only after reading the target back.

Building it against a live instance showed that a `200 OK` is not proof. Flagsmith's `PATCH`
silently drops multivariate weights ([02](02-flagsmith-api.md) Q1), and that one finding is
why every apply ends with verification.

## Status

Every task but the submission is done ([tasks.md](tasks.md)).
- The unit tests pass on Python 3.11–3.13; none touch the network.
- CI starts self-hosted Flagsmith inside the runner, runs the action and `apply` against it, then
  replays [evidence/live-run.txt](evidence/live-run.txt) and checks every result.
- That evidence covers diff, stale refusal, verified apply, rollback, the v2 write path, and a
  server that caches the environment document.

Still open: the submission (due Nov 29, 8 PM IST). The [demo video](https://youtu.be/whrYX1nAGUg) is up and the repo is public.
See [06-roadmap.md](06-roadmap.md).

## Conventions used in these docs

- **MUST / SHOULD / MAY** carry weight. MUST items are acceptance criteria.
- Anything marked **[verify]** has not been confirmed against a running instance or primary
  source. Confirm it before relying on it.
- Every claim about behaviour cites where it is shown: a test name, `evidence/live-run.txt`,
  a fixture in `tests/fixtures/`, or a CI run.
- "Verified" means the target was re-read after writing and showed zero drift on the planned
  features. It never means "the API returned 200".
