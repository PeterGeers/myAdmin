"""Unit tests for ``services.sns_message_verifier``.

These exercise the module with **real cryptography**: a throwaway RSA key and a
self-signed certificate stand in for AWS's SNS signing certificate, so the
signature path is genuinely verified rather than mocked. Only the transport
(``_fetch``) is patched — it is the one thing a unit test must not do for real.

Covers security-assessment-2026-12-08 task 1 (RT-1): signature verification
(v1 = SHA1, v2 = SHA256), canonical-string field ordering (incl. ``Subject``),
the AWS-host allowlist for ``SigningCertURL`` / ``SubscribeURL``, the optional
``SES_SNS_TOPIC_ARN`` topic check, header/body type confusion, certificate
caching, and the no-redirect fetch policy.
"""

from __future__ import annotations

import base64
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from services.sns_message_verifier import (
    SnsVerificationError,
    _BlockRedirects,
    _canonical_string,
    certificate_cache_clear,
    confirm_subscription,
    verify_sns_message,
)

CERT_URL = "https://sns.eu-west-1.amazonaws.com/SimpleNotificationService-test.pem"
SUBSCRIBE_URL = (
    "https://sns.eu-west-1.amazonaws.com/?Action=ConfirmSubscription"
    "&TopicArn=arn%3Aaws%3Asns%3Aeu-west-1%3A123456789012%3Ases-events"
)
TOPIC_ARN = "arn:aws:sns:eu-west-1:123456789012:ses-events"


@pytest.fixture(scope="module")
def signing_key() -> rsa.RSAPrivateKey:
    """A throwaway 2048-bit RSA key standing in for AWS's SNS signing key."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def signing_cert_pem(signing_key) -> bytes:
    """A self-signed certificate for ``signing_key``, PEM encoded."""
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(signing_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(signing_key, hashes.SHA256())
    )
    return certificate.public_bytes(serialization.Encoding.PEM)


@pytest.fixture(autouse=True)
def _clean_verifier_state(monkeypatch):
    """Reset the cert cache + topic warning, and never inherit a real topic ARN."""
    import services.sns_message_verifier as verifier

    monkeypatch.delenv("SES_SNS_TOPIC_ARN", raising=False)
    monkeypatch.setattr(verifier, "_topic_warning_logged", False)
    certificate_cache_clear()
    yield
    certificate_cache_clear()


@pytest.fixture
def serve_cert(monkeypatch, signing_cert_pem):
    """Patch the transport so the cert URL returns the throwaway certificate."""
    from unittest.mock import MagicMock

    fetch = MagicMock(return_value=signing_cert_pem)
    monkeypatch.setattr("services.sns_message_verifier._fetch", fetch)
    return fetch


def _canonical(fields: list[tuple[str, object]]) -> str:
    """Build the canonical string independently of the production code.

    Written from the AWS field ordering rather than by calling the module, so a
    bug in ``_canonical_string`` cannot make these tests pass by construction.
    """
    parts: list[str] = []
    for name, value in fields:
        parts.append(name)
        parts.append(str(value))
    return "\n".join(parts)


def _sign(canonical: str, key: rsa.RSAPrivateKey, version: str) -> str:
    digest = hashes.SHA1() if version == "1" else hashes.SHA256()
    signature = key.sign(canonical.encode("utf-8"), padding.PKCS1v15(), digest)
    return base64.b64encode(signature).decode("ascii")


def _notification(key: rsa.RSAPrivateKey, version: str = "2", subject: str | None = None) -> dict:
    """Build a Notification message whose signature really verifies."""
    message = {
        "Type": "Notification",
        "MessageId": "8f2c0f0e-0000-4000-8000-000000000001",
        "TopicArn": TOPIC_ARN,
        "Message": '{"notificationType":"Delivery","mail":{"messageId":"abc"}}',
        "Timestamp": "2026-12-08T19:14:51.000Z",
        "SignatureVersion": version,
        "SigningCertURL": CERT_URL,
    }
    fields: list[tuple[str, object]] = [
        ("Message", message["Message"]),
        ("MessageId", message["MessageId"]),
    ]
    if subject is not None:
        message["Subject"] = subject
        fields.append(("Subject", subject))
    fields.extend(
        [
            ("Timestamp", message["Timestamp"]),
            ("TopicArn", message["TopicArn"]),
            ("Type", message["Type"]),
        ]
    )
    message["Signature"] = _sign(_canonical(fields), key, version)
    return message


def _subscription_confirmation(key: rsa.RSAPrivateKey, version: str = "1") -> dict:
    """Build a SubscriptionConfirmation message whose signature really verifies."""
    message = {
        "Type": "SubscriptionConfirmation",
        "MessageId": "8f2c0f0e-0000-4000-8000-000000000002",
        "TopicArn": TOPIC_ARN,
        "Message": "You have chosen to subscribe to the topic.",
        "SubscribeURL": SUBSCRIBE_URL,
        "Timestamp": "2026-12-08T19:14:51.000Z",
        "SignatureVersion": version,
        "SigningCertURL": CERT_URL,
    }
    fields = [
        ("Message", message["Message"]),
        ("MessageId", message["MessageId"]),
        ("SubscribeURL", message["SubscribeURL"]),
        ("Timestamp", message["Timestamp"]),
        ("TopicArn", message["TopicArn"]),
        ("Type", message["Type"]),
    ]
    message["Signature"] = _sign(_canonical(fields), key, version)
    return message


# ============================================================================
# Happy paths — the signature really is verified
# ============================================================================


def test_verify_accepts_signed_notification_version_2(signing_key, serve_cert):
    """A correctly signed v2 (SHA256) Notification is accepted."""
    message = _notification(signing_key, version="2")

    assert verify_sns_message(message, header_message_type="Notification") == "Notification"


def test_verify_accepts_signed_notification_version_1(signing_key, serve_cert):
    """A correctly signed v1 (SHA1) Notification is accepted."""
    message = _notification(signing_key, version="1")

    assert verify_sns_message(message) == "Notification"


def test_verify_accepts_subscription_confirmation_with_subscribe_url(
    signing_key, serve_cert
):
    """A signed SubscriptionConfirmation (SubscribeURL in the canonical) is accepted."""
    message = _subscription_confirmation(signing_key)

    assert verify_sns_message(
        message, header_message_type="SubscriptionConfirmation"
    ) == "SubscriptionConfirmation"


def test_verify_includes_subject_in_the_canonical_string(signing_key, serve_cert):
    """A subject-bearing Notification verifies — Subject is part of what was signed."""
    message = _notification(signing_key, subject="SES delivery")

    assert message["Subject"] == "SES delivery"
    assert verify_sns_message(message) == "Notification"


def test_verify_uses_the_body_type_when_the_header_is_absent(signing_key, serve_cert):
    """The header is optional; the body's Type drives verification."""
    message = _notification(signing_key)

    assert verify_sns_message(message, header_message_type=None) == "Notification"


# ============================================================================
# Signature failures
# ============================================================================


def test_verify_rejects_a_tampered_message_body(signing_key, serve_cert):
    """Changing the Message after signing invalidates the signature."""
    message = _notification(signing_key)
    message["Message"] = message["Message"].replace("Delivery", "Complaint")

    with pytest.raises(SnsVerificationError, match="signature verification failed"):
        verify_sns_message(message)


def test_verify_rejects_a_missing_signature(signing_key, serve_cert):
    """A message without a Signature field is rejected."""
    message = _notification(signing_key)
    del message["Signature"]

    with pytest.raises(SnsVerificationError, match="Signature is missing"):
        verify_sns_message(message)


def test_verify_rejects_a_signature_that_is_not_base64(signing_key, serve_cert):
    """A non-base64 Signature is rejected before any crypto work."""
    message = _notification(signing_key)
    message["Signature"] = "not base64 !!!"

    with pytest.raises(SnsVerificationError, match="not valid base64"):
        verify_sns_message(message)


def test_verify_rejects_an_unsupported_signature_version(signing_key, serve_cert):
    """SignatureVersion 3 does not exist — reject rather than guess a digest."""
    message = _notification(signing_key)
    message["SignatureVersion"] = "3"

    with pytest.raises(SnsVerificationError, match="unsupported SNS SignatureVersion"):
        verify_sns_message(message)


@pytest.mark.parametrize("version", ["", None])
def test_verify_rejects_a_missing_signature_version(signing_key, serve_cert, version):
    """An absent/blank SignatureVersion is rejected."""
    message = _notification(signing_key)
    message["SignatureVersion"] = version

    with pytest.raises(SnsVerificationError, match="SignatureVersion is missing"):
        verify_sns_message(message)


# ============================================================================
# AWS-host allowlist — this is what stops the cert fetch becoming an SSRF
# ============================================================================


@pytest.mark.parametrize(
    "cert_url",
    [
        "https://evil.example.com/cert.pem",
        "https://sns.eu-west-1.amazonaws.com.evil.example.com/cert.pem",
        "https://attacker@sns.eu-west-1.amazonaws.com/cert.pem",
        "https://sns.eu-west-1.amazonaws.com:8443/cert.pem",
    ],
)
def test_verify_rejects_a_non_aws_signing_cert_url(signing_key, serve_cert, cert_url):
    """Anything that is not an https AWS SNS host/port is refused before fetching."""
    message = _notification(signing_key)
    message["SigningCertURL"] = cert_url

    with pytest.raises(SnsVerificationError, match="SigningCertURL"):
        verify_sns_message(message)
    serve_cert.assert_not_called()


def test_verify_rejects_an_http_signing_cert_url(signing_key, serve_cert):
    """A plain-http certificate URL is refused — AWS only serves these over TLS."""
    message = _notification(signing_key)
    message["SigningCertURL"] = CERT_URL.replace("https://", "http://")

    with pytest.raises(SnsVerificationError, match="SigningCertURL must use https"):
        verify_sns_message(message)


def test_verify_rejects_a_file_scheme_signing_cert_url(signing_key, serve_cert):
    """``file://`` must never reach the transport."""
    message = _notification(signing_key)
    message["SigningCertURL"] = "file:///etc/passwd"

    with pytest.raises(SnsVerificationError, match="SigningCertURL must use https"):
        verify_sns_message(message)
    serve_cert.assert_not_called()


@pytest.mark.parametrize(
    "subscribe_url",
    [
        "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
        "http://localhost:5000/api/email-log",
        "https://internal-db.corp.local/confirm",
        "file:///etc/passwd",
    ],
)
def test_verify_rejects_a_non_aws_subscribe_url(signing_key, serve_cert, subscribe_url):
    """A confirmation whose SubscribeURL is not an AWS SNS endpoint is refused."""
    message = _subscription_confirmation(signing_key)
    message["SubscribeURL"] = subscribe_url

    with pytest.raises(SnsVerificationError, match="SubscribeURL"):
        verify_sns_message(message)


# ============================================================================
# Topic authorisation (SES_SNS_TOPIC_ARN)
# ============================================================================


def test_verify_rejects_a_foreign_topic_when_configured(
    signing_key, serve_cert, monkeypatch
):
    """With SES_SNS_TOPIC_ARN set, a validly signed message from another topic is refused."""
    monkeypatch.setenv("SES_SNS_TOPIC_ARN", TOPIC_ARN)
    message = _notification(signing_key)
    message["TopicArn"] = "arn:aws:sns:eu-west-1:123456789012:some-other-topic"

    with pytest.raises(SnsVerificationError, match="TopicArn is not the configured topic"):
        verify_sns_message(message)


def test_verify_accepts_the_configured_topic(signing_key, serve_cert, monkeypatch):
    """With SES_SNS_TOPIC_ARN set to the signed topic, the message is accepted."""
    monkeypatch.setenv("SES_SNS_TOPIC_ARN", TOPIC_ARN)

    assert verify_sns_message(_notification(signing_key)) == "Notification"


def test_verify_warns_once_when_the_topic_is_not_configured(
    signing_key, serve_cert, caplog
):
    """An unset topic ARN is accepted (signature still enforced) but logged once."""
    with caplog.at_level("WARNING"):
        verify_sns_message(_notification(signing_key))
        verify_sns_message(_notification(signing_key))

    warnings = [r for r in caplog.records if "SES_SNS_TOPIC_ARN is not set" in r.message]
    assert len(warnings) == 1


# ============================================================================
# Type confusion / body shape
# ============================================================================


def test_verify_rejects_a_header_body_type_mismatch(signing_key, serve_cert):
    """Header says Notification, body says SubscriptionConfirmation — refused."""
    message = _subscription_confirmation(signing_key)

    with pytest.raises(SnsVerificationError, match="does not match the body"):
        verify_sns_message(message, header_message_type="Notification")


def test_verify_rejects_an_unknown_message_type(signing_key, serve_cert):
    """A type outside the SNS vocabulary is refused."""
    message = _notification(signing_key)
    message["Type"] = "MadeUpType"

    with pytest.raises(SnsVerificationError, match="unknown SNS message type"):
        verify_sns_message(message)


def test_verify_rejects_a_missing_message_type(signing_key, serve_cert):
    """No type anywhere on the request is refused."""
    message = _notification(signing_key)
    del message["Type"]

    with pytest.raises(SnsVerificationError, match="type is missing"):
        verify_sns_message(message)


@pytest.mark.parametrize("body", ["[]", '"a string"', "null", "123"])
def test_verify_rejects_a_non_object_body(body, serve_cert):
    """A JSON body that is not an object is refused."""
    import json

    with pytest.raises(SnsVerificationError, match="not a JSON object"):
        verify_sns_message(json.loads(body))


# ============================================================================
# Canonical string, caching and the transport policy
# ============================================================================


def test_canonical_string_notification_field_order():
    """Notification signs Message, MessageId[, Subject], Timestamp, TopicArn, Type."""
    message = {
        "Type": "Notification",
        "Message": "m",
        "MessageId": "id",
        "Subject": "s",
        "Timestamp": "t",
        "TopicArn": "arn",
        "SubscribeURL": "https://ignored.example.com",
    }

    assert _canonical_string(message, "Notification") == (
        "Message\nm\nMessageId\nid\nSubject\ns\nTimestamp\nt\nTopicArn\narn\nType\nNotification"
    )


def test_canonical_string_omits_absent_subject():
    """An absent Subject is omitted entirely, not rendered as an empty value."""
    message = {
        "Type": "Notification",
        "Message": "m",
        "MessageId": "id",
        "Timestamp": "t",
        "TopicArn": "arn",
    }

    assert "Subject" not in _canonical_string(message, "Notification")


def test_canonical_string_subscription_uses_subscribe_url():
    """Confirmation types sign SubscribeURL where a Notification would sign Subject."""
    message = {
        "Type": "SubscriptionConfirmation",
        "Message": "m",
        "MessageId": "id",
        "SubscribeURL": "https://sns.eu-west-1.amazonaws.com/x",
        "Timestamp": "t",
        "TopicArn": "arn",
    }

    canonical = _canonical_string(message, "SubscriptionConfirmation")

    assert canonical == (
        "Message\nm\nMessageId\nid\nSubscribeURL\nhttps://sns.eu-west-1.amazonaws.com/x"
        "\nTimestamp\nt\nTopicArn\narn\nType\nSubscriptionConfirmation"
    )


def test_canonical_string_requires_every_signed_field():
    """A message missing a signed field cannot be verified — raise, don't guess."""
    with pytest.raises(SnsVerificationError, match="missing the Timestamp field"):
        _canonical_string({"Type": "Notification", "Message": "m", "MessageId": "id"}, "Notification")


def test_certificate_is_fetched_once_and_cached(signing_key, serve_cert):
    """Two messages signed by the same cert URL cause exactly one certificate fetch."""
    verify_sns_message(_notification(signing_key))
    verify_sns_message(_notification(signing_key))

    assert serve_cert.call_count == 1


def test_invalid_pem_is_rejected(monkeypatch):
    """A body that is not a PEM certificate is refused."""
    from unittest.mock import MagicMock

    monkeypatch.setattr(
        "services.sns_message_verifier._fetch", MagicMock(return_value=b"not a certificate")
    )

    with pytest.raises(SnsVerificationError, match="not a valid PEM certificate"):
        verify_sns_message(_notification_for_key_only())


def _notification_for_key_only() -> dict:
    """A message whose signature checks are reachable without a real key."""
    return {
        "Type": "Notification",
        "MessageId": "id",
        "TopicArn": TOPIC_ARN,
        "Message": "m",
        "Timestamp": "t",
        "SignatureVersion": "2",
        "SigningCertURL": CERT_URL,
        "Signature": base64.b64encode(b"signature").decode("ascii"),
    }


def test_redirect_handler_refuses_to_follow():
    """The fetch policy must not follow redirects (post-allowlist SSRF guard)."""
    assert _BlockRedirects().redirect_request(None, None, 302, "Found", {}, "http://x") is None


# ============================================================================
# confirm_subscription — the allowlisted fetch, and nothing else
# ============================================================================


def test_confirm_subscription_fetches_an_allowlisted_url(serve_cert):
    """A valid SNS SubscribeURL is fetched exactly once."""
    assert confirm_subscription(_subscription_confirmation_for_fetch()) is True
    serve_cert.assert_called_once_with(SUBSCRIBE_URL)


def _subscription_confirmation_for_fetch() -> dict:
    return {"Type": "SubscriptionConfirmation", "SubscribeURL": SUBSCRIBE_URL}


@pytest.mark.parametrize(
    "subscribe_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://internal-db.corp.local/confirm",
        "file:///etc/passwd",
        "",
        None,
    ],
)
def test_confirm_subscription_never_fetches_a_foreign_url(serve_cert, subscribe_url):
    """A foreign SubscribeURL is never fetched; the failure is logged and reported."""
    assert confirm_subscription({"SubscribeURL": subscribe_url}) is False
    serve_cert.assert_not_called()


def test_confirm_subscription_reports_a_transport_failure(monkeypatch):
    """A failing confirmation fetch returns False instead of raising."""
    from unittest.mock import MagicMock

    monkeypatch.setattr(
        "services.sns_message_verifier._fetch",
        MagicMock(side_effect=SnsVerificationError("could not fetch")),
    )

    assert confirm_subscription(_subscription_confirmation_for_fetch()) is False