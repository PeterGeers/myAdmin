"""Verification of inbound AWS SNS messages for the public SES webhook.

The Flask plane exposes one **unauthenticated** endpoint that AWS can reach —
``POST /api/webhooks/ses`` (SNS cannot send a JWT). Its authenticity therefore
has to be established from the request itself, and this module is the single
place that does it:

* **Signature** — the SNS ``Signature`` over the canonical string is verified
  against the public key of the certificate at ``SigningCertURL``
  (``SignatureVersion`` 1 = SHA1withRSA, 2 = SHA256withRSA).
* **Certificate origin** — ``SigningCertURL`` must be an ``https`` URL on an AWS
  SNS host (``sns.<region>.amazonaws.com`` / ``sns.amazonaws.com``). This is the
  check that keeps "fetch the signing certificate" from becoming an SSRF
  primitive of its own.
* **Subscription origin** — a ``SubscribeURL`` is only ever fetched after the
  same host allowlist, and redirects are refused, so an attacker-supplied URL
  cannot walk the request into the internal network.
* **Topic** — when ``SES_SNS_TOPIC_ARN`` is configured, a message whose
  ``TopicArn`` differs is rejected. A valid signature already proves the message
  came from AWS SNS; the topic check proves it came from **our** topic (another
  topic in the same account could otherwise report forged delivery events).
  Unset is tolerated — see :func:`_expected_topic_arn`.

Failure posture: :class:`SnsVerificationError` is raised and the route answers
**401**. Exception messages are caller-safe, carry no payload (the body may
contain recipients), and are logged server-side only.

Reference: ``.kiro/specs/Common/Security/security-assessment-2026-12-08``
(task 1, RT-1); AWS SNS "Verifying the signatures of Amazon SNS messages".
"""

from __future__ import annotations

import base64
import binascii
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

logger = logging.getLogger(__name__)

#: Env var carrying the topic ARN this endpoint accepts. Optional — see below.
TOPIC_ARN_ENV = "SES_SNS_TOPIC_ARN"

#: Hosts AWS publishes SNS signing certificates from. Anything else is refused.
_SNS_HOST_RE = re.compile(r"^sns\.[a-z0-9-]+\.amazonaws\.com$")
_SNS_GLOBAL_HOST = "sns.amazonaws.com"

_FETCH_TIMEOUT_SECONDS = 5.0

#: Certificates are immutable per URL, so a small process-level cache is safe.
_CERT_CACHE: dict[str, x509.Certificate] = {}
_CERT_CACHE_MAX = 8

_CONFIRMATION_TYPES = frozenset({"SubscriptionConfirmation", "UnsubscribeConfirmation"})
_NOTIFICATION_TYPE = "Notification"

_topic_warning_logged = False


class SnsVerificationError(Exception):
    """Raised when an inbound SNS message cannot be trusted.

    The message text is safe to log and to surface as a rejection reason: it
    never contains the request body, only which check failed.
    """


class _BlockRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects outright.

    ``urlopen`` follows redirects by default, which would let a URL that passed
    the host allowlist bounce the server to an arbitrary destination afterwards.
    Returning ``None`` makes urllib raise instead of following.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_BlockRedirects)


def _fetch(url: str) -> bytes:
    """Fetch ``url`` with a timeout and no redirects.

    Raises:
        SnsVerificationError: on any transport error.
    """
    try:
        with _OPENER.open(url, timeout=_FETCH_TIMEOUT_SECONDS) as response:
            return response.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise SnsVerificationError(f"could not fetch {url}") from exc


def _validate_aws_url(url: Any, *, kind: str) -> str:
    """Return ``url`` if it is an AWS SNS https URL, else raise.

    Args:
        url: The candidate URL — any type, it comes straight from the request body.
        kind: Label for the rejection message (audit trail).

    Raises:
        SnsVerificationError: on a malformed URL, a non-https scheme, a host that
            is not an AWS SNS endpoint, embedded credentials, or a non-443 port.
    """
    if not isinstance(url, str) or not url:
        raise SnsVerificationError(f"{kind} is missing")
    try:
        parsed = urllib.parse.urlparse(url)
        port = parsed.port
    except ValueError as exc:  # malformed authority, e.g. a bad port
        raise SnsVerificationError(f"{kind} is malformed") from exc

    if parsed.scheme != "https":
        raise SnsVerificationError(f"{kind} must use https")
    host = (parsed.hostname or "").lower()
    if not (_SNS_HOST_RE.match(host) or host == _SNS_GLOBAL_HOST):
        raise SnsVerificationError(f"{kind} host is not an AWS SNS endpoint")
    if parsed.username or parsed.password or port not in (None, 443):
        raise SnsVerificationError(f"{kind} carries credentials or a non-standard port")
    return url


def _load_certificate(cert_url: str) -> x509.Certificate:
    """Return the (cached) SNS signing certificate for an already-validated URL."""
    cached = _CERT_CACHE.get(cert_url)
    if cached is not None:
        return cached

    pem = _fetch(cert_url)
    try:
        certificate = x509.load_pem_x509_certificate(pem)
    except ValueError as exc:
        raise SnsVerificationError(
            "SNS signing certificate is not a valid PEM certificate"
        ) from exc

    if len(_CERT_CACHE) >= _CERT_CACHE_MAX:
        _CERT_CACHE.clear()
    _CERT_CACHE[cert_url] = certificate
    return certificate


def _hash_algorithm(version: str) -> hashes.HashAlgorithm:
    """Map an SNS ``SignatureVersion`` to its digest (1 = SHA1, 2 = SHA256)."""
    if version == "1":
        return hashes.SHA1()
    if version == "2":
        return hashes.SHA256()
    raise SnsVerificationError("unsupported SNS SignatureVersion")


def _canonical_string(message: Mapping[str, Any], message_type: str) -> str:
    """Build the canonical string SNS signed, following the AWS field ordering.

    ``Notification`` signs ``Message, MessageId[, Subject], Timestamp, TopicArn,
    Type``; the confirmation types sign ``Message, MessageId, SubscribeURL,
    Timestamp, TopicArn, Type``. Each field is rendered ``name`` + newline +
    ``value``.
    """
    fields: list[str] = ["Message", "MessageId"]
    if message_type == _NOTIFICATION_TYPE:
        if "Subject" in message:
            fields.append("Subject")
    else:
        fields.append("SubscribeURL")
    fields.extend(["Timestamp", "TopicArn", "Type"])

    parts: list[str] = []
    for field in fields:
        value = message.get(field)
        if value is None:
            raise SnsVerificationError(f"SNS message is missing the {field} field")
        parts.append(field)
        parts.append(str(value))
    return "\n".join(parts)


def _expected_topic_arn() -> str | None:
    """Return the topic ARN this endpoint accepts, or ``None`` when unconfigured.

    An unset ``SES_SNS_TOPIC_ARN`` is **not** treated as "any topic is fine"
    silently: the signature check still applies, and a one-time warning is logged
    so the gap is visible in operations instead of being discovered in an
    incident. Failing closed from the first deploy would instead risk silently
    dropping every genuine SES event in an environment that never set it, which
    is the more damaging operational failure here.
    """
    global _topic_warning_logged

    configured = (os.getenv(TOPIC_ARN_ENV) or "").strip()
    if configured:
        return configured
    if not _topic_warning_logged:
        logger.warning(
            "%s is not set — inbound SNS messages are accepted from any topic once "
            "their signature verifies. Set it to reject foreign topics.",
            TOPIC_ARN_ENV,
        )
        _topic_warning_logged = True
    return None


def _resolve_message_type(message: Mapping[str, Any], header_type: str | None) -> str:
    """Return the message type, refusing a header/body disagreement.

    Routing on the header while signing the body type is a classic confusion bug,
    so a mismatch is rejected rather than resolved in either direction.
    """
    body_type = message.get("Type")
    if body_type is not None and not isinstance(body_type, str):
        raise SnsVerificationError("SNS message Type is not a string")
    if header_type and body_type and header_type != body_type:
        raise SnsVerificationError("SNS message type header does not match the body")

    message_type = body_type or header_type
    if not message_type:
        raise SnsVerificationError("SNS message type is missing")
    if message_type != _NOTIFICATION_TYPE and message_type not in _CONFIRMATION_TYPES:
        raise SnsVerificationError("unknown SNS message type")
    return message_type


def verify_sns_message(
    message: object,
    *,
    header_message_type: str | None = None,
) -> str:
    """Verify an inbound SNS message and return its authenticated type.

    Args:
        message: The parsed JSON body of the SNS POST.
        header_message_type: The ``x-amz-sns-message-type`` header, if present.

    Returns:
        The verified message type (``Notification`` /
        ``SubscriptionConfirmation`` / ``UnsubscribeConfirmation``).

    Raises:
        SnsVerificationError: if any authenticity check fails.
    """
    if not isinstance(message, Mapping):
        raise SnsVerificationError("SNS message body is not a JSON object")

    message_type = _resolve_message_type(message, header_message_type)

    signature = message.get("Signature")
    cert_url = message.get("SigningCertURL")
    version = message.get("SignatureVersion")
    if not isinstance(signature, str) or not signature:
        raise SnsVerificationError("SNS message Signature is missing")
    if not isinstance(version, str) or not version:
        raise SnsVerificationError("SNS message SignatureVersion is missing")

    _validate_aws_url(cert_url, kind="SigningCertURL")
    if message_type in _CONFIRMATION_TYPES:
        _validate_aws_url(message.get("SubscribeURL"), kind="SubscribeURL")

    expected_topic = _expected_topic_arn()
    if expected_topic and message.get("TopicArn") != expected_topic:
        raise SnsVerificationError("SNS TopicArn is not the configured topic")

    canonical = _canonical_string(message, message_type)
    certificate = _load_certificate(str(cert_url))

    try:
        signature_bytes = base64.b64decode(signature, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SnsVerificationError("SNS Signature is not valid base64") from exc

    try:
        certificate.public_key().verify(
            signature_bytes,
            canonical.encode("utf-8"),
            padding.PKCS1v15(),
            _hash_algorithm(version),
        )
    except InvalidSignature as exc:
        raise SnsVerificationError("SNS signature verification failed") from exc

    return message_type


def confirm_subscription(message: Mapping[str, Any]) -> bool:
    """Fetch an allow-listed ``SubscribeURL`` to confirm the SNS subscription.

    Assumes :func:`verify_sns_message` already passed for this message; the URL is
    re-validated here anyway so the function is safe standing on its own.

    Returns:
        ``True`` when the confirmation request succeeded, ``False`` otherwise. A
        failed auto-confirmation is logged and retried by SNS — it must not fail
        the HTTP response.
    """
    try:
        url = _validate_aws_url(message.get("SubscribeURL"), kind="SubscribeURL")
        _fetch(url)
    except SnsVerificationError as exc:
        logger.warning("SNS subscription confirmation not completed: %s", exc)
        return False
    return True


def certificate_cache_clear() -> None:
    """Drop the cached signing certificates (tests / key-rotation drills)."""
    _CERT_CACHE.clear()


__all__ = [
    "TOPIC_ARN_ENV",
    "SnsVerificationError",
    "certificate_cache_clear",
    "confirm_subscription",
    "verify_sns_message",
]
