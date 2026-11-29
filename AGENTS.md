# AGENTS.md

Rules for any coding agent (Claude Code, Cursor, etc.) working in this repo. Read
[docs/01-architecture.md](docs/01-architecture.md) before changing code.

## Non-negotiables

1. **No runtime dependencies.** Stdlib only (`urllib`, `argparse`, `tomllib`, `dataclasses`,
   `json`, `hashlib`). pytest is the only dev dependency. Ask before adding anything.
2. **Pure core stays pure.** `model.py`, `diff.py`, `plan.py`, `render.py` and `config.py` must
   not import `client`, do network calls, or read env vars.
3. **Only `writers.py` sends non-GET requests**, and only from `apply`.
4. **Never weaken a safety invariant** (01-architecture §5: stale-plan check, change-request
   refusal, backup, verify, the uncached cross-check, no keys in output). If one blocks you,
   stop and ask.
5. **Never code against an unverified API payload.** If [docs/02-flagsmith-api.md](docs/02-flagsmith-api.md) marks it ❓,
   verify it against the local instance and update docs/02-flagsmith-api.md first.
6. **Secrets.** The API key comes only from `FLAGSMITH_API_KEY` or `.env`. Never write it to a
   plan, backup, audit log, fixture, test or commit. Scrub captured fixtures of keys.

## Working

- Python 3.11+. Run tests with `pytest -q`. All must pass before a task is marked `done` in
  [docs/tasks.md](docs/tasks.md).
- Every new branch in diff or writer logic gets a test. Writer tests use a fake transport;
  never hit the network from tests.
- Keep the shortest working diff. No abstractions with one implementation, no config for
  values that never change.
- Fixtures in `tests/fixtures/` are real captured documents. Don't hand-edit them to make a
  test pass.

## Git

- Commit only at real checkpoints (a task from tasks.md done, tests green). No "wip" commits.
- **Never push, create the GitHub repo, tag, or open a PR unless the owner asks in that same
  message.**
- No AI attribution lines in commits.

## Exit codes (keep stable; CI depends on them)

`0` ok / no drift · `1` drift found, or apply refused / mismatch · `2` usage or API error
