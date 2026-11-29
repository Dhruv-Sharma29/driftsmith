# 07 — Learning checklist

Rule 07: *"AI coding assistants are allowed. You have to understand the code you submit and
be able to explain it."* Every team member should be able to answer each "done when" without
reading the code first. Tests named here are the fastest way to check yourself.

## Flagsmith's model

| Skill | Why | Done when |
| --- | --- | --- |
| Features and segments are project-level; *states* are per environment | Why diff is a key lookup and why features can't be "promoted into existence" | You can say why `plan.build` skips `missing_in_target` |
| Segment overrides: first match by priority wins | Why order is a drift aspect at all | You can explain the `banner` row in `evidence/live-run.txt` §1 |
| The environment document | One read per environment, the same view SDKs evaluate | You can point to where overrides live (`project.segments[].feature_states`) |
| v1 vs v2 feature versioning | Two incompatible write models | You can say what one v2 version contains and why it's atomic |

## The pure core

| Skill | Why | Done when |
| --- | --- | --- |
| Functional core, imperative shell | The risky decisions are testable without a server | You can name which modules may do I/O (`client`, `writers`, `cli`) |
| Rank vs raw priority | Q5 would make every environment look drifted | `test_same_order_different_priority_numbers_is_not_drift` explained |
| Strict value types (`1` is not `true`) | Flag values are typed; Python's `1 == True` lies | `test_value_type_difference_is_drift` explained |
| Ignore rules scoped to aspects | Intended differences without hiding real ones | `test_aspect_scoped_rule_still_reports_other_aspects` explained |

## Safety

| Skill | Why | Done when |
| --- | --- | --- |
| Optimistic concurrency with a fingerprint | No server-side compare-and-swap exists | You can say what the hash covers (planned features only) and why |
| Merge planned aspects onto the current target | Full-body writes would leak unplanned values | `test_v1_enabled_only_plan_keeps_targets_ignored_value` explained |
| Verify by re-reading | A 200 isn't proof (Q1) | You can describe Q1 and how `MISMATCH` would catch it |
| Don't decide on a cached copy | The document can be cached (Q10) | You can say which two endpoints apply cross-checks, and why a second apply within the cache window is refused (`test_cached_document_cannot_hide_a_concurrent_edit`) |
| Confirm the real target | The prompt is a guard only if it names the real environment | `test_plan_naming_another_environment_is_refused` explained |
| Fail closed on approvals | Never bypass a team's process | You can say which two fields trigger the refusal |
| Secrets stay in one header | Plans and logs get shared | `test_outputs_never_contain_the_api_key` explained |

## Delivery

| Skill | Why | Done when |
| --- | --- | --- |
| Composite GitHub Action, inputs passed via `env` | Prevents shell injection from inputs | You can say why `action.yml` never interpolates `${{ inputs.* }}` into the script |
| Docker Compose inside a GitHub runner | The e2e job proves self-hosted support | You can walk through `.github/workflows/ci.yml` job `e2e-self-hosted` |
| Verifying an API before coding against it | Found 11 quirks, 4 of which would have been silent bugs | You can tell the Q1 and Q10 stories in 30 seconds each |
