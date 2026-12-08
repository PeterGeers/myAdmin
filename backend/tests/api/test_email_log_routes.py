"""
API tests for email_log_routes.py

Tests email log query endpoint and SES webhook endpoint including
auth enforcement, role-based access, and SNS message processing.

Requirements: 6.1, 6.2, 8.3
Reference: .kiro/specs/missing-py-tests/design.md
"""
import json
from unittest.mock import MagicMock, patch

# ============================================================================
# Authentication Enforcement Tests
# ============================================================================


class TestEmailLogAuthEnforcement:
    """Verify 401/403 for unauthenticated/unauthorized requests."""

    def test_get_email_logs_unauthenticated_returns_401_or_403(self, client):
        """Unauthenticated request to email logs should be rejected."""
        auth_error = {
            'statusCode': 401,
            'body': '{"error": "Unauthorized", "message": "Missing or invalid token"}'
        }
        with patch('auth.cognito_utils.extract_user_credentials',
                   return_value=(None, None, auth_error)):
            response = client.get('/api/email-log')
        assert response.status_code in (401, 403)

    def test_get_email_logs_non_admin_returns_403(self, client):
        """Non-admin user should get 403 on email log endpoint."""
        with patch('auth.cognito_utils.extract_user_credentials',
                   return_value=('user@example.com', ['User'], None)):
            response = client.get('/api/email-log')
        assert response.status_code == 403


# ============================================================================
# Email Log Query Tests
# ============================================================================


class TestGetEmailLogs:
    """Tests for GET /api/email-log."""

    @patch('routes.email_log_routes.EmailLogService')
    def test_get_email_logs_sysadmin_success(self, mock_service_class,
                                             client, mock_auth_sysadmin):
        """SysAdmin can query email logs."""
        mock_service = MagicMock()
        mock_service_class.return_value = mock_service
        mock_service.get_logs.return_value = [
            {'id': 1, 'recipient': 'user@test.com', 'status': 'delivered'}
        ]

        response = client.get(
            '/api/email-log',
            headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['success'] is True
        assert data['count'] == 1

    @patch('routes.email_log_routes.EmailLogService')
    @patch('auth.tenant_context.get_current_tenant', return_value='test-tenant')
    def test_get_email_logs_tenant_admin_success(self, mock_tenant,
                                                 mock_service_class,
                                                 client, mock_auth_sysadmin):
        """Admin can query email logs."""
        mock_service = MagicMock()
        mock_service_class.return_value = mock_service
        mock_service.get_logs.return_value = []

        response = client.get(
            '/api/email-log',
            headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['success'] is True


# ============================================================================
# SES Webhook Tests
# ============================================================================


class TestSESWebhook:
    """Tests for POST /api/webhooks/ses.

    The endpoint is public (SNS cannot send a JWT), so every request must prove it
    came from AWS SNS. Since security-assessment-2026-12-08 (task 1 / RT-1) the
    handler verifies the SNS signature via ``services.sns_message_verifier`` and
    answers **401** to anything it cannot authenticate. The signature mechanics
    themselves are covered by ``tests/unit/test_sns_message_verifier.py``; here we
    assert the *route's* contract: reject unauthenticated traffic, and preserve the
    200-on-processing-error behaviour that SNS retries depend on.
    """

    def test_ses_webhook_rejects_an_unsigned_message(self, client):
        """A legacy unsigned payload is rejected and touches no state."""
        with patch('routes.email_log_routes.EmailLogService') as mock_service_class:
            response = client.post(
                '/api/webhooks/ses',
                data=json.dumps({
                    'Type': 'Notification',
                    'Message': json.dumps({
                        'notificationType': 'Delivery',
                        'mail': {'messageId': 'test-msg-123'}
                    })
                }),
                content_type='application/json',
                headers={'x-amz-sns-message-type': 'Notification'}
            )

        assert response.status_code == 401
        assert json.loads(response.data)['status'] == 'rejected'
        mock_service_class.assert_not_called()

    def test_ses_webhook_rejects_a_foreign_signing_cert_host(self, client):
        """The real verifier refuses a SigningCertURL that is not an AWS SNS host."""
        with patch('routes.email_log_routes.EmailLogService') as mock_service_class:
            response = client.post(
                '/api/webhooks/ses',
                data=json.dumps({
                    'Type': 'Notification',
                    'MessageId': 'id-1',
                    'TopicArn': 'arn:aws:sns:eu-west-1:123456789012:ses-events',
                    'Message': '{}',
                    'Timestamp': '2026-12-08T19:14:51.000Z',
                    'SignatureVersion': '2',
                    'Signature': 'aGVsbG8=',
                    'SigningCertURL': 'https://evil.example.com/cert.pem',
                }),
                content_type='application/json',
                headers={'x-amz-sns-message-type': 'Notification'}
            )

        assert response.status_code == 401
        mock_service_class.assert_not_called()

    def test_ses_webhook_invalid_json_is_rejected(self, client):
        """An unparseable body cannot be authenticated -> 401, not 200."""
        response = client.post(
            '/api/webhooks/ses',
            data='not valid json',
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'Notification'}
        )

        assert response.status_code == 401
        assert json.loads(response.data)['status'] == 'rejected'

    @patch('routes.email_log_routes.confirm_subscription', return_value=True)
    @patch('routes.email_log_routes.verify_sns_message',
           return_value='SubscriptionConfirmation')
    def test_ses_webhook_subscription_confirmation(self, mock_verify,
                                                   mock_confirm, client):
        """A verified SubscriptionConfirmation confirms via the allow-listed fetch."""
        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({
                'Type': 'SubscriptionConfirmation',
                'SubscribeURL': 'https://sns.eu-west-1.amazonaws.com/confirm?token=abc'
            }),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'SubscriptionConfirmation'}
        )

        assert response.status_code == 200
        assert json.loads(response.data)['status'] == 'subscribed'
        mock_confirm.assert_called_once()

    @patch('routes.email_log_routes.confirm_subscription', return_value=False)
    @patch('routes.email_log_routes.verify_sns_message',
           return_value='SubscriptionConfirmation')
    def test_ses_webhook_subscription_confirmation_failure_still_returns_200(
            self, mock_verify, mock_confirm, client):
        """A failed auto-confirmation answers 200 so SNS retries the delivery."""
        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({'Type': 'SubscriptionConfirmation'}),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'SubscriptionConfirmation'}
        )

        assert response.status_code == 200
        assert json.loads(response.data)['status'] == 'subscribed'

    @patch('routes.email_log_routes.verify_sns_message',
           return_value='Notification')
    @patch('routes.email_log_routes.EmailLogService')
    def test_ses_webhook_delivery_notification(self, mock_service_class,
                                               mock_verify, client):
        """A verified delivery notification updates the email-log status."""
        mock_service = MagicMock()
        mock_service_class.return_value = mock_service

        ses_message = json.dumps({
            'notificationType': 'Delivery',
            'mail': {'messageId': 'test-msg-123'}
        })

        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({
                'Type': 'Notification',
                'Message': ses_message
            }),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'Notification'}
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['status'] == 'ok'
        mock_service.update_status.assert_called_once()

    @patch('routes.email_log_routes.verify_sns_message',
           return_value='Notification')
    def test_ses_webhook_notification_without_message_id_is_ignored(
            self, mock_verify, client):
        """A verified notification with no SES message id is ignored."""
        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({
                'Type': 'Notification',
                'Message': json.dumps({'notificationType': 'Delivery', 'mail': {}})
            }),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'Notification'}
        )

        assert response.status_code == 200
        assert json.loads(response.data)['status'] == 'ignored'

    @patch('routes.email_log_routes.verify_sns_message',
           return_value='Notification')
    @patch('routes.email_log_routes.EmailLogService')
    def test_ses_webhook_processing_error_returns_200(self, mock_service_class,
                                                      mock_verify, client):
        """A *verified* message whose processing fails still answers 200 (no SNS retries)."""
        mock_service = MagicMock()
        mock_service.update_status.side_effect = RuntimeError('db down')
        mock_service_class.return_value = mock_service

        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({
                'Type': 'Notification',
                'Message': json.dumps({
                    'notificationType': 'Delivery',
                    'mail': {'messageId': 'test-msg-789'}
                })
            }),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'Notification'}
        )

        # Returns 200 to prevent SNS retries
        assert response.status_code == 200
        assert json.loads(response.data)['status'] == 'error'

    @patch('routes.email_log_routes.verify_sns_message',
           return_value='Notification')
    @patch('routes.email_log_routes.EmailLogService')
    def test_ses_webhook_bounce_notification(self, mock_service_class,
                                             mock_verify, client):
        """A verified bounce notification records the bounce type."""
        mock_service = MagicMock()
        mock_service_class.return_value = mock_service

        ses_message = json.dumps({
            'notificationType': 'Bounce',
            'mail': {'messageId': 'test-msg-456'},
            'bounce': {'bounceType': 'Permanent', 'bounceSubType': 'General'}
        })

        response = client.post(
            '/api/webhooks/ses',
            data=json.dumps({
                'Type': 'Notification',
                'Message': ses_message
            }),
            content_type='application/json',
            headers={'x-amz-sns-message-type': 'Notification'}
        )

        assert response.status_code == 200
        mock_service.update_status.assert_called_once_with(
            ses_message_id='test-msg-456',
            status='bounced',
            error_message='Bounce type: Permanent (General)'
        )
