"""
Email Log Routes

- GET  /api/email-log          — Query email logs (SysAdmin: all, Tenant Admin: own tenant)
- POST /api/webhooks/ses       — SNS webhook for SES delivery notifications
"""

import json
import logging

from flask import Blueprint, jsonify, request
from flask.typing import ResponseReturnValue

from auth.cognito_utils import cognito_required
from auth.tenant_context import get_current_tenant
from routes.error_responses import error_response
from services.email_log_service import EmailLogService
from services.sns_message_verifier import (
    SnsVerificationError,
    confirm_subscription,
    verify_sns_message,
)

logger = logging.getLogger(__name__)

email_log_bp = Blueprint("email_log", __name__)


@email_log_bp.route("/api/email-log", methods=["GET"])
@cognito_required(required_roles=["SysAdmin", "Tenant_Admin"])
def get_email_logs(user_email, user_roles) -> ResponseReturnValue:
    """
    Query email logs.
    SysAdmin sees all tenants. Tenant Admin sees only their own tenant.
    """
    try:
        is_sysadmin = "SysAdmin" in user_roles
        # Use explicit administration param when provided (Tenant Admin panel)
        explicit_tenant = request.args.get("administration")
        if explicit_tenant:
            tenant = explicit_tenant
        elif is_sysadmin:
            tenant = None  # SysAdmin sees all
        else:
            tenant = get_current_tenant(request)

        recipient = request.args.get("recipient")
        limit = min(int(request.args.get("limit", 100)), 500)

        service = EmailLogService()
        logs = service.get_logs(
            administration=tenant,
            recipient=recipient,
            limit=limit,
        )

        return jsonify({"success": True, "logs": logs, "count": len(logs)})

    except Exception as e:
        logger.error(f"Error fetching email logs: {e}")
        return error_response(e, "Email-log request failed", status=500)


@email_log_bp.route("/api/webhooks/ses", methods=["POST"])
def ses_notification_webhook() -> ResponseReturnValue:
    """
    Receive SES delivery notifications via SNS.

    SNS sends three types of messages:
    1. SubscriptionConfirmation — confirm the subscription (allow-listed URL only)
    2. Notification — delivery/bounce/complaint event from SES
    3. UnsubscribeConfirmation — ignored

    This endpoint is public (no auth) because SNS cannot send JWT tokens, so its
    authenticity is established from the request itself by
    ``services.sns_message_verifier.verify_sns_message`` — the SNS signature over
    the canonical string verified against the AWS signing certificate at
    ``SigningCertURL``, the AWS-host allowlist, and (when ``SES_SNS_TOPIC_ARN`` is
    configured) the topic ARN.

    Status codes:
        401 — the message could not be verified (unsigned, forged, foreign host,
              unknown type, or not JSON). Rejected before any state is touched.
        200 — verified. A *verified* message whose processing fails still answers
              200, because a non-2xx makes SNS retry the delivery.
    """
    try:
        message = json.loads(request.data)
    except (ValueError, TypeError):
        logger.warning("SES webhook rejected: body is not valid JSON")
        return jsonify({"status": "rejected"}), 401

    try:
        message_type = verify_sns_message(
            message,
            header_message_type=request.headers.get("x-amz-sns-message-type"),
        )
    except SnsVerificationError as exc:
        logger.warning("SES webhook rejected: %s", exc)
        return jsonify({"status": "rejected"}), 401

    # --- Verified from here on: only AWS-signed traffic reaches the handling ---
    try:
        if message_type == "SubscriptionConfirmation":
            if confirm_subscription(message):
                logger.info("SNS subscription confirmed")
            return jsonify({"status": "subscribed"}), 200

        if message_type == "Notification":
            ses_message = json.loads(message.get("Message", "{}"))
            notification_type = ses_message.get("notificationType", "").lower()
            mail = ses_message.get("mail", {})
            ses_message_id = mail.get("messageId")

            if not ses_message_id:
                return jsonify({"status": "ignored"}), 200

            service = EmailLogService()

            error_message = None
            if notification_type == "bounce":
                bounce = ses_message.get("bounce", {})
                error_message = (
                    f"Bounce type: {bounce.get('bounceType')} "
                    f"({bounce.get('bounceSubType')})"
                )
                status = "bounced"
            elif notification_type == "complaint":
                status = "complained"
            elif notification_type == "delivery":
                status = "delivered"
            else:
                status = notification_type or "unknown"

            service.update_status(
                ses_message_id=ses_message_id,
                status=status,
                error_message=error_message,
            )
            logger.info("SES %s for message %s", status, ses_message_id)

        return jsonify({"status": "ok"}), 200

    except Exception as e:
        logger.error(f"Error processing SES webhook: {e}")
        return jsonify({"status": "error"}), 200  # Return 200 to prevent SNS retries
