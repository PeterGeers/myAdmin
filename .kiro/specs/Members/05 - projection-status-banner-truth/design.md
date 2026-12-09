# Design Document — Projection-status banner truth (Members 05)

**Status:** Draft (design-first). Companion: `requirements.md`, `tasks.md`.

## 1. Current state — evidence

`MembersConfigStatus` (`frontend/src/components/TenantAdmin/MembersConfig/MembersConfigStatus.tsx`)
is presentation-only. It renders `config_status` from the module's `GET /members/field-config`.
Three facts were read from the code, not assumed:

| Layer | Fact | Location |
| --- | --- | --- |
| SAM reader | `get_config_status` reports **exactly three** ids: `scope`, `fields`, `mail` | `sam/members/repository/_config_reader_base.py:168-210` |
| SAM static provider | `_CONFIG_IDS = ("scope", "fields", "views", "mail")` — `views` can never be reported → stale residue | `sam/members/domain/config_status.py:67` |
| SAM response | `config_status` is emitted into the field-config payload | `sam/members/domain/_membership_writes_fieldconfig.py:183` |
| Flask sync | `ProjectionSync` emits **zero** `config#*` rows; it writes `tenant` / `module#` / `role#` / `scopegrant#` only | `backend/src/services/projection_sync.py:78-88` |
| Flask sources | `TenantSource` carries `tenants`, `tenant_modules`, `user_tenant_roles`, `user_tenant_scope` | `backend/src/services/_projection_source.py:21-47` |
| Flask grants | `build_scopegrant_rows` expands `user_tenant_scope.scopes` per dimension, module-filtered `MEMBERS` | `backend/src/services/_projection_scopegrant.py` |
| Flask roles | one `role#<email>#<role>` item per `user_tenant_roles` row | `backend/src/services/projection_builder.py:371-390` |
| Frontend labels | `CONFIG_LABELS` = fields/scope/views/mail; `CONFIG_ORDER` = `MEMBERS_PARAM_TO_CONFIG_ID` (`fields`,`scope`) + `mail` | `MembersConfigStatus.tsx:34-45`, `membersConfigService.ts:46-49` |

**Conclusion.** The banner's premise ("Flask projects the config; the module shows what it
received") has been false since Members/04. `config#scope` / `config#fields` / `config#mail` are
written and read by the same plane, so their "delivered" state is tautological. The projected data
the admin needs a staleness signal for — `role#` and `scopegrant#` — is absent from the banner.

## 2. Decisions

### D1 — `config#scope` row (Req 1.4) — **DECIDED 2026-12-09: remove**

- Option A: **remove** the row. It has no projection step; leaving it makes one row of the banner
  meaningless while the others are honest, which is worse than an honest pair.
- Option B (rejected): keep it, labelled "loaded config version" and explicitly not a projection.
  Preserves the "which scope vocabulary is the module serving" fact, at the cost of a second banner
  concept.
- **Decision: A — CONFIRMED.** `config#scope` is not rendered. The scope vocabulary's staleness is
  already covered by the existing `plane === 'mirror'` warning path in
  `MembersConfigEditor.tsx:200-202` (SAM authoritative, Flask `members.scope_dimensions` mirror
  stale → resync armed). Option B SHALL NOT be built.

### D2 — component identity — **DECIDED 2026-12-09: rename**

`MembersConfigStatus` → **`MembersProjectionStatus`** (file
`frontend/src/components/TenantAdmin/MembersConfig/MembersProjectionStatus.tsx`, component, test
suite). The old name
asserts the retired premise; steering `40` ("no UI anywhere still reflects the pre-change model")
applies to names as much as to copy. `formatVersion` (explicit UTC + local) is preserved verbatim.

### D3 — keep `config_status` in the module payload — **DECIDED 2026-12-09: keep**

Steering `38` rule 4 requires a read-side delivered/loaded status for `config#*`; the field stays as
that fact (and as a diagnostic for support), it simply stops being *rendered as a projection*. This
also keeps ~7 SAM fixtures and the `MembersConfigEditor` mocks untouched on that field.

### D4 — where the comparison lives

- Option A: SPA calls the module (delivered) **and** a Flask endpoint (expected) and diffs locally →
  two round-trips, duplicated counting rules, drift logic in the browser. Rejected.
- Option B: module reports delivered counts only → cannot claim drift. Rejected (weakest).
- Option C: **one Flask endpoint** reads MySQL (expected) + DynamoDB (delivered) and answers the
  verdict. **Chosen.** The Flask plane already owns both seams (`_projection_source.py`,
  `projection_reader.py`) and already hosts the sibling `/projection/resync` route, so the new route
  is the same pattern, not a new concept.

## 3. Architecture / data flow

```
 MySQL (system of record)                 DynamoDB governance_projection
   user_tenant_roles  ──ProjectionSync──▶  role#<email>#<role>
   user_tenant_scope  ──(odx4a versions)─▶ scopegrant#<email>#<dimension>
        │                                        │
        └───────────┐                ┌───────────┘
                    ▼                ▼
   GET /api/tenant-admin/projection/status   (Flask, READ-ONLY)
        expected = source counts   delivered = projection counts
                    │
                    ▼
   MembersProjectionStatus (SPA banner)   ──"Re-sync now"──▶ POST /projection/resync (existing)
```

`config#*` rows are deliberately **not** in this diagram: they flow SAM-write → SAM-read, and the
banner no longer presents them.

## 4. API contract — `GET /api/tenant-admin/projection/status`

Guards: `@cognito_required(required_roles=["Tenant_Admin"])` + `@tenant_membership_required()`,
tenant resolved from the verified context (mirrors `resync_projection`,
`backend/src/routes/tenant_admin_scope.py:314`). Module is fixed to `MEMBERS` for this spec.

```jsonc
{
  "success": true,
  "tenant": "h-dcn",
  "module": "MEMBERS",
  "as_of": "2026-12-09T15:00:00+00:00",       // UTC, server clock
  "record_classes": {
    "roles": {
      "expected": 12,
      "delivered": 12,
      "in_sync": true,
      "missing": 0,                            // expected - delivered, floored at 0
      "stale": 0,                              // delivered rows older than their source row
      "orphaned": 0,                           // present but no longer expected (residue)
      "version_max": "2026-12-01T09:12:44"     // newest real version; null when none/0-sentinel
    },
    "scope_grants": {
      "expected": 30,
      "delivered": 28,
      "in_sync": false,
      "missing": 2,
      "stale": 1,
      "orphaned": 1,
      "version_max": "2026-11-28T17:03:11",
      "dimensions": {
        "region": { "expected": 18, "delivered": 17 },
        "afdeling": { "expected": 12, "delivered": 11 }
      }
    }
  }
}
```

- `dimensions` keys come from the union of the source vocabulary and the delivered rows, so a
  dimension that exists only in MySQL still appears (`delivered: 0`) — the failure mode the admin
  most needs to see. Each entry also carries the **tenant-authored `label` map** (`{nl, en}`, read
  from the `config#scope` vocabulary) so the UI shows *Regio* instead of the raw `region` key; an
  unlabelled dimension ships an empty map and the UI falls back to the key. `version_max` is `null`
  when the only signal is the writer's `0` sentinel (a source table with no version column — every
  `user_tenant_roles` row today), so the UI never renders a meaningless "loaded version: 0".
- `delivered` counts rows that are BOTH present and still expected (the honest "N of M");
  `orphaned` counts present rows the source no longer expects — removed-grant residue the reconcile
  sweep has not yet deleted, which still grants access and therefore breaks `in_sync`.
- `in_sync` is `missing == 0 && stale == 0 && orphaned == 0`; it is a server-computed verdict so
  two clients can never disagree about the same tenant.
- `stale` is only ever claimed when the pair of versions is *provably* ordered; an incomparable
  pair (e.g. an integer source version versus an ISO-string delivered one) counts as not-stale
  rather than raising — a status surface must never 500 on legacy data.
- No `config_status` in this payload: the module's payload keeps its own (D3).

## 5. Counting rules (single implementation, server-side)

| Class | Expected | Delivered |
| --- | --- | --- |
| `roles` | `len(TenantSource.user_tenant_roles)` (one projected item per row) | count of `RECORD_TYPE_ROLE` items in the tenant partition |
| `scope_grants` | `Σ` over `user_tenant_scope` rows (module == `MEMBERS`) of `len(scopes)` **after the same parse `build_scopegrant_rows` applies** — the `*` all-access value counts as one row | count of `scopegrant#…` items; per-dimension keys from `split_sort_key` id parts |

`stale`: a delivered row whose `version` is strictly less than the freshness signal of its source
row (`updated_at` / `version` / `revision` / `modified_at`, per `_SCOPEGRANT_VERSION_FIELDS` in
`_projection_scopegrant.py`). Roles use `_extract_version(role_row)`
(`projection_builder.py`), grants use `_scopegrant_version(...)` — the same functions the sync
uses, so the status cannot drift from the writer.

**Reuse, not re-derivation (Req 3.4) — AS BUILT.** The expected grant set is produced by calling
`build_scopegrant_rows` itself (with the status reader injected for the `config#scope` vocabulary),
so deny-by-default, enum validation, the `*` wildcard and the ODx4a per-row version all come from
the writer's own code — no helper extraction was needed (task T1.1 was superseded by this stronger
reuse). Role versions come from `projection_builder._extract_version`, the same function the sync
uses.

**Known limitation — role freshness.** `DatabaseSourceProvider` selects only `email, role` from
`user_tenant_roles`, so a role row carries no version column and `_extract_version` returns the
default marker for every role. Role **count** drift is therefore fully detected, but role
**staleness** can never be proven and stays 0. Changing that means changing the writer's version
source for `role#` rows (a projection-semantics change, with its own migration/rollback story), so
it is deliberately out of scope here and recorded as a follow-up candidate.

**Cheapness (Req 3.5):** expected counts come from two tenant-scoped SELECTs
(`user_tenant_roles`, `user_tenant_scope WHERE module='MEMBERS'`), both small per tenant; delivered
counts come from ONE `Query` on the tenant partition (the Flask-plane `ProjectionReader` already
caches per invocation). No per-user query loop.

## 6. Frontend design

- `MembersProjectionStatus` props: `{ status?: ProjectionStatus; lang: 'nl' | 'en' }` from
  `getMembersProjectionStatus()` (`tenantAdminApi.ts`, next to `resyncProjection`).
- Rows are **derived from `record_classes`**, never from a hardcoded id list — a class the server
  stops reporting disappears without a frontend change.
- Labels (chosen after the live TEST inspection rejected "Rollen"/"Scopedoelen"): `roles` →
  **Gebruikers rollen** / *User roles*; `scope_grants` → **Gebruikers scope** / *User scope*; badges
  *Geleverd* / *Delivered* (in sync), *Achter* / *Behind* (drift), *Nog niet geleverd* / *Not yet
  delivered* (`delivered: 0`, `expected > 0`). Title stays *Projectiestatus* / *Projection status*.
- Drift row renders `28 / 30` plus `2 ontbrekend, 1 verouderd` / `2 missing, 1 stale`; the
  per-dimension breakdown renders as sub-rows only when `dimensions` is present, each under its
  tenant-authored label with the platform resolve order **active locale → `en` → `nl` → a readable
  form of the key** (so a dimension authoured before label carry-through never shows `region`).
- `status unavailable` (fetch error, or the endpoint missing → 404 on an older deploy) → `return
  null` (Req 4.3), matching today's posture.
- No sync on render. The editor's existing `Re-sync now` button is the **scope-mirror** resync
  (SAM `config#scope` → Flask `members.scope_dimensions`), which is a different recovery path; the
  projection-drift remedy is the server action `POST /api/tenant-admin/projection/resync`
  (`resyncProjection()` in `tenantAdminApi.ts`), which currently has **no** UI affordance. Adding
  one is out of scope for this spec (follow-up candidate, see requirements "Out of scope").

## 7. Correctness properties

1. **Tenant isolation** — for any two tenants A ≠ B, a status request for A never causes a read or a
   count that could include a B item (the partition key is the boundary; IAM `LeadingKeys` is
   defense in depth).
2. **Read-only** — every call performs zero `put_item` / `delete_item` / MySQL writes; a fake table
   that raises on write must never be reached (test-enforced).
3. **Verdict honesty** — `in_sync == true` ⇒ `delivered == expected` AND `stale == 0`. A class whose
   projection read failed is never reported as in sync (Req 3.6 error payload instead).
4. **Count-consistency with the writer** — for every source set S, `expected(S)` computed by the
   endpoint equals the number of items `ProjectionSync` would emit for S (property test over
   generated `user_tenant_roles` / `user_tenant_scope` rows, using the builder as the oracle).
5. **Empty is valid** — a tenant with no roles and no grants returns both classes with
   `expected == delivered == 0`, `in_sync == true`, never an error and never a missing key.
6. **No banner false claim** — with any `config_status` payload (including the legacy
   fields/scope/mail map), the banner renders zero rows (regression property, Req 6.4).

## 8. Error handling

- Projection read failure → `error_payload(...)` (`backend/src/routes/error_responses.py`) as a 503
  (`service unavailable`) with the tenant echoed, so the SPA shows "status unavailable" rather than
  "0 delivered".
- Missing datastore configuration (fail-fast env, steering `31`) → 500 with the standard payload;
  the banner still claims nothing.
- A tenant the caller has no verified membership in → 403 via `tenant_membership_required` (never a
  silent empty success, which would read as "in sync" for a tenant that is not the caller's).

## 9. Planes touched (steering 40, "all-planes delivery")

| Plane | Change | Task |
| --- | --- | --- |
| Flask / MySQL | new read-only `/projection/status` route + status service + shared parse helper | T1.x, T2.x |
| SAM module | `StaticConfigStatusProvider._CONFIG_IDS` residue, docstrings, id-set consistency test (no behavioural change to `get_config_status`) | T3.x |
| React frontend | banner renamed and retargeted at `record_classes`; dead `getMembersConfigStatus` client path removed; nl/en copy | T4.x |
| Data / projection | none (read-only; no migration, no backfill) | — |
| Admin UI copy | banner labels no longer name configs as projections | T4.x, T5.2 |

## 10. Governance verification (Req 5.4)

Read and cross-checked:

- `38-sam-module-field-config.md` rule 4 already states the end-state ("A module's `config#*` rows
  are authored DIRECTLY by the module … `ProjectionSync` emits ZERO `config#*` rows — only identity
  GRANTS (`role#`/`scopegrant#`) still project from MySQL") → **no steering edit needed**; this spec
  brings the UI in line with what steering already declares.
- `36-config-and-parameters.md` (versioned rails) is unaffected: no version scheme changes.
- `39-backend-data-access-sam-dynamodb.md` (Change-Op write contract) is unaffected: this change is
  read-only on the SAM plane.
- `40-spec-workflow.md` lifecycle/areas complied with: new active spec in `Members/`, area
  `README.md` index row added, `.config.kiro` `"status": "active"`.

**Residual doc debt found (fix under T3.1/T3.2, not a steering defect):** the module docstrings of
`sam/members/domain/config_status.py` and `_config_reader_base.py::get_config_status` still describe
the retired Flask-projection model, and `StaticConfigStatusProvider._CONFIG_IDS` still lists `views`.

## 11. Testing strategy

- **Flask** (`backend/tests/unit/`): contract tests for the route + a status service with injected
  fakes (in-memory source rows, fake projection table). Property test for design §7 property 4
  (count-consistency) using the builder as oracle. Read-only test: a fake table raising on any write
  is never reached.
- **SAM** (`sam/tests/`): id-set consistency (`StaticConfigStatusProvider._CONFIG_IDS` ⇄ reader
  ids), `config_status` still present in the field-config payload, banner-irrelevant fields
  untouched.
- **Frontend** (Vitest, `MembersConfig/__tests__/`): rewrite `MembersConfigStatus.test.tsx` →
  `MembersProjectionStatus.test.tsx` (roles/scope rows, drift copy, per-dimension sub-rows,
  unavailable→null, nl/en) and add the negative regression (legacy `config_status` ⇒ zero rows).
- **Cross-plane**: update `MembersConfigEditor.test.tsx` fixtures that assert the old banner text.