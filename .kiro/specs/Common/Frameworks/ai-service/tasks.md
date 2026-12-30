# Implementation Plan — AI Service (Phase A: unify)

**Status:** Ready for Implementation — tasks not started.

**Planes (steering 40 "all-planes"):** Flask `backend/src/**` ✅ · SAM `sam/shared/ai/**` ✅ ·
docs/steering ✅ · frontend `frontend/src/**` — **no change** (no UI in Phase A) · data/migrations —
**no change** · CI/CD — existing pipelines only, no new workflow.

## Phase 1 — Manifest and loaders (✅ done — `a47f5ff1` + D14 `9e382bb4`)

- [x] T1.1 Canonical manifest `backend/src/services/ai_models.json` (5 FIN profiles in their current
      order + `template_improve`, overrides, `allowed_models`, `max_cost_tier`, `policy`,
      `price_per_mtok`) **with the D14 refresh applied** — 10 live models, no `retired: true` entry,
      header `catalogue_verified_at: "2026-12-30"` + `catalogue_source` — design §4/§2.1.
  - [x] Mirrored byte-identically to `sam/shared/ai/ai_models.json` (parity test asserts it).
  - [x] Every id confirmed against `GET https://openrouter.ai/api/v1/models` (2026-12-30).
- [x] T1.7 **D14 as its own reviewable commit** (`9e382bb4`) — the retired → live refresh kept apart
      from the refactor (`a47f5ff1`); message lists the replacements + the revived `recommendation`.
- [x] T1.2 Flask loader `backend/src/services/ai/manifest.py` — load + eager validation (unknown
      model, duplicate key, override outside chain, chain ⊄ `allowed_models`, cost_tier >
      max_cost_tier, `free` without `:free`/router evidence, `policy ∈ {quality, cost}`), exposes
      `MODELS`, `PROFILES`, `MANIFEST_META`, `resolver`, `load_manifest`.
- [x] T1.3 `backend/src/services/ai_model_registry.py` is a thin re-export of `ai.manifest` (same
      public names/dataclasses/exceptions/`resolver`). Callers unchanged; the two registry count
      assertions were updated (11 models in the intermediate commit → 10 after D14; 6 profiles).
- [x] T1.4 SAM loader `sam/shared/ai/registry.py` — independent implementation, same vocabulary +
      validation (`AIRegistry`, `registry` singleton, `load_registry(path)`).
- [x] T1.5 Tests: `backend/tests/unit/test_ai_manifest_parity.py` (parity, free-evidence rule,
      retired-no-price, 12 fail-fast loader cases) + `sam/tests/test_ai_registry.py` (loader,
      `template_improve` free-only, manifest-ships check).
- [x] T1.6 Artifact check: Flask — `backend/Dockerfile` `COPY . .` (Railway root = `backend`,
      `dockerfilePath = Dockerfile`) ships `src/services/ai_models.json`; SAM —
      `sam/members/layer/Makefile` rsyncs `sam/shared/` wholesale, so `sam/shared/ai/ai_models.json`
      rides in `MembersLayer` (asserted by the SAM manifest-ships test). Loaded once at import
      (`services.ai.manifest` / `sam.shared.ai.registry` singletons).

## Phase 2 — Flask adapter and consumer migration

- [ ] T2.1 `backend/src/services/ai/adapter.py` — `AIRequest` / `AIResult` / `AIAdapter.complete()`
      with injected transport, fail-closed model validation before key read, chain fall-through,
      typed errors (design §5).
- [ ] T2.2 Re-export `AISanitizer` from `backend/src/services/ai/sanitizer.py`; apply in the adapter
      to `request.text` before prompt construction.
- [ ] T2.3 Migrate consumers to `complete(profile, AIRequest(...))`:
      `ai_extractor.py`, `image_ai_processor.py`, `budget_ai_service.py`,
      `ai_template_assistant.py`, `hybrid_pricing_optimizer.py`, `invoice_test_service.py`,
      `invoice_test_ai_rerun.py`.
- [ ] T2.4 Existing FIN/AI tests green **unmodified** (behaviour preservation, R7); add adapter tests
      with a fake transport (payload/timeout/max_tokens come from the manifest entry).
- [ ] T2.5 Exit criterion: `grep` finds no model id outside the manifest files (add as a test).
- [ ] T2.6 Sysadmin OpenRouter health probe (`routes/sysadmin_health.py:200-250`): keep it as a
      direct `GET /api/v1/models` probe (documented exception) or expose `adapter.list_models()`;
      add a test that it never reads/selects a manifest model id.

## Phase 3 — SAM adapter (extract from Members)

- [ ] T3.1 `sam/shared/ai/adapter.py` — same contract shape; `ai_improve`'s
      `ImproveRequest/ImproveResult/OpenRouterAdapter`, `require_env("OPENROUTER_API_KEY")`,
      timeout and the free-only allow-list expressed as the `template_improve` profile
      (`allowed_models = ["openrouter/free"]`, `max_cost_tier = "free"`).
  - [ ] Verify the `MembersLayer` packaging includes `sam/shared/ai/` (template.yaml layer
        `ContentUri`/`BuildMethod`); add a smoke test importing it from the layer path.
- [ ] T3.2 `sam/members/domain/ai_improve.py` becomes a thin re-export — the route
      (`routes_table_analytics.py:427-438`), dispatch (`_dispatch_analytics.py:306-330`) and
      `error_mapping.py:33` are unchanged.
- [ ] T3.3 Existing `sam/tests/test_ai_improve_adapter.py` + `test_ai_improve_upstream_502.py` pass
      **unmodified**.
- [ ] T3.4 Minimal SAM text sanitiser port (`sam/shared/ai/sanitizer.py`, D12: the 5 injection
      patterns, `MAX_TEXT_LENGTH = 10 000`, `REJECTION_THRESHOLD = 0.50`) + image payload validation
      on the vision path + shared fixture case-list parity test with Flask.
- [ ] T3.5 No template / samconfig / env-var change: confirm `OPENROUTER_API_KEY` and
      `MEMBERS_AI_MODEL` wiring untouched (`sam/members/template.yaml:882-883`).

## Phase 4 — One usage envelope

- [ ] T4.1 `AIResult` carries `prompt_tokens`, `completion_tokens`, `cost_estimate` on every call
      (success and failure) in both planes.
- [ ] T4.2 Derive `ai_usage_tracker.MODEL_PRICING` from the manifest (delete the hand-maintained
      dict); keep the "logging never fails the caller" behaviour.
- [ ] T4.3 SAM emits a structured `ai_usage` log record with the same envelope; **no** MySQL write
      (D10 — Phase B picks the persistence path: SQS → Flask ledger writer (preferred) or a
      module-table usage row).

## Phase 5 — Drift fixes, docs and registration

- [ ] T5.1 Correct `.kiro/specs/FIN/fin-budget/design.md:624` ("free first, then cheap, then paid")
      to the real per-profile order, cross-referencing this spec.
- [ ] T5.2 Fix `ai_usage_tracker.py:34` (it prices the retired `google/gemini-flash-1.5` as 0.0
      "FREE"): `MODEL_PRICING` is derived from the manifest — the refreshed `google/gemini-2.5-flash-lite`
      is `cheap` at 0.10/0.40 per 1M tokens (D14, design §2.1).
- [ ] T5.3 Document the sanitisation gap and its fix (vision path + poster path) — record it in the
      Events `inventory.md` §9 findings if it belongs there.
- [ ] T5.4 Register the building block in `.kiro/steering/37-shared-building-blocks.md` (`Planned` →
      `Stable` on completion; guide + reference impls); add the `.kiro/specs/Common/README.md` row.
- [ ] T5.5 State the relationship to `Common/ai-model-registry` in that spec's README/notes (this
      spec extends it; its tests remain authoritative for the Flask registry contract).

## Phase 6 — Verification and CI/CD (steering 43)

- [ ] T6.1 Run the full backend + SAM test suites; record that registry, `ai_improve` and FIN
      extractor tests pass unmodified.
- [ ] T6.2 Confirm the CI/CD surface: no new workflow, no samconfig parameter, no IAM change;
      per-PR CodeQL + GitGuardian gates apply; Flask ships on `test`→`main` via the existing backend
      deploy; the SAM change ships through `.github/workflows/deploy-sam-members.yml` unchanged.
- [ ] T6.3 Promote `test`→`main` as the production-release gate; no migration, no cutover, no notice
      (behaviour-preserving refactor).

## Decisions settled (design §9) — do not re-open without a note

- **D9** (was OD1) chain order: keep as-is, record via the informational `policy` field, fix the FIN doc;
  re-evaluate free-first per profile in Phase B with ledger data.
- **D10** (was OD2) SAM usage: structured log only in Phase A; Phase B picks SQS → Flask ledger
  (preferred) or a module-table usage row.
- **D11** (was OD3) `poster_analysis`: Events-owned, free-only h-dcn parity (vision, `json_out`,
  timeout 30, temperature 0.2); widening is a Phase-B tenant/system decision; input to Events D14.
- **D12** (was OD4) minimal SAM sanitiser port in Phase A (5 patterns, 10 000 cap, 0.50 rejection +
  image validation) with a shared case fixture list.
- **D13** env model override stays in Phase A (validated fail-closed against `allowed_models`),
  replaced by the Phase-B tenant/system parameter.
- **D14** (was Q1, option (c)) the 8 retired model ids are refreshed to live equivalents — mapping
  in design §2.1; the one accepted behaviour change (revives `recommendation`); own commit (T1.7).

Not in this spec (owner: Events): the `poster_analysis` manifest entry itself and the public-endpoint
throttle (D11).

Phase B (explicitly **not** Phase A — Phase A makes no schema change, R7.4): pick the SAM usage sink
(D10) and add the additive `ai_usage_log` columns `model_used`, `profile`, `module` (today's INSERT
omits `model_used`).

