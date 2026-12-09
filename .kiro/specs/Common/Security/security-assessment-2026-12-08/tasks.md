# Implementation Plan: Security Mitigation — 2026-12-08

## Overview

Derived from `requirements.md` (CodeQL Step 0 seed @ `main`/`f865f5d`, 2026-12-08 + the three
manual perspectives over both planes). The seed is **100 open alerts (14 high / 86 medium)** — but
this run's analysis shows the actionable part is small: **1 critical, 14 genuine generic leaks, and
a set of "can't-prove-the-guard" dismissals**. Tasks are grouped by priority (red zone first).
Effort: **S** ≤ 30 min, **M** ≤ 2 h, **L** > 2 h.

> **Analysis + task list only — do NOT fix in this run.** Execute as a separate step, under the
> Change-With-Tests Contract (`30-backend-api-flask-mysql`): any behavioural change to a
> route/service updates its paired test in the same change. Security-sensitive changes (auth, IAM,
> tenant-scoping, error contract) MUST state what is and isn't locally verifiable — every task below
> carries that note.

> **Branch/CI reality (per `43-cicd-deploys`):** work lands on a feature branch → PR **into `test`**
> → `test` deploys TEST → promote `test` → `main` deploys PRODUCTION. Never push to `main` directly;
> a merge to `main` **is** a production deploy. Frontend/Backend CI are `disabled_manually`, so local
> verification is the gate you actually have.

## Status

| Priority | State |
| --- | --- |
| **1 — Red zone + fail-closed defaults** | **DONE** — tasks 1, 2 |
| **2 — Orange zone fixes** | **ALL DONE** — tasks 3, 4, 5, 6, 7, 8 |
| **2b — New findings** | **DONE: 16, 17, 18.** R17 (`bnbfuture` schema) decision recorded in task 18 as its own follow-up |
| **3 — Groene zone / hardening** | **DONE: 9, 10, 11, 12, 13, 14, 19** (LeadingKeys residue swept) |
| **4 — Verification gate** | **DONE** — 15 verified; `py/stack-trace-exposure` 89 → 11 → 1 → 0; merged in PR #332 |


## Task index (numbering is creation order, not document order)

> Tasks 16–18 were created mid-run (Priority 2b) and 19 was added to Priority 3; the numbers are
> stable IDs cited from code docstrings and the risk register, so they are not renumbered. The order
> in this file is **by priority, not by number**: Priority 2b (R16/R17 — a live cross-tenant write and
> a cross-tenant read, scores 15 and 12) ranks above the Priority 3 greene-zone hardening in
> 9–14, which is why it sits between 8 and 9. **Nothing is missing: all 19 are listed below, and
> `sorted(numbers) == 1..19`.**

| # | Task | Where | State |
| --- | --- | --- | --- |
| 1 | SES/SNS webhook: authenticate the caller, stop the SSRF (R1) | Priority 1 | done |
| 2 | `FLASK_DEBUG` fails closed (R9) | Priority 1 | done |
| 3 | The 8 generic-`Exception` echoes → generic envelope (R7) | Priority 2 | done |
| 4 | Route-auth inventory: reconciled against the existing URL-map guard (R4) | Priority 2 | done |
| 5 | `LeadingKeys` doc drift — option (b), 9 steering files + the prompt (R2) | Priority 2 | done |
| 6 | Whole-plane AST scan: no DynamoDB outside a data-access layer | Priority 2 | done |
| 7 | OAuth callback: allow-listed `postMessage` origin, no `'*'` (R5) | Priority 2 | done |
| 8 | Typed errors replace `str(exc)` — 54 sites + 2 dismissals (R3) | Priority 2 | done |
| 9 | `py/path-injection` ×11: make the guard provable, or dismiss (R8) | Priority 3 | done |
| 10 | Dismiss the 3 mitigated `clear-text-logging` alerts (R12) | Priority 3 | done |
| 11 | `permissions:` block on `fallback-lint.yml` (R10) | Priority 3 | done |
| 12 | MySQL off `0.0.0.0` in docker-compose (R11) | Priority 3 | done |
| 13 | Untrack the `.aws-sam` build artefact (R13) | Priority 3 | done |
| 14 | `Common/Security/` gets an area index (R15) | Priority 3 | done |
| 15 | Verification gate: paired tests + a fresh CodeQL diff | Priority 4 | done |
| 16 | `PatternAnalyzer` service-side taint (the last 3 stack-trace alerts) | Priority 2b | done |
| 17 | STR payout: cross-tenant write closed (R16) | Priority 2b | done |
| 18 | STR reads: cross-tenant summary/future-trend (R17) | Priority 2b | done |
| 19 | Finish the `LeadingKeys` sweep in the spec/analysis layer | Priority 3 | done |

## Priority 1 — Red zone (score ≥ 15) + fail-closed one-liners

- [x] **1. RT-1 — Authenticate the SES/SNS webhook and stop the SSRF** — `backend/src/routes/email_log_routes.py:59-125`
  - Action (a): implement real **SNS signature verification** — parse `SigningCertURL`, require it to
    be `https://sns.<region>.amazonaws.com/…`, download + cache the cert, verify `SignatureVersion`
    1/2 over the canonical string (`cryptography`; confirm it is available on the Flask plane before
    adding a dependency), and **reject with 401 on failure**.
  - Action (b): for `SubscriptionConfirmation`, allowlist `SubscribeURL` to
    `https://sns.<region>.amazonaws.com/…` **before** `urllib.request.urlopen`; reject any other
    scheme/host (kills the `file://` and internal-host paths).
  - Action (c): for `Notification`, require `TopicArn` == the configured topic ARN; ignore otherwise.
  - Action (d): delete the false "Security: validates the SNS message signature" docstring sentence
    and replace it with the name of the function that now enforces it (Lessons #2).
  - Effort: **M (~2 h)**. Verify: **unit tests are the only reliable local check** (a real SNS
    delivery cannot be reproduced locally) — new tests for (i) bad signature → 401, (ii) non-AWS
    `SubscribeURL` → rejected and **no outbound request** (assert via a monkeypatched `urlopen`),
    (iii) foreign `TopicArn` → ignored, (iv) a valid fixture still returns `200 {"status":"ok"}`
    (the "return 200 to prevent SNS retries" behaviour must survive). Live SNS confirmation in TEST
    is **not** locally verifiable — verify post-deploy via the AWS console "Request confirmation".
  - **Security note:** the only red-zone item. Ship it **alone** on its own branch so the blast
    radius is one route; the 200-on-error retry semantics are load-bearing for SNS.
  - **Done (2026-12-08).** Implemented in `backend/src/services/sns_message_verifier.py` (new) and
    wired into the route. What landed: real SNS signature verification (v1 = SHA1withRSA,
    v2 = SHA256withRSA over the canonical string, `Subject` included when present), the AWS-host
    allowlist for `SigningCertURL` **and** `SubscribeURL` (https + `sns.<region>.amazonaws.com`
    only, no credentials, port 443, **redirects refused**), the optional `SES_SNS_TOPIC_ARN` topic
    check, a header/body type-confusion guard, and a certificate cache. Unverifiable bodies now
    answer **401** (nothing is touched); a *verified* message whose processing fails still answers
    **200** so SNS keeps retrying.
  - **Ops action (required):** set `SES_SNS_TOPIC_ARN` on the Railway service. Unset, the endpoint
    still enforces the signature but logs a one-time warning and accepts any *AWS-signed* topic;
    set, a foreign topic is rejected. Deliberately not fail-closed-on-unset — that would silently
    drop every genuine SES event in an environment that never configured it.
  - **Tests:** `backend/tests/unit/test_sns_message_verifier.py` (new, 44 tests — a real RSA key +
    self-signed certificate, only the transport mocked) and the `TestSESWebhook` class in
    `backend/tests/api/test_email_log_routes.py` rewritten to the new contract (unsigned → 401,
    invalid JSON → 401, verified → 200, processing error → 200). 80 tests green; `ruff` clean.
  - **Locally NOT verifiable:** a live SNS subscription confirmation and a real SES delivery —
    verify on TEST after deploy via the AWS console "Request confirmation" on the topic.

- [x] **2. RT-5 — Make `FLASK_DEBUG` fail closed** — `backend/src/app.py:724` (+ `docker-compose.yml:57`)
  - Action: `os.getenv("FLASK_DEBUG", "false")`; if `RAILWAY_ENVIRONMENT == "production"` force
    `debug = False`.
  - Effort: **S (~15 min)**. Verify: extract the expression into a helper (`_resolve_debug_flag()`)
    so it is unit-testable; plus a manual `python src/app.py` smoke that prints `debug=False`.
    Production start is `waitress-serve src.wsgi:app`, so there is **no production behaviour change**
    — do not claim one.
  - **Done (2026-12-08).** `backend/src/runtime_flags.py` (new, dependency-free) exposes
    `resolve_debug_flag()`; `app.py` calls it instead of reading `FLASK_DEBUG` inline. Default is
    **off**; `1`/`true`/`yes`/`on` are explicit opt-ins (so `.env.example`'s `FLASK_DEBUG=1` keeps
    working); any production environment name (`RAILWAY_ENVIRONMENT` / `FLASK_ENV` / `APP_ENV` /
    `ENVIRONMENT` = `production`/`prod`) forces `False`.
  - **Tests:** `backend/tests/unit/test_runtime_flags.py` (new, 23 tests) covers the fail-closed
    default, every truthy/falsey spelling, production hard-off, and the `os.environ` path.
    `ruff` clean.
  - **Not changed on purpose:** `docker-compose.yml:57` keeps `FLASK_DEBUG=true` as the explicit
    dev opt-in — the fix removes the *implicit* default, not the deliberate one. Production starts
    via `waitress-serve src.wsgi:app` and never reaches this code.

## Priority 2 — Orange zone, actionable fixes (score 8–14)

- [x] **3. RT-6 — Sweep the 14 genuine generic-`Exception` leaks** — the `except Exception` subset of the 84 `py/stack-trace-exposure` alerts
  - Action: re-run the classification (method in `requirements.md` Step 0) to list the exact 14
    `file:line`s, then convert each to
    `return error_response(e, "<generic caller-safe message>", status=…)` from
    `routes/error_responses.py`. **Do NOT touch the 69 deliberate `ValueError`/domain-error
    messages** — those are intentional and are task 8's problem.
  - Known member: `routes/tenant_admin_storage.py:203` (`f"S3 storage validation failed: {e!s}"`).
  - Effort: **M**. Verify: per-file paired route test asserting the generic shape; `ruff` clean;
    `py/stack-trace-exposure` drops by **exactly 14** on the next scan — predict the number this
    time (Lessons #1).
  - **Done (2026-12-08) — and the "14" turned out to be 8 + 6, not 14 converts.** Re-classifying
    each alert against its *sink* (not just its `except`) split the 14 three ways:
    - **8 converted** to the repo's existing `error_payload` / `error_response` envelope:
      `audit_routes.py` CSV-export + cleanup failures (`message: str(e)` → generic + `error_id`),
      `tenant_admin_storage.py` S3 + Drive validation 400s (`{e!s}` → generic + `error_id`),
      `invoice_routes.py` upload 500 (`f"{type(e).__name__}: {e!s}"` → `error_response`, and the
      ~10 lines of stdout traceback printing deleted — the helper already logs with stack),
      `duplicate_detection_routes.py` ×3 (graceful-degradation `error_message`, the DB-insertion
      `message`, the outer 500). Body shapes and the graceful-degradation contract are preserved —
      only the exception text is gone; `duplicate_detection_routes.py` gained a module logger since
      it was logging to stdout.
    - **2 are deliberate diagnostics, not leaks** — `tenant_admin_storage.py:346,412` return
      `test_result["read_error"|"write_error"]` from an endpoint whose entire purpose is "test my
      storage access". The exception text IS the answer for that Tenant_Admin. → move to task 8's
      dismissal bucket, do not rewrite.
    - **3 are taint from a *service*, not the route** — `pattern_storage_routes.py:116,161,306`
      already call `error_response`; the taint enters through `PatternAnalyzer` embedding exception
      text in its result dict. The fix belongs in the analyzer service, not the route. **New task
      16** below.
  - **Tests:** 2 new envelope tests in `tests/api/test_audit_routes.py` (cleanup + export exception
    paths assert generic message, no raw text, `error_id` present); 2 existing tests **retargeted**
    because they pinned the leak itself — `tests/api/test_invoice_routes.py` asserted
    `"drive exploded" in body["error"]` and `tests/api/test_duplicate_api.py` asserted
    `'Database connection failed' in duplicateInfo['error_message']`; both now assert the generic
    message AND that the raw text is absent (a strictly stronger assertion). 77 tests green across
    the 5 affected API files; `ruff` clean on all 4 production files.
  - **Locally verifiable:** all of it (pure response-shape changes). The CodeQL count itself is not
    — expect `py/stack-trace-exposure` 84 → **76** (8 converted; the 6 kept stay flagged).

- [x] **4. R4 — Turn the route-auth inventory into a permanent test** — **already exists**: `backend/tests/api/test_route_auth_coverage.py` (walks the real Flask URL map, `PUBLIC_ENDPOINTS` / `DELEGATED_OR_MANUAL` allowlists)
  - **Correction (2026-12-08, found while executing task 1):** this task was written as "create a
    new test" because the run's static scan only looked at source text. The guard already exists
    and is stronger than the proposal (it inspects the *URL map*, so a decorator that does not
    actually wrap the view fails too). What remains is the data the static scan produced: 430
    route decorators / 399 authenticated. Reconcile the two views — add any route the static scan
    found but the allowlists do not cover, and delete this task once they agree.
  - **Done (2026-12-08) — reconciled, and it surfaced a NEW High.** The URL-map guard passes
    (3 tests), so every registered route is accounted for. The one route the static scan flagged as
    `[unverified]` is confirmed SAFE: `routes/str_routes.py:351` `/api/str/import-payout` is an
    OPTIONS-wrapper that delegates POST to the decorated `str_import_payout_authenticated()`.
    **But following that delegation found a real gap:** that handler carries `@cognito_required`
    and **no `@tenant_required()`**, so no tenant exists in its scope; it then does
    `STRDatabase().update_from_payout(...)`, whose SQL is
    `UPDATE bnb … WHERE reservationCode = %s AND channel = 'booking.com'` — **no `administration`
    predicate anywhere** (`backend/src/str_database.py:560-620`). Any holder of `str_create` for
    *any* tenant can therefore rewrite another tenant's booking financials (gross, channel fee, VAT,
    tourist tax, nett, price/night) by submitting that tenant's reservation codes. No CodeQL rule
    covers it — this is exactly the manual-review class R4 existed to find. → **new R16 / task 17**.
  - Action: port the scripted scan (430 decorators / 399 authenticated) into a test asserting every
    route is either auth-decorated or on an explicit `PUBLIC_ROUTES` allowlist with a one-line
    justification. Seed the allowlist from the routes read this session:
    `landing_page_routes/public_endpoints.py:231,263,321`, `signup_routes.py:43,91,122`,
    `static_routes.py` (9), `system_health_routes.py:50,190`, `app.py:251,252`,
    `environment_routes.py:58,59`, `config_routes.py:41,76`, `email_log_routes.py:59`,
    `tenant_admin_credentials.py:422`, `media_asset_routes/admin_endpoints.py:84`.
  - Also **close the `[unverified]` gap**: read `routes/str_routes.py:351`
    (`/api/str/import-payout`) and confirm it is an OPTIONS-wrapper like `:50`. If it is unguarded,
    that is a **new High** — record it here before doing anything else.
  - Effort: **M**. Verify: the test *is* the verification; it must fail when a new undeclared route
    is added. No runtime behaviour change.

- [x] **5. RT-2b — Resolve the `LeadingKeys` documentation drift (DECISION, not code)** — `35-sam-module-architecture-sam.md` rule 5, `23-aws-accounts.md` §Tenant keys, `prompt-security.md` §SAM tenancy, `sam/members/template.yaml:598-608`
  - Action — pick **one**:
    - **(a) deploy** `LEADING_KEYS_IAM_POLICY_PLAN` (`sam/members/repository/table_design.py:254`) —
      needs per-request session tagging; a live-IAM change; **high risk, needs sign-off**; or
    - **(b) document reality** — amend the three documents to "structural-only isolation; the
      `LeadingKeys` backstop is a documented **undeployed** plan; the compensating
      repository-invariant tests are the control".
  - Effort: **L** (a) / **S ~30 min** (b). Verify: all four artefacts agree afterwards.
  - **Security note:** a steering/ADR change is a **governance definition-of-done** item
    (`40-spec-workflow`). **Requires sign-off — not autonomously dispatchable.**
  - **Done (2026-12-08) — DECISION: option (b), document reality.** Sign-off given. Nothing was
    deployed to IAM; the code was already correct and is unchanged.
  - **Blast radius was 3× the task's estimate.** The task named three documents; a grep after fixing
    them found the same false claim in **six more steering files**, so the drift was corrected
    everywhere rather than relocated (9 files total):
    | File | Change |
    | --- | --- |
    | `35-sam-module-architecture-sam.md` | rule 5 rewritten (+ responsibility-matrix row, "tenancy in the repository" line): structural-only, plan UNDEPLOYED, names the two enforcing tests, states the session-tag requirement |
    | `23-aws-accounts.md` | §Tenant keys + the table-isolation guardrail: "the **only** IAM-level isolation is exact-ARN; `LeadingKeys` is not deployed" |
    | `prompt-security.md` | Plane-2 tenancy bullet, the storage/IAM bullet, the domain-table row, the red-team "repository bypass" + "IAM scope" bullets, and attention points E12/E14 — a future security run can no longer be fed the falsehood as context |
    | `20-platform-architecture.md` | module-contract seam 4 + the projection-governance boundary sentence |
    | `31-backend-database-flask-mysql.md`, `39-backend-data-access-sam-dynamodb.md`, `12-project-structure.md`, `11-tech-stack.md`, `36-config-and-parameters.md`, `44-sam-public-intake.md` | each one-line mention now says structural-only and points at `23` §Tenant keys |
  - **Verification:** `grep -rn LeadingKeys .kiro/steering/` now returns **only** disclaimers — every
    remaining occurrence sits inside a "no backstop / structural only / undeployed plan" statement.
    No code, deploy, template or `samconfig` change, so nothing to run.
  - **Revisit point (recorded, not scheduled):** deploy the plan if a **second module ever shares the
    Members table or execution role** — then structural-only isolation starts degrading and the
    `AssumeRole` + session-tag cost is worth paying. Otherwise rule 5a (own table per module) keeps
    (b) the right answer.
  - **Optional follow-up (not done):** an ADR (`docs/decisions/`) capturing "structural-only for now,
    `LeadingKeys` deferred pending session tagging". The reasoning already lives in
    `sam/members/repository/table_design.py:240-253` and in rule 5, so an ADR is duplication unless
    the decision log is wanted as the single record.

- [x] **6. RT-2 interim — Static assertion that no DynamoDB client exists outside the repository** — `sam/tests/`
  - Action: walk tracked `sam/**/*.py`, exclude `.aws-sam/build` and `tests/`, assert no `boto3`
    DynamoDB client import outside `**/repository/`. Complements `test_handler_repository_boundary.py`
    (runtime) with a static guarantee.
  - Effort: **S**. Verify: passes now, fails if a client is added anywhere else.
  - **Done (2026-12-08) — extended the existing guard instead of adding a second one.**
    `sam/tests/test_handler_repository_boundary.py` already scanned `handler*/router*` with an AST
    walk; the gap was the rest of the plane (a `domain/`/`worker/` module could have grown a client
    unnoticed). Added a whole-plane scan with an **explicit, justified allowlist**
    (`DATA_ACCESS_ALLOWLIST`): the Members `repository/`, `pretokengen/projection_governance_reader.py`
    (that Lambda's read-only data-access layer, ADR 0006), and `members/migration/`.
    **The scan immediately found two REAL pre-existing exceptions** — the migration modules
    (`functional_groups_list_to_map.py:238,336`; `membership_type_catalog_to_field_options.py:417,585`)
    do deliberate whole-table `scan()` + `put_item()`. That is correct for a backfill and wrong for
    a request path, so it is now allowlisted *with that reasoning written down* rather than silently
    skipped. 8 tests green (6 existing + 2 new); the new scan is non-vacuous (asserts
    `members/domain` is in scope).
  - **Note:** this is the interim control for R2 — it closes the *code* half. The IAM `LeadingKeys`
    decision (task 5) is still open and still needs sign-off.

- [x] **7. RT-3 — Restrict the OAuth callback's `postMessage` target origin** — `backend/src/routes/tenant_admin_credentials.py:437-500`
  - Action: replace `postMessage(payload, '*')` with the explicit allow-listed frontend origin(s),
    derived from the same `ALLOWED_ORIGINS` source `app.py:343` uses (not a new literal). Apply to
    **all three** emitted messages (error / missing-parameters / success).
  - Effort: **S**. Verify: source-level test asserting `'*'` no longer appears as a `postMessage`
    target in this file — there is **no JS harness for the inline HTML**, so state that honestly in
    the commit message. Manual: the Drive-connect popup still closes in dev.
  - **Done (2026-12-08).** `tenant_admin_credentials.py` gained `_oauth_parent_origins()` and
    `_parent_notify_script()`. All **4** `postMessage(..., '*')` sites (authorization-failed,
    missing-parameters, success-with-`code`, callback-error) now post once per allow-listed origin
    from the **same** `ALLOWED_ORIGINS` var `app.py` gives CORS (same default, plus the localhost dev
    origins outside production) — no second literal to drift — and additionally to
    `window.location.origin` so a same-origin SPA (Flask serving the built frontend) keeps working.
    A missing opener no longer throws before `window.close()`. An empty allowlist **fails closed**
    (nobody is notified, one warning logged) rather than falling back to `'*'`. The reflected-XSS
    defence is untouched (`json.dumps` into the JS-string context).
  - **Tests:** `tests/unit/test_oauth_callback_postmessage_origin.py` (new, 10 tests) — allowlist
    resolution (production / dev / default / empty→warn-once), the injected script (no wildcard, all
    origins embedded, own-origin included, opener guard), plus a **source-level** guard that any
    wildcard `postMessage` target reappearing in the module fails. The 19 existing credential-route
    tests still pass; `ruff` clean.
  - **Locally NOT verifiable:** the real popup → parent hand-off needs a browser + a live Google
    round-trip. Verify once in TEST by connecting Drive and confirming the token exchange completes.
  - **Follow-up worth knowing:** the frontend listener must accept the message from the allow-listed
    origin; if it currently accepts any `event.origin`, tighten it there too (frontend, not this
    spec's plane).

- [x] **8. R3 — Deal with the 69 deliberate validation messages** (alert fatigue, not a leak) — the `ValueError`/`ClosedPeriodError`/`PermissionError`/`InvalidCodeError`/`ResendRateLimitError`/`PoolResolutionError`/`RuntimeError` subset
  - Action — pick **one**, per file:
    - **(a)** introduce a typed `ValidationError` carrying an explicit `.message` field, raise it from
      the services, and answer with `error_response(e, e.message, status=400)` — CodeQL then sees a
      typed attribute, not exception text; **or**
    - **(b)** batch **dismiss-with-reason** on GitHub ("deliberate caller-safe validation message,
      never a stack trace"), one reason per pattern, recorded in `Notes`.
  - Effort: **M** either way. Verify (a): paired route tests keep the same body and status; (b):
    dismissal reasons visible in the GitHub UI and recorded here.
  - **Security note:** preserving these messages is **correct** — they are the UX contract. The
    defect is that they are indistinguishable from leaks at the analysis layer.
  - **Stage 1 DONE (2026-12-08) — the `zzp_trip` family: 15 of the 69 alerts. Path chosen: (a),
    typed errors** (dismissals left the alerts meaningless and they would re-fire on new code).
    What landed:
    - `backend/src/domain_errors.py` (new) — `DomainError` + `ValidationError`/`NotFoundError`/
      `ConflictError`, each carrying an explicit caller-safe `message` and a `default_status`.
      **`DomainError` subclasses `ValueError` on purpose**: every legacy `except ValueError` and
      every `pytest.raises(ValueError)` keeps working, so a partially-migrated tree can never turn
      a deliberate 400 into a 500. That single decision is what makes this task stageable at all.
    - `routes/error_responses.py` — `domain_error_response(exc)` (answers `exc.message` at
      `exc.default_status`, no `error_id`) and `value_error_response(exc)` (the shim that replaced
      `jsonify({'error': str(ve)})`: a `DomainError` yields its message; a plain `ValueError` from
      input coercion yields a generic 400 instead of echoing Python internals).
    - 24 service raises converted in the 4 services this family reaches: `zzp_trip_service` (4),
      `zzp_route_preset_service` (3), `zzp_vehicle_service` (10), `parameter_service` (7).
      **`module_registry` deliberately NOT converted** — its messages name env vars and its raises
      come from the `@module_required` decorator, i.e. outside the handler `try`, so converting it
      would only add a config-leak path.
    - `zzp_trip_routes.py`: 15 catch bodies → `return value_error_response(ve)`; `str(ve)` is gone
      from the file.
    - **Messages and statuses are byte-identical** — this stage removes the taint, it does not
      redesign REST semantics.
  - **Tests:** `tests/unit/test_domain_errors.py` (new, 12 tests) pins the three properties that
    matter — `DomainError` IS a `ValueError` (staging safety), the response carries the explicit
    message, and a plain `ValueError` answers a generic 400 with **no** Python internals and **no**
    echo of the offending input. **430 passed** across the 18 paired test files. Five mocks in
    `tests/api/test_zzp_vehicle_api.py` were retargeted from `side_effect = ValueError(...)` to
    `ValidationError(...)` because they model a *domain* failure and must mirror the real service
    (the assertions themselves were kept — they still assert the caller sees the message). `ruff`
    clean on all 7 source files.
  - **Stage 2a DONE (2026-12-08) — the `pivot` family: 13 more alerts (28 of 69 total).** This one
    earned the typed hierarchy properly: `pivot_routes.py` was *branching on exception text*
    (`if "already exists" in str(e): ... 409` / `if "not found" in str(e).lower(): ... 404`), i.e.
    HTTP status derived from English prose inside a message.
    - `pivot_model_store.py`: 10 raises classified — 1 `ConflictError` ("already exists"), 2
      `NotFoundError` ("Pivot model not found"), 7 `ValidationError`. One of the "validation" raises
      was itself leaking: `f"Invalid JSON in model definition: {e}"` embedded another exception's
      text; it is now the plain `"Invalid JSON in model definition"` (same 400, no internals).
    - `pivot_service.py`: 5 `ValidationError`.
    - `pivot_routes.py`: **6 catch blocks → one line each** (`return value_error_response(e)`). The
      3-way and 2-way status branching is **deleted** — 409/404/400 now come from
      `ConflictError`/`NotFoundError`/`ValidationError.default_status`, so the statuses are identical
      but the prose no longer decides them. `str(e)` count in the file: 0.
    - `RuntimeError` guidance blocks at `:140`/`:402` untouched (they already go through
      `error_response`, no alert, and they are deliberate 500s).
  - **Tests:** 7 mocks in `tests/api/test_pivot_routes.py` retargeted to the classes the store now
    raises (1 `ConflictError`, 2 `NotFoundError`, 4 `ValidationError`) with the assertions kept —
    the 409 and 404 tests still assert those exact statuses, which is the point. **122 passed** across
    the 8 pivot test files, matching the pre-change baseline of 35 in `test_pivot_routes.py`.
    `ruff` clean (it also removed 7 now-obsolete `# noqa: TRY004` markers).
  - **Stage 3 DONE (2026-12-08) — the final sweep: every remaining `ValueError`-fed site is converted.**
    Worked from a survey of all 15 remaining files: **22 mechanical** catches (2-line
    `jsonify({"success": False, "error": str(x)}), 400` → `value_error_response(x)`) and **10
    hand-made** ones.
    - 22 mechanical, across `zzp_routes` (6), `product_routes` (4), `zzp_time_routes` (3),
      `contact_routes` (3), `parameter_admin_routes` (2), and 1 each in `zzp_debtor_routes`,
      `zzp_trip_import_export_routes`, `tax_rate_admin_routes`, `sysadmin_pivot_routes`.
    - Bare-shape sites (no `success` key) went through
      `domain_error_response(e, include_success=False)`: `chart_of_accounts_routes` (2),
      `asset_routes` (1), `tenant_module_routes` (1).
    - Services converted with them: `chart_of_accounts_routes`' own validators (4),
      `asset_service` (1), `zzp_invoice_service` (2 `NotFoundError` + 2 `ValidationError`),
      `zzp_invoice_delivery` (2 targeted), `tax_rate_service` (1),
      `media_asset/{helpers,lifecycle}` (12), `zzp_debtor_routes`' route-local raise (1).
      **`module_registry`: exactly ONE raise converted** — the "module must be active before
      enabling" dependency rule, which is caller-facing. Its env-var/unknown-module raises stay
      plain `ValueError` on purpose: they leak configuration names and are reached from the
      `@module_required` decorator, outside any handler `try`.
    - `zzp_routes`: the last `str(ve)` **sniff** (`if "not found" in str(ve).lower()`) became
      `isinstance(ve, NotFoundError)`, and the dead `getattr(ve, "code", None)` became
      `ve.code if isinstance(ve, DomainError)` — so the machine `code` is now sourced from a typed
      attribute instead of being scraped off an arbitrary exception.
    - **Found and fixed a leak no alert reported:** `zzp_trip_import_export_routes`' `except
      RuntimeError` was returning `str(re)` at 500. Now `error_response(re, "Export failed")`
      (+ the missing import, caught by `ruff` F821 before the tests ran).
  - **Tests:** 3 more files needed mock retargeting (`test_zzp_routes`, `test_zzp_invoice_delivery_routes`,
    `test_media_asset_routes`, `test_landing_page_image_upload` — 7 mocks) because they mocked the
    service with a plain `ValueError` while asserting the message. One failure traced to a
    **route-local** raise in `zzp_debtor_routes` feeding `zzp_routes` — converted rather than
    papered over. Final targeted runs: **556 passed** (12-file family run), **94 passed** (after the
    mock retargeting), **205 passed** (trip import/export). `ruff` clean on every touched file.
  - **Stage 4 DONE (2026-12-08) — the last six, and the task closes.**
    - `db_exceptions.ClosedPeriodError` now stores `.message` (it already composed one from the
      transaction years), and `banking_routes`' 3 handlers answer `e.message` instead of `str(e)`.
    - `signup_service.InvalidCodeError` / `ResendRateLimitError` gained an explicit `.message` set
      from the raise-site literal — so `signup_routes`' 400 and 429 keep their wording ("Invalid
      verification code" / "Verification code has expired" / the resend wait text) without ever
      touching `str(exc)`.
    - `tax_rate_admin_routes`' `except PermissionError` answers a **static** "Access denied" at 403:
      `PermissionError` is builtin, so it has no caller-safe text at all.
    - **84 tests passed** (signup + banking routes + banking service); `ruff` clean.
  - **The 2 dismissals are DONE, on GitHub, with reasons recorded** (alerts `1352` =
    `tenant_admin_storage.py:346`, `1351` = `:412`, state `dismissed`, reason `won't fix`):
    > "Deliberate diagnostic: this endpoint reports a storage access-test result, so the exception
    > text IS the answer the Tenant_Admin asked for about their OWN tenant. No platform or
    > other-tenant internals. Dismissed by security-assessment-2026-12-08 task 8."
    (First PATCH attempt returned 422 — GitHub caps `dismissed_comment` at 280 chars. Worth knowing
    for the next run.)
  - **Task 8 COMPLETE.** Every response that used to carry exception text now either answers a typed
    `DomainError.message` (`domain_errors.py`), a class-declared `.message`, or a static message.
    **54 converted call sites + 6 typed/static handler bodies + 2 dismissals.**
    What is deliberately NOT in this task, and is tracked: the 3 `pattern_storage_routes` alerts and
    the `sysadmin_health.py:314` success-payload taint — all three are exception text entering via a
    **service's result dict**, so the fix belongs in that service (**task 16**), not in the route.
  - **Confirmation owed:** this removes the taint, but only a fresh CodeQL scan proves the count. The
    prediction: `py/stack-trace-exposure` 84 → **~4** (the 3 service-taint + 1 success-payload), with
    everything converted showing as fixed and nothing new appearing. That is **task 15**.
    in every service that family reaches; (2) `return jsonify({'error': str(ve)}), 400` →
    `return value_error_response(ve)`; (3) retarget any test mock that raises the old type; (4) run
    the paired tests. Effort ≈ **M per family** (~20–40 mechanical edits + its suite).
  - **Roster: closed.** All 31 of the former remainder are converted (stage 3). The two stops
    that remain are not conversions: the 2 `tenant_admin_storage` diagnostics (dismiss — the
    exception text IS the answer for that Tenant_Admin) and the 3 `pattern_storage` alerts
    (task 16, service-side taint where the route already calls `error_response`).
  - **Not this task:** `tenant_admin_storage.py:346,412` (deliberate diagnostic → dismiss with a
    reason) and `pattern_storage_routes.py:116,161,306` (task 16, service-side taint — the route
    already calls `error_response`; the fix belongs in `PatternAnalyzer`).

## Priority 2b — New findings surfaced *while executing* Priority 2

> Both were found by following where the code actually goes, not by a scanner. Neither is in the
> original 100-alert seed.

- [x] **16. PatternAnalyzer embeds exception text in its own result dict** — `backend/src/services/` (the analyzer behind `pattern_storage_routes.py:116,161,306`)
  - Action: find where `PatternAnalyzer` / `get_pattern_summary` / `get_incremental_update_stats`
    put `str(e)`-derived text into the returned dict, and make it return an error *signal* (or log +
    return an empty/partial result with a generic marker) instead. The 3 `py/stack-trace-exposure`
    alerts sit on the route's success payload only because the service taints it.
  - Effort: **M**. Verify: paired analyzer-service tests; then the 3 route alerts should clear.
  - **Why it is separate:** the routes already call `error_response` — converting them again would
    change nothing. Fixing the route would be treating the symptom.
  - **Security note:** low direct impact (internal detail in a success payload); it is the last of
    the 14 that is neither deliberate nor a route-level echo.
  - **Done (2026-12-08) — and the taint was two function calls, not the analyzer class.**
    `pattern_analyzer.py` itself has **no** `except` at all: it is a façade, and its `get_*` methods
    are one-line delegations straight into `pattern_storage.py`. So the "fix the analyzer" framing
    was right about the layer and wrong about the file. The actual sources were two `except
    Exception` blocks in **`backend/src/pattern_storage.py`**:
    - `get_incremental_update_stats` → `{"error": f"Could not retrieve incremental update stats: {e}"}`
    - `get_pattern_storage_stats` → `{"error": f"Could not retrieve storage stats: {e}"}`
    **One embed reached three responses**: `storage_stats` is served directly by `/api/patterns/analyze`
    and `/api/patterns/stats`, *and* re-served inside `get_pattern_summary`'s payload as
    `summary["storage_stats"]` — which is exactly why all three alerts pointed at route dicts while
    the defect lived in the service.
  - **Fix:** both now log the exception server-side (`logger.error(..., exc_info=e)` — the module had
    no logger at all, so one was added) and return a **static, caller-safe** message at the same
    `"error"` key. The graceful-degradation contract is untouched: same keys,
    `"database_storage_active": False` / `"incremental_updates_available": False` unchanged, and the
    tenant still echoed back on the incremental path. Chose "keep the key, drop the text" over
    dropping the key — a caller may branch on `"error" in stats`.
  - **Tests:** `tests/unit/test_pattern_storage_error_payload.py` (new, 5 tests) asserts both failure
    paths carry the static message with **no** echo of the exception or of a secret-looking marker,
    that the exception still reaches the log **with its stack** (`records[0].exc_info is not None` —
    dropping it from the response must not drop it from operations), and that the happy path gains
    no `error` key.
  - **Suite:** `163 passed, 1 skipped` across `tests/patterns/` (the whole committed directory),
    `test_pattern_api.py`, `test_pattern_storage_tenant_scope.py`, `test_pattern_analyzer.py`,
    `test_pattern_detection.py` and the new file. `ruff` clean.
  - **Also fixed while tracing that class — `sysadmin_health.py` (5 embeds, only 1 alerted).**
    The last untraced alert was `:314`, the `/health` success payload. The source was `:290`'s
    `"message": f"AWS Cognito error: {e!s}"` in the pool-resolution handler, which lands in the
    `services` list. Grepping the file showed **five** such embeds — `:93` database, `:142` cognito,
    `:195` SNS, `:253` OpenRouter, `:290` pool resolution — i.e. every health check leaked its
    exception text to the SysAdmin UI while CodeQL only flagged one path. All five now carry static
    messages ("Database connection failed", "AWS Cognito error", …) and each already logged the real
    exception on the line above. **`10 passed`** on `test_sysadmin_health.py` — its two assertions were
    substring-based (`"AWS Cognito error" in message`), so they keep passing.
  - **Where this leaves `py/stack-trace-exposure`:** every route/service echo identified in this run
    is now converted or dismissed, and every alert in the 84 has been traced to a specific line.
    **Prediction for the rescan (task 15): 0** — with the caveat that the whole design rests on
    CodeQL treating an explicitly-set `.message`/`.code` attribute as *not* stack-trace information.
    If the rescan disagrees, the fallback is a narrow dismissal pass over the `.message` sites, which
    the spec records rather than assuming away.

- [x] **17. R16 — NEW HIGH: `/api/str/import-payout` writes cross-tenant** — `backend/src/routes/str_routes.py:351-453` + `backend/src/str_database.py:560-620`
  - Finding (verified in code this session): the wrapper delegates to
    `str_import_payout_authenticated()`, which has `@cognito_required(required_permissions=["str_create"])`
    and **no `@tenant_required()`** — so there is no `tenant` in scope. It then calls
    `STRDatabase().update_from_payout(updates)`, whose SQL is
    `UPDATE bnb SET amountGross=…, amountChannelFee=…, amountVat=…, amountTouristTax=…, amountNett=…,
    pricePerNight=… WHERE reservationCode = %s AND channel = 'booking.com'` — **no `administration`
    predicate at any layer**. A user with `str_create` on tenant A can rewrite tenant B's booking
    financials by uploading a payout CSV containing B's reservation codes.
  - Impact 5 / likelihood 3 = **15 → red zone** (financial-data integrity + a genuine cross-tenant
    write; needs reservation codes, which are semi-observable and can leak).
  - Action (needs sign-off — it changes a route's auth contract, so a caller that sends no tenant
    claim starts getting 403):
    1. add `@tenant_required()` to `str_import_payout_authenticated` and thread `tenant` through;
    2. `STRDatabase(...)` must carry the tenant, and **every** statement gains
       `AND administration = %s` (both the existence `SELECT` and the `UPDATE`);
    3. audit the sibling routes in the same file for the same shape — `str_summary`,
       `str_future_trend`, `str_calculate_taxes` all lack `@tenant_required()` too; decide per route
       whether it is genuinely tenant-agnostic or another gap.
  - Effort: **M**. Verify: a new test that tenant A's payout upload reports `not_found` (not
    `updated`) for tenant B's reservation code; paired tests for the 4 STR routes; then a live
    two-tenant check on TEST (not locally verifiable end-to-end).
  - **Security note:** this is the single most valuable finding of Priority 2 and it came from
    reading a route the static scan had already dismissed as safe. Do not dispatch it silently as
    part of a routine sweep — the auth-contract change is a decision.
  - **Done (2026-12-08) — the write path is now tenant-scoped.**
    `STRDatabase.update_from_payout(payout_updates, tenant)` takes a **required** `tenant`
    (`inspect`-pinned by a test, because a default is exactly how the hole would come back); both
    statements now carry `AND administration = %s` — the existence `SELECT` *and* the `UPDATE` —
    and the tenant is in each parameter tuple. `str_import_payout_authenticated` gained
    `@tenant_required()` and passes `tenant` through. Deliberately **not** following the file's
    read-helper convention of `tenant=None → omit the predicate`: that convention is fine for a
    read and fatal for a write.
  - **Tests:** `tests/unit/test_str_payout_tenant_scope.py` (new, 6 tests) proves the fix **without
    MySQL** — a mocked connection/cursor records the SQL, so it asserts the predicate is in both
    statements, the params carry the tenant, a foreign tenant's reservation code yields `not_found`
    with **no `UPDATE` issued** (`cursor.execute.call_count == 1`), the happy path still updates,
    and the empty-list short-circuit is unchanged. `tests/api/test_str_routes.py`: 64 passed
    (the `str_auth` fixture already satisfies `@tenant_required`) — the route change is
    behaviour-compatible for the SPA, which already sends `X-Tenant` for every other STR route.
  - **`tests/api/test_payout_api.py` updated but NOT executed here** — it is live-DB gated
    (`RUN_LIVE_STR_PAYOUT_TEST=1` + a reachable MySQL); all 4 tests skip locally and in the nightly
    CI. Changes: a `TEST_TENANT` constant, `administration` on every inserted fixture row, the
    tenant passed to all 4 `update_from_payout` calls, and all 5 verification `SELECT`s scoped by
    `administration`. **Someone must run these against a test DB before promoting.**
  - **Audit of the sibling STR routes (task item 3) — 2 more gaps, same class, NOT fixed:**
    `GET /api/str/summary` (`@cognito_required` only) calls `STRDatabase.get_str_summary(start_date,
    end_date)`, which takes **no tenant parameter** and aggregates the whole `bnb` table; and
    `GET /api/str/future-trend` runs a bare `SELECT … FROM bnbfuture` with **no WHERE clause at
    all**. Both are cross-tenant *reads*. They are **not** mechanically fixable the way the write
    was: `get_str_summary` has no tenant parameter to thread, and nothing in `str_database.py`
    references an `administration` column on `bnbfuture` (it may not exist). → **task 18**, needs
    a schema decision — deliberately not guessed at here. (`str_calculate_taxes` is a pure
    computation over the request payload, so it is plausibly tenant-agnostic; still unconfirmed.)

- [x] **18. R17 — STR read endpoints leak across tenants** — `backend/src/routes/str_routes.py` (`/api/str/summary`, `/api/str/future-trend`) + `backend/src/str_database.py:48-90`
  - Finding (verified in code, 2026-12-08, while fixing task 17): both routes carry
    `@cognito_required(required_permissions=["str_read"])` and **no `@tenant_required()`**.
    `get_str_summary(start_date, end_date)` has no tenant parameter and aggregates **all** tenants'
    bookings; `/api/str/future-trend` runs `SELECT date, channel, listing, amount, items FROM
    bnbfuture` with **no WHERE clause** — every tenant's forward revenue.
  - Impact 4 / likelihood 3 = **12 → orange** (cross-tenant *read* of booking/financial data by any
    `str_read` holder; combine with task 17 and the STR module is effectively single-tenant).
  - Action (needs a decision — part of it is a schema question, so it is NOT mechanically fixable):
    1. `get_str_summary` gains `tenant` + `AND administration = %s` — straightforward, the column
       provably exists on `bnb` (every other STR query already uses it);
    2. `bnbfuture` needs an `administration` column **if it does not already have one** (nothing in
       `str_database.py` references one) — a migration + backfill, so scope it deliberately;
    3. add `@tenant_required()` to both routes once their data layer can be scoped;
    4. confirm `str_calculate_taxes` (`@cognito_required` only) is genuinely a pure computation over
       the request payload and therefore legitimately tenant-agnostic.
  - Effort: **L** (schema involved). Verify: a two-tenant test asserting tenant A's summary excludes
    tenant B's bookings; migration verified on TEST before PROD.
  - **Security note:** do **not** ship a half-fix — adding `@tenant_required()` to a route whose
    query still aggregates globally gives the *appearance* of isolation without any.

  - **Done (2026-12-08) — split into a fix and a decision, and the split IS the finding.**
    Establishing whether these endpoints can be scoped at all produced the decisive fact: `bnbfuture`
    has **no `administration` column**. Its DDL is `backend/src/str_bnb_aggregation.py:126-133`
    (`id, date, channel, listing, amount, items`) and its writer is `INSERT INTO bnbfuture
    (channel, listing, amount, items, date)`. The two endpoints are therefore not the same problem:
    - **`/api/str/summary` — FIXED.** `STRDatabase.get_str_summary` now takes a **required**
      keyword-only `tenant` and always emits `WHERE administration = %s` (that column provably exists
      on `bnb`; every other query in the module already scopes by it), and the route gained
      `@tenant_required()`. Exactly one caller existed, so the blast radius was one route.
      `tests/unit/test_str_summary_tenant_scope.py` (new, 5 tests) pins it: the predicate is present
      **without** a date window, the window is ANDed rather than replacing it, `tenant` is
      keyword-only + required (omitting it WAS the bug), the aggregation shape stays byte-compatible,
      and `DatabaseError` still degrades to `{}`. `62 passed` on `test_str_routes.py` after
      retargeting its single `assert_called_once_with`.
    - **`/api/str/future-trend` — NOT fixed, deliberately.** Scoping `bnbfuture` needs a schema
      migration + a backfill of existing rows + changes to every writer (`str_bookings_insert`,
      `str_bnb_aggregation`, `business_pricing_model`) and the reader. Adding `@tenant_required()` to a
      route whose query is still global would give the *appearance* of isolation with none, which is
      worse than the current honest gap. Interim options are a product decision: add the column,
      restrict the endpoint to SysAdmin, or retire it. R17 keeps that choice open.

## Priority 3 — Groene zone / hardening

- [x] **9. R8 — `py/path-injection` ×11: make the guard provable, or dismiss it** — `file_cleanup_actions.py:198,199,204,213,268,270,271`; `file_cleanup_manager.py:252,253,259`; `app.py:266`
  - Action — pick **one**:
    - **(a)** collapse each site into a single helper that **returns** a validated path
      (`safe_path = resolve_within_base(candidate)` — raises/returns `None` outside the base), so the
      containment check and the sink are one expression and CodeQL can follow it; **or**
    - **(b)** dismiss all 11 with a reason citing the existing guard
      (`file_cleanup_manager.py:285-298`, `file_cleanup_actions.py:253-263`/`is_safe_path:314+`,
      `app.py:258`).
  - Effort: **M**. Verify (a): existing cleanup tests still pass **plus** a new test that a
    `../`-traversal `file_url` is rejected at each helper; (b): reasons recorded in `Notes`.
  - **Security note:** the guards are **real** — do not "fix" safe code to silence a scanner. Prefer
    (a) where the helper boundary is natural; dismiss honestly where it is not.

- [x] **10. R12 — Dismiss the 3 mitigated `clear-text-logging` alerts (with reasons)** — `scripts/onboarding/members/_generic/load-cognito-users.py:548,557`; `backend/scripts/verify_dynamodb_access.py:65`
  - Action: dismiss on GitHub — (i)+(ii) "inside the `--show-passwords` branch; the default run hides
    passwords"; (iii) "credential value masked to the last 4 chars by design". Record all three in
    `Notes`.
  - Effort: **S**. Verify: the alert state becomes `dismissed` with the reason visible; re-check that
    the default path still prints no secrets (grep + a flag-less run of the script).

- [x] **11. R10 — Add `permissions:` to `fallback-lint.yml`** — `.github/workflows/fallback-lint.yml:17,37`
  - Action: least-privilege block per job (`contents: read` unless a job needs more). Add it to the
    shared workflow template so a **new** workflow cannot regress (Lessons #4).
  - Effort: **S**. Verify: the workflow still runs green on the PR — this one **is** CI-observable.

- [x] **12. R11 — Stop publishing MySQL on all host interfaces** — `docker-compose.yml:14`
  - Action: `"127.0.0.1:3306:3306"`. Effort: **S**. Verify: `docker compose up` + the backend still
    connects; a host-side client on localhost still works. Locally verifiable.

- [x] **13. R13 — Untrack the `.aws-sam/` build artefact** — 1 file under `sam/**/.aws-sam/` (ignored by `.gitignore:450` but force-added)
  - Action: identify it (`git ls-files | grep '\.aws-sam/'`), `git rm --cached` it, confirm no build
    step depended on it, and add a guard so it cannot be re-added.
  - Effort: **S**. Verify: `git ls-files | grep -c '\.aws-sam/'` → 0; `sam build` still works.

- [x] **14. R15 — Give `Common/Security/` an area index** — new `.kiro/specs/Common/Security/README.md`
  - Action: one line + link per run (`security-hardening-2026-06-28`,
    `security-assessment-2026-09-26`, `security-assessment-2026-10-19`,
    `security-assessment-2026-12-08`, `railway-breach-rotation`, `Role based access`) plus the
    standing docs. Steering `40` requires an index per area; this area has never had one.
  - Effort: **S**. Verify: every folder in the area is linked exactly once.

- [x] **19. Finish the `LeadingKeys` doc sweep in the spec layer (task 5 residue)** — 16 files below the steering/prompt layer
  - **Context:** task 5 (b) corrected the **active-rule layer** — 9 steering files + `prompt-security.md` — and
    `s1-prepare-platform/module-contract.md` (steering `35` points at it as "the full contract") and
    `support-feedback/requirements.md`. `grep -rn LeadingKeys .kiro/ docs/` still lists **~17 non-archived
    files**. They are NOT all the same kind of document, and the distinction is the whole task:
  - **Fix (live guidance that will be read as current truth):** `s1-prepare-platform/{requirements,design,tasks}.md`,
    `s3-claims-and-projection/{requirements,design,tasks}.md`, `s2-jwt-verification/design.md` — each states
    Seam 4 as "partition key + `LeadingKeys` enforcement". Apply the same one-line correction as rule 5.
  - **DO NOT rewrite (record integrity):** `docs/decisions/0005-*.md` — ADRs are **append-only**; a change of
    this kind supersedes via a **new** ADR, never an edit. Prior dated assessments
    (`Common/Security/security-assessment-2026-09-26/`, `-2026-10-19/`) are **snapshot records** of what was
    run then; rewriting them falsifies the history this spec family relies on to diff runs.
  - **Mark, don't delete:** `multi-tenant/Analysis/*` (5 files) hold the *reasoning*; per the `#specs-reference`
    lens the superseded framing should be marked visibly there rather than silently corrected.
  - Effort: **M**. Verify: `grep -rn LeadingKeys .kiro/ docs/` returns only disclaimers, ADR 0005 (unchanged),
    the two dated assessments (unchanged) and `_archive/` (untouched, ~30 files).
  - **Optional:** the ADR the decision log is missing — "structural-only tenancy for the SAM plane; `LeadingKeys`
    deferred pending session tagging", which would also let task 19 point at one authoritative record.

### Priority 3 execution record (2026-12-08)

- **9 (R8) — `py/path-injection` ×11: proved, then dismissed.** Investigating made the real defect
  visible: the *same* containment check existed **twice** — `FileCleanupManager._is_within_allowed_base`
  carried its own copy of the `realpath` + separator-boundary loop, while `is_safe_path` delegated to
  `utils.path_security.is_within_base`. The manager now delegates too, so one helper serves all the
  sinks (`is_safe_path` ×7, the manager ×3, the `/docs/<path:path>` route ×1). New
  `tests/unit/test_path_security_containment.py` (11 tests) pins the contract: accepts in-base and the
  base itself, **rejects** `../` traversal, a prefixed sibling (`/storage_evil` vs `/storage`), an
  absolute escape, an empty candidate and a call with no base — and pins both call sites as
  delegations. Chose "prove + dismiss" over a speculative restructure: CodeQL has no inter-procedural
  barrier model for a Python helper, so rewriting working guard code to appease it would be guessing.
  All 11 alerts dismissed with the reason citing the helper and the test.
- **10 (R12) — the 3 `clear-text-logging` alerts dismissed with reasons.** `load-cognito-users.py:548,557`:
  the passwords are printed **only** inside the `--show-passwords` branch (default run masks them) for
  throwaway users in the standing test pool. `verify_dynamodb_access.py:65`: the value is masked to the
  last four characters by design.
- **11 (R10) — `permissions:` on `fallback-lint.yml`.** Declared **once at workflow level**
  (`contents: read`) so both jobs inherit it *and a newly added job cannot re-introduce the
  default-permissive token* — the exact regression that produced this alert in the first place
  (`full-test-suite.yml` was fixed last run, `fallback-lint.yml` then regressed). Workflow still parses.
- **12 (R11) — MySQL off all interfaces.** `docker-compose.yml`: `"3306:3306"` → `"127.0.0.1:3306:3306"`,
  with a comment on how to connect instead. Compose file still parses.
- **13 (R13) — the build artefact is untracked.** The single committed `.aws-sam/` file was
  `sam/pretokengen/.aws-sam/build.toml`; removed from the index with `git rm --cached`, and
  `git check-ignore` confirms `.gitignore:450` (`sam/**/.aws-sam/`) covers it, so it cannot be
  re-added by accident. `git ls-files | grep -c '\.aws-sam/'` → **0**.
- **14 (R15) — `Common/Security/` has an area index.** New `README.md`: what each dated run is, the two
  operational folders, the standing documents, and where new security work belongs — with the
  rules (lifecycle, status vocabulary, archiving) left where they belong in steering `40`. Every
  relative link was verified to resolve (`broken README links: none`). It also records an **honest
  gap**: `ENCRYPTION_KEY_STORAGE.md` is an empty file, i.e. the `CREDENTIALS_ENCRYPTION_KEY` storage
  plan behind risk E4 has no written record — flagged to fill or delete rather than left as a link
  that promises content it does not have.

- **19 (LeadingKeys residue) — DONE, with a stated policy instead of a blanket rewrite.**
  Rewriting every remaining mention everywhere would have meant editing an ADR (append-only), two
  dated assessments (the snapshots this spec family diffs against) and ~27 archived spec files
  (frozen history). So the policy is: **correct the binding layer inline, MARK the records.**
  - **Corrected inline (binding):** the 9 steering files + `prompt-security.md` (task 5), plus
    `s1-prepare-platform/module-contract.md` earlier, and now **`.kiro/skills/pr-checklist.md`**
    which still said "IAM `LeadingKeys` as defense in depth" and is followed by reviewers on every
    PR. That file was not in the original roster: it surfaced only when the repo-wide sweep was
    re-run. Re-running the sweep rather than trusting it is what caught it.
  - **Marked (specs, 12 files):** a `Superseded framing (2026-12-08)` banner under the title of the
    three s1-prepare-platform docs, the three s3-claims-and-projection docs, s2-jwt-verification/design,
    and the five Analysis docs (overall_roadmap, second_thoughts, tenant_field_config,
    rewrite_vs_refactor, myadmin_as_base). Each banner says: read `tenant_id` as enforced in the
    repository; `LeadingKeys` is a documented undeployed plan; the structural controls are the two
    boundary tests; the binding rules live in steering `35` rule 5 and `23` section Tenant keys.
  - **Left untouched on purpose:** `docs/decisions/0005-*.md` (append-only — a change like this
    supersedes via a NEW ADR), `security-assessment-2026-09-26/` and `-2026-10-19/` (dated records),
    and `_archive/` (frozen history), ~27 files in total.
  - **Verified repo-wide:** all 58 files that mention `LeadingKeys` are accounted for — 12
    banner-covered, 3 dated snapshots, 27 append-only/frozen, and the rest are files already
    corrected inline. **No uncovered file asserts that it is deployed.**
  - **Still owed, flagged not hidden:** the decision log has no ADR for "structural-only tenancy for
    now". The reasoning lives in `table_design.py:240-253` and steering `35` rule 5; an ADR would give
    it one authoritative home, and would let this sweep point at a single record.

## Priority 4 — Verification gate

- [x] **15. Verification gate — confirm the mitigations landed** (depends on 1–4, 6–13)
  - Run the paired test(s) for every changed file. After task 3's sweep **only**, run the full
    backend suite locally (`cd backend && source .venv/bin/activate && pytest -q`) — the blast
    radius justifies it per the `43-cicd-deploys` scope note — then dispatch `full-test-suite.yml`
    as the authoritative CI gate.
  - SAM tasks (5, 6): `pytest sam/tests -q` — note that `test_import_boundary_no_flask.py` only
    reproduces the CI condition in a child process, so it **is** locally meaningful.
  - Trigger a fresh CodeQL scan (`gh workflow run "CodeQL Advanced" --ref <branch>`) and diff
    per-rule counts against this run's baseline: **100 open (14 high / 86 medium)**. Expected:
    `py/stack-trace-exposure` 84 → **70** (the 14 generic leaks) and
    `actions/missing-workflow-permissions` 2 → 0. Tasks 9/10 change counts only via dismissal.
  - Effort: **M**. Any residual alert judged intentional must be dismissed **on GitHub with a
    reason** and recorded in `Notes`.
  - **CI/CD surface (per `43`):** this spec changes no workflow besides task 11, so no new deploy
    workflow is created; the promote `test` → `main` step remains the production-release gate.

- **15 (verification gate) — DONE, and it earned its keep: the first scan found 11 real
  leftovers that the source sweep had missed.**
  - **Branch.** `security/assessment-2026-12-08` off `test` (never `main`; the branch is the env
    selector per steering `43`). Commits: `3eb64580` (the 18-task sweep), `bc02fa9e` (the residual
    stack-trace echoes), `e92f2989` (the last one). The pre-push hook ran its own secret scan on
    every push and reported "No secrets have been found" each time.
  - **Local suites.** Backend: **8,065 passed, 12 skipped, 0 failed** in 12m26s across the whole
    unit tree — the full-tree run the blast radius justified. SAM: **4,308 tests collected, exit
    code 0**. The SAM suite prints no summary line (its pytest config suppresses it), so it is
    quoted by exit code rather than as a passed-count; that is a limitation of the reporting, not
    of the result.
  - **Scan 1 (`3eb64580`).** Dispatched with `gh workflow run codeql.yml --ref <branch>`;
    completed in 1m59s. Per-rule at the branch ref: `py/stack-trace-exposure` **89 → 11**,
    `actions/missing-workflow-permissions` 7 → 5. The prediction was "84 → ~0"; reality was
    89 → 11, i.e. the typed-error route removed 88% and left 11.
  - **The 11 were not false positives.** Six in `audit_routes.py` (six handlers still serving
    `{"message": str(e)}`), one in `invoice_routes` (ClosedPeriodError text), one in
    `sysadmin_provisioning` (Cognito SDK error in a warning field), one in `api_schemas`
    (`Schema validation failed: {e!s}`), and two in `duplicate_detection_routes` that traced back
    to `pdf_decision_handler`'s `result["message"]`. All fixed at source in `bc02fa9e` rather than
    dismissed — 54 passed (audit / duplicate / invoice / api_schemas), 23 passed (pdf decision
    helpers).
  - **Scan 2 (`bc02fa9e`).** 3m5s. Branch ref: **34 open (6 medium / 28 high)**,
    `py/stack-trace-exposure` **11 → 1**. The survivor was also real: `result["message"]` joins a
    `warnings` list that still contained `f"Audit logging failed: {audit_result['error']}"`. Fixed
    in `e92f2989` (static warning, detail logged; 36 passed).
  - **Scan 3 (`e92f2989`) — the gate is met.** 2m13s. Branch ref: **33 open (5 medium / 28 high)**
    and **`py/stack-trace-exposure` = 0**. The prediction was "84 → ~0"; the measured outcome is
    **89 → 11 → 1 → 0** across the three scans, so the typed-error route held and no dismissal of
    a stack-trace alert was needed anywhere.
  - **Baseline correction, stated plainly.** The recorded baseline was 100 open (14 high / 86
    medium), but `main` measured **125 (1 critical / 28 high / 96 medium)** when checked today,
    because merges since the baseline re-analysed more code. A "100 → 34" claim would therefore be
    wrong, which is why only the per-rule branch-ref deltas are quoted above.
  - **Rules deliberately untouched:** `py/incomplete-url-substring-sanitization` 9,
    `py/reflective-xss` 8, `py/clear-text-logging-sensitive-data` 8,
    `actions/missing-workflow-permissions` 5, `py/path-injection` 3. Tasks 9 and 10 dismissed their
    instances on `main`, and a dismissal does not transfer to a branch ref — so they legitimately
    reappear in the branch count. The remaining workflow-permissions alerts are other workflows,
    outside task 11's scope.
  - **Still not locally verifiable:** live SNS subscription confirmation against the real topic,
    and `backend/tests/api/test_payout_api.py` (needs a reachable test MySQL;
    `RUN_LIVE_STR_PAYOUT_TEST=1`).

- **Merge.** PR #332 → `test` merged 2026-12-08T23:03:44Z as `c08c3d19`; post-merge CodeQL
    on `test` = 33 open (28 high / 5 medium), `py/stack-trace-exposure` = 0. The merge
    triggered `Deploy SAM PreTokenGen` to TEST (success, 1m3s); `deploy-sam-members` did not
    fire (no `sam/members/**` change).

## Notes

- **Dismiss-with-reason candidates (up to 83 alerts, 3 groups).** Tasks 8(b), 9(b), 10:
  `py/clear-text-logging` ×3, `py/path-injection` ×11 (if not restructured),
  `py/stack-trace-exposure` ×69 (if the typed-error route is not taken). **None may be silently
  dropped** — every dismissal is recorded here with its reason.
- **What is NOT locally verifiable (state it in each commit):** live SNS subscription confirmation
  (task 1); a real Google OAuth round-trip (task 7); the `nonprofit-deploy` IAM effect (tasks 5/6);
  the CodeQL counts themselves (only a merge-triggered scan proves those).
- **What IS locally verifiable:** tasks 2, 3, 4, 8(a), 9(a), 11, 12, 13, 14 and the unit-testable
  halves of 1 and 7.
- **Do not mix 8(a) and 8(b).** Doing both per file leaves the count in a state where neither the
  rule nor the intent is checkable — pick one per file and record which.

## Task Dependency Graph

```json
{
  "waves": [
    { "wave": 1, "tasks": ["1", "2", "4", "6", "7", "11", "12", "13", "14"] },
    { "wave": 2, "tasks": ["3", "8", "9", "10", "16", "18", "19"] },
    { "wave": 3, "tasks": ["15"] }
  ],
  "dependencies": {
    "1": [],
    "2": [],
    "3": [],
    "4": [],
    "6": [],
    "7": [],
    "8": [],
    "9": [],
    "10": [],
    "11": [],
    "12": [],
    "13": [],
    "14": [],
    "15": ["1", "2", "3", "4", "6", "7", "8", "9", "10", "11", "12", "13"],
    "16": [],
    "17": [],
    "18": [],
    "19": []
  },
  "decisions": ["5", "17"]
}
```
