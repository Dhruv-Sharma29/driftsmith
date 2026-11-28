# 09 — Demo script

Target: **under 3 minutes**. Judges score the problem, what we built, and how Flagsmith fits in.
Every claim must be shown on screen.

## Seeded scenario (`demo/seed.py`)

Project **Shop** in a fresh org `Driftsmith Demo N` (one per `demo/seed.py` run, since self-hosted free allows 1 project per org), with environments `dev`, `staging`, `production`.
Staging has been tested and is ready to ship. Production has drifted:

| Feature | staging | production | Drift type |
|---|---|---|---|
| `new_checkout` | on | off | enabled |
| `checkout_button_text` | `"Pay now"` | `"Buy"` | value |
| `pricing_page` (MV) | A 50 / B 50 | A 90 / B 10 | variants |
| `free_shipping` | override for `vip_users` (on), priority 0 | no override | segment override added |
| `banner` | overrides `beta_testers` then `vip_users` | `vip_users` then `beta_testers` | override **reordered** (evaluated in the wrong order) |
| `api_base_url` | `staging.api…` | `api…` | intended difference → ignored by `.driftsmith.toml` |

Fixing all of this by hand in the dashboard took 27 clicks, 1 drag and 6 typed values
([04](04-evaluation.md)). Use that number in the video.

## Shot list

| Time | Show | Say (roughly) |
|---|---|---|
| 0:00–0:20 | Dashboard Compare page: differences shown, no apply button. Issue #542 open since 2021 | "You tested it in staging. Now you redo every flag in prod by hand. Flagsmith can show you the diff but can't apply it, and people have been asking since 2021." |
| 0:20–0:50 | `driftsmith diff staging production` table: 6 drifts, `api_base_url` listed as ignored | "One command finds every difference, including segment override order, which is easy to miss and changes who sees what." |
| 0:50–1:10 | `driftsmith plan -i …`: untick row 5 (`pricing_page` variants), press Enter, show the plan file | "A Flagsmith maintainer asked for checkboxes on #542. Pick exactly what ships. The plan is a file you can review, and apply writes exactly that." |
| 1:10–1:40 | **Edit production in the dashboard**, then `driftsmith apply plan.json` → `REFUSED: target changed since plan` | "If someone changes prod after you review, driftsmith won't overwrite their change." |
| 1:40–2:10 | Re-plan → apply → backup path → `VERIFIED: 0 drift`, and the dashboard now matches | "It doesn't trust a 200 OK. It reads prod back and checks." |
| 2:10–2:35 | GitHub Action run fails on drift, Markdown summary in the job | "In CI it runs on a schedule, so drift gets caught before a customer finds it." |
| 2:35–2:55 | README: install from the repo, the self-hosted docker compose | "Python standard library only, tested in CI against a real self-hosted Flagsmith." |

## Recording checklist

- [ ] Fresh `demo/seed.py` run just before recording
- [ ] Terminal font ≥ 18pt, dark theme, no API key on screen (`.env`, never inline)
- [ ] Hide browser bookmarks and notifications
- [ ] One full rehearsal run, timed
- [ ] Upload, then open the link in incognito
