---
inclusion: auto
---

# Authentication — Verified-JWT-Only

> Active-rules summary. Full reasoning:
> `.kiro/specs/Common/Serverless-applications/multi-tenant/s2-jwt-verification/` and `Analysis/first_thoughts.md` §1.
> Decision of record: **ADR 0004** (verified-JWT-only; no unverified-header trust;
> per-issuer JWKS verification). Identity model: `21-identity.md`; two-plane picture:
> `20-platform-architecture.md`. Current phase/status: `00-index.md`.

Every backend trusts a request's identity **only** after verifying the JWT signature
against the issuing Cognito pool's JWKS. This holds on **both planes** — the Flask /
MySQL plane (myAdmin) and any SAM-backed module plane.

## Verify before reading any claim

- Verify the JWT **before** reading any claim. No claim (`sub`, `email`,
  `cognito:groups`, `custom:tenants`, …) is trusted until the signature checks out.
- Verification contract: **RS256 signature** against the issuing pool's JWKS, plus
  `iss` (issuer), audience / `client_id` (`aud`), and `exp` (30s leeway).
- **Fail-fast, no dangerous fallback.** Any failed check → **401**. Never fall back
  to an unverified decode, a partial-trust path, or a default identity.

## Issuer → pool registry (config, not code)

- A request's pool is selected by its **`iss`**, then verified against **that** pool's
  JWKS. Unknown issuer → 401.
- Pools are **configuration, not code** — adding a pool (the standing test pool,
  production Pool A, later Pool B) is a registry entry, never a code change. Pool +
  app-client identifiers are documented in `23-aws-accounts.md`.
- The registry is **env-driven and fail-fast**: `COGNITO_POOL_KEYS` lists the pool
  keys; each pool's config comes from per-pool `{KEY}_COGNITO_*` vars. Missing/empty
  required vars → throw at startup (no defaults, no silent skip).

## Cached JWKS + rotation

- JWKS is **fetched and cached** keyed by `iss` — never fetched per request on the
  hot path.
  - Flask plane: module-level cache + TTL.
  - Module plane (Lambda): execution-environment / global scope, reused across warm
    invocations.
- **Rotation:** an unknown `kid` triggers **exactly one** refetch; if the key is still
  unknown after the refetch → 401.

## No unverified-header trust

- `X-Enhanced-Groups`, `X-Tenant`, and any similar client-supplied header are **not**
  a source of truth for identity, roles, or tenant — on **both planes**.
- Roles come only from the verified token's `cognito:groups`.
- Tenant comes only from the verified token's `custom:tenants` (Flask plane).
- `X-Tenant` may act **only** as a *selector* among tenants the verified token already
  grants — never as the grant itself. `X-Enhanced-Groups` is dropped entirely.

## Public surfaces — deliberate, ADR'd exceptions only

An unauthenticated route, or a route authenticated by anything other than a verified JWT,
is an **exception that needs an ADR** — never a shortcut. Two are granted today:

- **ADR 0008** — the SAM public intake (`POST /apply` and its siblings): token-less,
  fenced at the API Gateway, writing only through its own producer.
- **ADR 0011** — the Flask public device edge (`/api/public/zzp/*`): authenticated
  **only** by an `X-Device-Token` header (hash-verified against `zzp_device_tokens`),
  scoped per route, create-only plus one context read, idempotent by `client_uuid`.

Rules that any such surface must follow (both exceptions do):

- Membership is explicit: the route is listed in `PUBLIC_ENDPOINTS` **and** carries a
  written justification in `backend/tests/api/test_route_auth_coverage.py` — a monitor,
  not a gate: it fails the moment an unlisted public route appears.
- The credential is a **header**, never a query parameter, cookie or body field; identity
  (tenant, vehicle, label) comes **from the credential**, and identity keys in the body
  (`administration`, `created_by`) are **refused**, not ignored. Fields the app's own screen renders
  (e.g. `client_name`, or a `vehicle_id` **validated** to the token's administration) are accepted —
  parity means *the same body as the app*, never "accept anything".
- Failures are indistinguishable: missing / malformed / unknown / revoked / expired all
  answer **one identical `401`** — same body, same wording. No oracle.
- A bearer credential is never logged: hash only, and at most a short `prefix` for
  support tickets (`docs/runbooks/zzp-device-tokens.md`).
- The blast radius is bounded by design: create-only (no listing / edit / delete), and
  every write is marked (`source='device'`, audit action `device_create`) so a reviewer
  can tell it apart from an in-app write.
- Throttling lives inside the process, and the limit is stated honestly: the Flask
  limiter is `memory://` — per process, not global (see `30`/`31`).

ADR 0004 still governs every other route. A **third** exception is not a config change:
it needs its own ADR.

## Plane status

Point-in-time status is tracked in `00-index.md`. In summary: the Flask plane is fully
hardened and live in production (signature verification on every authenticated route;
tenant + roles from the verified token; header trust removed), validated against Pool A
(pool `eu-west-1_Hdp40eWmu`, app client `myAdmin-client`, id
`66tp0087h9tfbstggonnu5aghp`). The module (SAM) plane ships signature-verification via
the self-contained `sam/shared` toolkit; reading **tenant** from the token on the module
plane is wired with the first app migration (S5).
