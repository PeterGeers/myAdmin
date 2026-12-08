---
inclusion: fileMatch
fileMatchPattern: "sam/**/public_*.py,sam/**/tenant_directory.py,sam/**/template.yaml"
---

# SAM public (unauthenticated) intake edge — a fenced exception (ADR 0007 companion)

Default edge = authenticated (verified JWT + entitlement in `handler()` BEFORE dispatch; tenant from
`tenant_keys`) — see `35-sam-module-architecture-sam.md`. A module MAY add a **public, token-less
intake** (the Members application form, D27): a DELIBERATE, fenced exception to ADR 0007. The auth
gate is **replaced** by the controls below — never simply dropped.

## The pattern

1. **A SEPARATE public `AWS::Serverless::Api` with NO `DefaultAuthorizer`** — own stage, invoke URL,
   throttle + usage plan. NOT an `Auth: NONE` carve-out on the module API (`MembersPublicApi` +
   `MembersPublicApiUsagePlan`, exactly two explicit method+path routes, never `{proxy+}`).
2. **A token-less entrypoint that NEVER calls `_authenticate_and_authorize`** — dedicated
   `handler/public_app.py` (`MembersPublicFunction`), distinct from `handler/app.py`, thin in the same
   way and REUSING the shared response envelope (`_http._response` / `_error` /
   `_field_errors_array` / `_parse_request`) so there is ONE renderer. Domain/repository reused
   unchanged (public `create_application` reuses the authenticated `create_member` spine).
3. **Tenant is a PATH SLUG resolved against an allow-list — never a token, claim, or body value.**
   No JWT → no verified `tenant_keys`, so the slug (`/public/members/{slug}/…`, D19) resolves to a
   canonical `tenant_id` BEFORE anything else (`domain/tenant_directory.py` + a slug→`tenant_id`
   projection read). The slug grants nothing; it only SELECTS among allow-listed tenants. Unknown /
   forged / blank → a non-probeable 404 indistinguishable from "no such endpoint" (no enumeration
   oracle). The repository `tenant_id`-PK invariant covers this path identically (structural only —
   there is no IAM `LeadingKeys` backstop; `23` §Tenant keys).

## The controls that REPLACE the auth gate (ALL required — not a menu)

- **Honeypot** — a hidden form field; a non-blank value → NEUTRAL 400 BEFORE tenant resolution or
  write (the caller never learns which guard tripped).
- **Payload-size cap** — the raw body is bounded (measured before JSON parse); over-cap → the same
  neutral 400. A bad env override never DISABLES the cap.
- **CORS restricted to the form origin(s), never `*`** — echo `Origin` only when allow-listed, else
  fail closed (no `*` fallback). Headers ride EVERY response so the SPA can read error bodies.
- **API Gateway throttle + usage plan; NO WAF (D17)** — own rate/burst + usage plan. WAF is the one
  material recurring cost and is not provisioned at human-paced form volume; recorded as an easy
  add-on IF real abuse appears.
- **Least-privilege IAM — exact table/queue ARNs, no wildcard, no cross-account** — members write
  (`PutItem`/`UpdateItem`/`Query`/`GetItem` on `${MembersTableName}` + `/index/*`; NO `DeleteItem` /
  `BatchWriteItem`), projection read-only, `sqs:SendMessage` only. The `!Sub` on the table parameter
  means a TEST public fn (`test_*`) can never touch PROD tables.

## Readiness gate (fence WHEN a public edge is live)

Live only for a tenant that is **certified + has a verified sender domain** (`config#mail`:
`mail_certified` + `mail_domain`). Un-ready → a neutral "not available" (no config leak); the submit
path RE-checks the gate (refuse, write no record). No accepted submission is ever un-notifiable.

## Posture: the record is authoritative; the email is best-effort

The accepted **record** (`status=application`, staff inbox / overview filter) is the source of
truth; the notification is offloaded to the mail-send queue + worker and retried → DLQ, NEVER
failing or rolling back the submission.

> Any future public edge (events RSVP, guest checkout) follows THIS pattern plus its own ADR 0007
> companion: own no-authorizer API, token-less entrypoint, slug allow-list, the five controls, the
> readiness gate, and the record-is-authoritative posture.

## References

- ADR 0007 (`docs/decisions/0007-active-tenant-resolution-sam-edge.md`); D27/D17 in
  `.kiro/specs/Members/10 - application-app/`; the per-tenant verified-sender dependency on the
  SNS-SES spec.
- Seams: `sam/members/handler/public_app.py`, `sam/members/domain/tenant_directory.py`,
  `MembersPublicApi` / `MembersPublicFunction` in `sam/members/template.yaml`.
- Layering + the authenticated edge: `35-sam-module-architecture-sam.md`.
