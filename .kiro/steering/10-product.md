---
inclusion: auto
---

# Product Overview

myAdmin is a **multi-tenant platform base** hosting distinct application domains for many tenant
organizations under one shared identity, evolved **in place** (ADR 0003) — apps are imported as
**modules** (including AWS SAM-backed ones: Lambda + DynamoDB). Its first and primary app is the
finance/administration domain, but it is best understood by its building blocks: **modules** (what a
tenant can do), **tenants** (who uses it), and **cross-cutting capabilities** (shared features).

> Platform shape, planes, and how apps plug in as modules: `20-platform-architecture.md`.
> Current phase/status: `00-index.md`.

## Modules (what a tenant can enable)

A **module** is a unit of capability a tenant is entitled to via `tenant_modules`, enabled per
tenant independently; the authoritative list is `services/module_registry.py`. Each is
**Flask-backed** (in-process, MySQL) or **SAM-backed** (Lambda + DynamoDB) — same registry, same
entitlement (`20-platform-architecture.md`).

- **FIN — Financial Administration.** Bookkeeping around financial transactions: invoices, banking
  import, assets/depreciation, budget, reporting (P&L, balance, BTW, Aangifte IB).
- **ZZP — Freelancer Administration** (depends on FIN). Freelance-invoicing UI over the same
  transaction backbone: contacts, products, time-tracking, debtors → invoices.
- **STR — Short-Term Rental Management.** Autonomous domain (own data, not the finance ledger):
  Airbnb/Booking.com revenue processing, realized-vs-planned bookings, AI pricing optimizer.
- **TENADMIN — Tenant Administration.** Cross-cutting user/tenant/system configuration.
- **members / events / webshop** (h-dcn) — SAM-backed: member management, events, webshop/
  self-service, one shared SAM stack; each entitled per tenant for end-user capability. Members is
  the first app migrated onto the platform
  (`.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/`).

## Tenants and users (not the same thing)

A **tenant is an organization** using the platform (the club, the firm) — the isolation boundary
(`administration` on the Flask plane, `tenant_id` on the module plane), never a person. **Users are
the people** who access what a tenant enabled, in two **audiences**, each in its own Cognito pool
(`21-identity.md`):

- **Admins / staff** (Pool A) — operate the tenant (configure, bookkeeping, manage members); every tenant has these.
- **End-users** (Pool B) — a tenant's members / webshop customers, present **only** for tenants that enable end-user modules.

So a tenant is not "admin" or "end-user" — its **enabled modules** decide which audiences it has: a
FIN/ZZP/STR/TENADMIN-only tenant (e.g. a bookkeeping firm) has **admins only**; one that also
enables members/webshop (e.g. a membership club) has **admins plus an end-user population**. Whether
a tenant has end-users is an outcome of its module set, not a separate tenant type; isolation is
enforced regardless of audience.

## Cross-cutting capabilities (shared across modules)

Not owned by one module — any module can use them, configured per tenant where noted.

- **Document intake & processing.** AI extraction (OpenRouter) — universal invoice/document
  extraction + image parsing, with a model-fallback registry and per-tenant usage tracking (also
  powers budget AI and STR pricing); declarative CSV import (bank statements, Airbnb) with duplicate
  detection; PDF/EML/MHTML parsing plus a PDF validation system (link/URL validation + progress).
- **Storage (pluggable per tenant).** `invoice_provider` selects Google Drive (`google_drive`),
  S3 shared bucket (`s3_shared`), or S3 tenant bucket (`s3_tenant`); a resolver abstracts them so
  modules write documents without knowing the backend. (Consolidating the AWS footprint into the
  shared account is roadmap S6.)
- **Platform services.** Auth & entitlement (Cognito two-pool + verified JWT, `22-authentication.md`;
  `tenant_modules`); notifications (SNS; SES where configured); real-time updates (SSE);
  reporting/export (Recharts dashboards + Excel/XLSX); audit logging; test/production data-set
  switching via `.env`.

## Platform rules

- **Two audiences:** admins/staff vs end-users, in separate identity pools
  (`21-identity.md`).
- **Tenant isolation:** every record and request is scoped to a tenant; a user only
  sees data for tenants they belong to. Flask plane scopes by `administration`; module
  plane scopes by `tenant_id`.
- **Tenant-neutral platform:** do not bake one tenant's assumptions into
  platform-level code, naming, or config.
- **Capabilities are shared, entitlement is per-tenant:** a cross-cutting feature
  (AI, storage, notifications) is platform code; whether a tenant *uses* it follows from
  its enabled modules and per-tenant config, never hardcoded.
