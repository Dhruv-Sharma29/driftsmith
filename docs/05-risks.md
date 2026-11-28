# 05 — Risks and failure modes

There are two kinds of risk. **Product risks** mean the tool works but claims more than it
shows, or causes harm. **Delivery risks** mean it doesn't get submitted, or doesn't reproduce.
Risks that already happened are kept, along with what happened.

## Product risks

### R1 — Overselling *(high likelihood, fatal to credibility)*

The tempting pitch is "prevents production incidents". We have no incident data and no users.

**Mitigation:** claim only what [04](04-evaluation.md) shows. It finds every planted drift
kind, refuses stale and approval-gated writes, verifies by re-reading, and rolls back. The
"time saved" claim uses the measured click count in [04](04-evaluation.md), stated as a lower bound.

### R2 — Writing what nobody reviewed *(medium likelihood, high impact)*

Full-body writes can carry unplanned aspects, for example a staging-only URL, into production.

**Detection:** verification diffs **all** aspects of each planned feature against the merged
expectation, so an unplanned aspect that changed shows up as `MISMATCH`.
**Mitigation:** `writers.merge` takes only the planned aspects
(`test_v1_enabled_only_plan_keeps_targets_ignored_value`, `test_happy_path_verified_with_backup_and_audit`).

### R3 — Overwriting a concurrent human edit *(medium)*

Someone changes production between review and apply.

**Mitigation:** a target fingerprint covering the planned features only, checked before any
write or backup (`test_stale_plan_refused_before_any_write_or_backup`; live in
`evidence/live-run.txt` §2), and checked again after the confirmation prompt, which can stay
open for minutes (`test_target_changed_while_the_prompt_was_open_is_refused`). Flagsmith has no server-side compare-and-swap, so a few
milliseconds between the check and the first write can't be closed from outside. Verification
then reports any resulting mismatch. **Residual risk, documented.** The check itself was not
enough on a server that caches the environment document; see R11.

### R4 — Half-applied features on v1 *(low likelihood, medium impact)*

v1 writes a feature in several calls, so a network failure can leave it half done.

**Mitigation:** stop at the first failure and report applied / failed / not attempted per
feature. A backup is always taken first, and rollback goes through the same reviewed path. v2
environments are atomic per feature.

### R5 — Bypassing an approval process *(low, unacceptable)*

**Mitigation:** refuse when `minimum_change_request_approvals` is set on the environment *or*
the project (`test_change_request_environments_refused`, both cases).

### R6 — Flagsmith API changes *(medium over time)*

Version 2.295.2 is pinned in `demo/docker-compose.yml`. Only `model.py` knows the JSON shape,
so a format change breaks in one place, and the fixture tests catch it. Writers depend on the
verified quirks ([02](02-flagsmith-api.md)). A Flagsmith fix to Q1 would be harmless, since a
full PUT still works.

### R11 — Deciding on a cached copy of the target *(realised in review, high impact)*

Flagsmith may serve the environment document from a cache (02 Q10). Reproduced live with a 60 s
cache: the stale check passed on the cached copy and a colleague's edit was overwritten, the
backup held the old state, and verify reported MISMATCH after good writes, pointing at a rollback
that would have made things worse.

**Mitigation:** planned features are checked against uncached reads right before writing, and
verified against them wherever the document disagrees (ADR-011, I8; `evidence/live-run.txt` §6).
**Residual:** `diff` and `plan` can show state up to the cache age old; apply then refuses
instead of acting on it.

## Delivery risks

### R7 — Docker / Flagsmith too heavy to demo *(realised once)*

Docker Desktop stopped after a restart. `docker compose up` plus `bootstrap.py` and
`seed.py` rebuilt everything in under a minute.

### R8 — Self-hosted free plan allows 1 project per org *(realised)*

`MAX_PROJECTS_IN_FREE_PLAN = 1`. `seed.py` creates a fresh org per run instead of deleting
anything ([08](08-implementation-notes.md) §3).

### R9 — Late submission *(medium, fatal)*

Late entries are rejected. Internal deadline: Nov 29, 4 PM IST (PLAN.md).

### R10 — "Did the team understand the code?" *(rule 07)*

AI assistants are allowed, but submitters must explain what they submit. [07](07-learning-checklist.md)
lists what each member should be able to explain and the test that backs each point.

## Claim hygiene

- Say "verified" only for the re-read-and-diff result, never for a 200.
- Mention the scale limits and that Cloud and change-request environments weren't run live ([04](04-evaluation.md)).
- Credit what other tools do better (README § Compared with FlagLens).
- Write the Q1 finding as "we observed on 2.295.2", not "Flagsmith is broken".

## The question to have a real answer for

*"Why not just use the dashboard's Compare page, or Terraform?"*

Compare shows the difference but can't apply it, and it can't run in CI. Terraform can apply,
but only after a team moves all flag management into it, and `terraform plan` compares code
with an environment, not two environments with each other. driftsmith works on the live state a
team already has, needs one API key, and adds two things neither offers: a refusal when the
target changed after review, and proof by re-reading.
