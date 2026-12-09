# Requirements Document — Projection-status banner truth (Members 05)

**Status:** In Progress — Phases 1–4 landed on all planes (FL endpoint + service, SAM residue,
FE banner) with their paired tests green. Remaining: end-user docs (T5.3), the CI/CD release gates
(T5.5–T5.7), and archiving. Decisions **D1 / D2 / D3 confirmed 2026-12-09**; **T0.3 (endpoint shape)
approved**.

**Origin:** the backlog candidate `myBacklog/projections-left-overs.md` — graduated into this spec and
retired on 2026-12-09 (the raw report is preserved verbatim in the Introduction below).

## Introduction

A Tenant Admin editing **Tenant Administration → Members → field configuration** sees a
`Projectiestatus` banner listing three configs — **Veldoverlay**, **Scope-dimensies**,
**E-mail** — each with a loaded version and a green **Geleverd** badge.

That banner is `MembersConfigStatus`
(`frontend/src/components/TenantAdmin/MembersConfig/MembersConfigStatus.tsx`). It renders the
module's `config_status` map from `GET /members/field-config`, which the SAM reader builds in
`sam/members/repository/_config_reader_base.py::get_config_status` for exactly three config ids
(`scope`, `fields`, `mail`). The banner was authored (impact-analysis Phase 0 step 3 / risk #6,
"no read-side version/staleness surface") under a premise that **no longer holds**:

- When it was written, `config#scope` / `config#fields` / `config#mail` were **projected** from the
  Flask/MySQL plane into `governance_projection`.
- Members/02 moved those rows onto the **SAM-owned write path**
  (`MembersConfigWriteRepository` via `PUT /members/config/{scope,fields,mail}`) and Members/04
  removed the Flask builders: `ProjectionSync.sync_administration` now emits **zero** `config#*`
  rows (`backend/src/services/projection_sync.py`, split-ownership docstring).

So the banner reports the module's **own write back to itself**: "Geleverd" cannot fail, and a
green badge carries no information. Meanwhile the only two data sets that are *still* projected
from Flask/MySQL — **per-user role grants** (`role#<email>#<role>`, sourced from
`user_tenant_roles`) and **per-user scope grants** (`scopegrant#<email>#<dimension>`, sourced from
`user_tenant_scope`) — have **no** staleness surface at all. The staleness risk there is already
documented as security-relevant (the ODx4a freshness hazard in `_projection_scopegrant.py`).

The report, verbatim:

> Still existiing in Field configuration in Members in Tenant administration:
> Projectiestatus: Veldoverlay / geladen versie: 2026-12-08T18:45:55.903543+00:00 UTC / Geleverd;
> Scope-dimensies / geladen versie: 2026-10-20T21:27:11.940810+00:00 UTC / Geleverd;
> E-mail / geladen versie: 2026-11-07T11:58:39.689842+00:00 UTC / Geleverd.
> As there are no projections for Veldoverlay and for Email they can be removed.
> For scope-dimensions I am not sure.
> There is still a projection needed for user-tenants-roles and scope as this data is stored in
> FLASK.

This spec makes the banner tell the truth: **stop reporting self-authored config rows as
projections**, and **report the two genuinely projected record classes as expected-vs-delivered
drift**. It consumes the established projection model (steering `35-sam-module-architecture-sam.md`,
`36-config-and-parameters.md`, `38-sam-module-field-config.md` rule 4, `39-backend-data-access-sam-dynamodb.md`)
and redefines none of it.

## Glossary

- **Self-authored config row** — a `config#<id>` row the **SAM module** writes itself
  (`PUT /members/config/*`) and then reads. It has no projection step, so a "projection status" for
  it is vacuous.
- **Projected record class** — a record class the **Flask plane** copies MySQL → DynamoDB through
  `ProjectionSync`: `role#<email>#<role>` (source `user_tenant_roles`) and
  `scopegrant#<email>#<dimension>` (source `user_tenant_scope`, module-filtered to `MEMBERS`).
- **Delivered** — the number (and versions) of that record class **present in the projection** for
  the tenant, as read by the module/reader.
- **Expected** — the number of rows the **MySQL source of record** says should exist for the tenant
  (roles: one per `user_tenant_roles` row; grants: one per granted dimension value, i.e. the
  `scopes` JSON expanded).
- **Drift** — `expected − delivered ≠ 0`, or any delivered row whose `version` is older than its
  source row's freshness signal.
- **Status unavailable** — the status read failed or the deployed build predates the surface: the
  banner MUST claim nothing (never a false "Geleverd" *and* never a false "Nog niet geleverd").
- **Origin note** — retired with this spec (T5.8); the verbatim report lives in the Introduction.

## Requirements

### Requirement 1 — Stop reporting self-authored config rows as projections

**User story:** As a Tenant Admin, I want the projection banner to list only data that is actually
projected, so that a green "Geleverd" badge means something.

**Acceptance criteria**

- 1.1 The banner SHALL NOT render a row for `config#fields` (**Veldoverlay**) or `config#mail`
  (**E-mail**). Both are SAM-authored (`PUT /members/config/{fields,mail}`) and have had **zero**
  Flask projection since Members/04 (`projection_sync.py` emits no `config#*` rows).
- 1.2 The banner SHALL NOT render a row for `config#scope` (**Scope-dimensies**) either: Members/04
  Req 3 retired its Flask builder, so its status is the same category error as 1.1. The scope data
  that *is* projected is the per-user grant set (Requirement 2.2), and that is what the banner
  reports instead.
- 1.3 `config#views` (**Weergavecontexten**) SHALL remain absent. The row is retired
  (`_projection_views_cleanup.py`); no surface may reintroduce it. The stale `views` entries in
  `StaticConfigStatusProvider._CONFIG_IDS` (`sam/members/domain/config_status.py`) and in the
  frontend `CONFIG_LABELS` are residue to remove under Requirement 5.
- 1.4 **D1 — DECIDED (2026-12-09): REMOVE the `config#scope` row.** The reporter's "For
  scope-dimensions I am not sure" is resolved by the same reasoning as 1.1/1.2: `config#scope` has no
  projection step since Members/04, so it SHALL NOT be shown as a projection. The alternative — a
  single informational "loaded config version" row — is **rejected** and SHALL NOT be built.
- 1.5 No requirement here changes who authors any `config#*` row (steering `38` rule 4: the SAM
  plane stays the sole author) and none deletes `config_status` from the module payload — it stays
  as the rule-4 "what version the module loads" fact; it simply stops being *presented* as a
  projection status.

### Requirement 2 — Report the genuinely projected record classes as expected-vs-delivered

**User story:** As a Tenant Admin, I want to see whether the role and scope assignments I just saved
in Flask have actually reached the module, so that a user never silently keeps or loses access.

**Acceptance criteria**

- 2.1 The status surface SHALL report **two record classes**: `roles`
  (`role#<email>#<role>`, source MySQL `user_tenant_roles`) and `scope_grants`
  (`scopegrant#<email>#<dimension>`, source MySQL `user_tenant_scope` filtered to module
  `MEMBERS`).
- 2.2 For each class it SHALL expose at minimum: `expected`, `delivered` (rows both PRESENT and
  still expected), `missing`, `stale`, `orphaned` (present but no longer expected — removed-grant
  residue that still grants access), `version_max`, and `in_sync` (`missing == 0 && stale == 0 &&
  orphaned == 0`).
- 2.3 For `scope_grants` it SHALL additionally expose a per-dimension breakdown
  (`{dimension: {label, expected, delivered}}`), the `label` being the tenant-authored per-language
  label from the `config#scope` vocabulary (empty when unauthored), so a single lagging dimension
  (e.g. `region`, shown as *Regio*) is visible instead of averaged away.
- 2.4 A class with `expected == 0` (tenant has no roles / no grants) SHALL resolve to a complete,
  explicit "0 / 0 — in sync" state, never a missing row and never an error (empty-is-valid).
- 2.5 A missing or unreadable projection SHALL resolve to `delivered: 0` **with** the expected
  count, so the banner can say "not yet delivered" truthfully; it MUST NOT raise.
- 2.6 The counts SHALL be tenant-scoped: every read is bounded to the verified tenant's partition
  (steering `35`/`39`, `dynamodb:LeadingKeys`); cross-tenant rows are structurally unaddressable.

### Requirement 3 — One authoritative, read-only status endpoint on the Flask plane

**User story:** As a maintainer, I want a single place that knows both halves of the comparison
(MySQL expected + DynamoDB delivered), so the SPA does not stitch a drift verdict from two calls.

**Acceptance criteria**

- 3.1 A new tenant-scoped endpoint SHALL serve the status:
  `GET /api/tenant-admin/projection/status`, guarded exactly like its sibling
  `POST /api/tenant-admin/projection/resync` (`@cognito_required(required_roles=["Tenant_Admin"])`
  + `@tenant_membership_required()`), tenant taken from the **verified context, never the body**.
- 3.2 The response SHALL carry `{success, tenant, module, record_classes: {roles, scope_grants}}`
  per Requirement 2, plus an `as_of` UTC timestamp.
- 3.3 The endpoint SHALL be **read-only**: it issues only SELECTs against MySQL and only
  `Query`/`get_item` against the projection table. It MUST NOT write, MUST NOT trigger a sync, and
  MUST NOT call `ProjectionSync.sync_administration` (that is the resync action's job).
- 3.4 Status computation SHALL reuse the existing seams rather than re-deriving them: MySQL
  expected counts via the `SourceProvider`/`TenantSource` source seam
  (`backend/src/services/_projection_source.py`), projection reads via the Flask-plane
  `services/projection_reader.py`; the grant-expansion rule SHALL reuse the
  `user_tenant_scope.scopes` parsing already implemented by
  `services/_projection_scopegrant.py::build_scopegrant_rows`.
- 3.5 The endpoint SHALL NOT read MySQL per user row in a loop over users (no N+1): counts come from
  aggregate reads of the two small tenant-scoped tables.
- 3.6 A failure to read the projection SHALL answer an error payload the SPA can distinguish from
  "not yet delivered", using the standard contract
  (`backend/src/routes/error_responses.py`), never a silent 200 with fabricated zeros.

### Requirement 4 — Banner presentation (nl/en, honest, no false claims)

**User story:** As a Tenant Admin, I want the banner's words and badges to match the data, in my
language.

**Acceptance criteria**

- 4.1 The banner SHALL render exactly the classes returned by the status endpoint, in a fixed order
  (`roles`, `scope_grants`), with Dutch and English labels and no hardcoded config ids. The wording
  SHALL address the Tenant Admin's own data — **Gebruikers rollen** / *User roles* and
  **Gebruikers scope** / *User scope* — and a dimension SHALL be shown under its tenant-authored
  label (resolve order active locale → `en` → `nl` → a **readable form of the key**, e.g. *Region*
  for `region`), never the bare storage token.
- 4.2 A class in sync SHALL show a green delivered state; drift SHALL show amber/grey with
  `delivered` **of** `expected` (e.g. `28 / 30`) and the missing/stale count, never a bare green.
- 4.3 `status unavailable` (fetch failed, or the deployed Flask build predates the endpoint) SHALL
  render nothing rather than a false claim — preserving the current "claim nothing" posture.
- 4.4 The banner SHALL NOT trigger a sync (no write-on-render). The drift remedy is the existing
  server action `POST /api/tenant-admin/projection/resync`. Surfacing that as a UI affordance is
  **out of scope** here — the editor's existing `Re-sync now` button resyncs the Flask scope
  MIRROR (SAM `config#scope` → `members.scope_dimensions`), which is a different recovery path —
  and is recorded as a follow-up candidate.
- 4.5 Timestamps SHALL keep the existing explicit-UTC formatting behaviour
  (`formatVersion`: show the stored UTC value **and** the viewer's local equivalent) so a CEST
  viewer cannot misread freshness.

### Requirement 5 — Retire the stale naming, docstrings and residue that assert the old model

**User story:** As a maintainer, I want the code's own words to stop contradicting reality, so the
next reader does not re-derive the retired projection model.

**Acceptance criteria**

- 5.1 UPDATE the docstrings that still state that the `members.*` config "is authored on the
  Flask/MySQL plane and projected one-directionally into `config#scope` / `config#fields` /
  `config#mail`" (`sam/members/domain/config_status.py` module docstring,
  `sam/members/repository/_config_reader_base.py::get_config_status`) to the post-Members/04
  end-state: SAM-authored, no projection.
- 5.2 REMOVE `views` from `StaticConfigStatusProvider._CONFIG_IDS` (the real reader can never report
  it) and from the frontend `CONFIG_LABELS`; a consistency test SHALL pin the static provider's id
  set to the reader's.
- 5.3 UPDATE the frontend module docstring of the banner and of `getMembersConfigStatus` (whose
  delivered/loaded framing is the retired premise) to the new meaning; delete the client read if
  Requirement 4 makes it dead.
- 5.4 By the governance definition-of-done, verify that no steering statement now contradicts the
  implementation (steering `38` rule 4 already describes SAM-authored config + identity grants as
  the projected classes) and record that verification in `design.md`; no steering edit is expected.

### Requirement 6 — Tests on every plane that changes

**User story:** As a maintainer, I want a test per plane so the new truth cannot silently regress to
the old banner.

**Acceptance criteria**

- 6.1 **Flask unit/integration**: the new endpoint's contract — tenant-scoping, the two classes, the
  per-dimension breakdown, `expected == 0` empty-is-valid, projection-read failure → error payload,
  and a **no-write** assertion (a fake table raising on any `put_item`/`delete_item`).
- 6.2 **SAM**: `get_config_status` stays contract-stable for the ids it reports, and the static vs
  real id sets agree (5.2); a test asserts the module still exposes `config_status` (rule-4
  observability) although the banner no longer presents it.
- 6.3 **Frontend**: the banner renders rows **only** for `roles` and `scope_grants` (an explicit
  negative assertion: no `Veldoverlay` / `E-mail` / `Scope-dimensies` text), the drift rendering
  (`N / M`), the unavailable → renders-nothing path, and nl/en labels.
- 6.4 **Regression**: an explicit test that a `config_status` map containing `fields`/`scope`/`mail`
  produces **no** banner rows — the exact defect this spec fixes.
- 6.5 Every changed plane's suite is green: `backend/tests/unit/…`, `sam/tests/…`, the Members
  `__tests__/…` Vitest suites, and the translation-completeness check if a label key is added.

### Requirement 7 — All-planes delivery and CI/CD surface (steering 40 + 43)

**User story:** As a maintainer, I want the change to ship through the codified pipeline with every
touched plane updated in the same release.

**Acceptance criteria**

- 7.1 The planes are enumerated and each gets a task: SAM module (`sam/members/**`), Flask/MySQL
  (`backend/src/**`), React frontend (`frontend/src/**`), and the admin-facing UI copy — no plane is
  deferred to "later".
- 7.2 No UI anywhere still presents a `config#*` row as projected (grep-verifiable: no
  `Veldoverlay` / `E-mail` label inside a projection-status surface).
- 7.3 Quality gates per steering `43`: per-PR CodeQL + GitGuardian, the nightly Full Test Suite,
  Backend/Frontend CI when re-enabled.
- 7.4 Branch→env: `test` → TEST, `main` → PRODUCTION, through the deploy workflows the changed paths
  already trigger (SAM module deploy for `sam/**`, the Railway/Flask deploy for `backend/**`, the
  Pages deploy for `frontend/**`) — never a hand-typed deploy. Any workflow / `samconfig.toml` /
  IAM-OIDC change is its own task (none expected).
- 7.5 The `test → main` promotion is the production-release gate.

## Out of scope

- Changing **who authors** `config#*` rows (SAM-owned, steering `38` rule 4) or reintroducing any
  Flask config projection.
- Changing projection freshness semantics (ODx4a per-row versioning), the reconcile sweep, or the
  `POST /projection/resync` behaviour.
- Removing `config_status` from the module's `GET /members/field-config` payload (1.5 keeps it).
- Any MySQL schema/migration change; the endpoint is read-only over existing tables.
- A general "projection dashboard" for other modules (FIN/STR/ZZP/Commerce) — if wanted, that is a
  separate `Common/Serverless-applications/` spec; this spec builds the Members surface only.
- Backfilling or repairing existing drift — the endpoint reports it; the operator's remedy stays
  `Re-sync now`-style resync (`POST /api/tenant-admin/projection/resync`).
- A UI affordance for the projection resync (the button/refetch flow) — the endpoint exists and is
  tested; wiring it into the banner is a follow-up candidate.
- Changing the `role#` row version source so role STALENESS becomes provable
  (`DatabaseSourceProvider` selects only `email, role` today). Role COUNT drift is covered; the
  version-source change is a projection-semantics change with its own rollback story — follow-up.

## Cross-references

- Prior specs: `Members/_archive/02 - members-config-sam-owned-write-path` (SAM-owned write path),
  `Members/_archive/04 - config-builder-end-of-band-cleanup` (config#* builders deleted; zero Flask
  `config#*` projection), `Members/_archive/01 …/s5b-members-runnable-in-spa` (scopegrant# contract,
  ODx4a freshness), `Common/Serverless-applications/multi-tenant/s3-claims-and-projection`.
- Code — SAM: `sam/members/domain/config_status.py`,
  `sam/members/repository/_config_reader_base.py`,
  `sam/members/domain/_membership_writes_fieldconfig.py`,
  `sam/members/handler/_providers.py`. Flask: `backend/src/services/projection_sync.py`,
  `_projection_source.py`, `_projection_scopegrant.py`, `projection_reader.py`,
  `backend/src/routes/tenant_admin_scope.py` (the resync sibling),
  `backend/src/routes/error_responses.py`. Frontend:
  `frontend/src/components/TenantAdmin/MembersConfig/MembersConfigStatus.tsx`,
  `MembersConfigEditor.tsx`, `frontend/src/services/membersConfigService.ts`,
  `frontend/src/services/tenantAdminApi.ts`.
- Steering: `35-sam-module-architecture-sam.md`, `36-config-and-parameters.md`,
  `38-sam-module-field-config.md` (rule 4), `39-backend-data-access-sam-dynamodb.md`,
  `40-spec-workflow.md`, `43-cicd-deploys.md`, `30`/`31` (Flask plane), `32`/`33` (frontend), `34`
  (backend tests).
- End-user documentation (T5.3 — delivered): `docs/docs/tenant-admin/members-config.md` + `.en.md`
  (mkdocs nav: *Tenant Beheer → Ledenconfiguratie*, i18n pair) document the field-configuration
  screen AND the projection-status states + remedies; entry points added in
  `docs/docs/tenant-admin/index.md` / `index.en.md`. Conventions per
  `.kiro/specs/Common/end-user-documentation/`.

## Open decisions

| ID | Decision | Resolution | Status |
| --- | --- | --- | --- |
| **D1** | Does the retired `config#scope` row stay visible as an informational *loaded* version (Req 1.4)? | **REMOVE it** — no projection step since Members/04; the projected scope data is `scopegrant#` (Req 2). The informational-row alternative is rejected. | **Decided 2026-12-09** |
| **D2** | Does the banner component keep the name `MembersConfigStatus`, or become `MembersProjectionStatus`? | **RENAME** to `MembersProjectionStatus` (file + component + test); "config status" asserted the retired premise. | **Decided 2026-12-09** |
| **D3** | Keep `config_status` in the module payload (unused by the UI after this change)? | **KEEP** — it remains steering `38` rule 4's read-side loaded-version fact and a support diagnostic; it simply stops being rendered as a projection. | **Decided 2026-12-09** |