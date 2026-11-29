---
name: driftsmith
description: Compare two Flagsmith environments and prepare a reviewed promotion plan with the driftsmith CLI. Use when asked whether staging and production flags differ, to explain flag drift, or to prepare promoting flags between Flagsmith environments. Never applies changes itself.
---

# driftsmith: find and promote Flagsmith flag drift, safely

driftsmith compares two environments of one Flagsmith project (enabled state, value,
multivariate weights, segment overrides and their order), writes a plan file a person
reviews, and applies it only after the person confirms. You prepare; a person applies.

## Setup

- `pipx install git+https://github.com/Dhruv-Sharma29/driftsmith` (Python 3.11+, no other dependencies).
- `FLAGSMITH_API_URL` and `FLAGSMITH_API_KEY` (an organisation API key) must be set, or be in `./.env`.
  Never print, echo or ask for the key in chat; if it is missing, tell the person to set it.

## What you may run

| Command | Writes to Flagsmith? | Use it to |
| --- | --- | --- |
| `driftsmith diff SRC TGT --project P` | No (read-only by type) | Show drift. Exit 0 = none, 1 = drift, 2 = error |
| `driftsmith diff SRC TGT --project P --format json` | No | Read the differences as data |
| `driftsmith plan SRC TGT --project P -o plan.json [--feature F]... [--aspects a,b]` | No | Write a plan file for review |

Intended differences live in `.driftsmith.toml` (`[[ignore]]` rules); `--show-ignored` lists them.

## What you must not run

- **Never run `driftsmith apply`, and never with `--yes`.** Tell the person the exact command
  (`driftsmith apply plan.json`) and let them run it: it shows the changes, asks them to type
  the target environment's name, then writes and verifies.
- Never edit `plan.json` by hand. To change what's in it, re-run `plan` with `--feature` / `--aspects`.

## How to report

1. Run `diff` and summarise it per feature in plain words ("production serves the old
   button text", "the VIP override is missing", "overrides are evaluated in the opposite order").
2. If the person wants to promote, run `plan` with only what they asked for and show its table.
3. Hand over: "Review plan.json, then run `driftsmith apply plan.json`."
4. Pass on `REFUSED:` messages as they are: they mean writing would be unsafe (the target
   changed after review, needs change-request approvals, or Flagsmith served a stale cached
   document). Don't work around them.
