# Backlog candidate — GRADUATED

**Status:** GRADUATED (2026-12-08) → `.kiro/specs/Members/04 - config-builder-end-of-band-cleanup/`.
The detailed plan (requirements / design / tasks) now lives in that spec — this file is kept only as
the historical origin pointer plus the one cross-spec note below. **Do not edit the plan here**;
the single source of the cleanup plan is the spec.

## Why it was a backlog item (historical)

Spec-02 removed the `config#*` EMISSION from `ProjectionSync` but kept the three Flask builders
(`build_config_fields_row` / `build_config_scope_row` / `build_config_mail_row`) alive because they
are still CALLED by the one-off PROD migration scripts, the builder unit tests, and the SAM
round-trip / e2e tests, and are the reversible rollback path until each record is read-back verified
in PROD. Deleting them early would break the live migrations and spend the rollback net before PROD
is verified — hence deferred, not done. The per-record safety gate (a `config#*` row always has
exactly one authoritative writer) is encoded in the graduated spec's Requirement 1.

## Cross-spec note (kept here because it is about spec-02, not this cleanup)

03b Task 10.3 DELETED `UserTenantScopeService.reconcile_scope_change` /
`ScopeChangeReconciliation` / `ScopeReconciliationBlocked` / `assert_appliable` (+ their tests).
Those were BUILT by spec-02 tasks 3.9/3.10 but 03b's design ruled them dead (the axis-vs-value gate
is the real scope-change gate, not the orphan-block reconciliation). So spec-02 3.9/3.10 are
**SUPERSEDED** — mark them as such, do not re-build.
