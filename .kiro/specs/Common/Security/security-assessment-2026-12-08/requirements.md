# Security Assessment — 2026-12-08

Run of `.kiro/specs/code-quality-maintenance/prompts/prompt-security.md`.
Seeded (Step 0) by the live CodeQL code-scanning alerts on `refs/heads/main`, then the three
manual perspectives (Security Architect / Red Team / Risk Manager) over **both planes**
(Flask/MySQL and SAM/DynamoDB).

**Run metadata (all facts captured this session, 2026-12-08):**

| Fact | Value |
| --- | --- |
| Branch under review | `test` @ `e7a31365f` (`2026-12-08 20:26 +0100`) |
| Remote `main` (alerts ref) | `f865f5d68` (`2026-12-08T19:14:51Z`) |
| Local `main` ref | `14a4f4e6` — **stale, 87 commits behind `origin/main`**; used `origin/main`/GitHub API as truth |
| Seed source | `gh api repos/PeterGeers/myAdmin/code-scanning/alerts?ref=refs/heads/main&state=open` |
| Latest analyses | `refs/heads/test` `e7a3136` `2026-12-08T19:29:06Z` (python 141 results) + `refs/heads/main` @ `f865f5d` |
| Previous run | `security-assessment-2026-10-19` (its execution record is the baseline this run diffs against) |

> **Scope note / confidence.** The CodeQL seed is factual and authoritative (GitHub's own
> scan output). The three manual perspectives are a **desk review grounded in files actually
> read this session** — each manual finding below cites the file:line that proves it, and
> findings that were *not* confirmed against code are explicitly tagged **[unverified]**.
> This is not a substitute for a full manual pentest.

---

## Step 0 — CodeQL seed (authoritative, automated)

**Totals — open on `refs/heads/main` @ `f865f5d`, 100 alerts, identical on `refs/heads/test`:**

| Severity | Count | Rules |
| --- | --- | --- |
| **Critical** | 0 | — |
| **High** | **14** | `py/path-injection` ×11, `py/clear-text-logging-sensitive-data` ×3 |
| **Medium** | **86** | `py/stack-trace-exposure` ×84, `actions/missing-workflow-permissions` ×2 |
| **Low** | 0 | — |
| **Total** | **100** | 4 distinct rules |

### By rule

| Rule | Count | Sev | Plane | Domain (perspective 1) | Verdict this run |
| --- | --- | --- | --- | --- | --- |
| `py/stack-trace-exposure` | 84 | medium | Flask | Logging & error-handling | **Mixed** — 69 deliberate messages, **14 genuine generic-`Exception` leaks** |
| `py/path-injection` | 11 | high | Flask | Data security (file paths) | **Guarded in code** — realpath containment present; unprovable to CodeQL |
| `py/clear-text-logging-sensitive-data` | 3 | high | Flask tooling / scripts | Logging & auditing | **Mitigated in code** — 2 flag-gated, 1 masked |
| `actions/missing-workflow-permissions` | 2 | medium | CI | Supply chain | **New file** (`fallback-lint.yml`), not the one fixed last run |
| — | **0** | — | **SAM/DynamoDB** | — | **No CodeQL alerts on `sam/`** |

### Exact locations

**`py/path-injection` ×11** — all Flask, all files that already carry an explicit realpath guard:

- `backend/src/file_cleanup_actions.py:198,199,204,213,268,270,271` (7)
- `backend/src/file_cleanup_manager.py:252,253,259` (3)
- `backend/src/app.py:266` (1)

**`py/clear-text-logging-sensitive-data` ×3**

- `scripts/onboarding/members/_generic/load-cognito-users.py:548,557` — **inside the
  `if show_passwords:` branch** (`--show-passwords`, default off). Verified read this session.
- `backend/scripts/verify_dynamodb_access.py:65` — prints a **masked** secret
  (`f"  AWS_SECRET_ACCESS_KEY: ****{secret[-4:]}"`). Verified read this session.

**`actions/missing-workflow-permissions` ×2** — `.github/workflows/fallback-lint.yml:17,37`.

**`py/stack-trace-exposure` ×84** — concentrated in the ZZP/pivot/tenant-admin surface:

| File | Count | File | Count |
| --- | --- | --- | --- |
| `backend/src/routes/zzp_trip_routes.py` | 15 | `routes/duplicate_detection_routes.py` | 4 |
| `backend/src/routes/pivot_routes.py` | 13 | `backend/src/pattern_storage_routes.py` | 4 |
| `backend/src/routes/zzp_routes.py` | 8 | `routes/zzp_time_routes.py` | 3 |
| `routes/tenant_admin_storage.py` | 4 | `routes/contact_routes.py`, `routes/banking_routes.py` | 3, 3 |
| `routes/product_routes.py` | 4 | 10 further files | 1–2 each |

### The 84, classified by the `except` clause that feeds the sink

Scripted: for each alert, the nearest preceding `except` clause was extracted.

| Clause feeding the sink | Count | Nature |
| --- | --- | --- |
| `except ValueError` | **60** | **Deliberate** caller-safe validation message (`400`) |
| `except Exception` | **14** | **GENUINE LEAK** — exception text to the client |
| `except ClosedPeriodError` | 4 | Deliberate domain error (`400`) |
| `except PermissionError` / `InvalidCodeError` / `ResendRateLimitError` / `PoolResolutionError` / `RuntimeError` | 1 each (5) | Deliberate domain/guidance errors |
| *not resolvable to a preceding `except`* | 1 | **[unverified]** — likely a `finally`/callback path |

Representative evidence:

```python
# backend/src/routes/zzp_trip_routes.py:80,230,458 — deliberate validation message
except ValueError as ve:
    return jsonify({"success": False, "error": str(ve)}), 400

# backend/src/routes/pivot_routes.py:138,301 — deliberate, and business-branches on the text
except ValueError as e:
    error_msg = str(e)
    if "already exists" in error_msg:  return jsonify({...}), 409
    if "not found" in error_msg.lower(): return jsonify({...}), 404

# backend/src/routes/tenant_admin_storage.py:203 — GENUINE generic leak
except Exception as e:
    return jsonify({"error": f"S3 storage validation failed: {e!s}"}), 400
```

**Therefore the actionable generic-leak subset is 14, not 84.** The 69 deliberate ones are the
"intentionally preserved" set the 2026-10-19 execution record named — CodeQL flags the data
flow regardless of intent. Closing them by *rewriting the responses* is **not** what the client
wants; closing them by (a) a typed `ValidationError` whose `.message` is an explicit field, or
(b) per-alert dismissal-with-reason, is.

---

## Trend vs the previous run (`security-assessment-2026-10-19`)

The prior run established the baseline at **100 open (17 high / 83 medium)** and its execution
record claimed the `str(e)` sweep converted ~259 sites and that `py/stack-trace-exposure` would
drop to ~0. **It did not.** The live count is 84. That claim was wrong in a specific way worth
recording: the sweep deliberately *preserved* deliberate caller-safe messages, and those are
exactly what still trips the rule. The sweep was not the failure; the *expectation* was.

| Rule | 2026-10-19 | 2026-12-08 | Δ | Reading |
| --- | --- | --- | --- | --- |
| `js/xss-through-dom` | 2 | **0** | −2 ✅ | Mail-preview DOM XSS **fixed** (DOMPurify) |
| `js/insecure-randomness` | 1 | **0** | −1 ✅ | `Math.random()` → `crypto` **fixed** |
| `py/polynomial-redos` | 2 | **0** | −2 ✅ | Public contact-form ReDoS **fixed** |
| `py/incomplete-url-substring-sanitization` | 8 | **0** | −8 ✅ | Test-side URL checks **fixed** |
| `actions/missing-workflow-permissions` | 4 | **2** | −2 | `full-test-suite.yml` fixed; **new** `fallback-lint.yml` regressed in |
| `py/path-injection` | 3 | **11** | +8 ⚠ | Guards added (`realpath`) but CodeQL now traces taint into the sibling sinks it previously under-sampled; static analysis cannot see the guard |
| `py/stack-trace-exposure` | 79 | **84** | +5 ⚠ | **Not a regression of the sweep** — composition changed; **14** are genuine generic leaks, 69 are preserved deliberate messages |
| `py/clear-text-logging-sensitive-data` | 1 | **3** | +2 | 2 of the 3 are now **inside a default-off flag** → mitigated, unprovable |
| **Total** | **100** | **100** | 0 | Same number, **much better composition**: the exploitable highs (XSS/ReDoS/randomness) are gone; what remains is a static-analysis-vs-deliberate-intent argument |

**Net read:** four rules fully resolved, one partially, three re-surfaced in a
"can't-prove-the-guard" form. The count is flat while real exposure dropped.

---

## 1. Security Architect — per-domain status (both planes)

### Flask / MySQL plane (`backend/`)

| Domain | Status | Evidence read this session | Risks |
| --- | --- | --- | --- |
| **Authentication** | **goed** | `auth/jwt_verifier.py` + `jwks_cache.py`: RS256 + `iss` + aud + `exp`, per-issuer JWKS cache with one-refresh-on-unknown-`kid`; fail-closed gate → 503 in production. Matches `22-authentication.md`. | E1 **CLOSED** — the "decode-only" premise of prior runs is stale |
| **Authorization (RBAC)** | goed/matig | 399 / 430 route decorators carry an auth decorator (**scripted scan, first time measured**); SysAdmin bypass fires only on the *verified* `cognito:groups` claim; `role_cache.invalidate_cache()` called from every role-change route | 31 routes lack an auth decorator in the adjacent window; ~9 need per-route confirmation (F-A14) |
| **Multi-tenant isolation** | matig | `@tenant_required` on 245 decorator sites; tenant only from the verified `custom:tenants` claim | No cross-tenant CodeQL finding. Per-route `administration`-filter coverage remains **[unverified]** — no scripted audit exists |
| **API / data security** | **goed (was zwak)** | Mail-preview XSS + file-cleanup path injection both carry real guards (`realpath` containment at `file_cleanup_manager.py:285-298`, `file_cleanup_actions.py:253-263`, `is_safe_path:314+`, `app.py:258`) | Residual: guard is invisible to CodeQL → 11 standing alerts (F-A9) |
| **Availability** | **goed (was matig)** | Contact-form ReDoS gone | 100 MB `MAX_CONTENT_LENGTH` with no per-user rate limit (carried E8) |
| **Crypto** | goed | Insecure randomness resolved | — |
| **Logging & auditing** | **matig (was zwak)** | `routes/error_responses.py` helper landed + adopted broadly | **14 genuine generic-`Exception` leaks** survive (F-A7) |
| **Secrets management** | goed | Only `.env.example` files tracked; no `.env` in git; credential printing masked | — |
| **Infrastructure** | matig | Prod start = `waitress-serve … src.wsgi:app` (Railway `deploy.startCommand`, `backend/railway.toml`) — **not** `app.run` | MySQL `3306:3306` host-published (dev); `FLASK_DEBUG` **defaults to `"true"`** (F-A6) |
| **Compliance (GDPR)** | matig | Tenant-scoped schemas, EU region throughout | No audit-trail completeness evidence; financial-data retention undocumented |

**New, verified Flask finding — the public SES/SNS webhook does not do what it says.**
`backend/src/routes/email_log_routes.py:59-125` is an **unauthenticated** `POST /api/webhooks/ses`.
Its docstring asserts *"Security: validates the SNS message signature via the x-amz-sns headers"*,
but **no signature verification exists anywhere in the handler**:

```python
msg_type = request.headers.get("x-amz-sns-message-type", "")
if msg_type == "SubscriptionConfirmation":          # attacker controls this header
    subscribe_url = message.get("SubscribeURL")     # attacker controls this URL
    urllib.request.urlopen(subscribe_url)           # no allowlist, no scheme check
```

→ **blind SSRF** plus **unauthenticated write to email-log state** (`service.update_status(...)`
on any `messageId` an attacker supplies). Highest-severity item of the run (perspective 2, R1).

**Route-auth inventory (scripted, first time measured):** 430 route decorators in
`backend/src/**`; 399 carry `@cognito_required` / `@tenant_required` / `@jwt_required` adjacent;
31 do not. Of the 31 read this session:

- **Verified SAFE by construction** — `routes/invoice_routes.py:27` (`/api/upload`) and
  `routes/str_routes.py:50` (`/api/str/upload`) are OPTIONS-wrappers that `return
  upload_file_authenticated()` / `str_upload_authenticated()`, i.e. they call the **decorated**
  name, so `@cognito_required` + `@tenant_required` still run. Fragile pattern, currently correct.
- **Public by design** — `landing_page_routes/public_endpoints.py:231,263,321`,
  `signup_routes.py:43,91,122`, `static_routes.py:*` (9), `system_health_routes.py:50,190`,
  `app.py:251,252` (`/docs/`), `environment_routes.py:58,59`.
- **Needs confirmation** — `config_routes.py:41,76` (documented public, static parameter JSON),
  `str_routes.py:351` (`/api/str/import-payout` — **[unverified]** wrapper or unguarded?),
  `media_asset_routes/admin_endpoints.py:84` (SSE, JWT **in the query string** — F-A5),
  `tenant_admin_credentials.py:422` (OAuth callback — public, `postMessage(..., '*')` — F-A4).

### SAM / module plane (`sam/`)

| Domain | Status | Evidence | Risks |
| --- | --- | --- | --- |
| **Edge auth (verified JWT)** | **goed** | `sam/shared/_verifier.py` + `_jwks.py`; `auth_utils.get_verified_claims()` is the only claim source — "never consults a header (R5.1)" | — |
| **`X-Tenant` = select-not-grant (ADR 0007)** | **goed** | `sam/members/handler/authorization.py:99-235`: empty `tenant_keys` → **deny**; selected tenant ∉ `tenant_keys` → **deny**; no default-to-first, no fallback | — |
| **Entitlement decoding** | **goed** | `sam/shared/entitlement_claim.py`: total decoder, absent/malformed/unknown-version → `fallback_required=True`; `has_capability()` is **three-state** (`True`/`False`/`None`) so "token can't answer" is never a silent allow | — |
| **PreTokenGen Lambda** | **goed** | `sam/pretokengen/handler.py:224-286`: config errors **re-raise** (fail-fast R2.5); runtime failures **omit** the claim and return an unmutated event (fail-closed, all-or-nothing across both generations); logs exception *type* only. Reads the projection, imports no MySQL | — |
| **SAM tenancy (DynamoDB)** | **matig — GOVERNANCE DEFECT** | `sam/members/template.yaml:598-608`: *"there is intentionally NO `dynamodb:LeadingKeys` condition … tenant isolation is STRUCTURAL-ONLY today … The `LeadingKeys` credential-level backstop is a documented PLAN only"*; `sam/members/repository/table_design.py:254 LEADING_KEYS_IAM_POLICY_PLAN` marked **UNDEPLOYED** | **Steering `35` rule 5, `23-aws-accounts.md` and this prompt itself all assert `LeadingKeys` as current enforcement.** The code deliberately does not. **F-A3 / R2** |
| **IAM least-privilege** | goed | `template.yaml:583-660`: exact-ARN grants, `PutItem` only on the config-write path, no wildcard table, no cross-account | — |
| **Plane coupling** | **goed** | `sam/tests/test_import_boundary_no_flask.py` reproduces the CI condition in a child process with `flask` blocked (incl. a sanity test that the block really works) + `test_import_boundary_no_mysql.py`. The `flask`-via-`auth/__init__` collapse of the prior run is **guarded** | — |
| **Deploy chain / supply chain** | matig | `sam/members/samconfig.toml` + `sam/pretokengen/samconfig.toml` committed; `deploy-sam-*.yml` OIDC workflows; no hand-typed overrides found | 1 `.aws-sam/` build artifact is **git-tracked** despite `.gitignore:450` (F-A10) |
| **Repository-only DynamoDB** | goed | No `boto3` DynamoDB client outside `**/repository/` in tracked `sam/*.py` — only `.aws-sam/build` copies and tests | Compensating tests present: `test_members_repository_tenant_invariant.py`, `test_handler_repository_boundary.py` |

---

## 2. Red Team — attack paths

### RT-1 — Unauthenticated SSRF + email-state forgery via the SES webhook — **CRITICAL**

1. **Preconditions:** none. `POST /api/webhooks/ses` is public by design and needs no JWT.
2. **Exploit:**
   - `POST` with `x-amz-sns-message-type: SubscriptionConfirmation` and
     `{"SubscribeURL": "http://<internal-host>/..."}` → the server performs the request
     (`email_log_routes.py:83`, `urllib.request.urlopen`). No host allowlist, no scheme
     restriction (`file://` reaches `urlopen` too). Result: **blind SSRF**, internal
     port/service probing, and a request-forgery primitive inside the production network.
   - `x-amz-sns-message-type: Notification` + a forged `Message` body →
     `EmailLogService().update_status(ses_message_id=<any id>, status="delivered"|"bounced"|
     "complained")` (`:114-118`) with **zero authenticity check**.
3. **Impact:** integrity of the e-mail subsystem (suppression + bounce state poisoned → real
   deliverability damage), internal recon, SSRF. Not a cross-tenant data read — but real.
4. **Detection:** partial. `logger.info(f"SES {status} for message {ses_message_id}")` records the
   *result*, not the source IP or a signature verdict; a forged Notification is indistinguishable
   from a genuine one. No rate limit on the endpoint.
5. **Mitigation (concrete):**
   - **Verify the SNS signature properly** — fetch `SigningCertURL`, validate it is an
     `https://sns.<region>.amazonaws.com/…` URL, verify `SignatureVersion` 1/2 over the canonical
     string with `cryptography`; reject otherwise (401).
   - **Constrain the subscription confirm** — allowlist `SubscribeURL` to
     `https://sns.<region>.amazonaws.com/…`; never `urlopen` an attacker-supplied URL unvalidated.
   - Reject a `Notification` whose `TopicArn` is not the configured topic ARN.
   - Add this endpoint to the rate-limit surface; log source IP + verdict.
   - **Fix the docstring**, which currently claims a control that does not exist.

### RT-2 — Cross-tenant read/write if the SAM repository layer is ever bypassed — **HIGH (assurance)**

1. **Preconditions:** a code change (or a future module) talking to DynamoDB outside
   `sam/<module>/repository/`, in the `nonprofit-deploy` account.
2. **Exploit:** the Members Lambda is a **single shared principal** with no
   `dynamodb:LeadingKeys` condition (`template.yaml:598-608`), so nothing at the credential level
   restricts *which* partition key it may touch. Any handler/service that formats a key itself can
   read or write another tenant's partition — and it would look like a normal success.
3. **Impact:** silent cross-tenant data breach (PII + membership data).
4. **Detection:** **only** the two compensating tests (`test_members_repository_tenant_invariant.py`,
   `test_handler_repository_boundary.py`) plus code review. No runtime control, no log signal.
5. **Mitigation:** either (a) deploy the documented `LEADING_KEYS_IAM_POLICY_PLAN` (per-request
   session tagging with `tenant_id`), or (b) **accept structural-only isolation explicitly and
   correct the documents that claim otherwise** (RT-2b). Interim, cheap: add a static test
   asserting *no* `boto3` DynamoDB client import exists outside `**/repository/`.

### RT-2b — False assurance manufactured by the documentation — **HIGH**

`35-sam-module-architecture-sam.md` rule 5, `23-aws-accounts.md` ("IAM `dynamodb:LeadingKeys` as
defense in depth") and `prompt-security.md` §Tenancy all describe `LeadingKeys` as present. An
auditor — or a future contributor — reading those believes a credential-level backstop exists that
does not. **Mitigation:** one of the two must change: deploy the plan, **or** amend all three to
state "structural-only; the `LeadingKeys` backstop is a documented, undeployed plan
(`table_design.LEADING_KEYS_IAM_POLICY_PLAN`); the compensating repository-invariant tests are the
control". Steering `40`'s governance rule makes the mismatch a defect regardless of direction.

### RT-3 — OAuth `code` leak through `postMessage(..., '*')` — **MEDIUM**

1. **Preconditions:** the attacker gets a victim to load the public callback URL in a window/popup
   they control (a "connect your Drive" phishing page, or an XSS on any origin).
2. **Exploit:** `tenant_admin_credentials.py:437-500` — unauthenticated `GET
   /credentials/oauth/callback?code=…&state=…` responds with a page whose script calls
   `window.opener.postMessage({type:'oauth_success', code, state}, '*')`. The `'*'` targetOrigin
   means **any** opener origin receives the Google authorization `code`.
3. **Impact:** an attacker who opened that popup redeems the `code` at Google for the tenant's
   Drive tokens (confused deputy). Needs user interaction and a live `code`.
4. **Detection:** none today.
5. **Mitigation:** replace `'*'` with the explicit allow-listed frontend origin(s) —
   `if (window.opener) window.opener.postMessage(payload, '<origin>')`. Note: the reflected-XSS
   defence on the same page **is** correctly implemented (`json.dumps` for the JS-string context,
   `error` param never reflected) — that prior finding is **closed**; this is the remaining hole.

### RT-4 — JWT in the query string on the SSE endpoint — **MEDIUM**

1. **Preconditions:** an authenticated user's bearer token ends up in a URL that gets logged.
2. **Exploit:** `media_asset_routes/admin_endpoints.py:84-100` documents
   `?token=<JWT>&administration=<tenant>` for `/scan/<scan_id>/status` "since EventSource cannot
   send custom headers". URLs land in proxy logs, `Referer` headers, browser history, and the
   backend's own request log.
3. **Impact:** token replay by anyone with log access (a SysAdmin, or a log-ingest breach).
4. **Detection:** none.
5. **Mitigation:** a short-lived single-use stream ticket minted by an authenticated POST and
   exchanged at the SSE endpoint; or SSE over `fetch()` with the `Authorization` header. At
   minimum, stop logging the query string for this path and document the residual.

### RT-5 — Fail-open debug default — **MEDIUM**

1. **Preconditions:** the process is started via `python src/app.py` (the module path — **not** the
   Railway `waitress-serve … src.wsgi:app` path) with `FLASK_DEBUG` unset.
2. **Exploit:** `backend/src/app.py:724` — `debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"`,
   then `app.run(debug=debug, host="0.0.0.0", threaded=True)`. Debug mode enables the Werkzeug
   interactive debugger (tracebacks + live console; RCE if the PIN is bypassed) on `0.0.0.0`.
   `docker-compose.yml:57` additionally sets `FLASK_DEBUG=true`.
3. **Impact:** RCE / information disclosure **if** an env is ever started this way facing untrusted
   input. Production is **not** exposed today (verified start command is waitress) → a
   defence-in-depth default, not a live breach.
4. **Detection:** only the production warning at `security_audit.py:321-330`.
5. **Mitigation:** default to `"false"` and require an explicit opt-in; assert
   `debug is False` whenever `RAILWAY_ENVIRONMENT=production`.

### RT-6 — Information disclosure via generic-`Exception` echoes — **MEDIUM**

1. **Preconditions:** ability to trigger an error on an authenticated route.
2. **Exploit:** the **14** `except Exception` sites that still interpolate the exception into the
   response — e.g. `tenant_admin_storage.py:203` (`f"S3 storage validation failed: {e!s}"`) — reveal
   bucket names, table names, internal paths and library versions → recon for RT-2/RT-5.
3. **Impact:** recon amplifier; low direct impact.
4. **Detection:** server-side logging exists in the same `except`; the client-visible leak is
   flagged by nothing except CodeQL.
5. **Mitigation:** route them through `routes/error_responses.error_response(e, "<generic>")`,
   exactly as the 2026-10-19 sweep did for the generic paths. The deliberate `ValueError` messages
   are **not** leaks and should stay (F-A8).

### RT-7 — Attack paths that are **closed** (verified this run — keep them closed)

- `X-Tenant` spoof to reach another tenant on the SAM edge → **403**; deny on empty `tenant_keys`
  and on ∉ `tenant_keys` (`handler/authorization.py:99-235`).
- Force the PreTokenGen fail-safe omit then exploit the missing claim → `has_capability()` returns
  `None` = "consult fallback / deny", never allow (`shared/entitlement_claim.py:97-120`).
- Privilege escalation by forging `cognito:groups` → JWT signature verification exists on **both**
  planes; the SysAdmin bypass reads only verified claims.
- Flask-only code entering the Lambda import graph → guarded by
  `test_import_boundary_no_flask.py`, including a non-vacuity test that the Flask block works.
- Committed secrets → only `*.env.example` files are tracked.

---

## 3. Risk Manager — register, matrix, plan, governance

### A. Risk register

Impact (1–5) × Likelihood (1–5) = Score. Categories per the prompt.

| # | Risk | Category | Owner | Impact | Kans | Score | Status | Mitigatie | Deadline |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **R1** | Unauthenticated SES webhook: SSRF + forged email-status writes (RT-1) | Data Integrity / Availability | Backend owner | 5 | 4 | **20** | **OPEN — red** | Verify SNS signature + allowlist `SubscribeURL` + TopicArn check | **Q1 / immediate** |
| **R2** | SAM tenancy is structural-only while docs claim `LeadingKeys` (RT-2/2b) | Autorisatie / Data Integrity | SAM owner | 5 | 2 | **10** | **RESOLVED (2026-12-08)** — option **(b)**: docs corrected in **9** files (3 named + 6 more found by grep); static whole-plane scan added | No IAM change. Revisit only if a second module shares the Members table/role | Done |
| **R3** | 69 deliberate validation messages flagged → alert fatigue hides the 14 real ones | Compliance / Logging | Backend owner | 4 | 3 | **12** | **RESOLVED (2026-12-08)** — typed `DomainError`s + `value_error_response`; 54 call sites converted, 6 handler bodies typed/static, 2 alerts dismissed on GitHub with reasons | Confirm on a fresh scan (task 15); the ~4 left are service-side taint (task 16) | Done |
| **R4** | Per-route auth/tenant coverage never measured; 31 no-decorator routes partly unconfirmed (F-A14) | Autorisatie | Backend owner | 4 | 3 | **12** | OPEN — orange | Finish the per-route inventory as a **test** (not a script), so it can't rot | Q2 |
| **R5** | OAuth callback broadcasts `code` to `'*'` (RT-3) | Authenticatie | Backend owner | 3 | 3 | **9** | OPEN — orange | Explicit `postMessage` target origin | Q2 |
| **R6** | JWT in the query string (SSE) (RT-4) | Authenticatie | Backend owner | 3 | 3 | **9** | OPEN — orange | Single-use stream ticket | Q3 |
| **R7** | 14 generic `except Exception` echoes (RT-6, F-A7) | Logging & auditing | Backend owner | 3 | 3 | **9** | OPEN — orange | `error_response(...)` sweep of exactly those 14 | Q2 |
| **R8** | 11 `py/path-injection` standing alerts, guarded but unprovable (F-A9) | Infrastructure / Data security | Backend owner | 4 | 2 | **8** | **RESOLVED (2026-12-08)** — Guarded + proved | Delegated to `utils.path_security.is_within_base`; 11 containment tests; 11 alerts dismissed with that reason | Done |
| **R9** | `FLASK_DEBUG` defaults to `"true"` (RT-5, F-A6) | Infrastructure | Backend owner | 4 | 2 | **8** | OPEN — orange | Default `false` + prod assertion | **Q1** |
| **R10** | 2 CI workflows lack `permissions:` (`fallback-lint.yml:17,37`) | Supply Chain | DevOps owner | 3 | 2 | **6** | **RESOLVED (2026-12-08)** — Fixed | Workflow-level `permissions: contents: read`, inherited by every job | Done |
| **R11** | MySQL `3306:3306` host-published (docker-compose, dev) | Infrastructure | DevOps owner | 3 | 2 | **6** | **RESOLVED (2026-12-08)** — Fixed | MySQL bound to `127.0.0.1:3306:3306` | Done |
| **R12** | 3 `clear-text-logging` alerts: flag-gated (2) + masked (1) | Compliance | Backend owner | 3 | 1 | **3** | **RESOLVED (2026-12-08)** — Dismissed | 3 alerts dismissed with reasons (flag-gated passwords; masked secret) | Done |
| **R13** | 1 `.aws-sam/` build artifact git-tracked (F-A10) | Supply Chain | DevOps owner | 2 | 2 | **4** | **RESOLVED (2026-12-08)** — Fixed | `build.toml` untracked; `.gitignore:450` verified to cover it | Done |
| **R14** | 100 MB upload cap, no per-user upload rate limit (carried E8) | Availability | Backend owner | 3 | 2 | **6** | Accepted | Per-user token-bucket on upload routes | Q4 |
| **R15** | `Common/Security/` has no `README.md` area index (steering `40`) | Compliance (governance) | Any | 1 | 3 | **3** | **RESOLVED (2026-12-08)** — Fixed | `Common/Security/README.md` area index; all links verified | Done |
| **R16** | **Flask plane: `POST /api/str/import-payout` writes `bnb` rows with NO tenant predicate** (`str_database.py:560-620`) and its handler has no `@tenant_required()` — a `str_create` holder of tenant A can rewrite tenant B's booking financials (`str_routes.py:351-453`, task 17) | Data Integrity / Autorisatie | Backend owner | 5 | 3 | **15** | **OPEN — red (added 2026-12-08 while executing task 4)** | `@tenant_required()` + `administration` predicate on every statement; audit the 3 sibling STR routes | **Q1** |

| **R17** | **Flask plane: STR read endpoints leak across tenants** — `/api/str/summary` aggregates the whole `bnb` table (`get_str_summary` takes no tenant) and `/api/str/future-trend` is a bare `SELECT … FROM bnbfuture` with no WHERE; both carry only `@cognito_required`, no `@tenant_required()` (task 18) | Data Integrity / Autorisatie | Backend owner | 4 | 3 | **12** | **OPEN — orange (added 2026-12-08 while fixing R16)** | Scope `get_str_summary` by `administration`; decide whether `bnbfuture` needs the column + a migration; then add `@tenant_required()` to both | Q2 |

**Register update (2026-12-08):** R16 was added during the Priority-2 execution — it is a *manual*
finding with no CodeQL alert, produced by following the delegation from a route the static scan had
already cleared. It is the run's second red-zone item, and the only one that is a live cross-tenant
*write* — **and it was fixed the same session** (`update_from_payout` is now tenant-scoped, both
statements, with a required `tenant` and 6 DB-free tests). Fixing it exposed **R17**, the same defect
on the read side of the same module, which needs a schema decision and is therefore tracked rather
than guessed at. Everything in the orange band that Priority 2 covered is now either fixed (R3
partial, R4, R5, R7, R8 partial, R9, R16) or explicitly deferred with a reason — see `tasks.md`.

**No item scores ≥ 15 except R1.** Previous run's red-zone items (R1 ReDoS, R2 DOM XSS) are
**closed and verified closed** — the two are not on this register at all.

### B. Risk matrix (Impact × Likelihood)

```
Impact
  5 │ .    R2   .    R1   .
  4 │ .    R8   R3,R4  .
  3 │ R12  R10,  R5,R6, .
    │      R11,  R7,R14
    │      R14
  2 │ .    R13  .    .
  1 │ .    R15  .    .
    └──────────────────────
       1    2    3    4    5   Likelihood
```

- **Rode zone (score ≥ 15):** **R1 only** → immediate action.
- **Oranje zone (8–14):** R2, R3, R4, R5, R6, R7, R8, R9 → planned handling.
- **Groene zone (≤ 7):** R10–R15 → accept or monitor (R12 = dismiss).

### C. Mitigation plan per quarter (1–2 developer team, realistic cadence)

**Q1 — critical fixes (score ≥ 15) + the one-line fail-closed defaults**
1. **R1** SNS signature verification + `SubscribeURL` allowlist + `TopicArn` check (M, ~2 h) — the
   only red-zone item; do it first, ship it alone so the blast radius is one route.
2. **R9** `FLASK_DEBUG` default `false` + production assertion (S, ~15 min).
3. Fix the **false docstring** on the same route (S) — one comment, zero risk.

**Q2 — high risks (score 8–14) + the decisions that unblock them**
4. **R2** LeadingKeys decision: deploy the IAM plan **or** amend `23`/`35`/prompt + add the
   static boundary test. (Decision, L — needs sign-off; do not dispatch autonomously.)
5. **R7** Sweep the 14 generic-`Exception` echoes to `error_response` (M).
6. **R3** Typed `ValidationError` for the 69, **or** batch dismiss-with-reason (M each way).
7. **R4** Turn the route-auth inventory into a unit test (M) — 399/430 measured; the test locks it.
8. **R5** Explicit `postMessage` origin (S).

**Q3 — medium risks + hardening**
9. **R8** path-injection: CodeQL-visible sanitizer restructure or dismissal (M).
10. **R6** SSE stream ticket (M). **R10** workflow `permissions:` (S). **R11** bind MySQL to
    `127.0.0.1` (S). **R13** untrack the `.aws-sam` artefact (S). **R15** Security area index (S).
    **R12** dismiss the 3 mitigated clear-text alerts **on GitHub with a reason** (S).

**Q4 — audit, pentest, compliance**
11. External/self pentest focused on the two planes' edges; GDPR audit-trail + retention review
    (financial data); dependency-pin review of `sam/shared/requirements.txt`
    (PyJWT / cryptography / requests) and the vendored Lambda layer.

### D. Continuous risk management

**KPI's (measured this run where possible — a KPI with no measurement is a slogan):**

| KPI | Target | Now (2026-12-08) |
| --- | --- | --- |
| CodeQL open alerts, total | ↓ monotonic | 100 (flat vs last run, better composition) |
| CodeQL open alerts that are *genuine* generic leaks | 0 | **14** |
| Routes with a verified auth decorator | 100 % accounted for | **399/430 = 92.8 %**; 28 unconfirmed + 3 open |
| Routes with `@tenant_required` among tenant-scoped routes | 100 % | **unmeasured** — no test exists (R4) |
| % module data access through the repository layer | 100 % | 100 % of tracked `sam/*.py`; structural-only IAM (R2) |
| Alerts dismissed-with-reason vs. silently dropped | 100 % recorded | 0 dismissals so far — the candidates are named in `tasks.md` |
| Mean time-to-fix, red-zone | ≤ 7 days | R1 opened this run |
| `FLASK_DEBUG` fail-open default present | false | **true** (R9) |
| Committed secrets (GitGuardian) | 0 | 0 |

**Triggers for re-assessment:**

- A **new module** is registered in `MODULE_REGISTRY` or migrated onto the SAM plane (the IAM /
  tenancy surface changes with it).
- A **dependency bump** in `sam/shared/requirements.txt` (PyJWT / cryptography / requests) or in the
  vendored Lambda layer.
- A **new public/unauthenticated endpoint** (`/api/public/*`, webhooks) — R1's class of bug.
- Any change to `samconfig.toml`, the OIDC deploy workflows, or the Cognito pool config (`23`'s
  "replace-the-whole-pool" trap).
- Any **security incident**; any CodeQL rule count that *rises*.
- Quarterly, unconditionally (perspective 3 = periodic review).

**Escalation path (security incident):**

1. **Contain** — disable the affected route/flow at the edge; rotate the affected credentials
   (walk `Common/Security/railway-breach-rotation/`).
2. **Identify** — use the `error_id` correlation ids `error_responses` already emits, plus the
   audit log (`_log_sysadmin_bypass`, SNS handler logs).
3. **Assess blast radius per plane** — Flask/MySQL (`administration`) vs SAM (`tenant_id`); the two
   tenancy models do not share a breach surface.
4. **Notify** — tenant-scoped if tenant data was touched (GDPR, EU tenants, 72 h).
5. **Learn** — append to this spec family's `Lessons / Recurring Issues` and add the missing KPI.

**Responsibilities (1–2 developer team):** Backend owner = Flask plane, routes, error contract.
SAM owner = `sam/**`, IAM, PreTokenGen, deploy chain. DevOps = CI/CD, workflow permissions,
Docker/Railway. **Security review owner** = whoever runs this prompt after each merge to `main`;
they are the only one who may dismiss an alert (and must record the reason).

### E. Attention points E1–E17 — current verdict

| # | Attention point | Verdict this run |
| --- | --- | --- |
| **E1** | JWT without signature verification (Flask) | **CLOSED — verified.** `jwt_verifier.py` does RS256 + iss + aud + exp; fail-closed gate → 503. The "decode-only" premise is stale. |
| **E2** | Role-cache staleness (5 min) + SysAdmin bypass | **CLOSED — verified.** No escalation path; bypass reads verified claims only. Residual = privilege *retention* ≤ 5 min on an out-of-band revoke (accepted). |
| **E3** | OpenRouter AI processes sensitive invoice data | Open/accepted — third-party processor; prompt-injection risk carried. **[unverified]** |
| **E4** | One encryption key for all tenants (`CREDENTIALS_ENCRYPTION_KEY`) | Open/accepted — single-key blast radius unchanged. |
| **E5** | MySQL port exposed in Docker | **Still present:** `docker-compose.yml:14` `"3306:3306"`. Dev-only. → R11 |
| **E6** | Security middleware disabled in debug/test | **CLOSED — verified.** `security_audit.py:317-319` — checks run on ALL requests regardless of `FLASK_DEBUG`/`TEST_MODE`. |
| **E7** | CORS with wildcard origin | **CLOSED — verified.** `app.py:343-365`: `/api/public/*` → `https://.*\.jabaki\.nl`; `/api/*` → explicit `ALLOWED_ORIGINS`; no `*`. |
| **E8** | 100 MB uploads, no per-user rate limit | Present (`app.py:124`). → R14 |
| **E9** | Password-reset 6-digit code | 1 M space × 3 attempts; timing-attack exposure **[unverified]** — no constant-time compare read this pass. |
| **E10** | Terraform state in repo | **CLOSED — verified.** No `*.tfstate` tracked. Keep watching `infrastructure/`. |
| **E11** | PreTokenGen as single point of authz truth | **goed** — the fail-fast vs fail-safe split is explicit and correct (`handler.py:37-65, 249-286`). |
| **E12** | DynamoDB tenant-scoping in one layer | **goed** structurally — the repository is the sole touch-point; **but no credential backstop** → R2. |
| **E13** | `X-Tenant` select-not-grant (ADR 0007) | **goed** — deny-on-mismatch verified; no default-to-first. |
| **E14** | IAM least-privilege for Lambda roles | **goed** — exact-ARN grants; `PutItem` only on the config-write path. |
| **E15** | Cross-account boundary (`personal` vs `nonprofit-deploy`) | **goed** — no static keys in `.env`; the `AWS_PROFILE` trap is documented in `41`. **[unverified]** by a live `sts get-caller-identity` this pass. |
| **E16** | Plane coupling (Flask code into the Lambda graph) | **goed** — guarded by `test_import_boundary_no_flask.py` **and** `test_import_boundary_no_mysql.py`. |
| **E17** | SAM deploy chain / supply chain | matig — codified `samconfig.toml` + OIDC workflows present; 1 build artifact tracked (→ R13); pinned deps **[unverified]**. |

---

## Totals per plane

| Plane | Critical | High | Medium | Low |
| --- | --- | --- | --- | --- |
| **Flask / MySQL** — CodeQL | 0 | 14 (11 path-injection, 3 clear-text) | 84 (stack-trace) | 0 |
| **Flask / MySQL** — manual | **1** (RT-1) | **2** (RT-6 family, R16) | 4 (RT-3, RT-4, RT-5, R17) | 3 (R11, R13, R15) |
| **SAM / DynamoDB** — CodeQL | 0 | 0 | 0 | 0 |
| **SAM / DynamoDB** — manual | 0 | **2** (RT-2, RT-2b) | 0 | 0 |
| **CI / supply chain** — CodeQL | 0 | 0 | 2 (workflow-perms) | 0 |
| **Combined, deduplicated** | **1** | **18** | **90** | **3** |

> The combined Medium (89) = CodeQL's 86 + 3 manual-only mediums, and does **not** double-count the
> 14 generic leaks already inside the 84 stack-trace alerts. The honest headline:
> **one genuinely exploitable critical (RT-1) + two SAM assurance defects (RT-2 family)**; the rest
> is accuracy-of-alerts debt.

---

## Lessons / Recurring Issues

1. **Same total, better composition — and the previous "expect ~0" claim was the lesson.** Last run
   answered "will `py/stack-trace-exposure` reach ~0?" with "yes, after the sweep". It answered the
   wrong question: the sweep deliberately *kept* 69 caller-safe messages, so the rule must keep
   firing. **A future run should predict per-subset counts (generic-`Exception` vs deliberate), not
   per-rule totals.**
2. **Recurring: the AI-generated docstring asserts a control that was never implemented.**
   `email_log_routes.py` claims SNS signature validation (RT-1); `template.yaml` needed an explicit
   disclaimer because the *steering* claimed `LeadingKeys` (RT-2b). The pattern is the same:
   prose that reads as assurance rather than as an assertion to verify. **Mitigation: this spec's
   rule — any "Security:" docstring must name the function that enforces it.**
3. **Recurring: static analysis cannot see a hand-rolled guard.** Both `py/path-injection` (+8) and
   `py/clear-text-logging` (+2) rose *because* the fixes made the code safer in a way CodeQL can't
   model (a method-level `_is_within_allowed_base`, a boolean flag). Expect this every run until
   either the guards are restructured into sanitizer-shaped helpers or dismissed-with-reason.
4. **Recurring: the fix one file breaks the count in another.** `actions/missing-workflow-permissions`
   went 4 → 0 in `full-test-suite.yml` and 0 → 2 in a *new* `fallback-lint.yml`. New CI files need
   the `permissions:` block in the template, not per-file fixes.
5. **Recurring: rules that close stay closed.** XSS, randomness, ReDoS and URL-substring are all at
   zero and were verified at their exact former sites — the fixes are real, not reclassified.
6. **Stale local `main` is a methodological hazard.** Local `main` was 87 commits behind
   `origin/main`; a seed taken from the local ref would have described a different codebase. **Pin
   the seed to the GitHub API commit sha (done here) and record it in the run metadata table.**
7. **Route-auth coverage had never been measured.** It took a 20-line script to turn "every route is
   protected" from an assumption into 399/430. Convert it into a permanent test (R4) so the number
   can't rot.