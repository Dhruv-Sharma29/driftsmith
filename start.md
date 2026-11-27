# Start here

How to install driftsmith, run the tests, watch it work against self-hosted Flagsmith, and
reproduce every result in [docs/04-evaluation.md](docs/04-evaluation.md). For the why, read
[docs/README.md](docs/README.md).

Needs Python 3.11+ and Docker. driftsmith itself has no runtime dependencies. Check with
`python3 --version`: macOS's built-in Python is 3.9, so use e.g. `python3.12 -m venv .venv`.

## 1. Install

```bash
git clone https://github.com/Dhruv-Sharma29/driftsmith && cd driftsmith
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## 2. Run the tests

```bash
.venv/bin/pytest -q          # 102 tests, no network, < 1 s
```

## 3. See it work on self-hosted Flagsmith

```bash
docker compose -p driftsmith -f demo/docker-compose.yml up -d   # Flagsmith 2.295.2 + Postgres
python3 demo/bootstrap.py    # local admin, org, API key -> .env (gitignored)
python3 demo/seed.py         # fresh org + project "Shop" with planted drift
.venv/bin/driftsmith diff staging production --project Shop --config demo/.driftsmith.toml
```

The dashboard is at http://localhost:8000. Sign in with `DEMO_ADMIN_EMAIL` and
`DEMO_ADMIN_PASSWORD` from `.env`, then choose org *Driftsmith Demo N*.

Then promote and check:

```bash
.venv/bin/driftsmith plan staging production --project Shop --config demo/.driftsmith.toml -o plan.json
.venv/bin/driftsmith apply plan.json        # type "production" to confirm
.venv/bin/driftsmith diff staging production --project Shop --config demo/.driftsmith.toml
```

## 4. Reproduce the results

```bash
bash demo/evidence.sh        # rewrites docs/evidence/live-run.txt
```

It seeds fresh orgs, so it never touches earlier data. In one run it covers the diff, the
stale-plan refusal, a verified apply, a rollback, and the v2 path.

## 5. Read the output

| You see | Meaning |
| --- | --- |
| `6 differences (1 ignored)`, exit 1 | Drift found; ignored rows are hidden unless `--show-ignored` |
| `REFUSED: … changed since this plan was made` | Someone edited the target after `plan`; nothing was written. Re-plan and review |
| `REFUSED: … requires change-request approvals` | The environment or project needs approvals; driftsmith won't bypass them |
| `VERIFIED` | The target was re-read and matches the plan on every planned feature |
| `MISMATCH` / `FAILED` | Something didn't take effect or a call failed; the output prints the rollback command with the backup path |

Exit codes: `0` ok / no drift · `1` drift, refused or mismatch · `2` usage or API error.
State lives in `.driftsmith/`: `backups/` holds one file per apply, and `audit.jsonl` gets
one line per apply.

## 6. Use it on your own Flagsmith

```bash
export FLAGSMITH_API_URL=https://flagsmith.example.com   # or https://api.flagsmith.com
export FLAGSMITH_API_KEY=...                            # organisation API key
driftsmith diff staging production --project "Your Project"
```

For CI, copy [docs/examples/drift-check.yml](docs/examples/drift-check.yml).

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `cannot reach http://localhost:8000` | `docker compose -p driftsmith -f demo/docker-compose.yml ps`; Docker Desktop may have stopped |
| `pip install -e`: `setup.py ... not found` | `.venv` was made with Python older than 3.11 (macOS's built-in 3.9). `rm -rf .venv`, recreate it with `python3.12 -m venv .venv` |
| `apply`: `refusing to apply without a terminal` | Run it in a terminal to type the confirmation, or pass `--yes` in scripts and CI |
| `bootstrap.py`: `.env exists` | It's already bootstrapped; just run `seed.py` |
| `project 'Shop' not found` | `.env` points at an org without it. Run `seed.py`, which repoints `.env` |
| `HTTP 403` creating projects | The self-hosted free plan allows 1 project per org; `seed.py` already handles this |

## 8. Regenerate the README images

```bash
bash demo/screenshots.sh     # real output from the live instance -> docs/img/*.svg (needs `expect`)
```
