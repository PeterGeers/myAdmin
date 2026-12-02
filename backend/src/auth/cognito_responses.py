"""Lambda-style response builders for the Cognito auth plane.

Extracted VERBATIM from :mod:`auth.cognito_utils` (code-quality-fixes-2026-12-01 task 11):
a pure structural move, no behaviour change. These build the API-Gateway / Lambda response
dicts (``{statusCode, headers, body}``) the auth helpers return. They hold no crypto, no
identity decision and no Flask dependency, so they sit apart from the verification core.

Re-exported by ``auth.cognito_utils`` so the existing import surface is unchanged.
"""

import json
from typing import Any

__all__ = [
    "cors_headers",
    "create_error_response",
    "create_success_response",
    "handle_options_request",
]


def cors_headers() -> dict[str, str]:
    """
    Standard CORS headers for the Lambda-style response-dict path.

    This helper builds the ``headers`` dict returned by ``handle_options_request``,
    ``create_error_response`` and ``create_success_response`` — the response-dict
    (API-Gateway / Lambda) convention, NOT the browser CORS layer served by Flask.
    The Flask app enforces an env-driven origin allowlist (``ALLOWED_ORIGINS`` in
    ``app.py`` via Flask-CORS with ``supports_credentials=True``); this helper is a
    separate path and does not participate in that layer.

    Security invariant (risk F3, security-assessment-2026-09-26):
        ``Access-Control-Allow-Origin: *`` is safe here ONLY because it is paired
        with ``Access-Control-Allow-Credentials: false``. A wildcard origin combined
        with credentials is what browsers forbid and what leaks cross-origin. With
        credentials off there is nothing sensitive to leak, so the wildcard is
        non-exploitable BY DESIGN. Do NOT set ACAC to "true" on this path — if a
        credentialed response is ever needed here, switch to an explicit allowlisted
        origin (mirroring ``app.ALLOWED_ORIGINS``) instead of the wildcard.

    Returns:
        dict: CORS headers (wildcard origin, credentials disabled).
    """
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "OPTIONS,GET,POST,PUT,DELETE,PATCH",
        # R2 (S2): X-Enhanced-Groups is NOT accepted — roles come only from the
        # verified token's cognito:groups, never from a client-supplied header.
        "Access-Control-Allow-Headers": "Content-Type,Authorization",
        # INVARIANT (F3): must stay "false" — the wildcard origin above is only
        # safe while credentials are disabled. See the docstring.
        "Access-Control-Allow-Credentials": "false",
    }


def handle_options_request() -> dict[str, Any]:
    """
    Handle CORS preflight OPTIONS request

    Returns:
        dict: Response with CORS headers
    """
    return {"statusCode": 200, "headers": cors_headers(), "body": ""}


def create_error_response(
    status_code: int, message: str, details: str | None = None
) -> dict[str, Any]:
    """
    Create standardized error response

    Args:
        status_code: HTTP status code
        message: Error message
        details: Optional additional details

    Returns:
        dict: Error response with CORS headers
    """
    body = {"error": message}
    if details:
        body["details"] = details

    return {
        "statusCode": status_code,
        "headers": {**cors_headers(), "Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def create_success_response(data: Any, status_code: int = 200) -> dict[str, Any]:
    """
    Create standardized success response

    Args:
        data: Response data
        status_code: HTTP status code (default 200)

    Returns:
        dict: Success response with CORS headers
    """
    return {
        "statusCode": status_code,
        "headers": {**cors_headers(), "Content-Type": "application/json"},
        "body": json.dumps(data) if not isinstance(data, str) else data,
    }
