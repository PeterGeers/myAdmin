It is the intention to migrate h-dcn workspace event administration to the myAdmin SAM plane multi tenant Event module


Can you create a 001 sam-events-basic-principles.md in .kiro/specs/myBacklog

considering 
1. Lessons learned and best practices from sam/members
2. Current implementation of single tenant administration in h-dcn see 
"\\wsl.localhost\Ubuntu\home\peter\projects\h-dcn"
3n the following Hints and tipps from claude  see below

Migration Approach: Event Administration App into myAdmin

**Status:** Proposed approach
**Scope:** Migrate the single-tenant event administration app (SPA + AWS SAM + DynamoDB) into the multi-tenant myAdmin platform as a new module.

## 1. Approach in one paragraph

Keep the serverless stack and DynamoDB. Re-key the data so every item is tenant-scoped, put all data access behind a single tenant-aware layer, and attach the module to myAdmin's existing Cognito authentication. The existing app becomes tenant #1. Migrate in phases with a parallel-run period instead of a big-bang rewrite.

**Why DynamoDB stays:** moving to a relational store would force a rewrite of every access pattern and adds no new capability. The change that matters is tenancy, not the database engine.

## 2. Target architecture

- **Backend:** Lambda functions defined in SAM, behind API Gateway.
- **Auth:** the same Cognito user pool and JWT authorizer as the rest of myAdmin.
- **Tenant identity:** always taken from the verified token claim, never from the request body, path or query string.
- **Frontend:** a lazy-loaded feature module in the myAdmin SPA, using the shared UI components, API client, routing guards and i18n.
- **Module switch:** the module is enabled per tenant through a feature flag or entitlement.

## 3. DynamoDB key design

| Item | PK  | SK  |
| --- | --- | --- |
| Event | `TENANT#<id>#EVENT#<eventId>` | `META` |
| Registration | `TENANT#<id>#EVENT#<eventId>` | `REG#<regId>` |
| Payment | `TENANT#<id>#EVENT#<eventId>` | `PAYMENT#<paymentId>` |

- **Listing GSI:** `GSI1PK = TENANT#<id>`, `GSI1SK = EVENT#<date>`.
- Including the event in the partition key avoids hot partitions when one tenant is much busier than others.
- **Table choice:** use a dedicated table for this module unless a shared serverless table already exists. A dedicated table is simpler to reason about, back up and remove.

## 4. Tenant safety by construction

- One data-access module is the only code allowed to call DynamoDB. Every function requires `tenant_id` and builds the keys itself.
- CI check: fail the build if direct DynamoDB client calls appear outside that module.
- Cross-tenant tests are written first. Create data as tenant A and prove tenant B can never read, update or delete it, on every endpoint.
- Files (for example ticket PDFs or invoices in S3) use a tenant-prefixed key structure.

## 5. Authorization

- Map existing roles to Cognito groups and module-level permissions.
- Reuse the platform's audit logging, rate limiting and security middleware rather than building parallel versions.

## 6. Configuration

- Move hardcoded constants (branding, fees, event rules, email templates) into the platform's tenant parameters.
- Settings that vary per customer, such as the payment provider, are tenant-driven.

## 7. Phased plan

| Phase | Work | Exit criterion |
| --- | --- | --- |
| 0. Inventory | List routes, entities, roles, integrations, secrets, hardcoded constants, data volumes | Inventory reviewed and agreed |
| 1. Design | Key schema, table choice, module registration, permission map | Design signed off |
| 2. Tenancy layer | Data-access module, JWT tenant extraction, leakage tests | All leakage tests pass |
| 3. Backend port | Re-implement endpoints on the tenant-aware layer | Feature parity on staging |
| 4. Frontend port | Move screens into the myAdmin module, behind a feature flag | Screens usable end to end |
| 5. Data migration | Idempotent converter, dry run, staging run | Reconciliation matches source |
| 6. Cutover | Freeze, delta migration, flip routes | Production verified |
| 7. Hardening | Alarms, backups, docs, tenant entitlements | Handover complete |

## 8. Data migration method

1. Export the source table (DynamoDB export to S3, or a parallel Scan).
2. Run a converter that rewrites each key with the tenant prefix and writes to the new table in batches.
3. Make it **idempotent**: conditional puts, plus an old-key to new-key mapping table.
4. Include a **dry-run mode** that reports what would be written.
5. **Reconcile** before sign-off: item counts per entity type, registrations per event, and payment totals.
6. Create the existing customer as a normal tenant record, with its configuration moved into tenant parameters.

The old table is never modified in place. The migration always writes to a new table, so rollback means pointing back at the old one.

## 9. Operations

- SAM template per environment with parameterised settings.
- Point-in-time recovery enabled and `DeletionPolicy: Retain` on the table.
- Alarms on Lambda errors, throttles and API 5xx responses.

## 10. Cutover plan

1. Build the key schema and data-access layer.
2. Pass the cross-tenant leakage tests.
3. Run a dry-run migration into staging.
4. Run a full staging migration and reconcile.
5. Freeze the old app and run the final delta migration.
6. Reconcile again, then switch the SPA routes to the new module.
7. Keep the old stack read-only for one full event cycle before decommissioning.

## 11. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Cross-tenant data exposure | Single data-access layer, CI check, leakage tests as a release gate |
| Data loss or mismatch in migration | Idempotent converter, dry run, reconciliation, old table kept intact |
| Hidden hardcoded behaviour | Inventory phase, plus review of every constant |
| Hot partitions | Event-level partition keys, load test before cutover |
| Cutover issues during a live event | Avoid cutover near active events, keep rollback path |

## 12. Open questions

- Do payments or ticket PDFs live in S3, or only in DynamoDB?
- Is there an existing shared serverless table, or does this module get its own?
- Which events or dates should the cutover avoid?