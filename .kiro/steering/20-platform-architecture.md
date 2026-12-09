---
inclusion: auto
---

# System Architecture

> Phase/status lives in `00-index.md` and the roadmap
> (`.kiro/specs/Common/Serverless-applications/multi-tenant/Analysis/overall_roadmap.md`); this file
> describes the architecture AS IT IS.

## The transaction-centric model (finance app)

`mutaties` is the backbone: every data-entry workflow produces transactions; every report consumes
them via `vw_mutaties`.

```
PRODUCERS (write mutaties)        mutaties        CONSUMERS (read vw_mutaties)
Banking (CSV import)                              P&L, Balance, BTW, Aangifte IB,
Invoices (AI extraction)                          Mutaties, Toeristenbelasting
Assets (depreciation)                             Budget (actuals)
ZZP (invoice generation)
```

## Module boundaries (finance app)

- **FIN** — revolves around `mutaties` (banking, invoices, assets, budget, reports). **ZZP** — a
  domain UI on top of `mutaties`; its entities feed invoices, the result is always transactions.
- **STR** — AUTONOMOUS: own tables (bookings, pricing, revenue); never touches `mutaties`.
- **Admin** — cross-cutting system/tenant administration; not transaction-related.

| Module | URL prefix | Role gate | Data source |
| --- | --- | --- | --- |
| FIN | `/fin/*` | `fin_read` | mutaties / vw_mutaties |
| ZZP | `/zzp/*` | `zzp_read` | mutaties (via invoices) |
| STR | `/str/*` | `str_read` | own tables |
| Admin | `/admin/*` | `admin_manage` | system/tenant config |

## Key integration points

Cognito JWT → `@cognito_required` (`22`) → `@tenant_required` (tenant context; every query filters
`administration`) → `DatabaseManager` (never raw `mysql.connector`, `31`). Drive = invoice PDFs;
OpenRouter = AI extraction; SNS = notifications; env model → `11-tech-stack.md` + `#database`.

## What belongs where

| Question | Answer |
| --- | --- |
| Touches `mutaties` directly? | FIN module |
| Produces invoices → `mutaties`? | FIN (AI) or ZZP (manual) |
| STR bookings/pricing? | STR — autonomous |
| Shared UI components (filters, charts)? | `Common/` specs, `components/common/` code |
| Cross-tenant/system-wide? / reusable pattern? | Admin module / `Common/` spec + steering doc |

## Platform evolution — myAdmin as the multi-tenant base

myAdmin is the **platform base** hosting apps as **modules**, evolved **in place** (ADR 0003; no
separate trunk). Tenanted capability is governed by MySQL keyed by `administration`:

- **`tenant_modules`** — which modules each tenant enabled (`administration`, `module_name`,
  `is_active`); **`MODULE_REGISTRY` / `module_registry.py`** — available modules + metadata.
- **Provisioning** (`tenant_provisioning_service.py`) inserts the rows at tenant creation. Today:
  FIN, ZZP, STR, TENADMIN.
- **Authorization = the intersection** of the user's module permissions and the tenant's enabled
  modules (`tenant_module_routes.py`).

### Two service planes

- **Plane A — Flask / MySQL:** admin, finance (FIN/ZZP/STR), tenant governance; scopes by
  `administration`, queries MySQL directly.
- **Plane B — AWS SAM / Lambda / DynamoDB** (SAM-backed modules, e.g. h-dcn `members`/`events`/
  `webshop`): scopes by `tenant_id`. Layering → `35-sam-module-architecture-sam.md`.

### The SAM-backed module contract (four seams)

1. **Register** in `MODULE_REGISTRY`. 2. **Entitle** via `tenant_modules`. 3. **Authorize** from the
VERIFIED token — a Lambda never queries MySQL per request (entitlement is projected into the token;
tenant governance is projected read-only into DynamoDB). 4. **Scope** by the `tenant_id` partition key
in the repository — structural only, there is NO IAM `LeadingKeys` backstop (`23`/`35`). Full
contract:
`.kiro/specs/Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md`.

### Governance rules for this evolution

- **MySQL is the tenant system of record** (`tenants`, `tenant_modules`, `user_tenant_roles`) for ALL
  tenants, including SAM-backed ones. No module owns a writable copy; the `sam/` plane has no MySQL
  client. Module tenant facts arrive one-directionally (token entitlement or the read-only
  projection), never a request-time MySQL query from a Lambda.
- **The MySQL→DynamoDB projection is one-directional** (`governance_projection`, `eu-west-1`,
  `PAY_PER_REQUEST`, outside CFN with retain/human-only deletion): the sync is the SOLE writer (zero
  MySQL writes); monotonic `version` + conditional idempotent re-runs; the `tenant_id` partition key is
  the boundary (pinned in the repository — no IAM backstop); modules READ their own partition;
  staleness bounded by triggers + a reconcile backstop; readers invalidate on `version`. Detail:
  `s3-claims-and-projection/`.
- **Entitlement is projected into the token at issuance** (never read per request): a Cognito V2
  Pre-Token-Generation Lambda computes per-tenant entitlement (roles ∩ active modules, via
  `backend/src/auth/entitlement_resolver.py`) and stamps a versioned `custom:entitlements` claim
  ADDITIVELY. It reads the projection (not MySQL) in the data account (trigger cross-account from
  Pool A, `23`). Token = per-user path; projection = tenant-level path. One resolver serves both the
  claim and Flask `role_cache.py`; a failure omits the claim (login still succeeds). Detail:
  `s4-token-entitlement-projection/` + ADR 0006; JWT/issuer → `22-authentication.md`.
- Identity uses audience-split Cognito pools → `21-identity.md`. Each roadmap step has its own spec
  under `.kiro/specs/Common/Serverless-applications/multi-tenant/` (`overall_roadmap.md`).
