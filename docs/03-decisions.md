# 03 — Decisions (ADRs)

Short records of each design choice: what we picked, why, and what would make us change it.

---

## ADR-000: Positioning. CLI and CI tool, not a core Flagsmith change

**Context.** Issue #542 has been open since 2021. On 2026-11-10 another hackathon participant
offered to build it *inside the Flagsmith dashboard* and shared Figma mockups. A maintainer
replied that it needs UX research and mockup review before any implementation.

**Decision.** Build an external tool that works against any existing Flagsmith instance today,
with no core change and no upstream review cycle. It complements a future dashboard feature;
it doesn't compete with one. CI drift checks and reviewed plans are things a dashboard button
can't offer.

**Judging fit (Track 03).** Self-hosted Flagsmith ✓ · developer tool ✓ · easy to reuse
(pipx install, GitHub Action) ✓.

---

## ADR-001: Python, standard library only at runtime

**Decision.** Python 3.11+. `urllib.request` for HTTP, `argparse` for the CLI, `tomllib` for
config, `dataclasses` for the model. pytest is the only dev dependency.

**Why.** The team already works in Python. With zero runtime dependencies, `pipx install`
can't break on a version conflict, and the code is fast to audit.

**Rejected.** Go, to match the official Flagsmith CLI: a better long-term fit, but unfamiliar
in a 4-day window. `httpx`/`click`: nice to have, not needed.

**Revisit if** we need async fan-out across many projects.

---

## ADR-002: Functional core, imperative shell

**Decision.** `model`, `diff`, `plan`, `render` and `config` are pure functions over frozen
dataclasses. Only `client`, `writers` and `cli` do I/O.

**Why.** The bugs that matter here are wrong decisions: a missed difference, or writing a field
that shouldn't change. Pure functions let us test those on captured JSON fixtures with no
server: *rules decide, the executor acts*.

---

## ADR-003: Plan/apply with a target fingerprint (optimistic concurrency)

**Decision.** `apply` only accepts a plan file. The plan stores the desired state and a SHA-256
of the target's planned features as they were when the plan was made. If the target has
changed since, apply refuses.

**Why.** Between review and apply, someone can edit production in the dashboard. Applying
anyway would silently overwrite their change. Terraform's plan/apply model is familiar, and
the stale-plan refusal makes a strong demo moment.

**Trade-off.** A busy environment can make plans go stale often. That's acceptable, because
the fingerprint only covers the planned features.

---

## ADR-004: Read through the environment document endpoint

**Decision.** Build each snapshot from
`GET /api/v1/environments/{api_key}/document/` (admin auth). Only versioning and
change-request flags come from the environment detail endpoint.

**Why.** It's one request per environment instead of N features × M segment-override calls,
and it's the same document SDKs use for local evaluation, so it reflects what clients actually
see. Verified in `api/environments/views.py` (`get_document`) and used by
`flagsmith environment document`.

**Verified 2026-11-26.** Segment overrides are in `project.segments[].feature_states` with
`feature_segment.priority`. The document has no feature-segment ids, so only the v1 writer
does an extra lookup, at apply time.

**Amended 2026-11-28 (ADR-011).** The document may be a cached copy (Q10). `diff` and `plan`
still read it; `apply` no longer relies on it alone.

---

## ADR-005: Strategy pattern for writers, exactly two implementations

**Decision.** `V1Writer` and `V2Writer` expose the same `apply(...)` method, and
`pick_writer()` chooses between them with an `if` on `use_v2_feature_versioning`.

**Why.** Flagsmith really does have two incompatible write models
(`api/features/versioning/`). Two implementations justify the interface. A registry, plugin
system or abstract base class does not, so we have none of those.

---

## ADR-006: Refuse environments that require change requests

**Decision.** If the target's `minimum_change_request_approvals` is set, apply exits with an
explanation and writes nothing.

**Why.** Writing around an approval process would be a security bug, not a feature. Creating
change requests depends on the optional `workflows_logic` package
(`WORKFLOWS_LOGIC_INSTALLED` in settings), which we can't count on for open-source
self-hosted installs.

**Revisit if** we finish early and the local instance supports change requests: open one
instead of refusing.

---

## ADR-007: Identity overrides are out of scope

They belong to individual users in one environment. A user in staging is not the same user in
production, so promoting their override makes no sense.

---

## ADR-008: No web UI

The dashboard already has `CompareEnvironments`. Building another diff viewer would cost a day
and add nothing new. Output formats are terminal table, Markdown (PR comments, CI job summary)
and JSON (scripts).

---

## ADR-009: Ignore rules in TOML

**Decision.** `.driftsmith.toml`, with feature globs plus an optional list of aspects.

**Why.** Some differences between environments are intended. A drift check that always fails
gets ignored. TOML because `tomllib` is in the stdlib and YAML would need PyYAML.

---

## ADR-010: Verification is part of apply, not an optional extra

**Decision.** Apply reports `VERIFIED` only after re-reading the target and finding zero
drift on the planned aspects. Otherwise it reports `MISMATCH` with the remaining diff, and
exits 1.

**Why.** A `200 OK` from the API doesn't prove the flag ended up in the state we intended.
Verifying by re-reading is the only honest success signal.

---

## ADR-011: Apply's safety reads bypass the document cache

**Context.** Flagsmith can serve the environment document from a cache
(`CACHE_ENVIRONMENT_DOCUMENT_SECONDS`, `CACHE_ENVIRONMENT_DOCUMENT_MODE=PERSISTENT`), and in
the default mode writes don't clear it (02 Q10). Reproduced live: the stale-plan check passed
on the cached copy and a colleague's edit was overwritten, the backup held the old state, and
verify reported MISMATCH after writes that had all landed.

**Decision.** Right before writing (after the confirmation), `apply` reads each planned
feature from `/features/featurestates/?environment=&feature=` (plus `/features/feature-segments/…`
when it has overrides), which read the database, and builds the same `FlagState`
(`model.flag_from_states`). The document must equal those reads, or apply refuses and writes
nothing. Verification reads the document first and, for any feature where it disagrees with the
plan, the uncached endpoints; if only the document lags, apply says so.

**Trade-off.** One or two extra GETs per planned feature. A first version checked before and
after the prompt and verified everything this way: four times the requests, minutes at 300
features. Before the prompt only the document is read, so on a caching server you may confirm a
preview that is out of date; you are still refused before anything is written. A second apply
inside the cache window is refused until the cache refreshes. Both beat a silent overwrite. `diff` and `plan` keep the single document read (one request per environment); a
plan made from a stale copy is caught at apply.

**Revisit if** Flagsmith offers a cache-bypassing document read for admin clients.
