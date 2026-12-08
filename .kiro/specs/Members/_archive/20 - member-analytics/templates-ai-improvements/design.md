# Design Document — Member Analytics → Templates “Improve with AI”

## Overview

Members → Analytics → Pivots → Template Manager lets tenant administrators author mail templates. The “Improve with AI” action rewrites a stored template’s subject/body using a free OpenRouter model. This feature fixes the missing `POST /members/templates/{template_id}/ai-improve` route in the SAM members router so the action returns 200 + improved content instead of HTTP 404.

This spec touches the **SAM module plane only** — no Flask/backend (`backend/src/`) changes, no frontend changes (the URL/payload are already correct).

## Architecture

```
Frontend                          SAM members Lambda
──────────────                    ──────────────────
MemberTemplateManager.tsx       handler/routes_table.py (new RouteSpec)
 └── “Improve with AI”             └── dispatch → domain/ai_improve.py
 POST …/ai-improve                  └── OpenRouterAdapter
  {lang, instruction}                └── OPENROUTER_URL (chat/completions)
 200 {subject, body}                <- free model from MEMBERS_AI_MODEL
```

Route table insertion (between `delete_template` and Schedules):

```python
RouteSpec(
    name="ai_improve_template",
    method=HttpMethod.POST,
    path="/members/templates/{template_id}/ai-improve",
    group=RouteGroup.ANALYTICS,
    capability=None,
    capabilities_any=(CAP_MEMBERS_ADMIN,),
    self_service=False,
    summary=(...),
),
```

## Contracts

### Request
`POST /members/templates/{template_id}/ai-improve`  
Body: `{ "lang": "en", "instruction": "…" }`  
Auth: Cognito JWT + `tenant_keys` claim containing `members:admin`.

### Response
`200 { "subject": "...", "body": "..." }`  
`404` when template absent; `403` when caller lacks `members:admin`; `400` for bad payload; `500` on unexpected errors.

## Security

- `OPENROUTER_API_KEY` is a secret (`!Ref OpenRouterApiKey`) injected into Lambda env via `template.yaml`; never in frontend bundle.
- Model selection enforced by `FREE_MODEL_ALLOW_LIST` (fail-closed): only `openrouter/free` + pinned `:free` ids.
- No member PII in the OpenRouter prompt — only the template’s own subject/body/branding.

## Testing

- Unit tests: `sam/tests/test_ai_improve_adapter.py` (key presence, model resolution, allow-list guard).
- Integration: POST route returns 200 with improved subject/body.
- Frontend smoke test: click “Improve with AI” on template `992db5a0b9574a4aaf735c7828a22d38`.

## Phases

1. Register `ai_improve_template` RouteSpec in `routes_table.py`.
2. Confirm `template.yaml` `MembersAiModel` default = `openrouter/free`; wire `OPENROUTER_API_KEY`.
3. Deploy via OIDC pipeline with `samconfig.toml` parameter overrides.
4. Run adapter tests; front-end smoke test.
5. Promote `test` → `main`.
