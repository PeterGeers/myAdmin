---
inclusion: auto
---

# SAM module architecture (SAM plane) — where application logic lives

Authoritative layering rule for **SAM-backed modules** on the myAdmin platform
(React + TS frontend → API Gateway → Lambda → DynamoDB). It governs how a migrated
app (Members first, then Events/Webshop) is structured, and it is the standard the
first migration (S5) validates. Seeded from the settled design principle:
**React owns presentation, Lambda owns business/application logic, DynamoDB owns
persistence + data-level integrity.**

> Promoted to `inclusion: auto` because the S5 app migration it governs is active — this
> layering rule should always be in context, not opt-in.

## The layers (dependencies point downward only; nothing skips a layer)

```
React / TypeScript            presentation + client-side UX only
      │  DTO over HTTPS (never DynamoDB directly)
      ▼
API Gateway
      ▼
Lambda HANDLER (thin adapter) parse request · authenticate + tenant context ·
      │                       authorize (entitlement + regional) · shape HTTP response
      ▼
Application / domain SERVICE  business rules · validation · authorization ·
      │                       workflows · orchestration  (storage-agnostic, testable)
      ▼
Repository                    the ONLY code that talks to DynamoDB
      ▼
DynamoDB                      persistence + data integrity (keys/indexes, conditional
                              writes, transactions, atomic counters, tenant scoping)
```

**Golden rule:** the Lambda **handler is an adapter, not the logic**. Substantial
business logic never lives in the handler — it lives in application/domain services the
handler calls. This keeps handlers small and lets the same rules be reused by multiple
APIs, jobs, or event handlers.

```python
# handler = adapter
def handler(event, context=None):
    command = parse_request(event)          # + authenticate + tenant context
    result = order_service.create_order(command)   # all logic here
    return to_http_response(result)
```

## Responsibility matrix (who owns what)

| Concern | React | Lambda (handler→service) | DynamoDB |
| --- | :---: | :---: | :---: |
| UI behaviour / navigation / loading+error states | ✅ | | |
| Formatting, display sort/filter, optimistic UI | ✅ | | |
| Form validation | ✅ (immediate feedback) | ✅ (**authoritative**) | |
| **Business rules** | | ✅ | |
| Price / calculation / workflow / orchestration | | ✅ | |
| **Authorization** (entitlement, roles) | | ✅ | ✅ (supporting conditions) |
| **Tenant access / scoping** | | ✅ (context) | ✅ (`tenant_id` key + `LeadingKeys`) |
| Data integrity / uniqueness / atomicity | | | ✅ (conditional writes, transactions) |
| Data relationships / access-pattern modelling | | ✅ (repository) | ✅ |
| Query optimisation (keys/GSIs) | | | ✅ |
| Persistence | | | ✅ |

## Non-negotiable rules

1. **Never trust React to enforce a business rule.** A client can bypass the frontend
   entirely. Validation may be **duplicated** — React for immediate feedback, Lambda for
   the **authoritative** check — and that is *good* duplication (different purposes), not
   a smell. The authoritative decision is always server-side.
2. **DynamoDB is not a business-rule engine.** It protects *data* — invariants, atomicity,
   uniqueness — via conditional expressions and transactions (e.g. `Update stock WHERE
   stock >= requested` guards the invariant even under concurrent invocations). Business
   *policy* stays in the application service.
3. **The handler is thin.** Parse → authenticate/tenant-context → authorize → delegate →
   respond. No domain logic, no direct DynamoDB access in the handler.
4. **The domain/application service is storage-agnostic.** It calls the repository through
   an interface; it does not know it is DynamoDB and it does not build HTTP responses. This
   is where reused app logic (e.g. h-dcn's regional access + membership workflow) lands.
5. **The repository is the only DynamoDB touch-point**, and it is where **tenant scoping is
   enforced** (`tenant_id` partition key + IAM `dynamodb:LeadingKeys`) — so the layers
   above cannot cross tenants even by mistake.
5a. **A SAM module's data is NEVER persisted via another plane's storage endpoint — not even to
   reuse an existing table.** A SAM module's data — including its *feature/config* data such as
   saved analytics sets, saved views, or user preferences — is persisted by its **own repository**
   in its **own DynamoDB table** (`tenant_id` tenancy) and reached through its **own Lambda**. It
   MUST NEVER be stored via a **Flask/MySQL endpoint** (e.g. the `pivot_models` store) to piggy-back
   on an existing table: that crosses the plane boundary, mixes tenancy models (`administration`
   column vs. `tenant_id` + `LeadingKeys`), and couples the module to a store built for a different
   plane. **Reuse the client/engine CODE across planes if useful; never reuse the other plane's
   STORAGE.** (This is the anti-pattern finding F-012 corrected — a SAM-module feature persisting
   through the Flask pivot CRUD. The React frontend of a SAM module talks to that module's own
   Lambda for its data, never to another plane's store.)
6. **SAM-plane tables are per-ENVIRONMENT, with the environment as a `test_` PREFIX.**
   Each module owns its own table(s), resolved from a per-module env var (fail-fast, e.g.
   `MEMBERS_TABLE`) — **never hardcoded/synthesized**. PRODUCTION tables are unprefixed
   (`sam-members`, `governance_projection`); the TEST environment uses the `test_` prefix
   (`test_sam-members`, `test_governance_projection`). No DynamoDB table is shared across
   environments — a projection can legitimately deviate over time, so TEST owns its own.
   The hard isolation boundary is **IAM** (not the Lambda's resolved name): a stack's
   execution role is scoped to the EXACT table ARNs its parameters resolve to, so a TEST
   stack can only reach `test_*` tables and a PROD stack only the unprefixed ones (defense
   in depth over the `tenant_id` LeadingKeys). See `23-aws-accounts.md` and the
   test-environment spec (`.kiro/specs/Common/test-environment/`).
   > **Source of truth + retired suffix form.** The RESOLVED names are pinned in each module's
   > committed `samconfig.toml` (`MembersTableName` / `GovernanceProjectionTableName` under
   > `[prod|test].deploy.parameters`) — that file, not a docstring, is authoritative. The earlier
   > `sam-<module>-test` **suffix** form is RETIRED: a few stale docstrings used it
   > (`sam/members/repository/_table_schema.py`,
   > `scripts/onboarding/members/_generic/provision-members-tables.py`) and were corrected to the
   > `test_`-prefix form. IAM scopes the EXACT `${MembersTableName}` ARN, so the name form is not
   > IAM-sensitive (any `table/sam-*` wildcard note is stale).
7. **A split child is tested THROUGH its parent, or it is a gap.** Every child this plane is
   split into — a `_`-private handler/domain/repository module, a mixin, an extracted service —
   must be exercised by the PARENT's suite. A split is a structural move, so the parent's tests
   must still reach the child's branches; importing the child is not covering it. When a split
   leaves a branch reachable only through a new seam, add the test in the SAME change. The
   "test-exempt-via-parent" rule is valid only when the parent's suite actually executes the
   child's branches. (Steering `34-backend-testing.md` → "Split-child coverage"; recorded after
   `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/`
   task 17 — last cycle's splits added ~38 private SAM children and the raw missing-test count
   rose 17 → 44.)

## Stack-per-environment (the SAM compute plane's TEST/PROD split)

The TEST environment on the SAM plane is a **separately deployed stack**, not a mode of one
stack. Each module ships TEST and PROD as DISTINCT CloudFormation stacks — e.g. members =
`test_sam-members` / `sam-members`, pretokengen = `test_pretokengen` / `pretokengen-prod` —
so a deploy of one can never rename/replace the other, and each gets its own API Gateway
(distinct invoke URL) and its own Cognito authorizer pool (test pool `eu-west-1_xyrlzfqbl`
vs Pool A `eu-west-1_Hdp40eWmu`).

The single environment knob is the existing per-module `Stage` SAM parameter
(`local` | `test` | `prod`), from which `APP_ENV` is DERIVED via a `StageToAppEnv` mapping
(`local`/`test` → `test`, `prod` → `production`) and threaded into each Lambda as the
`APP_ENV` env var — so stage, pool, tables, and `APP_ENV` cannot drift. Deploy per
environment with `sam deploy --config-env <test|prod>` (the per-env `samconfig.toml` block
pins the stack name, pool ARN, and `test_`/unprefixed table names). `sam local` + the local
DynamoDB emulator are **dev-only** and out of scope for the TEST environment (see
`42-local-dynamodb-testing.md`).

## How this composes with the rest of the platform

- **Auth/entitlement plug in at the handler layer:** the vendored `sam/shared` toolkit
  (verified JWT → `get_verified_claims`/`get_groups` + `get_entitlements`/`has_capability`)
  is adopted **once** at the edge — never re-implemented per route/handler.
- **Fixed vs. variable fields live in the domain layer:** the field-resolution service
  merges the platform **base registry** (fixed personal/membership fields) with the
  **per-tenant overlay** (variable club fields, via `tenant_template_config`/field-config),
  and serves the resolved config to a presentation-only React frontend. For the
  tenant-configurable field-model pattern (catalog-first, group→field→attribute, derived
  ordering, i18n), see `38-sam-module-field-config.md`.
- **Tenancy lives in the repository/data layer:** `tenant_id` PK + `LeadingKeys`, one place.

## The public (unauthenticated) intake edge — a fenced exception (ADR 0007 companion)

Everything above assumes the authenticated edge: the `sam/shared` verified-JWT + entitlement
toolkit runs **once** in `handler()` (via `_authenticate_and_authorize`) BEFORE dispatch, and the
tenant comes from the verified entitlement's `tenant_keys` (the `X-Tenant` header SELECTS among
verified tenants; see ADR 0007). That is the default and it does not change.

A module MAY ALSO expose a **public, token-less intake edge** — e.g. the Members *application
form*, where an applicant is a member of the public, not an authenticated user. This is the plane's
FIRST such surface (Member Application Form, D27) and a **deliberate, fenced exception** to ADR
0007's "deny without a verified token" invariant. Because it removes the single gate every other
rule leans on, it is only allowed with the controls below — all of them. Read this as: *the auth
gate is replaced by an explicit set of edge controls, not simply dropped.*

### The pattern (how the public edge is wired)

1. **A SEPARATE public `AWS::Serverless::Api` with NO `DefaultAuthorizer` (D27).** The public
   routes do NOT live on the authenticated module API as an `Auth: {Authorizer: NONE}` per-route
   carve-out — they get their **own** `AWS::Serverless::Api`, its own stage, its own invoke URL,
   and its own throttle / usage plan. The authenticated API and its `handler()` are **untouched** —
   cleanest blast-radius isolation for an unauthenticated surface. (Precedent that an
   unauthenticated carve-out is possible already exists on the authenticated API:
   `AddDefaultAuthorizerToCorsPreflight: false` exempts the CORS preflight today.) In the Members
   module this is `MembersPublicApi` + `MembersPublicApiUsagePlan` in `sam/members/template.yaml`,
   with exactly two explicit method+path routes (never a catch-all `{proxy+}`).

2. **A token-less entrypoint that NEVER calls `_authenticate_and_authorize`.** The public API is
   routed to a **dedicated** handler entrypoint (`handler/public_app.py` → `MembersPublicFunction`),
   DISTINCT from the authenticated `handler/app.py`. It is thin in exactly the same way
   (parse → guards → resolve-tenant → delegate → shape response) and REUSES the shared response
   envelope (`handler/_http._response` / `_error` / `_field_errors_array` / `_parse_request`), so
   there is ONE response + error renderer — but it has **no auth step**: no token, no
   tenant-from-claims, no capability / scope gate. Authority does not apply to a public applicant.
   The domain / repository layers below the edge are reused **unchanged** (the public
   `create_application` reuses the authenticated `create_member` spine), so the exception lives at
   the edge only.

3. **Tenant is a PATH SLUG resolved against an allow-list (verify-before-trust) — never a token,
   claim, or body value.** Without a JWT there is no verified `tenant_keys`, so the tenant is
   carried as a path segment (`/public/members/{slug}/…`, reusing the existing landing-page slug,
   D19) and resolved to a canonical `tenant_id` against an **allow-list** before anything else
   (`domain/tenant_directory.py` + a thin slug→`tenant_id` projection reader). The slug is trusted
   for NOTHING: it only SELECTS among allow-listed tenants, and the resolved `tenant_id` becomes the
   record's ONLY tenant source (mirroring the authoritative-tenant stamp on the authenticated
   edge). An unknown / forged / blank slug resolves to a **non-probeable 404** that is
   deliberately indistinguishable from "no such endpoint" — so the allow-list is not an enumeration
   oracle. The repository tenant-invariant (`tenant_id` PK + `LeadingKeys`) covers this path with
   the SAME test as the authenticated path.

### The controls that REPLACE the auth gate (all required — not a menu)

A public edge is only in-bounds with every one of these, provisioned on its own API / function:

- **Honeypot** — a hidden form field a real browser leaves blank; a non-blank value is a bot tell
  and is rejected with a NEUTRAL 400 before any tenant resolution or write (the caller is never
  told which guard tripped).
- **Payload-size cap** — the raw body is bounded (measured before JSON parse) so an unauthenticated
  caller cannot stream an arbitrarily large body into the Lambda (memory / cost abuse). Over-cap →
  the same neutral 400. Fail-safe: a bad env override never *disables* the cap.
- **CORS restricted to the form origin(s) — never `*`.** The authenticated edge may answer
  `Access-Control-Allow-Origin: *` (token-gated); a public POST must NOT be callable cross-origin
  from any site, so the edge echoes the caller's `Origin` only when it is in a configured allow-list
  and is otherwise **fail-closed** (no origin header set — no `*` fallback). CORS headers ride
  EVERY response, success AND error, so the SPA can read the body in all cases.
- **API Gateway throttle + usage plan (NO WAF — D17).** The public API has its own rate + burst
  throttle and a usage plan on its stage. A WAF (rate-based rule / CAPTCHA) is the one material
  recurring cost and is deliberately NOT provisioned at a member-form's low, human-paced volume; it
  is recorded as an **easy add-on at this edge** IF real abuse appears. Revisit on volume / attack.
- **Least-privilege IAM (exact table / queue ARNs, no wildcard, no cross-account).** The public
  function's role is scoped to EXACTLY what the intake needs and nothing more — e.g. in Members:
  members-table write (`PutItem`/`UpdateItem`/`Query`/`GetItem` on the exact `${MembersTableName}`
  ARN + its `/index/*`, deliberately **no** `DeleteItem` / `BatchWriteItem`, D23), governance
  projection **read-only** (`Query`/`GetItem`, one-way projection ADR 0005), and mail-queue
  **`sqs:SendMessage` only** (producer, never consume) on the exact queue ARN. The `!Sub` on the
  table-name parameter means a TEST public fn (resolved to `test_*`) can never touch the PROD tables
  — IAM is the hard isolation boundary, as everywhere on this plane.

### The readiness gate (fence WHEN a public edge is live)

A public intake edge is only *reachable* for a tenant that is actually ready to receive it. The
Members form is gated on the tenant being **certified + having a verified sender domain**
(`config#mail` → `mail_certified` + `mail_domain`): an un-ready tenant's form returns a neutral
"not available" (no config leak), and the submit path RE-checks the same gate (defense in depth —
refuse, write no record). So no accepted submission is ever silently un-notifiable, and a public
surface cannot be opened for a tenant that has not completed the prerequisite onboarding.

### Posture: the record is the authoritative channel; the email is best-effort

The accepted intake **record** (the `status=application` member, surfaced in the staff inbox /
overview filter) is the source of truth. The notification is **offloaded** to the mail-send queue +
worker and is **best-effort**: a slow or failing SES send is retried → DLQ and NEVER fails or rolls
back the applicant's submission. Staff act on the inbox, not the email; a record whose email send
failed is still in the `status=application` filter. Keep this split for any future public intake —
commit the record synchronously, offload the notification.

> Any future public edge (an events RSVP, a webshop guest checkout) follows THIS pattern: its own
> no-authorizer API + token-less entrypoint, slug→tenant allow-list, the five edge controls, a
> readiness gate, and the record-is-authoritative posture — and it gets its OWN ADR companion to
> ADR 0007 recording the fenced exception and its controls.

## Why generic (reusable across app migrations)

Only the **application/domain service** is app-specific. The **frontend contract**, the
**handler edge** (auth + entitlement + tenant context), and the **repository/DynamoDB
tenancy** are platform-standard. Migrating the next app is therefore "write its domain
services + repository; reuse the edge and tenancy" — which is exactly what the Members
Go/No-Go pilot (`.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/`) is meant to prove.

### Shared SAM application-capability pattern (CODE shared, DATA stays per-module)

Beyond the edge/tenancy toolkit (`sam/shared` for auth/entitlement), a generic **application
capability** that several modules want — e.g. **analytics** (the saved-set shape, the saved-set
CRUD service/repo pattern, the client-side pivot/list adapter, the result/export) — MAY have its
**CODE** shared via a `sam/shared/<capability>/` library. The hard constraint:

- **Each module owns its DATA.** A shared capability still persists into **each module's own
  DynamoDB table**, under that module's `tenant_id` tenancy. There is **NO** single shared
  cross-module table with a module discriminator column — that would recreate exactly the
  cross-cutting coupling rule 5a forbids. Share the *mechanism*, never the *store*.
- **Build per-module first; extract on the SECOND consumer (rule of three).** Do not build the
  `sam/shared/<capability>/` abstraction while there is one consumer. Write the first module's
  implementation in **module-agnostic files with a clean seam** (no module-specific logic in the
  adapter / set CRUD / result / export), so the second module that needs it (e.g.
  events/webshop for analytics) triggers the **extraction** into the shared library, with both
  modules then consuming it. Member Analytics is the first such consumer; the shared analytics
  library is NOT built until the second.

> **Shared `sam/shared/` capabilities today:** the auth/entitlement edge toolkit, and
> `sam/shared/page_styles/` — the SAM-owned, **dependency-free** page look-and-feel CSS generator
> (the "Layer-2" styling logic). It exposes a single page-type-agnostic `render_page_styles(values)`
> function that turns a page's stored look-and-feel *values* into CSS; it holds no page-specific
> state and no Flask-plane dependency (it relocated the former Flask `LandingPageStyles`, removing
> the build-time vendored `cp` in `sam/members/layer/Makefile`). The Members application-form publish
> step is its first consumer; a future SAM landing page is the intended second. See
> `.kiro/specs/Members/15 - sam-page-look-and-feel/` (DD-1).

## References

- `20-platform-architecture.md` (two-plane platform, module contract, projection),
  `22-authentication.md` (verified-JWT), `31-backend-database-flask-mysql.md`, `23-aws-accounts.md`.
- `.kiro/specs/Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md` (the four seams).
- `.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/members-wireframe.md` +
  `migration-plan.md` (the first app this governs).
- **Deploying a SAM app (codified, not hand-typed):** each app has a committed
  `samconfig.toml` + an OIDC CI workflow; deploy via `sam deploy --config-env <env>` (never
  inline `--parameter-overrides` / `--stack-name`). See `sam/members/samconfig.toml` +
  `.github/workflows/deploy-sam-members.yml`, and `sam/pretokengen/DEPLOY.md` +
  `deploy-sam-pretokengen.yml` (spec `s5e-codify-sam-deploys`).
- **Active-tenant resolution at the edge (the module contract):** the ACTIVE tenant is a
  PER-REQUEST selection — the client sends `X-Tenant`, the edge validates it is in the
  verified entitlement's `tenant_keys` (the header SELECTS among verified tenants, never
  GRANTS one), and scopes the request to that one tenant. Single entitled tenant + no header
  → that tenant; a selected tenant not in `tenant_keys`, or no header with multiple tenants →
  403 (no default-to-first, no fallback). The active tenant BOUNDS capability. Mirrors the
  Flask `auth/tenant_context.py` pattern. See **ADR 0007**
  (`docs/decisions/0007-active-tenant-resolution-sam-edge.md`) + spec
  `s5f-sam-edge-active-tenant`. Future modules (Events/Webshop) resolve tenant identically.
- **Public (unauthenticated) intake edge (the fenced exception above):** its own
  no-`DefaultAuthorizer` API + token-less entrypoint, slug→tenant allow-list, the five edge
  controls, the readiness gate, and the record-is-authoritative posture. First instance = the
  Member Application Form (`.kiro/specs/Members/10 - application-app/`, D27/D17). Real seams:
  `sam/members/handler/public_app.py` (edge), `sam/members/domain/tenant_directory.py` (allow-list
  slug resolver), and `MembersPublicApi` + `MembersPublicFunction` in `sam/members/template.yaml`.
  Recorded as a **companion to ADR 0007** (`docs/decisions/` — the public-unauthenticated-intake
  ADR) alongside the per-tenant verified-sender dependency on the SNS-SES / SES Email Service spec.
