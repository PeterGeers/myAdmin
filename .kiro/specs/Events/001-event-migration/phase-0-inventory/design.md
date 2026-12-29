# Design Document — Events Phase 0: Inventory (Events 001 / Phase 0)

**Status:** Draft. Companion: `requirements.md`, `tasks.md`.

## 1. Approach

Phase 0 is a **read-only survey** of h-dcn's Events administration. No code changes. The deliverable
is one `inventory.md` in this folder, organised to mirror requirements R1–R8, with evidence
(file:line or command output) on every entry.

## 2. Sources to read (grounded)

| Area | Source (h-dcn workspace / platform) |
| --- | --- |
| Backend handlers | `backend/handler/*/app.py` (one Lambda per action) |
| SAM template / routes | `backend/template.yaml` |
| Event fields / taxonomy | `frontend/src/config/eventFields/eventTypes.ts` |
| Events UI | `frontend/src/modules/events/*`, `frontend/src/modules/eventBooking/*` |
| Docs | `docs/events/`, `.kiro/steering/aws-dynamodb.md` |
| Tables (live, read-only) | AWS `nonprofit-deploy` — account `506221081911`, `eu-west-1`, DynamoDB |
| Prior analysis | `../analysis.md` §4 (current state), §2 (D1–D9) |

## 3. Method per requirement

- **R1 routes** — enumerate the relevant `backend/handler/*` dirs; read each `app.py` docstring/route
  for method + path + role; cross-check `backend/template.yaml` and the "union" in `../analysis.md`
  §4.4.
- **R2 entities** — read handler table/reference usage (`Events`, `Orders`, `Products`, `Members`,
  `Payments`), the event record fields (from `create_event`), and `aws-dynamodb.md` for key schema;
  verify against a read-only `aws dynamodb describe-table` (key schema, GSIs).
- **R3 roles** — grep the `cognito:groups` / role checks in handlers + frontend; map to capabilities
  and the region scope dimension.
- **R4 integrations** — grep for Mollie / Google Calendar / S3 / EventBridge references; list the
  scheduler rule.
- **R5 secrets** — grep `os.environ` / `os.getenv` in Events handlers + `template.yaml`; list names
  only.
- **R6 constants** — read `eventTypes.ts`, fee constants, email templates, register settings;
  classify on the ladder.
- **R7 volumes** — read-only counts via `aws dynamodb` (query/scan count or `describe-table` item
  count); record the query + time.
- **R8 boundary + ladder sweep** — reconcile against D1–D4 / D9; record any contradiction as a
  finding.
- **R10 frontend logic** — read `frontend/src/modules/events` + `frontend/src/modules/eventBooking`
  (components + utils); grep for calculations/aggregations, validation, access, version checks; note
  any backend counterpart (e.g. `backend/layers/auth-layer/python/shared/event_validation.py`).

## 4. Output format — `inventory.md`

Ordered sections, each a small table with an evidence column:

1. **Snapshot** — date, h-dcn commit/branch, account id.
2. **Routes** (admin / public) — method · path · handler · auth/role · notes.
3. **Entities & ownership** — per table: key schema · GSI · fields · owner (D1–D4).
4. **Roles → capabilities + region scope.**
5. **Integrations.**
6. **Secrets / env** (names only).
7. **Hardcoded constants → ladder.**
8. **Data volumes.**
9. **Frontend logic** — logic in the h-dcn events frontend, classified (presentation-only /
   must-become-server-authoritative / duplicated) + owning module (D1–D4) + backend counterpart.
10. **Boundary confirmation + findings** (D1–D4, D9).

## 5. Verification

- Route list reconciled against handler dirs and `template.yaml` (a missed route is visible).
- Table key/GSI claims cross-checked with `aws dynamodb describe-table` (read-only).
- Counts reproducible (command recorded).
- Every claim has evidence; assumptions marked.

## 6. Guardrails

- **Read-only only:** no writes to h-dcn data/infra, no myAdmin changes, no secrets printed (names
  only).
- Never run a mutating DynamoDB/AWS call; strip env keys
  (`env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN`) and use
  `--profile nonprofit-deploy` (`23-aws-accounts.md`).
