# Design — AI Service (Phase A: unify)

**Status:** Ready for Implementation (D1–D13 settled; Q1 open — retired model ids). Companions:
`requirements.md`, `tasks.md`.

**Relationship to `.kiro/specs/Common/ai-model-registry/`:** that spec owns the Flask registry's
contract and its property tests; **this spec extends it** — the registry becomes a *manifest* (data)
loaded by both planes, and the adapter seam + SAM plane + drift fixes are added.

## 1. Scope

Phase A = **unify, no new runtime** (requirements R1–R7). No tenant config, no SysAdmin UI, no
quota, no hosted gateway.

| Plane | Change | Files (target) |
| --- | --- | --- |
| Flask backend | new `services/ai/` package (manifest loader + adapter + sanitizer re-export + usage), consumers rewired | `backend/src/services/ai/`, `backend/src/services/ai_models.json` |
| SAM plane | extract the Members adapter to a shared module + manifest loader | `sam/shared/ai/` (`ai_models.json`, `adapter.py`, `registry.py`) — `sam/members/domain/ai_improve.py` becomes a thin re-export |
| Docs/steering | building-block registration | `37-shared-building-blocks.md`, `Common/README.md`, FIN `fin-budget/design.md:624` |
| Frontend | **none** | — |
| Data/migrations | **none** | — |
| CI/CD | no new workflow; no samconfig change; existing gates apply | — |

## 2. Current state (evidence)

| Copy | File | Notes |
| --- | --- | --- |
| Registry (Flask) | `backend/src/services/ai_model_registry.py` | 10 model entries, 5 profiles, `cost_tier∈{free,cheap,paid}`, import-time validation, `resolver` singleton |
| Consumers (Flask) | `ai_extractor.py:58`, `image_ai_processor.py:40`, `budget_ai_service.py:46`, `ai_template_assistant.py:101`, `hybrid_pricing_optimizer.py:92`, `invoice_test_service.py:77`, `invoice_test_ai_rerun.py:84,264` | by profile name via `resolve_profile` |
| Usage (Flask) | `ai_usage_tracker.py` | `MODEL_PRICING` hand-maintained; `ai_usage_log` table |
| Adapter (SAM) | `sam/members/domain/ai_improve.py` | its own `FREE_MODEL_ALLOW_LIST`, `MEMBERS_AI_MODEL`, `require_env("OPENROUTER_API_KEY")`, `OPENROUTER_TIMEOUT=(3.05,22.0)`, `ImproveRequest`/`ImproveResult`; docstring already says "can extract to `sam/shared/` on a second consumer" |
| Consumer (SAM) | `sam/members/handler/_dispatch_analytics.py:306-330`, route `routes_table_analytics.py:427-438` | `members:admin` gate |
| Template/CI (SAM) | `sam/members/template.yaml:178-200,882-883`; `.github/workflows/deploy-sam-members.yml:123,150` | `NoEcho` `OpenRouterApiKey` + `MembersAiModel` |
| Adapter (h-dcn) | `handler/analyze_poster/app.py` | third copy; arrives with Events migration (D14) |
| Tests (Flask registry) | `backend/tests/...` (`Common/ai-model-registry` property tests) | must stay green |
| Tests (SAM) | `sam/tests/test_ai_improve_adapter.py`, `test_ai_improve_upstream_502.py` | must stay green |

**Catalogue check (2026-12-30, `GET https://openrouter.ai/api/v1/models`):** of the **10** ids
registered in `ai_model_registry.py` only `deepseek/deepseek-chat` and `openai/gpt-4o-mini` are still
offered (`openrouter/free` — the SAM `template_improve` model — is live too); **8 ids are retired**
(they 404 and the chain moves on). Consequences today: `recommendation` has **no live model** and
`template_assistance` only reaches a live model at its 3rd entry. Phase A records this
(`retired: true`, `catalogue_verified_at`) without touching the chains — refreshing is **Q1** (§9).

## 3. Design decisions

| ID | Decision | Why |
| --- | --- | --- |
| D1 | **The manifest is a JSON data file**, not Python literals; one canonical file + one mirror, **byte-identical**, enforced by a parity test | one vocabulary across planes without a cross-plane import (steering 36 rule 5) |
| D2 | **No shared runtime between planes**: each plane has its own loader/adapter implementing the same contract | `backend/src` and `sam/` are packaged separately and must not import each other |
| D3 | **Consumers ask for a profile, never a model id** | keeps one place to change models; enables Phase B tenant override without touching consumers |
| D4 | **Policy is data**: `profile.allowed_models` + `profile.max_cost_tier`; validation is fail-closed **before** the key read / network call | preserves today's free-only guarantee for `template_improve`/`poster_analysis`, keeps tiered chains for FIN |
| D5 | **Chain order preserved as-is** in Phase A; the manifest documents the real order | behaviour preservation (R7); the "free first" sentence in the FIN spec is corrected instead of reordering chains (reordering would change cost *and* reliability characteristics) |
| D6 | **Sanitisation lives at the seam** for text inputs; the vision path and the poster path get the same pre-flight (text fields of the request sanitised; image payload validated for size/type) | today only `ai_extractor.py` calls `AISanitizer` |
| D7 | **Usage envelope on every result**; Flask persists via `AIUsageTracker` (unchanged table), SAM emits a structured log record (no MySQL at request time) | ADR 0005/0006; D10 decides the SAM persistence path in Phase B |
| D8 | **Phase B hook designed in, unused**: the resolver signature accepts an optional `overrides` argument (unused in Phase A, no tenant logic) | avoids a breaking change later; keeps Phase A free of tenant branching |

## 4. Manifest schema (illustrative — exact chains from today's code)

```json
{
  "version": 1,
  "free_routers": ["openrouter/free"],
  "models": {
    "deepseek/deepseek-chat":            {"cost_tier": "cheap", "max_tokens": 4096, "default_timeout": 10, "supports_vision": false, "price_per_mtok": 0.685},
    "meta-llama/llama-3.2-3b-instruct:free": {"cost_tier": "free", "max_tokens": 4096, "default_timeout": 10, "supports_vision": false, "price_per_mtok": 0.0},
    "openrouter/free":                   {"cost_tier": "free",  "max_tokens": 4096, "default_timeout": 15, "supports_vision": true,  "price_per_mtok": 0.0}
  },
  "profiles": {
    "structured_extraction": {
      "chain": ["deepseek/deepseek-chat", "meta-llama/llama-3.2-3b-instruct:free", "..."],
      "overrides": {"deepseek/deepseek-chat": {"max_tokens": 500}},
      "allowed_models": ["..."],
      "max_cost_tier": "paid",
      "policy": "quality"
    },
    "template_improve": {
      "chain": ["openrouter/free"],
      "allowed_models": ["openrouter/free"],
      "max_cost_tier": "free",
      "policy": "cost"
    }
  }
}
```

Rules: every `chain` id MUST exist in `models`; every `overrides` key MUST be in `chain`; every
`chain` id MUST be in `allowed_models`; `cost_tier` ≤ `max_cost_tier`; `cost_tier="free"` requires
a `:free` id or membership of `free_routers`. `policy` (`quality` | `cost`) is **informational** in
Phase A (documents *why* the chain is ordered as it is — decision D9); it changes no behaviour.
Model entries also carry `price_per_mtok`, `catalogue_verified_at` (date of the last
`GET /api/v1/models` check) and `retired` (bool — the id is no longer offered by OpenRouter; see §2
catalogue check and Q1 in §9).

### Load timing, caching and override precedence

- **Packaged, not fetched.** The manifest is a file inside the deployment artifact (the Flask image;
  the `MembersLayer` for SAM) — it ships with the normal pipeline (`test` → deploy / `main` →
  deploy). No build-time code generation and no runtime remote read.
- **Loaded once per process, at import.** Flask: at app/worker start (import of
  `services/ai/manifest.py`). SAM: at **Lambda cold start** of each function that imports
  `sam/shared/ai/` (each function has its own container). The parsed, validated registry is cached
  in module globals for warm invocations — the same shape as today's `ai_model_registry`
  (`MODELS`/`PROFILES`/`resolver` built at import) and `ai_improve` (module-level constants).
- **Not per request.** `complete()` resolves a profile from the in-memory registry; the file is
  never re-read. Changing a model or a chain = a code change + a deploy (the Phase-A intent:
  versioned and PR-reviewed). Phase B moves the *choice* to `parameters`/the projection, read at
  request time; the manifest stays the code-level catalogue.
- **Fail-fast.** An invalid manifest raises at import → Flask fails to boot / the Lambda fails at
  init. The CI parity + validation tests catch it before merge.
- **Env-override precedence.** Where a consumer still has a model env var (`MEMBERS_AI_MODEL`, and
  an Events equivalent later), the env value overrides the profile's chain head **and is validated
  against `profile.allowed_models` fail-closed** (today's `resolve_model()` semantics). Unset → the
  manifest chain order applies. The env value is itself fixed per deploy (CFN parameter → Lambda
  env), so in Phase A both paths only change on a deploy.

## 5. Adapter contract (same shape, both planes)

```python
# transport is injected: OpenRouterTransport (requests) in prod, a fake in tests
class AIRequest:          # no entity objects — text and/or image only
    prompt: str           # caller's prompt (system/user split built by the adapter)
    text: str | None = None       # document text -> sanitised before prompting
    image_b64: str | None = None  # base64 payload
    image_mime: str | None = None
    max_tokens: int | None = None # optional cap (<= manifest max_tokens)

class AIResult:
    ok: bool
    content: str | dict          # JSON parsed when the profile declares json_out
    model_used: str
    prompt_tokens: int
    completion_tokens: int
    cost_estimate: float
    error: str | None

class AIAdapter:
    def complete(self, profile: str, request: AIRequest, *, transport=None) -> AIResult: ...
```

Order inside `complete()` (same cost-guard order as h-dcn's `analyze_poster`):
1. resolve profile (unknown → `RegistryError`); 2. iterate the chain — **validate each model against
`allowed_models` / `max_cost_tier` first** (disallowed → typed error, no key read, no network);
3. read the key fail-fast; 4. sanitise `text` (`AISanitizer`) + validate the image payload;
5. build the request from the manifest entry (`timeout`, `max_tokens`, temperature); 6. call the
transport; 7. parse (JSON inside a code fence tolerated); 8. build the usage envelope; 9. fall
through the chain on timeout / API error / invalid response; all failed → `AIServiceError`.

Error vocabulary shared with today's `ai_improve.py`: `AIConfigError`, `AIServiceError`,
`DisallowedModelError`, plus `RegistryError` from the loader. SAM maps them in
`sam/members/handler/error_mapping.py:33` exactly as today; Flask keeps its current handling.

## 6. Per-plane layout and migration map

**Flask** (`backend/src/services/ai/`):
- `manifest.py` — load `ai_models.json`, validate at import, expose `MODELS`, `PROFILES`, `resolver`.
- `adapter.py` — `complete()` + `OpenRouterTransport`; `sanitizer.py` re-exports `AISanitizer`.
- `backend/src/services/ai_model_registry.py` becomes a thin re-export of `ai.manifest`
  (`MODELS`, `PROFILES`, `resolver`, `RegistryError`, dataclasses) so imports and tests don't move.
- `ai_usage_tracker.MODEL_PRICING` is built from the manifest (no hand-maintained dict).
- Consumers change only their call site: `resolver.resolve_profile("x") + requests.post(...)` →
  `complete("x", AIRequest(...))` — `ai_extractor`, `image_ai_processor`, `budget_ai_service`,
  `ai_template_assistant`, `hybrid_pricing_optimizer`, `invoice_test_service`,
  `invoice_test_ai_rerun`.
  - Indirect callers need no change: `pdf_ai_extraction.py` and `pdf_processor.py` go through
    `AIExtractor`; `pdf_parsing_strategies.process_image` goes through `ImageAIProcessor`.
  - **Exception — not a completion consumer:** `routes/sysadmin_health.py:200-250`
    (`check_openrouter_health`, `GET /api/v1/models`) is a key-liveness probe; it stays a direct
    probe or uses an adapter `list_models()` helper and never picks a model (task T2.6).

**SAM** (`sam/shared/ai/`):
- `ai_models.json` (mirror) + `registry.py` (loader, same validation) + `adapter.py`.
- `sam/members/domain/ai_improve.py` shrinks to a re-export of the shared adapter
  (`ImproveRequest`, `ImproveResult`, `OpenRouterAdapter`, `FREE_MODEL_ALLOW_LIST` derived from the
  `template_improve` profile) — the dispatch (`_dispatch_analytics.py:306-330`) and the route are
  untouched.
- `OPENROUTER_API_KEY` / `MEMBERS_AI_MODEL` env names stay (no template/samconfig change).
- The SAM layer packaging (`MembersLayer`) must include `sam/shared/ai/` (verify `ContentUri` /
  `BuildMethod` covers it — task T3.1).

**Manifest copies:** `backend/src/services/ai_models.json` and `sam/shared/ai/ai_models.json`,
byte-identical; a parity test (`backend/tests/unit/test_ai_manifest_parity.py`) asserts equality.

## 7. Testing strategy

- **Registry/manifest:** the existing `Common/ai-model-registry` unit + property tests stay valid;
  new tests for validation failures, `allowed_models`, `max_cost_tier`, the free-evidence rule.
- **Adapter (each plane):** a fake transport asserts the payload we would send (model id from the
  chain, timeout/max_tokens from the entry, prompt structure); fail-closed test (disallowed model or
  unknown profile → typed error, transport never called, `OPENROUTER_API_KEY` never read); chain
  fall-through (timeout → next model; all fail → `AIServiceError`); sanitisation rejection.
- **Behaviour preservation:** the existing `sam/tests/test_ai_improve_adapter.py`,
  `test_ai_improve_upstream_502.py` and the FIN extractor tests must pass **unmodified** — that is
  the acceptance proof for R7.
- **Parity:** manifest equality; the two `allowed_models` sets agree for shared profiles.
- **Drift:** the free-evidence test (R4.1) and a test that `MODEL_PRICING` is derived (R3.5).

## 8. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| The `MembersLayer` build misses `sam/shared/ai/` → import error in prod | task T3.1 verifies the layer build; a smoke test imports the module from the layer path |
| A JSON manifest breaks the registry's import-time typing/validation guarantee | the loader validates eagerly and raises `RegistryError` at import (same guarantee) |
| A hidden hardcoded model id in a consumer or test fixture | "no model id outside the manifest" grep is a task exit-criterion **and** a test |
| Retired model ids stay in the chains → a dead fallback costs one failed round-trip (latency), never money | recorded `retired: true`; removing/refreshing them is Q1 (its own change) |
| SAM text-sanitisation port drifts from Flask's | both planes tested against the same fixture case list (a parity test on cases, not on code) |

## 9. Decisions (former OD1–OD4 — settled 2026-12-30)

- **D9 — Chain order: document reality, decide per profile (was OD1).** Keep today's chain order —
  **no reordering in Phase A** (behaviour preservation, R7). Record the order as the policy through
  an informational `policy` field per profile (`quality` | `cost`) in the manifest, and correct
  `fin-budget/design.md:624`. Re-evaluating free-first per profile is a **Phase-B** decision,
  taken with ledger data (`ai_usage_log`: head-model success rate vs cost). Rationale: reordering
  mixes a cost decision with a reliability change.
- **D10 — SAM usage persistence (was OD2).** Phase A: SAM emits the structured `ai_usage` log
  record only (same envelope), **no MySQL write**. Phase B picks the persistence path:
  **(c) SQS → Flask ledger writer** — preferred if the goal is one platform ledger (reuses the
  `MailSendQueue` / `MailWorkerFunction` precedent; the writer must be idempotent), or
  **(b) a `usage#` row in the module's own DynamoDB table** — simpler, per module. Quota
  enforcement is blocked on this decision.
  **Phase-B ledger gap (not Phase A):** `ai_usage_log` stores only `administration, feature,
  tokens_used, cost_estimate` — `log_ai_request` accepts `model_used` but the INSERT omits it
  (`ai_usage_tracker.py:77-84`; `backend/sql/create_ai_usage_log_table.sql:8-17`). Phase B adds
  `model_used`, `profile`, `module` (additive columns) when it picks the sink — needed for
  one-ledger reporting and for D9's ledger-informed chain-order review.
- **D11 — `poster_analysis` profile: Events-owned, free-only (was OD3).** The profile is added to
  the manifest by the **Events** spec (its consumer) as: vision, `json_out`, `timeout 30`,
  `temperature 0.2`, `chain`/`allowed_models = ["openrouter/free"]`, `max_cost_tier = "free"`,
  `policy = "cost"` → **h-dcn parity**. Widening to a paid vision model is a Phase-B tenant/system
  decision (data, not code). The Events spec also owns the public-endpoint throttle (steering 44).
  This is the input to Events **D14**.
- **D12 — Minimal SAM sanitiser port in Phase A (was OD4).** Add `sam/shared/ai/sanitizer.py`:
  the same 5 injection patterns, `MAX_TEXT_LENGTH = 10 000`, `REJECTION_THRESHOLD = 0.50` as the
  Flask `AISanitizer`, plus image payload validation (size/type) on the vision path. Both planes
  are tested against one shared fixture case list. The full Flask `AISanitizer` (prompt build +
  response validation) stays in Flask — no full port in Phase A.
- **D13 — Env model override stays in Phase A.** The env model var (`MEMBERS_AI_MODEL`, and an
  Events equivalent later) overrides the profile's chain head and is validated fail-closed against
  `allowed_models` (today's `resolve_model()` semantics); it is replaced by the Phase-B
  tenant/system parameter. The manifest stays the single catalogue (see §4 "Load timing…").

### Q1 — refresh the retired model ids? (**open**, not blocking Phase A)

8 of the 10 registered ids are no longer offered (catalogue check 2026-12-30, §2). Phase A keeps the
chains **exactly** (R7/D9) and marks those ids `retired: true` + `catalogue_verified_at`. Options:

- **(a) leave them** — retired ids are dead fallbacks: they 404 and the chain moves on, cost nothing.
  Recommended for Phase A (a behaviour-preserving refactor must not swap models).
- **(b) prune** the retired ids — cleaner manifest, same outcomes, **except** `recommendation`
  (both entries retired) which would then have an empty chain and must be removed or kept ≥ 1 entry.
- **(c) refresh** each retired id to a live equivalent — revives `recommendation` and shortens
  `template_assistance`, but it is a **behaviour change** (new models, new prices) and belongs in its
  own small change, not in the Phase-A refactor.

## 10. Rollout, CI/CD and registration

- No new workflow, no samconfig parameter, no IAM change. Both planes ship through the existing
  pipelines: Flask via the backend deploy on `test`→`main`; the SAM side via
  `.github/workflows/deploy-sam-members.yml` (unchanged parameters; `MembersLayer` must carry
  `sam/shared/ai/`).
- Quality gates unchanged: per-PR CodeQL + GitGuardian; backend/pytest suites; parity + adapter tests.
- Registration: `37-shared-building-blocks.md` row (`Planned` → `Stable` at completion) with guide
  (this design) and reference implementations (Flask `ai_extractor.py`, SAM
  `sam/members/domain/ai_improve.py`); `Common/README.md` link.
- Definition of done: R1–R7 verified; grep clean; existing registry + `ai_improve` + FIN extractor
  tests green unmodified; `fin-budget/design.md:624` corrected.


