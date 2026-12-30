# Requirements — AI Service (shared AI capability: model registry + adapter)

**Status:** Ready for Implementation — **Phase A (unify)** scope only. Decisions D1–D14 settled
(`design.md` §3, §9). Phase B (SysAdmin/Tenant governance config) and Phase C (hosted AI gateway)
are deliberately out of scope here (see §Out of scope).

**Related:** `.kiro/specs/Common/ai-model-registry/` (the Flask registry contract this extends),
Events **D14** (`.kiro/specs/Events/001-event-migration/analysis.md` — AI poster analysis; recorded
there on PR #411; its input is settled here as **D11**), `.kiro/specs/FIN/fin-budget/design.md:624`,
steering `37-shared-building-blocks.md`, `36-config-and-parameters.md`.

## Introduction

AI calls in myAdmin are implemented **three times**, independently, with **two contradictory
policies**:

| Where | Policy today | Config source | Cost visibility |
| --- | --- | --- | --- |
| Flask FIN — `ai_extractor.py` (`structured_extraction`), `image_ai_processor.py` (`vision`), `budget_ai_service.py` (`text_generation`), `ai_template_assistant.py` (`template_assistance`), `hybrid_pricing_optimizer.py` (`recommendation`), plus `invoice_test_service.py` / `invoice_test_ai_rerun.py` | tiered registry; **a cheap/paid model is chain-head in 4 of 5 profiles** (`deepseek/deepseek-chat`, `openai/gpt-4o-mini`, `openai/gpt-3.5-turbo`; `anthropic/claude-3.5-sonnet` at chain tail) | `backend/src/services/ai_model_registry.py` — static Python, import-time validation, **no tenant/config layer** | `ai_usage_tracker.py` → `ai_usage_log` (post-hoc) |
| SAM Members — `sam/members/domain/ai_improve.py` (route `POST /members/templates/{template_id}/ai-improve`) | **free-only**, fail-closed: `FREE_MODEL_ALLOW_LIST = {openrouter/free}` | env `MEMBERS_AI_MODEL` + CFN `MembersAiModel` | none |
| h-dcn Events — `handler/analyze_poster/app.py` (POST `/analyze-poster`, public, no auth) — **arrives with the Events migration** | **free-only**, fail-closed: `FREE_MODEL_ALLOW_LIST = {openrouter/free}` | env `OPENROUTER_MODEL` + CFN `OpenRouterModel` | none |

Known drift (all verified in code):

- `google/gemini-flash-1.5` is registered as `cost_tier="free"` (`ai_model_registry.py:330`) **and**
  priced `0.0` (`ai_usage_tracker.py:34`), but the id carries no `:free` suffix — it is a paid
  OpenRouter id.
- `.kiro/specs/FIN/fin-budget/design.md:624` states *"Free models first, then cheap, then paid — controlled
  by the registry profile's fallback chain order"* — the code has cheap/paid **first** in
  `structured_extraction`, `vision`, `text_generation` and `recommendation`.
- Only the **text** path runs `AISanitizer` (`ai_extractor.py`); the vision path
  (`image_ai_processor._try_ai_vision`) and h-dcn's `analyze_poster` send user-supplied imagery with
  no sanitation/validation step.
- **Model catalogue check (2026-12-30, `GET https://openrouter.ai/api/v1/models`):** of the **10**
  ids registered in `ai_model_registry.py` only **2 are still offered** —
  `deepseek/deepseek-chat` and `openai/gpt-4o-mini`. The other **8**
  (`meta-llama/llama-3.2-3b-instruct:free`, `moonshotai/kimi-k2:free`, `google/gemini-flash-1.5`,
  `microsoft/phi-3-mini-128k-instruct:free`, `openai/gpt-3.5-turbo`,
  `google/gemini-2.0-flash-exp:free`, `anthropic/claude-3-haiku`, `anthropic/claude-3.5-sonnet`)
  are **retired** — a retired id is a dead fallback (it 404s and the chain moves on). Consequences
  today: `recommendation` has **no live model** (always "AI service unavailable");
  `template_assistance` only works via its 3rd entry (`deepseek/deepseek-chat`);
  `structured_extraction`, `vision` and `text_generation` work via their head; the SAM
  `template_improve` profile uses `openrouter/free`, which **is** live. `google/gemini-flash-1.5`
  therefore cannot be "re-tiered" (it is not offered at all) — **Q1 resolved = refresh (D14):** the
  manifest replaces each retired id with a live equivalent (mapping table in design §2.1); this is
  the **one deliberate behaviour change** of Phase A (also revives `recommendation`).

**This spec (Phase A) unifies the vocabulary, the adapter and the usage record — without changing
behaviour, without a new service, and without a new runtime.** It is the building block that the
Events poster analyzer (`D14`) plugs into, and that Phase B later hangs governance config on.

## Glossary

- **AI_Service** — the shared building block defined here: a **model registry (data manifest)** plus
  one **adapter contract** implemented per plane. Not a network service.
- **Manifest** — the single JSON data file listing model entries and task profiles (design §4).
- **Model_Entry** — `model_id`, `cost_tier` (`free` | `cheap` | `paid`), `max_tokens`,
  `default_timeout`, `supports_vision`.
- **Task_Profile** — a named capability a consumer asks for (e.g. `structured_extraction`, `vision`,
  `template_improve`): ordered fallback chain + per-model overrides + `allowed_models` +
  `max_cost_tier`.
- **Allowed_Set** — `profile.allowed_models` — the allow-list of model ids permitted for that profile.
  Fail-closed: a resolved model outside it is refused before any network call.
- **Adapter** — the per-plane seam (`backend/src/services/ai/`, `sam/shared/ai/`): one `complete()`
  entry point, injected transport, typed errors, usage envelope.
- **Transport** — the injectable HTTP callable (`OpenRouterTransport` shape) so the adapter is unit
  testable with no network and no live key.
- **Usage_Ledger** — the per-call usage record (`tenant`, `module`, `profile`, `model_used`,
  `prompt_tokens`, `completion_tokens`, `cost_estimate`).
- **Consumer** — a module or function that calls the adapter by profile name (never by model id).
- **Fail_Closed** — an unknown/disallowed profile or model raises *before* the network call; it is
  never silently downgraded to a default model.
- **Drift** — a divergence between the spec/registry metadata and the actual code/OpenRouter catalogue.

## Requirements

### Requirement 1 — One model registry (data manifest)

**User Story:** As a platform developer, I want all OpenRouter model metadata and task profiles in
one manifest that both planes load, so that adding, retiring or re-tiering a model is a one-file
change and nothing is hardcoded in a consumer.

#### Acceptance Criteria

1. THE manifest SHALL be the single source of model ids, `cost_tier`, `max_tokens`,
   `default_timeout`, `supports_vision`, profile fallback chains and `allowed_models`.
2. THE manifest SHALL be valid JSON, loaded and validated (referential integrity, ranges, duplicate
   ids, unknown model, override outside chain) at import time in **each** plane, raising before any
   request is served.
3. THE Flask loader (`backend/src/services/ai/`, re-exported by the existing `ai_model_registry`
   module) SHALL preserve the current public API (`resolver.resolve_profile`, `list_models`,
   `list_profiles`, `MODELS`, `PROFILES`) so the existing `Common/ai-model-registry` tests and
   property tests keep passing unchanged.
4. THE SAM loader (`sam/shared/ai/`) SHALL expose the same profile / `allowed_models` vocabulary
   from its own copy of the manifest.
5. THE two manifest copies SHALL be byte-identical, enforced by a cross-plane parity test (steering
   36 rule 5: one vocabulary, enforced by a test, **no** cross-plane import).
6. WHEN a consumer requests a profile that does not exist, THE adapter SHALL raise a `RegistryError`
   listing the available profiles.
7. WHEN a resolved model is not in the profile's `allowed_models` (or exceeds `max_cost_tier`), THE
   adapter SHALL raise a disallowed-model error **before** reading the API key or making a network
   call.
8. THE resolved chain SHALL preserve the manifest's order exactly.
9. THE manifest SHALL be read from the deployment artifact **at import time** (Flask app/worker
   start; Lambda cold start) and cached in process for warm invocations; it SHALL NOT be fetched
   remotely or re-read per request. A manifest change therefore requires a deploy.

### Requirement 2 — One adapter contract, implemented per plane

**User Story:** As a module developer, I want one `complete(profile, request)` seam in my plane so
that I never build an OpenRouter request, choose a model, or handle raw errors myself.

#### Acceptance Criteria

1. THE adapter SHALL expose a single entry point taking a profile name + a typed request (text
   and/or image) and returning a typed result with `content`, `model_used`, token counts and
   `cost_estimate`, plus typed failures (`AIConfigError`, `AIServiceError`, disallowed-model,
   `RegistryError`).
2. THE adapter SHALL accept an injected transport; unit tests SHALL exercise the request we would
   send with no network and no live key.
3. THE adapter SHALL read model timeouts/max_tokens from the resolved entry, never from a literal
   in a consumer.
4. THE adapter SHALL apply text sanitisation (`AISanitizer` in Flask; a minimal ported equivalent in
   SAM) to any text input **before** prompt construction, and SHALL reject content that sanitisation
   rejects.
5. THE adapter SHALL NOT accept member/event/financial entity objects in its request contract —
   "no PII in the prompt" stays a structural property, not a convention.
6. ALL existing consumers SHALL call the adapter by profile name: the 5 FIN consumers + invoice-test
   tools (Flask) and `sam/members/domain/ai_improve.py` (SAM). No consumer SHALL contain a model id.
   The sysadmin OpenRouter **health probe** (`routes/sysadmin_health.py:200-250`, `GET /api/v1/models`)
   is **not** a completion consumer — it stays a direct probe or calls an adapter `list_models()`
   helper; it never selects a model.
7. THE Flask and SAM adapters SHALL implement the same contract shape and error vocabulary
   (documented side by side in design §5); they SHALL NOT import each other.

### Requirement 3 — One usage record

**User Story:** As a platform operator, I want every AI call to produce the same usage envelope so
that cost is attributable per tenant, module and profile.

#### Acceptance Criteria

1. EVERY adapter result (success or failure) SHALL carry a usage envelope
   (`model_used`, `prompt_tokens`, `completion_tokens`, `cost_estimate`).
2. THE Flask adapter SHALL persist successful usage through the existing `AIUsageTracker`
   (`ai_usage_log`) — no new table in Phase A.
3. THE SAM adapter SHALL emit the same envelope as a structured log record and SHALL NOT write
   MySQL at request time (ADR 0005/0006). Persisting SAM usage is **D10** (design §9): Phase B
   picks the path — SQS → Flask ledger writer (preferred) or a module-table usage row.
4. Usage logging SHALL NOT fail the caller (existing "never fail the extraction because of logging"
   rule).
5. THE `MODEL_PRICING` table SHALL be derived from the manifest (single source), not a second
   hand-maintained dict.

### Requirement 4 — Drift fixes and an explicit policy

**User Story:** As a reviewer, I want the metadata and the specs to say what the code actually does,
so that the cost policy is auditable and no "free" label is wrong.

#### Acceptance Criteria

1. EVERY `cost_tier="free"` entry SHALL be justified by evidence: a `:free` suffix **or** an entry
   in an explicit router list (`openrouter/free`), verified against the OpenRouter catalogue
   (`GET https://openrouter.ai/api/v1/models`) — asserted by a test. **Retired** entries are exempt
   (they are marked `retired: true` and carry no price).
2. EVERY retired id SHALL be replaced in the manifest by the live equivalent from the D14 mapping
   (design §2.1) — e.g. `google/gemini-flash-1.5` → `google/gemini-2.5-flash-lite` (cheap),
   `anthropic/claude-3-haiku` → `anthropic/claude-haiku-5.5`, `anthropic/claude-3.5-sonnet` →
   `anthropic/claude-sonnet-5`, `openai/gpt-3.5-turbo` → `openai/gpt-5-nano`, free slots → live
   zero-price models / `openrouter/free`. `MODEL_PRICING` SHALL follow the manifest.
3. THE fallback order retained per profile SHALL be the **actual** current order (no reordering in
   Phase A — behaviour preservation, R7; decision D9); the manifest SHALL record the order as an
   informational per-profile `policy` field (`quality` | `cost`). Re-ordering is a Phase-B decision
   taken with ledger data.
4. `.kiro/specs/FIN/fin-budget/design.md:624` SHALL be corrected to describe the real per-profile
   order (chain head may be `cheap`/`paid`), cross-referencing this spec.
5. THE policy fields (`allowed_models`, `max_cost_tier`) SHALL be data, so a profile can be
   free-only (`template_improve`, `poster_analysis`) or tiered (`structured_extraction`, `vision`,
   …) without a code change.
6. EVERY model entry SHALL carry `catalogue_verified_at` (the date of the last
   `GET /api/v1/models` check) and `retired` (bool). After the D14 refresh the manifest SHALL contain
   **no** retired entry; the fields stay in the schema so a future retirement is visible, not silent.

### Requirement 5 — Secrets and configuration unchanged

**User Story:** As a security reviewer, I want the key handling to stay exactly as it is today, so
that unifying the seam does not widen the blast radius.

#### Acceptance Criteria

1. THE key SHALL remain server-side only: Flask env `OPENROUTER_API_KEY`; SAM `NoEcho` CFN
   parameter → Lambda env (`sam/members/template.yaml:178-192, 882-883`, passed by
   `.github/workflows/deploy-sam-members.yml:123,150`). It SHALL never reach the frontend, a
   commit, a samconfig file, or tenant config.
2. THE key SHALL be read fail-fast (`require_env` shape) with no default and no fallback key.
3. THE model id SHALL remain configuration (env / manifest), never a literal at a call site
   (steering 36).
4. No Phase-A change SHALL add a new parameter, table, workflow, env var or IAM permission, except
   the manifest files and the runtime code that loads them.

### Requirement 6 — Discoverability and registration

**User Story:** As a developer new to the codebase, I want the AI building block to be findable the
same way the filter framework and LazySelect are.

#### Acceptance Criteria

1. THE block SHALL be registered in `.kiro/steering/37-shared-building-blocks.md` (`Planned` until
   Phase A ships, then `Stable`) with guide + reference implementation columns filled.
2. `.kiro/specs/Common/README.md` SHALL link this spec.
3. THE spec SHALL name a reference implementation per plane (SAM: `sam/shared/ai/` + the Members
   `ai-improve` consumer; Flask: `backend/src/services/ai/` + `ai_extractor.py`).
4. THE relationship to `.kiro/specs/Common/ai-model-registry/` SHALL be stated: that spec owns the
   registry's Flask contract and its tests stay valid; this spec extends it with the manifest,
   the SAM plane, the adapter seam and the drift fixes.

### Requirement 7 — Behaviour preservation

**User Story:** As the platform owner, I want Phase A to be a refactor with zero user-visible
change, so it can ship without a migration, a cutover or a notice.

#### Acceptance Criteria

1. THE SAM route `POST /members/templates/{template_id}/ai-improve` SHALL keep the same request and
   response shape, the same gate (`members:admin`), the same free-only behaviour and the same
   error mapping.
2. THE 5 FIN consumers + invoice-test tools SHALL produce the same fields and the same chain order
   as today (only the corrected tier labels differ, which affect the manifest/ledger, not the
   extraction output).
3. NO frontend change SHALL be part of Phase A.
4. NO DynamoDB/MySQL schema change, NO new deploy workflow, NO samconfig parameter change SHALL be
   part of Phase A.
5. THE **one** accepted behaviour change is the **D14 model refresh** (retired → live ids, design
   §2.1), which revives `recommendation` and replaces retired entries in `template_assistance`,
   `structured_extraction`, `vision`, `text_generation`; it SHALL be its own reviewable commit, and
   no other behaviour SHALL change.

## Success metrics

- `grep` for any model id outside the manifest files → empty.
- Cross-plane parity test green; `Common/ai-model-registry` tests still green.
- The drift items closed (retired-ids refresh D14, FIN spec sentence, sanitisation gap documented +
  applied to the vision path).
- Zero behaviour diff on the SAM route and the FIN extraction outputs **except** the D14 model
  refresh (no retired id left in the manifest; `recommendation` has a live chain again).

## Out of scope (Phase B / C — not this spec)

- **Phase B — governance:** system-scope parameters per profile (`ai.profile.<name>.default_model`,
  `.allowed_models`, `.max_cost_tier`, `.enabled`), tenant-scope overrides within the ceiling,
  `FUNCTION_REGISTRY` entries for AI per module, SysAdmin settings panel + usage report, quota
  enforcement, SAM usage persistence (D10), `poster_analysis` profile/consumer (the Events spec
  adds its own consumer; the profile lands in the manifest when that ships).
- **Phase C — hosted gateway:** a standalone AI API service (central quota, key isolation) — only
  if Phase B shows it is needed.
- **Other providers / routers** (a tenant-supplied key, a second provider): a separate decision.
- **Frontend AI UI** of any kind.


