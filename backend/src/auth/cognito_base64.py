"""The UNVERIFIED base64 JWT-payload fallback (local dev / tests only).

Extracted VERBATIM from :mod:`auth.cognito_utils` (code-quality-fixes-2026-12-01 task 11):
a pure structural move, no behaviour change. This is the code path the fail-closed policy
in ``cognito_utils._get_jwt_verifier`` / ``extract_user_credentials`` deliberately does NOT
reach in production (H1, risk F1): when a verifier is REQUIRED a missing one yields 503
instead of an unsigned-payload decode. Isolated here so the trust boundary is visible in
one file that nothing else imports except the verifier-disabled branch.

Re-exported by ``auth.cognito_utils`` so the existing import surface is unchanged.
"""

import base64
import json
import logging
from datetime import datetime, timezone
from typing import Any

from auth.cognito_responses import create_error_response

logger = logging.getLogger(__name__)

__all__ = [
    "_extract_with_base64",
    "_normalize_tenants_claim",
]


def _normalize_tenants_claim(tenants: Any) -> list[str]:
    """Normalize a ``custom:tenants`` claim into a list of tenant names.

    Cognito may deliver ``custom:tenants`` as a real list, a JSON-encoded string,
    or a JSON string with escaped quotes (e.g. ``[\\"ExampleTenant\\"]``). This
    accepts all shapes and always returns a list. Purely a shape adapter — it does
    no trust decision (the caller is responsible for using a *verified* payload).
    """
    if isinstance(tenants, list):
        return tenants

    if isinstance(tenants, str):
        raw = tenants
        try:
            if raw.startswith("[") and "\\" in raw:
                raw = raw.replace('\\"', '"').replace("\\'", "'")
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
            return [parsed] if parsed else []
        except json.JSONDecodeError:
            return [tenants] if tenants else []

    return [tenants] if tenants else []


def _extract_with_base64(
    jwt_token: str,
) -> tuple[str | None, list[str] | None, dict[str, Any] | None]:
    """
    Extract credentials using base64 payload decoding (fallback, no cryptographic verification).

    Used when Cognito environment variables are not configured (e.g., local development).

    Args:
        jwt_token: Raw JWT token string (without 'Bearer ' prefix)

    Returns:
        tuple: (user_email, user_roles, error_response)
    """
    # Split JWT token into parts
    parts = jwt_token.split(".")
    if len(parts) != 3:
        return (
            None,
            None,
            create_error_response(401, "Missing or invalid Authorization header"),
        )

    # Decode payload (second part of JWT)
    payload_encoded = parts[1]

    # Add padding if necessary (base64 requires length to be multiple of 4)
    padding = 4 - (len(payload_encoded) % 4)
    if padding != 4:
        payload_encoded += "=" * padding

    # Decode base64
    try:
        payload_decoded = base64.urlsafe_b64decode(payload_encoded)
        payload = json.loads(payload_decoded)
    except Exception as e:
        logger.debug(f"JWT base64 decode error: {type(e).__name__}")
        return (
            None,
            None,
            create_error_response(401, "Missing or invalid Authorization header"),
        )

    # Extract user email (try multiple fields)
    user_email = payload.get("email") or payload.get("username") or payload.get("sub")

    if not user_email:
        return (
            None,
            None,
            create_error_response(401, "No user identifier found in JWT token"),
        )

    # Extract user roles from cognito:groups claim
    user_roles = payload.get("cognito:groups", [])

    # Ensure user_roles is a list
    if not isinstance(user_roles, list):
        user_roles = [user_roles] if user_roles else []

    # Check token expiration (optional but recommended for fallback)
    exp = payload.get("exp")
    if exp:
        # JWT `exp` is seconds since the Unix epoch in UTC (RFC 7519). Use a
        # timezone-aware UTC datetime so `.timestamp()` converts correctly
        # regardless of the server's local timezone. A naive `utcnow()` would
        # be interpreted as local time by `.timestamp()`, skewing the check.
        current_time = datetime.now(timezone.utc).timestamp()
        if current_time > exp:
            return None, None, create_error_response(401, "Token has expired")

    return user_email, user_roles, None
