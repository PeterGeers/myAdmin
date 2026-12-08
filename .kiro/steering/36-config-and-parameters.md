---
inclusion: auto
---

# Config & parameters — stored, used, shared across planes

Convention for any configuration/parameter, on the Flask plane and/or projected to SAM. Follow it
instead of inventing a config store or a tenant-name branch.

## The model

**MySQL `parameters` is the single source of truth for Flask-authored config. Flask authors it; SAM
reads a one-directional projection. Never two writers for that config.**

> **Carve-out — SAM-owned config is authored AND owned by SAM.** No Flask writer, no Flask→SAM
> projection; SAM writes its values on the governance projection table via the Change-Op path.
> Canonical case: page look-and-feel (below). The projection interface proved too weak to depend on
> for config SAM must author itself (Members 15).

## Rules

1. **One store, scoped.** Config lives in `parameters`, resolved user → role → tenant → system →
   code-default via `ParameterService`; every parameter is defined in `parameter_schema.py` (`type`,
   `default`, `required`, `options`, `visible_when`). No parallel config store.
2. **Data vs strategy.** Most config is DATA (currencies, prefixes, thresholds) — read and use it.
   When a value must SELECT code, give it an `options` list and dispatch via a resolver;
   `services/storage_resolver.py` is the template. **Config chooses; code runs.** Never a
   `if tenant == ...` branch (currently absent on the Flask plane — keep it absent).
3. **Flask writes, SAM reads (one-directional) — for FLASK-AUTHORED config.** Flask is the only
   writer; the value is projected into `governance_projection` by `ProjectionSync` (e.g. `config#...`
   rows) and read by the module's projection reader — a Lambda NEVER queries MySQL at request time
   (ADR 0005/0006). New SAM-consumed Flask config = a new projected `config#<name>` row, same rails.
   **Exception:** SAM-owned config (look-and-feel) is SAM-authored with no projection;
   `config#fields` is mixed — `fields`/`overrides` follow the projection, `look_and_feel` is SAM-owned.
4. **Validate at the seam.** Reject invalid config on save (the `members.*` params do it in
   `services/members_config_validation.py`, surfaced as a 400); a bad value never reaches projection.
5. **No shared code across planes.** `backend/src` and `sam/` are separately packaged and MUST NOT
   import each other. Where both must agree on a vocabulary (param `options` vs a SAM registry key),
   keep one source and enforce agreement with a test.

## Tenant-configurable BEHAVIOR — selection order

- **(preferred) a config value selects a registered generic strategy** (`storage_resolver` shape:
  safe default, no tenant literal).
- **(only for genuinely bespoke logic)** a tenant-keyed hook registry with safe generic defaults
  (SAM `TenantHookRegistry` / `HookName`); the core never branches on the tenant (Property 5).
- **(never)** `if administration == "<tenant>"`. Data-only differences stay in `ParameterService` /
  `FieldConfigMixin` / `FUNCTION_REGISTRY`.

## SAM-owned config: page look-and-feel (presentation)

Three layers, strictly one-directional (values → generator → render). NOT a `parameters` row, NOT
Flask-authored, NOT projected.

- **Layer 1 — stored VALUES (SAM-authored).** Values (never CSS) live in a named `look_and_feel`
  slice on the SAM-owned `config#fields` row — a presentation slice, not a field attribute and not
  mixed into `fields`/`overrides`. Authored values-only via ONE version-conditional Change-Op
  (`MembersConfigWriteRepository.apply_ops`; `config#fields` is in `_WRITABLE_CONFIG_IDS`). Ten
  attributes: `color_primary`, `color_accent`, `font_heading`, `font_body`, `base_spacing`,
  `border_radius_global`, `shadow_style`, `logo` (URL/asset ref, never inline binary),
  `header_title` (escaped text), `columns` (bounded enum 1..4). Values-only, by domain identity.
- **Layer 2 — the SAM-owned CSS generator.** A pure, deterministic, page-type-agnostic
  `render_page_styles(values) -> PageStyles` in `sam/shared/page_styles/`: same values → same CSS,
  no page state; absent attribute → SAM default; unsupported → rejected. No Flask
  `landing_page_styles` module and no vendored layer copy.
- **Layer 3 — publish wiring.** `ApplicationPublishService.publish` resolves the Layer-1 values, runs
  Layer 2, passes `branding=<styles>` into `render_application_form_page`, baking CSS into the
  artifact; a Layer-2 failure writes nothing and leaves the published page intact.

The admin live preview is a second Layer-2/3 implementation (React, in-browser) kept in parity with
the Python output by a shared fixture — two implementations by design, not one shared renderer.

Rules: SAM authors/owns it (no projection); values-only at Layer 1 (generated CSS goes stale); the
generator is page-type-agnostic (the page type lives in the caller, and a page type reuses this by
storing its own `look_and_feel` slice — no generic `Page` entity until a second consumer); tenant
isolation via the `tenant_id`-PK repository + verified identity (structural only — there is no IAM
`LeadingKeys` backstop), `members:admin`-gated.
**Legacy rows:** pre-existing `config#fields` rows have NO `look_and_feel` parent map, so the FIRST
authoring write must be a WHOLE-SLICE set/copy (`SET look_and_feel = :snapshot`); later
single-attribute SETs then work normally.

## Convergence — where tenant-specific behavior lives

- **(C) DEFAULT — config-selected generic handler** (data + `options` + resolver). Preferred shape.
- **(B) ONLY un-configurable logic — tenant-keyed registered hook** with a safe default.
- **(A) NEVER — tenant-name branch** on any plane (currently absent on Flask — keep it that way).
- **Data stays (D):** generic services parameterized by `administration`/`tenant_id`, never a fork.

Proven template: `storage_resolver.resolve_storage_provider`. Enforcement: `scripts/fallback_lint.py`
+ the per-plane suites. Default to (C), justify (B), never (A).

## Related

- DB connections / `railway-db.sh` / migrations → `#database` skill (rules here, how-to there).
- Entitlement/backing selection → `MODULE_REGISTRY`; MySQL data rules → `31`; SAM plane → `35`.
- Look-and-feel detail → Members 15 `sam-page-look-and-feel`; Change-Op + resolved-view rules →
  `39-backend-data-access-sam-dynamodb.md`; the projection ADR → `docs/decisions/0005-two-pool-identity-mysql-system-of-record-one-directional-projection.md`.
- Admin-surface registry (`flask`/`module` namespace ownership) →
  `.kiro/specs/Common/Tenant/admin-surface-registry/`.
