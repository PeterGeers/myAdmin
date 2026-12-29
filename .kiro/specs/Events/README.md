# Events Overview

**Status**: Active (Draft — analysis settled, build gated on the S5 Members Go decision)
**Purpose**: The **Events** module — multi-tenant event administration migrated from h-dcn's
single-tenant app onto the myAdmin SAM plane (SPA + SAM + DynamoDB). Consumes the platform's
auth/tenancy seams (`Common/Serverless-applications/`); it does **not** redefine them (steering
[`35-sam-module-architecture-sam.md`](../../steering/35-sam-module-architecture-sam.md)).

## Specs in this area

| Spec | Status | Description | Link |
| --- | --- | --- | --- |
| 001-event-migration | Draft *(analysis settled — ✅ all decisions made)* | Migrate h-dcn's single-tenant event administration (SPA + SAM + DynamoDB) into the platform as a multi-tenant `events` SAM-backed module: keep DynamoDB + the serverless stack, re-key all data by `tenant_id`, adopt the `sam/members` recipe. Owns events + event config + event access + registry claims; **Orders/Products/Payments belong to the Webshop (Order/Payment) module** (referenced by id, read via its API). | [001-event-migration](001-event-migration) |

## Archived

| Item | Description | Link |
| --- | --- | --- |
| 001 plan of approach to migrate events | Incoming Claude migration hints — consolidated into [`001-event-migration/analysis.md`](001-event-migration/analysis.md). | [_archive](_archive) |
| 001 sam-events-basic-principles | The detailed spec candidate — consolidated into [`001-event-migration/analysis.md`](001-event-migration/analysis.md). | [_archive](_archive) |

## Conventions

Active-vs-completed placement and archiving follow steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status".
Active specs sit directly in this folder; completed ones move to `_archive/` (`status: "done"`).
The tree index is [`.kiro/specs/README.md`](../README.md).
