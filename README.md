# driftsmith

[![ci](https://github.com/Dhruv-Sharma29/driftsmith/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhruv-Sharma29/driftsmith/actions/workflows/ci.yml)

**Find drift between Flagsmith environments, then promote the flags you choose with a plan you can review. driftsmith reads production back afterwards to prove the change took effect.**

Built for *Toggle Wars* (WeMakeDevs × Flagsmith), **Track 03: Build on Open Source Flagsmith**.
Developed and verified against **self-hosted Flagsmith 2.295.2**.

```console
$ driftsmith diff staging production --project Shop
feature               aspect                         change     target now                   source has
--------------------  -----------------------------  ---------  ---------------------------  ---------------------------
banner                segment_overrides              reordered  vip_users > beta_testers     beta_testers > vip_users
checkout_button_text  value                          changed    "Buy"                        "Pay now"
free_shipping         segment_overrides [vip_users]  added      -                            vip_users: on, "free"
new_checkout          enabled                        changed    off                          on
pricing_page          variants                       changed    variant_a=90% variant_b=10%  variant_a=50% variant_b=50%

5 differences (1 ignored)

$ driftsmith plan -i staging production --project Shop -o plan.json   # tick what to promote
  1 [x] banner                segment_overrides  order vip_users > beta_testers -> beta_testers > vip_users
  2 [ ] checkout_button_text  value              "Buy" -> "Pay now"
  3 [x] free_shipping         segment_overrides  added vip_users
  ...
$ driftsmith apply plan.json
backup: .driftsmith/backups/production-2026-11-26T144919Z.json
  applied        banner  (segment_overrides)
  ...
VERIFIED: production now matches the plan (0 drift on planned features)
```

**Proof it works.** 96 tests, no network. Every push runs [CI](.github/workflows/ci.yml),
which starts self-hosted Flagsmith in the runner, finds the seeded drift, promotes it, and
checks it's gone. [`docs/evidence/live-run.txt`](docs/evidence/live-run.txt) records the full
story on a live instance: a stale plan refused, a verified apply, a rollback, and the v2 path.
Regenerate it with `bash demo/evidence.sh`.

## The problem

A feature gets tuned in staging: its enabled state, value, multivariate weights, and segment
overrides along with their **evaluation order**. Then someone has to repeat every one of those
settings by hand in production. Flagsmith can show the differences, but it can't apply them:

| Existing option | What it can't do |
|---|---|
| Dashboard **Compare** page | Shows diffs only; nothing to apply |
| Feature **import/export** | Whole environment at once, only `SKIP` or `OVERWRITE_DESTRUCTIVE`, no segment overrides |
| `flagsmith environment clone` | Creates a *new* environment; can't update an existing one |
| Terraform provider | Requires moving all flag management into Terraform first |

The request has been open since 2021:
[Flagsmith/flagsmith#542](https://github.com/Flagsmith/flagsmith/issues/542), *"apply the state
of one or more features from 1 environment to another."*

### Compared with FlagLens

[FlagLens](https://github.com/mrjack-star/FlagLens) is another drift tool for self-hosted
Flagsmith. They solve different halves of the problem. This comparison is based on the
FlagLens README as of 2026-11-26:

| | FlagLens | driftsmith |
|---|---|---|
| Compares enabled state and value | ✓ | ✓ |
| Flags that exist in only one environment | ✓ | ✓ (reported; not promotable, because features are project-level) |
| Multivariate weights | — | ✓ |
| Segment overrides | — | ✓ added, removed, changed, and **evaluation order** |
| Intended differences | — | `.driftsmith.toml` ignore rules |
| Fixes the drift | — (read-only by design) | reviewed plan → apply → re-read and verify, with backup and rollback |
| Choose what to promote, per aspect | — | `plan -i` checkbox list (as suggested on #542) |
| Runs in CI | — | GitHub Action, exit codes, Markdown job summary |
| Live dashboard with change history | ✓ refreshes every 30 s and records changes | — (CLI; the Flagsmith dashboard has a Compare page) |
| Credentials needed | Public client-side SDK keys only | Organisation API key (reads the full environment document, and writes) |

Pick FlagLens to *watch* two environments with the lowest possible privilege. Pick driftsmith
to *fix* drift safely, including the overrides and weights that decide who sees what.

## What it does

| Command | |
|---|---|
| `diff SRC TGT` | Compares enabled state, value, multivariate weights and segment overrides, including their order, compared by rank. Output is a table, Markdown or JSON. Exits `1` on drift, so it works in CI. |
| `plan SRC TGT -o plan.json` | Saves the selected changes plus a SHA-256 **fingerprint** of the target to a JSON file you can review. `--feature X` limits the plan; `--aspects` narrows it to specific aspects. |
| `plan -i SRC TGT` | **Pick what to promote** from a checkbox list: one row per feature and aspect (enabled, value, multivariate weights, segment overrides), as a Flagsmith maintainer suggested on #542. Toggle rows by number and press Enter. Only what you keep goes into the plan. |
| `apply plan.json` | Refuses if the target changed after the plan was made. Refuses environments that require change requests. Asks you to type the environment name to confirm. Backs up the target, writes **only the planned aspects**, then re-reads the target and confirms zero drift before it reports `VERIFIED`. Every run is appended to `.driftsmith/audit.jsonl`. |
| `plan --from-snapshot BACKUP TGT` | Rollback: builds a plan from a backup, then goes through the same review, apply and verify steps. |
| GitHub Action | A read-only drift check that writes a Markdown report to the job summary. [Example workflow](docs/examples/drift-check.yml) |

Intended differences, such as per-environment URLs, go in `.driftsmith.toml`:

```toml
[[ignore]]
feature = "api_base_url"
aspects = ["value"]   # still reports it if the flag is turned off in one environment
```

## Install

Requires Python 3.11+. It has no runtime dependencies.

```bash
pipx install git+https://github.com/Dhruv-Sharma29/driftsmith
export FLAGSMITH_API_URL=http://localhost:8000      # self-hosted, or https://api.flagsmith.com
export FLAGSMITH_API_KEY=...                        # organisation API key (or put both in ./.env)
driftsmith diff staging production --project "My Project"
```

## Try the full demo on self-hosted Flagsmith (about 3 minutes)

```bash
git clone https://github.com/Dhruv-Sharma29/driftsmith && cd driftsmith
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
docker compose -p driftsmith -f demo/docker-compose.yml up -d   # Flagsmith 2.295.2 + Postgres
python demo/bootstrap.py     # local admin, org, API key -> .env (gitignored)
python demo/seed.py          # project "Shop" with planted drift between staging and production
.venv/bin/driftsmith diff staging production --project Shop --config demo/.driftsmith.toml
```

CI does the same thing on every push: [`.github/workflows/ci.yml`](.github/workflows/ci.yml)
starts self-hosted Flagsmith inside the runner, seeds the drift, runs the action and expects
drift, promotes, then runs the action again and expects none.

## How it uses Flagsmith

- **Reads:** one `GET /api/v1/environments/{key}/document/` call per environment. This is the
  same document SDKs use for local evaluation, so the diff reflects what clients actually see.
- **Writes, picked per environment:**
  - **v2 feature versioning:** one published version per feature, atomic.
  - **Unversioned environments:** full-body feature-state writes plus the segment-override endpoints.
- **Respects approvals:** environments that require change requests are refused, never bypassed.

Every endpoint and payload was verified against a live instance; see [docs/02-flagsmith-api.md](docs/02-flagsmith-api.md).
That work turned up quirks that shaped the design, including:

- `PATCH` on a feature state **returns 200 but silently drops multivariate weights**. This is
  why `apply` never trusts a write response and always re-reads to verify.
- Segment override `priority` numbers aren't normalized: the same order can be stored as
  `0,1` or `1,2`. The diff compares rank so it doesn't report false drift.

## Safety model

| Rule | How |
|---|---|
| `diff` and `plan` can't write | The client is read-only by type |
| A stale plan is refused | Target fingerprint is checked before any write |
| Approvals are never bypassed | Change-request environments are refused |
| Only planned aspects are written | Merged onto the target's current state, so an ignored value never leaks to production |
| A backup is taken before the first write | `.driftsmith/backups/` |
| Success means verified | Target is re-read; anything left over is reported as `MISMATCH` (exit 1) |
| Keys never leak | API key is never written to plans, backups, audit log or error messages |

Each rule has a test in [`tests/test_apply.py`](tests/test_apply.py) and
[`tests/test_writers.py`](tests/test_writers.py).

## Limitations

- Compares environments **within one project**. Cross-project comparison is not built.
- Identity overrides are out of scope, because they belong to individual users.
- Multivariate weights on individual segment overrides are not compared yet.
- On unversioned environments a feature is written in several calls, so it isn't atomic.
  A partial failure is reported per feature, with the backup path to roll back from.

## Docs

**[start.md](start.md)** to run it · **[docs/](docs/README.md)** for the design record (charter, architecture, verified API notes, decisions, evaluation, risks, roadmap) · [live evidence](docs/evidence/live-run.txt)

## License

BSD-3-Clause, the same license as Flagsmith.
