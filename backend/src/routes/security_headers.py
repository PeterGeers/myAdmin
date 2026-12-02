"""Shared CSP / security headers for the tenant-admin template surface.

The templates live in their own blueprints (``tenant_admin_templates_bp`` /
``tenant_admin_template_ai_bp``) after the route split, and a blueprint's ``after_request``
only runs for requests that blueprint HANDLES. The hook used to sit on the route-less
``tenant_admin_bp``, which silently meant the template preview/validation responses carried
NO Content-Security-Policy at all (found by the never-run integration sweep,
code-quality-fixes-2026-12-01 task 20.8). One applier, registered per blueprint, keeps the
defence-in-depth headers on every template response.

Why a CSP at all: a tenant-uploaded template is rendered for preview/validation, so the
response that carries it must forbid inline scripts, restrict resource loading to the same
origin, and block framing.
"""

from __future__ import annotations

CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'none'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def apply_security_headers(response):
    """Attach the CSP + companion security headers to ``response`` and return it."""

    response.headers["Content-Security-Policy"] = CSP_POLICY

    # Additional security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    return response


__all__ = ["CSP_POLICY", "apply_security_headers"]
