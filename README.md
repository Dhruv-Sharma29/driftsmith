# driftsmith

**Find drift between Flagsmith environments, then promote the flags you choose with a plan you can review.**

> Status: design phase. Nothing below runs yet. See [docs/PLAN.md](docs/PLAN.md).
> Built for *Toggle Wars* (WeMakeDevs × Flagsmith), Track 03: Build on Open Source Flagsmith.

```bash
driftsmith diff    staging production              # what differs? (exit 1 if drift)
driftsmith plan    staging production -o plan.json # freeze the changes to review
driftsmith apply   plan.json                       # apply exactly what was reviewed
```

## The problem

Most Flagsmith teams use at least three environments: dev, staging and production. A feature
gets tuned in staging (enabled state, value, multivariate weights, segment overrides), then
someone has to repeat every one of those settings by hand in production. Mistakes at this step
are easy to make and easy to miss.

- The dashboard's **Compare** page shows the differences, but you can't apply them from there.
- **Import/export** works on a whole environment at once, offers only `SKIP` or
  `OVERWRITE_DESTRUCTIVE`, and its mapper does not appear to carry segment overrides.
- **`flagsmith environment clone`** creates a *new* environment. It doesn't update an existing one.
- **Terraform** can do this, but only after the team moves all flag management into Terraform.

The request to "apply the state of one or more features from one environment to another" is
[Flagsmith/flagsmith#542](https://github.com/Flagsmith/flagsmith/issues/542), open since December 2021.

## What driftsmith does

| | |
|---|---|
| **diff** | Compares two environments in the same project: enabled state, value, multivariate weights, and segment overrides (including their priority order). Output as a table, Markdown, or JSON. |
| **plan** | Saves the changes you selected, plus a fingerprint of the target environment, to a JSON file you can review in a PR. |
| **apply** | Refuses if the target changed after the plan was made. Backs up the target, writes through the right API for the environment's versioning mode, then re-reads the target and confirms there is zero drift. |
| **CI** | A GitHub Action that runs `diff` on a schedule and writes a drift report to the job summary. An ignore file lists differences that are intended (for example, per-environment URLs). |

It works with a live self-hosted or cloud Flagsmith instance using an organisation API key. The
team doesn't have to change how it manages flags.

## How it uses Flagsmith

- **Reads:** one `GET /api/v1/environments/{api_key}/document/` call per environment.
- **Writes:** the admin API. Environments that use v2 feature versioning get a single new version per feature, which is atomic. Other environments are written state by state.
- **Safety:** environments that require change-request approvals are detected and refused, so the tool never bypasses an approval process.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md)

## Docs

| File | What's in it |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data model, the diff → plan → apply flow, safety invariants |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Design decisions and the reasoning behind them (ADRs) |
| [docs/API.md](docs/API.md) | Flagsmith endpoints we depend on, and how each one was verified |
| [docs/PLAN.md](docs/PLAN.md) | Day-by-day build plan until the Nov 29 deadline, the cut list, and risks |
| [docs/DEMO.md](docs/DEMO.md) | Demo scenario and shot list for the video |
| [tasks.md](tasks.md) | Task tracker |
| [AGENTS.md](AGENTS.md) | Rules for coding agents working in this repo |

## Quickstart (target: works by Nov 27)

```bash
pipx install driftsmith        # or: pip install -e .
export FLAGSMITH_API_URL=http://localhost:8000
export FLAGSMITH_API_KEY=...   # organisation API key
driftsmith diff staging production --project "Demo"
```

## License

BSD-3-Clause, matching Flagsmith.
