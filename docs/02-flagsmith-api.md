# 02 — Flagsmith API surface

Every endpoint driftsmith depends on. **All rows were verified on 2026-11-26 against a local
self-hosted instance** (`demo/docker-compose.yml`, image `flagsmith/flagsmith:2.295.2`), using
an organisation (master) API key. Captured responses are in `tests/fixtures/`.

Legend: ✅ verified live · ⚠️ verified, with a quirk the code must handle

## Auth

| Item | Status | Notes |
|---|---|---|
| `Authorization: Api-Key <org master API key>` | ✅ | Works for every read and write below |

## Reads

| Purpose | Method + path | Status | Notes / fixture |
|---|---|---|---|
| List projects | `GET /api/v1/projects/` | ✅ | Plain list. Also has a project-level `minimum_change_request_approvals` |
| List environments | `GET /api/v1/environments/?project={id}` | ✅ | Paginated `{results: [...]}`; each item has `id`, `name`, `api_key`, `use_v2_feature_versioning`, `minimum_change_request_approvals` · `environments.json` |
| Environment detail | `GET /api/v1/environments/{api_key}/` | ✅ | Same fields as the list |
| **Environment document** | `GET /api/v1/environments/{api_key}/document/` | ⚠️ | `doc_*.json`. See [Document shape](#document-shape) |
| Feature segments (override IDs) | `GET /api/v1/features/feature-segments/?environment={env_id}&feature={feature_id}` | ✅ | `{id, segment, priority, segment_name}` · `api/feature_segments_staging_f1.json`. On v2 environments only the live version's rows (✅ 2026-11-28) |
| Feature states including overrides | `GET /api/v1/features/featurestates/?environment={env_id}&feature={feature_id}` | ⚠️ | Returns the default, the override states (`feature_segment` = feature-segment ID) **and identity overrides** (`identity` set, `feature_segment` null). Values are **TYPED**; MV rows carry `multivariate_feature_option` as a bare id. Reads the database, not the document cache. On v2 environments only the live version's states (✅ 2026-11-28 · `api/live_reads_v1_staging.json`, `api/live_reads_v2_production.json`) |
| Versions (v2) | `GET /api/v1/environments/{env_id}/features/{feature_id}/versions/` | ✅ | Numeric env id |

### Document shape

```text
id, name, api_key
feature_states[]                      # environment defaults
  feature {id, name, type}
  enabled, feature_state_value        # RAW value: str | int | bool | null
  django_id                           # = feature state id, used for v1 writes
  multivariate_feature_state_values[]
    multivariate_feature_option {id, value}, percentage_allocation
project.segments[]                    # segment overrides live HERE
  id, name
  feature_states[]
    feature {id, name}, enabled, feature_state_value, django_id
    feature_segment {priority}        # priority only, no feature-segment id
```

## Writes, v1 (`use_v2_feature_versioning = false`)

| Purpose | Method + path + body | Status |
|---|---|---|
| Environment default: enabled, value, MV weights | `PUT /api/v1/environments/{api_key}/featurestates/{fs_id}/` `{feature, environment, enabled, feature_state_value: <RAW>, multivariate_feature_state_values: [{id, multivariate_feature_option, percentage_allocation}]}` | ⚠️ |
| Create override | `POST /api/v1/environments/{api_key}/features/{feature_id}/create-segment-override/` `{feature_segment: {segment, priority}, enabled, feature_state_value: <TYPED>}` | ✅ |
| Create override with its own MV weights | same, plus `multivariate_feature_state_values: [{multivariate_feature_option, percentage_allocation}]` (no `id`) | ✅ 2026-11-27 |
| Update override enabled/value | `PUT /api/v1/features/featurestates/{override_fs_id}/` `{feature, environment, feature_segment: <fs-seg id>, enabled, feature_state_value: <TYPED>}` | ⚠️ |
| Update override MV weights | same `PUT`, plus `multivariate_feature_state_values` with or without row `id`s (rows are matched by option). Leaving the key out keeps the weights | ✅ 2026-11-27 |
| Reorder overrides | `POST /api/v1/features/feature-segments/update-priorities/` `[{id, priority}, ...]` | ✅ |
| Delete override | `DELETE /api/v1/features/feature-segments/{feature_segment_id}/` → 204 | ✅ |

## Writes, v2 (`use_v2_feature_versioning = true`)

One request per feature, published atomically:

```http
POST /api/v1/environments/{env_id}/features/{feature_id}/versions/
{
  "publish_immediately": true,
  "feature_states_to_update": [
    {"feature_segment": null, "enabled": true, "feature_state_value": <TYPED>,
     "multivariate_feature_state_values": [{"multivariate_feature_option": 1, "percentage_allocation": 90}]},
    {"feature_segment": {"segment": 1, "priority": 0}, "enabled": false, "feature_state_value": <TYPED>}
  ],
  "feature_states_to_create": [
    {"feature_segment": {"segment": 2, "priority": 1}, "enabled": true, "feature_state_value": <TYPED>}
  ],
  "segment_ids_to_delete_overrides": [3]
}
```

| Item | Status |
|---|---|
| Environment default update (enabled, value) | ✅ |
| MV weights inside `feature_states_to_update` (no `id` needed) | ✅ |
| Create, update and delete overrides in the same version | ✅ |
| Override MV weights inside `feature_states_to_create` / `_update` (no `id`); key left out keeps them, `[]` removes the rows | ✅ 2026-11-27 |
| `segment_ids_to_delete_overrides` takes **segment** ids (not feature-segment ids) | ✅ |
| Switch environment to v2: `POST /api/v1/environments/{api_key}/enable-v2-versioning/` → 202, done in ~4 s | ✅ |

## Value encoding

| Where | Format |
|---|---|
| Document reads, v1 environment-default PUT | RAW: `"Pay now"`, `42`, `true` (types round-trip correctly) |
| Override create/update, all v2 payloads | TYPED: `{"type":"unicode","string_value":…}` · `{"type":"int","integer_value":…}` · `{"type":"bool","boolean_value":…}` |

Typed objects sent to the v1 environment-default PUT are **rejected with 400**.

## Quirks found (each one is handled in code and covered by a test)

| # | Quirk | Consequence for driftsmith |
|---|---|---|
| Q1 | `PATCH …/featurestates/{id}/` with `multivariate_feature_state_values` returns **200 and silently ignores the weights** | Use full-body `PUT`. This is also why apply re-reads and verifies (ADR-010) |
| Q2 | Write responses are truncated: `PATCH` returned only `{feature, enabled}` | Never trust a write response; always re-read |
| Q3 | `PATCH /features/featurestates/{id}/` without `environment` → **500** (`KeyError` in the validator) | Always send the full body |
| Q4 | `GET /environments/{key}/featurestates/` leaves out override states | Use `/features/featurestates/?environment=&feature=` |
| Q5 | Override `priority` numbers aren't normalized. After deletes and re-adds, the same order can be stored as `0,1` or `1,2` | Diff compares override **rank**, not the raw priority |
| Q6 | The document has no feature-segment id | v1 writer looks ids up via `feature-segments/?environment=&feature=` |
| Q7 | Earlier writes can leave a stale typed field behind (e.g. `integer_value: 42` on a unicode state) | Read values only through the document, which resolves the active type |
| Q8 | v1 can't delete an override's MV weight rows: `PUT` with `[]` sets each row to 0%. v2 `[]` deletes them | A 0% option is never served, so the model drops 0% rows and both read as "no weights". Writers send 0% for options the plan doesn't have, so a partial list can't leave an old weight behind (`tests/fixtures/doc_mv_v1.json`) |
| Q9 | On open-source installs, `PATCH /environments/{key}/` with `minimum_change_request_approvals: 1` returns **200 and keeps `null`** (2026-11-28) | The change-request refusal can't be exercised on a local instance; it is unit-tested (ADR-006) |
| Q10 | The document endpoint serves a **cached copy** when `CACHE_ENVIRONMENT_DOCUMENT_SECONDS > 0` or `CACHE_ENVIRONMENT_DOCUMENT_MODE=PERSISTENT` (`Environment.get_environment_document`). In the default `EXPIRING` mode, feature-state writes don't clear it. It also reads through `using_database_replica` (2026-11-28) | Reproduced with a 60 s cache: a colleague's edit after `plan` passed the stale check and was overwritten; verify said MISMATCH after good writes. Apply now checks planned features against `features/featurestates` + `feature-segments`, which read the database (ADR-011, invariant I8; `evidence/live-run.txt` §6) |
| Q11 | Two segments in one project can have the **same name** (2026-11-28) | Override order is compared by segment id, not name (`test_reorder_of_two_segments_with_the_same_name_is_drift`) |

## Not used, but checked (prior art)

| What | Why it doesn't solve #542 |
|---|---|
| `features/feature-import/{env_id}` + export | Whole environment; only `SKIP` or `OVERWRITE_DESTRUCTIVE` (`import_export/constants.py`); the mapper has no segment-override handling |
| `flagsmith environment clone` | Creates a new environment; can't update an existing one |
| Dashboard `CompareEnvironments` | Shows diffs only |
| Terraform `flagsmith_feature_state` | Requires moving all flag management into Terraform |

## Change requests

`minimum_change_request_approvals` is readable on both the environment and the project. Apply
refuses when **either** is non-null (ADR-006). Creating change requests needs the optional
`workflows_logic` package and is not attempted. Without it the field can't even be set (Q9).
