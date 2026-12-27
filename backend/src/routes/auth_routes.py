"""
Auth Routes — Password Reset via SES

Replaces Cognito's built-in forgot-password email flow with our own SES-based
flow so all emails go through one system and are tracked in email_log.

Flow:
1. POST /api/auth/forgot-password  — generates a 6-digit code, stores it, sends via SES
2. POST /api/auth/confirm-reset    — validates code, sets new password via Cognito admin API

Endpoints are public (no JWT required — user is locked out).
Rate-limited by code expiry (10 minutes) and max 3 attempts.
"""

import logging
import os
import secrets
from datetime import datetime, timedelta

import boto3
from botocore.exceptions import ClientError
from flask import Blueprint, jsonify, make_response, request
from flask.typing import ResponseReturnValue

from auth.admin_pool_resolver import (
    PoolResolutionError,
    resolve_pool_id_for_email,
)
from auth.cognito_utils import cognito_required
from auth.rate_limiter import RateLimiter
from database import DatabaseManager
from routes.error_responses import error_response

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

AWS_REGION = os.getenv("AWS_REGION", "eu-west-1")
CODE_EXPIRY_MINUTES = 10
MAX_ATTEMPTS = 3

# Pool resolution (bugfix ``cognito-admin-pool-resolution``, R1 + R2): the admin
# ops in this file (``admin_get_user`` / ``admin_set_user_password`` for password
# reset) no longer read the legacy single-pool ``COGNITO_USER_POOL_ID`` var. The
# target pool is resolved per request through the shared registry-backed resolver
# (:func:`auth.admin_pool_resolver.resolve_pool_id_for_email`) in email mode, keyed
# to the target user, exactly like token validation. forgot-password resolves with
# ``anti_enumeration=True`` so a user absent from every pool yields ``None`` — handled
# exactly like the existing ``UserNotFoundException`` branch (return the same success
# message, never revealing whether the account exists).

# Singleton rate limiter for password reset endpoints
password_reset_limiter = RateLimiter()


def _generate_code() -> str:
    """Generate a cryptographically secure 6-digit code."""
    return f"{secrets.randbelow(1000000):06d}"


def _get_db() -> DatabaseManager:
    return DatabaseManager()


@auth_bp.route("/clear-site-data", methods=["POST", "OPTIONS"])
def clear_site_data() -> ResponseReturnValue:
    """Logout hygiene (spec ``Common/cognito-token-hardening`` task 4.2 / R6.2).

    Instructs the browser to purge client-side storage for this origin when a
    session ends (OWASP *Session Management* -> the ``Clear-Site-Data`` header).
    Deliberately **token-less** — it runs as the session ends, so no JWT is
    present — and guarded by a **required custom header**: a custom header forces
    a CORS preflight, which a cross-site form POST cannot satisfy, so nobody can
    trigger a drive-by logout of another origin's user.
    """
    if request.method == "OPTIONS":
        return ("", 204)

    if request.headers.get("X-Clear-Site-Data") != "1":
        return jsonify(
            {"success": False, "error": "missing X-Clear-Site-Data header"}
        ), 400

    # NOTE: Clear-Site-Data is a response *header*; it cannot be set from JS, so
    # this endpoint exists solely to emit it. It clears caches, cookies and
    # client-side storage for this origin; the app holds no session cookies.
    resp = make_response("", 204)
    resp.headers["Clear-Site-Data"] = '"cache", "cookies", "storage"'
    return resp


@auth_bp.route("/forgot-password", methods=["POST"])
def forgot_password() -> ResponseReturnValue:
    """
    Send a password reset code via SES.

    Request: { "email": "user@example.com" }
    Response: { "success": true, "message": "..." }

    Always returns success (even if user doesn't exist) to prevent
    user enumeration attacks.
    """
    try:
        data = request.get_json() or {}
        email = (data.get("email") or "").strip().lower()

        if not email:
            return jsonify({"success": False, "error": "Email is required"}), 400

        # Rate limit check — by both email and client IP independently
        client_ip = RateLimiter.get_client_ip(request)
        rate_limit_result = password_reset_limiter.check_rate_limit(email, client_ip)

        if not rate_limit_result.allowed:
            response = make_response(
                jsonify({"error": "Too many requests. Please try again later."}), 429
            )
            response.headers["Retry-After"] = str(rate_limit_result.retry_after_seconds)
            return response

        # Record the request against both email and IP windows
        password_reset_limiter.record_request(email, client_ip)

        # Verify user exists in Cognito (silently — don't reveal to caller)
        cognito = boto3.client("cognito-idp", region_name=AWS_REGION)

        # Resolve the target user's pool via the shared registry-backed resolver
        # (email mode). anti_enumeration=True: a user absent from every registered
        # pool resolves to None, handled exactly like the UserNotFoundException
        # branch below — same success message, no existence signal (2.7 / 3.5).
        try:
            pool_id = resolve_pool_id_for_email(
                email, anti_enumeration=True, client=cognito
            )
        except PoolResolutionError as exc:
            # Registry misconfigured / no pool to act on: cannot safely act, but the
            # anti-enumeration contract still requires the same success response.
            logger.error("Password reset pool resolution failed for %s: %s", email, exc)
            return jsonify(
                {
                    "success": True,
                    "message": "If an account exists, a reset code has been sent.",
                }
            )

        if pool_id is None:
            # Not found in any registered pool — return success anyway
            # (anti-enumeration), exactly like the UserNotFoundException branch.
            logger.info(f"Password reset requested for non-existent user: {email}")
            return jsonify(
                {
                    "success": True,
                    "message": "If an account exists, a reset code has been sent.",
                }
            )

        try:
            user_response = cognito.admin_get_user(UserPoolId=pool_id, Username=email)
            user_status = user_response.get("UserStatus", "")
        except ClientError:
            # User doesn't exist — return success anyway (anti-enumeration)
            logger.info(f"Password reset requested for non-existent user: {email}")
            return jsonify(
                {
                    "success": True,
                    "message": "If an account exists, a reset code has been sent.",
                }
            )

        # Don't send reset codes to users in FORCE_CHANGE_PASSWORD status
        # They need a "Resend Invitation" from their Tenant Admin instead
        if user_status == "FORCE_CHANGE_PASSWORD":
            logger.info(f"Password reset blocked for {email} (status: {user_status})")
            return jsonify(
                {
                    "success": True,
                    "message": "If an account exists, a reset code has been sent.",
                }
            )

        # Get user's tenant for email logging
        administration = None
        for attr in user_response.get("UserAttributes", []):
            if attr["Name"] == "custom:tenants":
                try:
                    import json

                    tenants = json.loads(attr["Value"])
                    administration = tenants[0] if tenants else None
                except Exception as exc:
                    # Malformed custom:tenants attribute is non-fatal here — the
                    # tenant is only used for optional email logging below.
                    logger.debug("Could not parse custom:tenants attribute: %s", exc)

        # Generate code and store in password_reset_codes table
        code = _generate_code()
        expires_at = datetime.utcnow() + timedelta(minutes=CODE_EXPIRY_MINUTES)
        db = _get_db()

        # Upsert: delete any existing code for this email, then insert new one
        db.execute_query(
            "DELETE FROM password_reset_codes WHERE email = %s",
            (email,),
            fetch=False,
            commit=True,
        )
        db.execute_query(
            """INSERT INTO password_reset_codes (email, code, expires_at, attempts)
               VALUES (%s, %s, %s, 0)""",
            (email, code, expires_at),
            fetch=False,
            commit=True,
        )

        # Send code via SES
        from services.email_template_service import EmailTemplateService
        from services.ses_email_service import SESEmailService

        ses = SESEmailService()
        email_service = EmailTemplateService(administration=administration)

        # Try to render a template, fall back to plain text
        try:
            html_content = email_service.render_template(
                template_name="password_reset",
                variables={
                    "email": email,
                    "code": code,
                    "expiry_minutes": CODE_EXPIRY_MINUTES,
                },
                format="html",
            )
        except Exception:
            html_content = None

        text_content = (
            f"Your password reset code is: {code}\n\n"
            f"This code expires in {CODE_EXPIRY_MINUTES} minutes.\n"
            f"If you did not request this, please ignore this email."
        )

        subject = "Password Reset Code — myAdmin"

        ses.send_email(
            to_email=email,
            subject=subject,
            html_body=html_content,
            text_body=text_content,
            email_type="password_reset",
            administration=administration,
        )

        logger.info(f"Password reset code sent to {email}")
        return jsonify(
            {
                "success": True,
                "message": "If an account exists, a reset code has been sent.",
            }
        )

    except Exception as e:
        logger.error(f"Error in forgot-password: {e}")
        return jsonify(
            {
                "success": True,
                "message": "If an account exists, a reset code has been sent.",
            }
        )


@auth_bp.route("/confirm-reset", methods=["POST"])
def confirm_reset_password() -> ResponseReturnValue:
    """
    Validate reset code and set new password.

    Request: { "email": "...", "code": "123456", "new_password": "..." }
    Response: { "success": true } or { "success": false, "error": "..." }
    """
    try:
        data = request.get_json() or {}
        email = (data.get("email") or "").strip().lower()
        code = (data.get("code") or "").strip()
        new_password = data.get("new_password") or data.get("newPassword", "")

        if not email or not code or not new_password:
            return jsonify(
                {
                    "success": False,
                    "error": "Email, code, and new password are required",
                }
            ), 400

        db = _get_db()

        # Look up the code
        rows = db.execute_query(
            """SELECT code, expires_at, attempts
               FROM password_reset_codes
               WHERE email = %s""",
            (email,),
            fetch=True,
        )

        if not rows:
            return jsonify(
                {
                    "success": False,
                    "error": "No reset code found. Please request a new one.",
                }
            ), 400

        row = rows[0]
        stored_code = row["code"] if isinstance(row, dict) else row[0]
        expires_at = row["expires_at"] if isinstance(row, dict) else row[1]
        attempts = row["attempts"] if isinstance(row, dict) else row[2]

        # Check expiry
        if datetime.utcnow() > expires_at:
            db.execute_query(
                "DELETE FROM password_reset_codes WHERE email = %s",
                (email,),
                fetch=False,
                commit=True,
            )
            return jsonify(
                {
                    "success": False,
                    "error": "Reset code has expired. Please request a new one.",
                }
            ), 400

        # Check max attempts
        if attempts >= MAX_ATTEMPTS:
            db.execute_query(
                "DELETE FROM password_reset_codes WHERE email = %s",
                (email,),
                fetch=False,
                commit=True,
            )
            return jsonify(
                {
                    "success": False,
                    "error": "Too many attempts. Please request a new code.",
                }
            ), 429

        # Validate code
        if code != stored_code:
            db.execute_query(
                """UPDATE password_reset_codes
                   SET attempts = attempts + 1
                   WHERE email = %s""",
                (email,),
                fetch=False,
                commit=True,
            )
            remaining = MAX_ATTEMPTS - attempts - 1
            return jsonify(
                {
                    "success": False,
                    "error": f"Invalid code. {remaining} attempt(s) remaining.",
                }
            ), 400

        # Code is valid — set new password via Cognito admin API.
        # Resolve the same target user's pool via the shared registry-backed
        # resolver (email mode) so the password is set on the pool the user actually
        # belongs to, not the legacy PROD var.
        cognito = boto3.client("cognito-idp", region_name=AWS_REGION)
        try:
            pool_id = resolve_pool_id_for_email(
                email, anti_enumeration=True, client=cognito
            )
        except PoolResolutionError as exc:
            logger.error("Password reset pool resolution failed for %s: %s", email, exc)
            return jsonify({"success": False, "error": "Password update failed"}), 400

        if pool_id is None:
            # User no longer exists in any registered pool — treat as a password
            # update failure (same non-500 contract as a Cognito error).
            logger.error(f"Cognito password set failed for {email}: user not found")
            return jsonify({"success": False, "error": "Password update failed"}), 400

        try:
            cognito.admin_set_user_password(
                UserPoolId=pool_id,
                Username=email,
                Password=new_password,
                Permanent=True,
            )
        except ClientError as e:
            error_msg = e.response["Error"]["Message"]
            logger.error(f"Cognito password set failed for {email}: {error_msg}")
            return jsonify(
                {"success": False, "error": f"Password update failed: {error_msg}"}
            ), 400

        # Clean up the used code
        db.execute_query(
            "DELETE FROM password_reset_codes WHERE email = %s",
            (email,),
            fetch=False,
            commit=True,
        )

        logger.info(f"Password reset completed for {email}")
        return jsonify(
            {"success": True, "message": "Password has been reset successfully."}
        )

    except Exception as e:
        logger.error(f"Error in confirm-reset: {e}")
        return error_response(e, "Auth request failed", status=500)


@auth_bp.route("/me", methods=["GET"])
@cognito_required()
def get_current_user_info(user_email, user_roles) -> ResponseReturnValue:
    """
    Return the current user's merged roles (global from JWT + per-tenant from DB).
    The @cognito_required decorator already does the merge, so user_roles is ready.
    """
    return jsonify({"email": user_email, "roles": user_roles})
