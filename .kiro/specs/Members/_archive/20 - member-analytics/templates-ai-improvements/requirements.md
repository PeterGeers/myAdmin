# Requirements Document — Members Templates “Improve with AI”

**Feature:** `POST /members/templates/{template_id}/ai-improve` — SAM module plane route that rewrites a stored mail template’s subject/body using a free OpenRouter model.
**Domain:** Members — Member Analytics → Templates manager.
**Status:** Draft (requirements phase).

## 1. Introduction

The Members → Analytics → Pivots → Template Manager’s “Improve with AI” button sends

```
POST {VITE_MEMBERS_API_BASE_URL}/members/templates/{template_id}/ai-improve
```

with payload `{ "lang": "en", "instruction": "…" }`. It currently returns **HTTP 404 Not Found** because the route is not registered in the SAM members router. This spec fixes the missing route, wires the backend-side OpenRouter key, and keeps the handler fail-closed on zero-price ids.

This spec covers the **SAM module plane only** — no Flask/frontend changes needed because the frontend already builds the correct URL and payload.

## 2. Glossary

- **Members Templates Manager:** frontend UI (`MemberTemplateManager.tsx`) listing/storing mail templates per tenant.
- **Mail Template:** stored row in DynamoDB `sam-members` keyed by `template_id`.
- **AI-improve:** OpenRouter-backed subject/body rewrite via a free model.
- **OpenRouter key:** `OPENROUTER_API_KEY` secret, wired backend-side via `template.yaml` (`!Ref OpenRouterApiKey`) → SSM/Secrets Manager. Never exposed to frontend.
- **Free model:** `openrouter/free` default on `FREE_MODEL_ALLOW_LIST` in `sam/members/domain/ai_improve.py` (fail-closed cost guard).

## 3. Requirements

### R1 — Route registration

**User story:** As a tenant administrator using the Templates Manager, I want “Improve with AI” to hit a registered endpoint so it returns an improved template instead of 404.

**Acceptance criteria**

1. THE `ROUTES` table in `sam/members/handler/routes_table.py` SHALL register a `RouteSpec` named `ai_improve_template`:
   - method `POST`
   - path `/members/templates/{template_id}/ai-improve`
   - group `RouteGroup.ANALYTICS`
2. THE route SHALL be gated by `capabilities_any=(CAP_MEMBERS_ADMIN,)`.
3. WHEN the route matches and the template exists, THE edge dispatches to the `ai_improve` domain logic (task 2.4).
4. WHEN the template does NOT exist, THE handler SHALL return a 404 API-safe error.

### R2 — Auth gate

1. THE AI-improve route SHALL require `members:admin` (single-capability gate, NOT any-of write/export).
2. WHEN a caller lacks `members:admin`, THE edge SHALL return 403 before any OpenRouter call.

### R3 — Request payload

1. THE handler SHALL accept `lang` (optional, default `en`) and `instruction` (required, free text).
2. THE handler SHALL ignore unexpected extra fields defensively.

### R4 — Free model enforcement

1. THE model SHALL resolve from `MEMBERS_AI_MODEL`, defaulting to `openrouter/free`.
2. THE resolved model SHALL be validated against `FREE_MODEL_ALLOW_LIST` before any network call; disallowed values raise `DisallowedModelError`.

### R5 — OpenRouter key storage (backend-side only)

1. The key SHALL be supplied via `OpenRouterApiKey` SSM parameter / Secrets Manager referenced by `template.yaml` and injected as `OPENROUTER_API_KEY` env var.
2. The frontend SHALL NOT receive the key.

### R6 — CI/CD gates

1. Deploy SHALL go through `sam deploy` / `sam update-application` with OIDC pipeline + `samconfig.toml` overrides.
2. PR SHALL pass CodeQL + GitGuardian; promotion `test` → `main` SHALL be the release gate.

## 4. Out of scope

- Flask plane edits (`backend/src/`).
- Frontend changes (payload/URL already correct).
- DynamoDB table creation (`sam-members` exists).
- Model allow-list churn beyond pinning free ids at build time (design §12).

## 5. Cross-references

- `.kiro/steering/40-spec-workflow.md`
- `.kiro/steering/23-aws-accounts.md`
- `.kiro/steering/41-shell-environment.md`
- `sam/members/domain/ai_improve.py`
- `sam/members/handler/routes_table.py`
- `sam/members/template.yaml`
- `samconfig.toml`

