---
inclusion: fileMatch
fileMatchPattern: "sam/**/*.py"
---

# Data & Service Access (SAM plane / DynamoDB)

> Scope: `sam/**`. Layering is owned by `35`; this file adds the DATA-ACCESS rules that keep storage
> shape from leaking. One principle: **a store's raw record shape and its client stay inside the
> repository. Every consumer — handler, domain service, API response, frontend — uses a RESOLVED
> domain view for READ and writes by DOMAIN IDENTITY.**

Why: the raw `config#fields` shape was served to the frontend, which reconstructed it and drifted
(empty groups, missing fields, stuck toggles) — `Members/01 .../root-cause-analysis.md`.

## Abstraction layer

All DynamoDB (and SES / SNS / S3 / SQS / CloudFront / outbound HTTP) access goes through the
**repository layer** (`sam/<module>/repository/`, plus `sam/shared/` for the JWKS fetch). No handler or
domain file constructs or imports a service client. Handlers → domain services → repositories via an
injected Protocol; `app.py` is the single composition root (tests inject an in-memory fake).

- **No `boto3`, no `requests`/`urllib`/`http.client` outside the repository layer** (mirrors `31`'s
  "no `mysql.connector` outside `database.py`"). Allowed files = the access guard's list.
- Repository methods are domain operations, not `get_raw_item`.
- **One repository per external service / aggregate:** the `config#*` reader/writer, the members
  repository, `slug_marker_store` (S3), `mail_send_queue` / `mail_send_adapters` (SES/SQS),
  `scheduler_api`, `template_body_store`.

## The resolved-view contract

- A repository returns a **resolved domain view** — origin-agnostic, identity-stable. For
  `config#fields`: the flat field list keyed by the BARE `key`, each carrying its resolved
  `functional_group`. The physical two-map/dotted-key layout (`fields` vs `overrides`,
  `personal.gender`) is INTERNAL.
- A repository accepts a **write by domain identity** (field `key` + the change) and performs the
  logical→physical placement itself. The caller never supplies placement; the frontend never builds
  `{group}.{key}`.
- **Raw record shape MUST NOT cross the boundary** — not to a domain service, not into a response,
  not to the frontend: no `field_overlay`, `overrides`, `fixed_overrides`, or dotted `{group}.{key}`
  keys in an API response.
- A repository returning the raw item (legacy `get_raw_*`) is internal-helper only, never on the API
  path.

## The Change-Op write contract (no whole-record replace)

(ADR 0009; spec `.kiro/specs/Members/03 - config-fields-foolproof-crud/`; default for any mutable
aggregate.)

- **A write is a Change-Op addressing ONE domain identity** — never a whole record/catalog/container.
- **Writes address a single path via `update_item`** (`SET`/`REMOVE` on a named attribute path); every
  attribute the op did not name survives by construction, so a partial payload cannot truncate a
  sibling slice or a catalog.
- **Whole-record `put_item` is an internal create/migration primitive ONLY** — never client-reachable.
- **Merge_Target = Resolved_Record:** when placement needs current state, read the resolved view with
  `ConsistentRead=True` and use it ONLY to validate + choose the path — never read-merge-write.
- **Clear-vs-unchanged:** an ABSENT attribute = leave untouched; an explicit `null` = scoped `REMOVE`.
  Reverting an override is an explicit reset op, not a payload of nulls.
- **A record may carry MULTIPLE independent server-owned slices**, each written by its own scoped
  Change-Op (`config#fields` also carries `look_and_feel` — `Members/15`, DD-2).
- **Concurrency is version-conditional:** each `update_item` carries a `ConditionExpression` on
  `version` (and bumps it), so a stale write fails cleanly → caller-safe 409, never last-writer-wins.

## Core rules

- **Fail-fast resource resolution:** table/bucket/queue from an env var with NO default
  (`GOVERNANCE_PROJECTION_TABLE` model); a missing value raises at the first real call.
- **Tenant isolation:** `tenant_id` partition key from the verified token — never the request body;
  pinned in the repository on every read/write, no `.scan()` across tenants. **Structural only** —
  there is no IAM `LeadingKeys` backstop (see `23` §Tenant keys / `35` rule 5).
- **Accounts/identity:** `23` + the override-ranking trap in `41`; never hard-code account ids/endpoints.

## Change-with-tests + real data (non-negotiable)

- A behavior change to a repository or the view it returns updates its paired test in the SAME change
  (`34-backend-testing.md`).
- **Prove round-trips against REAL data, not a hand-built fixture** — the real `config#fields` row
  (e.g. `h-dcn`), asserting read → write → read preserves identity, group and flags. "Tests pass" is
  NOT evidence (spec 11: trust runs, not inference).

## Enforcement (so the rule can't silently decay)

- **config#* CRUD / shape guard** (`scripts/check_sam_config_crud.py`): fails on (a) a raw
  `put_item`/`update_item`/`delete_item` on the governance projection table outside the Change-Op
  write repository (+ the two sanctioned migrations), (b) a raw-shape key in an API response, and (d)
  the 03a anti-reintroduction rules. Its `RAW_WRITE_ALLOWED_FILES` / `RESPONSE_SHAPE_ALLOWED_FILES`
  are the ONE allow-list; wired into `.githooks/pre-commit`, `pr-gate.yml`, `full-test-suite.yml` and
  Backend CI.
- **Handler/repository boundary test** (`sam/tests/test_handler_repository_boundary.py`): no `boto3`
  import or `boto3.resource/client('dynamodb')` outside repository/shared, no raw `.query(`/`.scan(`
  in a handler, and no raw-shape key in a handler response.
- A new egress is a REVIEWED allow-list entry — never a suppression (`--no-verify` is not the path).
- **Flask authorship — structural (Members/04):** the Flask `build_config_*_row` builders were
  RETIRED, so the Flask plane no longer authors any `config#*` row — SAM is the SOLE author (spec 02;
  Req 11.1/11.2). The former `check_projection_config_authorship.py` AST guard was removed with the
  builders; the invariant now holds by their absence + the split-ownership property tests.
- Introduce a guard report-only, clear the baseline, then flip to blocking.

## Reference

- Layering/matrix → `35`; field config → `38`; Change-Op ADR 0009 + `Members/03`; Flask sibling → `31`.
