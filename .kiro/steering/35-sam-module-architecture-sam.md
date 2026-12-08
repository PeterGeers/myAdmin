---
inclusion: auto
---

# SAM module architecture (SAM plane) — where application logic lives

Layering rule for **SAM-backed modules** (React → API Gateway → Lambda → DynamoDB), the standard
the S5 migration validates: **React owns presentation, Lambda owns business logic, DynamoDB owns
persistence + data integrity.**

## The layers (dependencies point downward only; nothing skips a layer)

```
React / TS      presentation + client-side UX only
   │ DTO over HTTPS (never DynamoDB)
   ▼
API Gateway → Lambda HANDLER (thin adapter): parse · authenticate + tenant context ·
               authorize (entitlement + regional) · shape HTTP
   ▼
Domain SERVICE  business rules · validation · authorization · workflows (storage-agnostic)
   ▼
Repository      the ONLY code that talks to DynamoDB
   ▼
DynamoDB        persistence + integrity (keys/GSIs, conditional writes, transactions,
                atomic counters, tenant scoping)
```

**Golden rule: the handler is an adapter, not the logic.**


## Responsibility matrix (who owns what)

| Concern | React | Lambda (handler→service) | DynamoDB |
| --- | :---: | :---: | :---: |
| UI behaviour / navigation / loading+error states; formatting, sort/filter, optimistic UI | ✅ | | |
| Form validation | ✅ (immediate) | ✅ (**authoritative**) | |
| **Business rules**, price/calculation/workflow/orchestration | | ✅ | |
| **Authorization** (entitlement, roles) | | ✅ | ✅ (supporting conditions) |
| **Tenant access / scoping** | | ✅ (context) | ✅ (`tenant_id` PK — structural only: no IAM `LeadingKeys` backstop) |
| Data integrity / uniqueness / atomicity | | | ✅ (conditional writes, transactions) |
| Relationships / access patterns; keys/GSIs; persistence | | ✅ (repository) | ✅ |

## Non-negotiable rules

1. **Never trust React to enforce a business rule.** Duplicated validation is GOOD (React = feedback,
   Lambda = authoritative); the decision is server-side.
2. **DynamoDB is not a business-rule engine.** It protects *data* (invariants, atomicity,
   uniqueness) via conditions/transactions; *policy* stays in the application service.
3. **The handler is thin:** parse → authenticate/tenant-context → authorize → delegate → respond.
   No domain logic, no direct DynamoDB access.
4. **The domain/application service is storage-agnostic** — calls the repository through an
   interface, builds no HTTP responses. Reused app logic lands here.
5. **The repository is the only DynamoDB touch-point** and enforces tenant scoping (`tenant_id`
   partition key pinned on every read/write, no `.scan()`), so upper layers cannot cross tenants by
   mistake.
   **Isolation here is STRUCTURAL ONLY today — there is NO `dynamodb:LeadingKeys` backstop.**
   The deployed Lambda is a single shared principal, so a `LeadingKeys` condition on
   `${aws:PrincipalTag/tenant_id}` resolves to nothing (it would deny every call). The policy is a
   documented but **UNDEPLOYED** plan:
   `sam/members/repository/table_design.py:254 LEADING_KEYS_IAM_POLICY_PLAN`. Do not cite
   `LeadingKeys` as an existing control anywhere. What *is* enforced:
   - `sam/tests/test_members_repository_tenant_invariant.py` (every read/write pins the partition
     key, no `.scan()`), and
   - `sam/tests/test_handler_repository_boundary.py` (AST scan: no `boto3`/DynamoDB outside a
     declared data-access layer, over the whole `sam/` plane).
   Deploying the IAM plan needs per-request session tagging — a live-IAM change, deliberately
   deferred. Decision + revisit point:
   `.kiro/specs/Common/Security/security-assessment-2026-12-08/` (task 5 / R2).
5a. **A module's data is NEVER persisted via another plane's storage endpoint** — not even to reuse a
   table. Feature/config data (saved sets, views, preferences) lives in its OWN repository + table
   (`tenant_id`) behind its OWN Lambda, never via Flask/MySQL (e.g. `pivot_models`): that crosses the
   plane and mixes tenancy models. **Reuse the CODE, never the other plane's STORAGE** (F-012).
6. **Tables are per-ENVIRONMENT with a `test_` PREFIX** — resolved from a per-module env var
   (fail-fast, e.g. `MEMBERS_TABLE`); PROD unprefixed. Never shared across environments. The hard
   boundary is **IAM** (role scoped to the EXACT resolved ARNs), not the Lambda name; RESOLVED names
   are pinned in each module's `samconfig.toml`. The `sam-<module>-test` suffix form is retired.
7. **A split child is tested THROUGH its parent, or it is a gap** — an `_`-private child / mixin /
   extracted service must be exercised by the PARENT's suite; importing is not covering. Add the test
   in the SAME change. See `34-backend-testing.md` → "Split-child coverage".

## Stack per environment

Each module ships TEST and PROD as DISTINCT stacks (members `test_sam-members`/`sam-members`;
pretokengen `test_pretokengen`/`pretokengen-prod`), each with its own API Gateway + authorizer pool,
so deploying one cannot replace the other. One knob: the `Stage` parameter (`local|test|prod`), from
which `APP_ENV` is DERIVED (`StageToAppEnv`). Stack names / `samconfig.toml` / `--config-env` →
`43-cicd-deploys.md`.

## How this composes with the rest of the platform

- **Auth/entitlement at the handler edge:** the vendored `sam/shared` toolkit (verified JWT →
  claims/groups + `has_capability`) is adopted ONCE — never re-implemented per route.
- **Fixed ⊕ variable fields in the domain layer:** base registry ⊕ per-tenant overlay, served as a
  resolved config to a presentation-only React frontend → `38-sam-module-field-config.md`.
- **Tenancy in the repository/data layer:** `tenant_id` PK, one place — structural only, the IAM
  `LeadingKeys` backstop is an **undeployed** plan (rule 5).
- **Public (unauthenticated) intake is a fenced exception** → `44-sam-public-intake.md`.

## Why generic + shared capabilities

Only the **domain service** is app-specific; edge, repository/tenancy and the frontend contract are
platform-standard — migrating an app is "write its services + repository; reuse the edge and
tenancy". Share capability **CODE** (`sam/shared/<capability>/`) only on the SECOND consumer (rule of
three); each module keeps its OWN table (rule 5a) — share the mechanism, never the store. Shared
today: auth/entitlement toolkit + `sam/shared/page_styles/` (`render_page_styles(values)` → CSS,
values only; first consumer = application-form publish, spec 15 DD-1).

## References

- `20-platform-architecture.md`, `22-authentication.md`, `23-aws-accounts.md`,
  `31-backend-database-flask-mysql.md`; module contract
  `.kiro/specs/Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md`.
- First governed app: `.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/`.
- Deploys (codified): each app's `samconfig.toml` + OIDC workflow, `sam deploy --config-env <env>`
  → `43-cicd-deploys.md`. Active-tenant resolution (ADR 0007) → `22-authentication.md`.
