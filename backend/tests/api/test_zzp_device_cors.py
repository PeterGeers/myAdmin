"""CORS preflight contract for the paired-device public edge (B4b).

The paired phone runs the SPA (production origin ``https://petergeers.github.io``) and calls
``/api/public/zzp/*`` cross-origin. It sends the ``X-Device-Token`` header plus the
``X-Language`` / ``X-Frontend-URL`` headers that ``apiService`` always adds, and
``credentials: 'include'``. The browser therefore needs a preflight that allows the origin,
those request headers, and credentials.

Before the dedicated ``/api/public/zzp/*`` CORS resource the requests matched the broad
``/api/public/*`` rule (origins ``*.jabaki.nl`` only, ``Content-Type`` only, no credentials),
so the preflight was rejected and the device gate rendered "Geen verbinding" / "No connection"
— no request ever reached the route.

These tests exercise the REAL ``src.app`` CORS configuration (not a copy of it): the
``client`` fixture comes from ``backend/tests/api/conftest.py``, which imports ``src.app``.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/{requirements,design}.md §3, §4
"""

# The production SPA origin (window.API_BASE_URL points at the Railway API). ALLOWED_ORIGINS
# includes it by default and no CI/local env overrides it.
SPA_ORIGIN = "https://petergeers.github.io"


def _preflight(client, path, origin, request_method, request_headers):
    return client.options(
        path,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": request_method,
            "Access-Control-Request-Headers": request_headers,
        },
    )


def test_device_context_preflight_allows_origin_header_and_credentials(client):
    """GET /api/public/zzp/trips/context — the read the device gate performs first."""
    response = _preflight(
        client,
        "/api/public/zzp/trips/context",
        SPA_ORIGIN,
        "GET",
        "x-device-token,x-language,x-frontend-url,content-type",
    )

    allow_headers = response.headers.get("Access-Control-Allow-Headers", "").lower()
    assert response.status_code == 200
    assert response.headers.get("Access-Control-Allow-Origin") == SPA_ORIGIN
    assert response.headers.get("Access-Control-Allow-Credentials") == "true"
    assert "GET" in response.headers.get("Access-Control-Allow-Methods", "")
    for header in ("x-device-token", "x-language", "x-frontend-url", "content-type"):
        assert header in allow_headers, (
            f"{header} missing from Access-Control-Allow-Headers"
        )


def test_device_create_preflight_allows_post(client):
    """POST /api/public/zzp/trips — saving a trip from the paired phone."""
    response = _preflight(
        client,
        "/api/public/zzp/trips",
        SPA_ORIGIN,
        "POST",
        "content-type,x-device-token",
    )

    assert response.headers.get("Access-Control-Allow-Origin") == SPA_ORIGIN
    assert "POST" in response.headers.get("Access-Control-Allow-Methods", "")


def test_broad_public_intake_rule_is_not_widened(client):
    """The scoped device rule must not loosen the broad public-intake rule.

    A *different* ``/api/public/*`` path from the SPA origin is still rejected (it is reserved
    for ``*.jabaki.nl`` tenant forms), and a ``*.jabaki.nl`` origin still gets the intake rule.
    """
    # Non-jabaki.nl origin on another public path → no CORS grant.
    rejected = _preflight(
        client,
        "/api/public/some-tenant-form",
        SPA_ORIGIN,
        "POST",
        "content-type",
    )
    assert "Access-Control-Allow-Origin" not in rejected.headers

    # A jabaki.nl tenant origin on that same path still works (the intake rule is intact).
    allowed = _preflight(
        client,
        "/api/public/some-tenant-form",
        "https://h-dcn.jabaki.nl",
        "POST",
        "content-type",
    )
    assert (
        allowed.headers.get("Access-Control-Allow-Origin") == "https://h-dcn.jabaki.nl"
    )


# --- the app-side pairing (mint) route: POST /api/zzp/device-tokens ----------------------
# Regression: the mint route listed OPTIONS in its methods, so Flask dispatched the browser
# preflight *through the view*. There @cognito_required (which wraps the view) rejected the
# header-less preflight with 401 before the in-view OPTIONS branch could run. A 401 preflight
# is a hard CORS failure regardless of the CORS headers it carries — Safari reports it as
# "Load failed", so the Apparaten panel could never mint a token. Leaving OPTIONS off the
# route lets Flask answer the preflight itself with 200, like every other /api/* route.


def test_device_token_mint_preflight_returns_200_and_allows_headers(client):
    """The pairing (mint) preflight must be 2xx, not 401, and allow the app's headers."""
    response = _preflight(
        client,
        "/api/zzp/device-tokens",
        SPA_ORIGIN,
        "POST",
        "authorization,content-type,x-tenant,x-language,x-frontend-url",
    )

    assert response.status_code == 200, (
        "a 401 preflight is a hard CORS failure regardless of its headers "
        f"(got {response.status_code})"
    )
    assert response.headers.get("Access-Control-Allow-Origin") == SPA_ORIGIN
    allow_headers = response.headers.get("Access-Control-Allow-Headers", "").lower()
    for header in (
        "authorization",
        "content-type",
        "x-tenant",
        "x-language",
        "x-frontend-url",
    ):
        assert header in allow_headers, (
            f"{header} missing from Access-Control-Allow-Headers"
        )
