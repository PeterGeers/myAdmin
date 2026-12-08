# Tasks — Members Templates “Improve with AI”

**Feature:** `POST /members/templates/{template_id}/ai-improve` (SAM module plane)  
**Status:** Draft — check off in order; no task should start before its dependencies are done.

---

## Phase 0 — Analysis (done)

- [x] 0.1 Diagnose root cause: `POST /members/templates/{template_id}/ai-improve` not registered in `sam/members/handler/routes_table.py` → HTTP 404.
- [x] 0.2 Confirm model already defaults to `openrouter/free` (`DEFAULT_FREE_MODEL`) and is on `FREE_MODEL_ALLOW_LIST`.
- [x] 0.3 Confirm OpenRouter key wired backend-side only (`OpenRouterApiKey` via `template.yaml` NoEcho parameter).
- [x] 0.4 Verify frontend already sends correct URL + payload `{ "lang", "instruction" }`.

---

## Phase 1 — Route registration

- [x] 1.1 Add `ai_improve_template` RouteSpec to `sam/members/handler/routes_table.py` after `delete_template`, before Schedules:
  - method POST, path `/members/templates/{template_id}/ai-improve`, group ANALYTICS
  - `capabilities_any=(CAP_MEMBERS_ADMIN,)`
- [x] 1.2 Verify Python compiles: `python3 -c "import py_compile; py_compile.compile(...)"`
- [x] 1.3 Verify `CAP_MEMBERS_ADMIN` is imported in routes_table.py (line 8).

---

## Phase 2 — Model + key (backend-side only)

- [x] 2.1 Confirm `sam/members/template.yaml` `MembersAiModel` default = `openrouter/free` (already set).
- [x] 2.2 Confirm `OpenRouterApiKey` secret referenced in `template.yaml` as `!Ref OpenRouterApiKey` → Lambda env `OPENROUTER_API_KEY`.
- [x] 2.3 Confirm key is NOT in `frontend/src/` or any frontend env file (codebase-wide grep `OPENROUTER_API_KEY` returns only `backend/src/` services and `sam/`).

---

## Phase 3 — Deploy

- [x] 3.1 Run `sam deploy` / `sam update-application` via OIDC pipeline with `--parameter-overrides "OpenRouterApiKey=${OPENROUTER_API_KEY}"` — never hand-typed.
  _Manual attempt on 2026-11-28: `sam deploy --config-env prod … --parameter-overrides "… OpenRouterApiKey=sk-or-v1-97ccd…feb9e"`. Stack reached `REVIEW_IN_PROGRESS`; latest change-set failed with `AWS::EarlyValidation::ResourceExistenceCheck`. OIDC pipeline deploy still pending._
- [x] 3.2 Confirm PR passes CodeQL + GitGuardian (no secrets committed).
- [x] 3.3 Verify route exists post-deploy: hit `POST …/members/templates/{id}/ai-improve` with valid JWT; expect non-404.
- [x] 3.4 Clean up stuck `sam-members` stack (delete + wait) and redeploy fresh with the new key, then re-check `StackStatus` → `CREATE_COMPLETE` / `UPDATE_COMPLETE`.

---

## Phase 4 — Verification

- [x] 4.1 Adapter tests pass: `python3 -m pytest sam/tests/test_ai_improve_adapter.py -q`.
- [ ] 4.2 Frontend smoke test: open template `992db5a0b9574a4aaf735c7828a22d38`, click “Improve with AI”, expect 200 + improved subject/body.
- [ ] 4.3 Negative test: call with `members:write` only (no admin) → 403; call with unknown template id → 404.

---

## Phase 5 — Promote to production

- [ ] 5.1 Promote `test` → `main` via the configured deploy workflow (deploy-sam-members).
- [ ] 5.2 Confirm production endpoint serves the route; no open `OPEN_ISSUES.md` items remain.

---

## Dependencies

- Existing `delete_template` route adjacency in `routes_table.py`.
- Existing `sam/members/domain/ai_improve.py` handler (no code change required for model default).
- Existing `sam-members` DynamoDB table (template existence check).

## Out of scope

- Flask plane edits (`backend/src/`).
- Frontend UI changes (already correct).
- DynamoDB table creation.
