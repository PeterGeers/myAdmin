"""Initial-admin-user provisioning + notification emails.

Extracted verbatim from ``services/tenant_provisioning_service.py``
(code-quality-fixes-2026-12-03 task 22): the create-initial-admin step and its two
notification emails are a cohesive concern. They reach the DB and the Cognito
service through ``self`` (``self.db`` + a lazily-imported ``CognitoService``), which
the composed :class:`TenantProvisioningService` supplies — the mixin holds no state.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class TenantProvisioningAdminUserMixin:
    """Initial-admin-user creation + notification emails, composed into the service."""

    def create_initial_admin_user(
        self,
        administration: str,
        email: str,
        created_by: str,
        locale: str = "nl",
    ) -> dict[str, Any]:
        """
        Create an initial admin user for a newly provisioned tenant.

        Idempotent — skips if a Tenant_Admin role already exists for this
        email + administration pair.  Handles both brand-new Cognito users
        and users that already exist (e.g. from the promo signup flow).

        For NEW users:
          - Creates Cognito user with custom:tenants
          - Sets permanent password so status is CONFIRMED (not FORCE_CHANGE_PASSWORD)
          - Creates invitation record with temporary password
          - Inserts user_tenant_roles with Tenant_Admin
          - Sends invitation email

        For EXISTING users:
          - Adds tenant to Cognito custom:tenants
          - Inserts user_tenant_roles with Tenant_Admin
          - Sends tenant-added notification email

        Failures are logged as warnings — they never fail the overall
        provisioning operation (matches the chart-of-accounts pattern).

        Args:
            administration: Tenant identifier
            email:          Admin user email
            created_by:     Email of the user performing the action
            locale:         'nl' or 'en' — used for email language

        Returns:
            {'status': 'created'|'existing_user'|'skipped'|'failed',
             'warning': <optional str>}
        """
        email = email.strip().lower()

        try:
            # ── Idempotent guard ────────────────────────────────────
            existing_role = self.db.execute_query(
                """
                SELECT id FROM user_tenant_roles
                WHERE email = %s AND administration = %s AND role = 'Tenant_Admin'
                """,
                (email, administration),
                fetch=True,
            )
            if existing_role:
                logger.info(
                    f"Tenant_Admin role already exists for {email} "
                    f"in '{administration}' — skipping"
                )
                return {"status": "skipped"}

            # ── Service instances ───────────────────────────────────
            from services.cognito_service import CognitoService
            from services.email_template_service import EmailTemplateService
            from services.invitation_service import InvitationService
            from services.ses_email_service import SESEmailService
            from utils.frontend_url import get_frontend_url

            cognito = CognitoService()
            invitation_service = InvitationService()
            email_template = EmailTemplateService(administration=administration)
            ses = SESEmailService()
            login_url = get_frontend_url()

            # ── Check if Cognito user exists ────────────────────────
            cognito_user = cognito.get_user(email)

            if cognito_user is None:
                # ── NEW user path ───────────────────────────────────
                return self._create_new_admin_user(
                    administration,
                    email,
                    created_by,
                    locale,
                    cognito,
                    invitation_service,
                    email_template,
                    ses,
                    login_url,
                )
            else:
                # ── EXISTING user path ──────────────────────────────
                return self._add_admin_role_existing_user(
                    administration,
                    email,
                    created_by,
                    locale,
                    cognito,
                    cognito_user,
                    email_template,
                    ses,
                    login_url,
                )

        except Exception as exc:
            msg = (
                f"Failed to create initial admin user {email} "
                f"for '{administration}': {exc}"
            )
            logger.error(msg)
            return {"status": "failed", "warning": msg}

    # -------------------------------------------------------------------------
    # Initial-admin helpers
    # -------------------------------------------------------------------------

    def _create_new_admin_user(
        self,
        administration: str,
        email: str,
        created_by: str,
        locale: str,
        cognito,
        invitation_service,
        email_template,
        ses,
        login_url: str,
    ) -> dict[str, Any]:
        """Create a brand-new Cognito user and grant Tenant_Admin."""

        # 1. Create invitation record (generates temp password)
        invitation = invitation_service.create_invitation(
            administration=administration,
            email=email,
            created_by=created_by,
            template_type="user_invitation",
        )
        if not invitation.get("success"):
            return {
                "status": "failed",
                "warning": f"Invitation creation failed: {invitation.get('error')}",
            }

        temp_password = invitation["temporary_password"]

        # 2. Create Cognito user (suppresses default welcome email)
        cognito.create_user(
            email=email,
            tenant=administration,
            password=temp_password,
            suppress_email=True,
        )

        # 3. Set permanent password → moves status to CONFIRMED
        cognito.client.admin_set_user_password(
            UserPoolId=cognito.resolve_pool_id(username=email),
            Username=email,
            Password=temp_password,
            Permanent=True,
        )

        # 4. Update invitation with Cognito username
        invitation_service.create_invitation(
            administration=administration,
            email=email,
            username=email,
            created_by=created_by,
            template_type="user_invitation",
        )

        # 5. Insert user_tenant_roles row
        self.db.execute_query(
            """
            INSERT INTO user_tenant_roles (email, administration, role, created_by)
            VALUES (%s, %s, 'Tenant_Admin', %s)
            """,
            (email, administration, created_by),
            fetch=False,
            commit=True,
        )

        # 6. Send invitation email
        self._send_invitation_email(
            email,
            administration,
            temp_password,
            locale,
            email_template,
            ses,
            login_url,
            created_by,
            invitation_service,
        )

        logger.info(f"Initial admin user {email} created for '{administration}'")
        return {"status": "created"}

    def _add_admin_role_existing_user(
        self,
        administration: str,
        email: str,
        created_by: str,
        locale: str,
        cognito,
        cognito_user: dict,
        email_template,
        ses,
        login_url: str,
    ) -> dict[str, Any]:
        """Grant Tenant_Admin to an existing Cognito user."""

        # 1. Add tenant to Cognito custom:tenants
        cognito.add_tenant_to_user(email, administration)

        # 2. Insert user_tenant_roles row
        self.db.execute_query(
            """
            INSERT INTO user_tenant_roles (email, administration, role, created_by)
            VALUES (%s, %s, 'Tenant_Admin', %s)
            """,
            (email, administration, created_by),
            fetch=False,
            commit=True,
        )

        # 3. Send tenant-added notification email
        self._send_tenant_added_email(
            email,
            administration,
            cognito_user,
            locale,
            email_template,
            ses,
            login_url,
            created_by,
        )

        logger.info(
            f"Existing user {email} granted Tenant_Admin for '{administration}'"
        )
        return {"status": "existing_user"}

    def _send_invitation_email(
        self,
        email: str,
        administration: str,
        temp_password: str,
        locale: str,
        email_template,
        ses,
        login_url: str,
        created_by: str,
        invitation_service,
    ) -> None:
        """Send invitation email to a new admin user."""
        try:
            html_body = email_template.render_user_invitation(
                email=email,
                temporary_password=temp_password,
                tenant=administration,
                login_url=login_url,
                format="html",
                language=locale,
            )
            text_body = email_template.render_user_invitation(
                email=email,
                temporary_password=temp_password,
                tenant=administration,
                login_url=login_url,
                format="txt",
                language=locale,
            )
            subject = email_template.get_invitation_subject(
                administration,
                language=locale,
            )

            result = ses.send_invitation(
                to_email=email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                administration=administration,
                sent_by=created_by,
            )

            if result.get("success"):
                invitation_service.mark_invitation_sent(
                    administration=administration,
                    email=email,
                )
                logger.info(f"Invitation email sent to {email}")
            else:
                logger.warning(
                    f"SES failed to send invitation to {email}: {result.get('error')}"
                )
                invitation_service.mark_invitation_failed(
                    administration=administration,
                    email=email,
                    error_message=f"SES send failed: {result.get('error')}",
                )
        except Exception as exc:
            logger.warning(f"Failed to send invitation email to {email}: {exc}")
            invitation_service.mark_invitation_failed(
                administration=administration,
                email=email,
                error_message=f"Email send failed: {exc}",
            )

    def _send_tenant_added_email(
        self,
        email: str,
        administration: str,
        cognito_user: dict,
        locale: str,
        email_template,
        ses,
        login_url: str,
        created_by: str,
    ) -> None:
        """Send tenant-added notification to an existing user."""
        try:
            # Resolve display name from Cognito attributes
            user_name = email.split("@")[0]
            for attr in cognito_user.get("UserAttributes", []):
                if attr["Name"] == "name":
                    user_name = attr["Value"]
                    break

            html_body = email_template.render_template(
                template_name="tenant_added",
                variables={
                    "email": email,
                    "tenant": administration,
                    "name": user_name,
                    "login_url": login_url,
                },
                format="html",
                language=locale,
            )
            text_body = (
                f"Hi {user_name},\n\n"
                f"You have been added to the {administration} tenant "
                f"in myAdmin.\n\n"
                f"You can log in with your existing credentials at: "
                f"{login_url}\n\n"
                f"Regards,\nmyAdmin"
            )

            if locale == "nl":
                subject = f"U bent toegevoegd aan {administration} in myAdmin"
            else:
                subject = f"You've been added to {administration} in myAdmin"

            result = ses.send_invitation(
                to_email=email,
                subject=subject,
                html_body=html_body or text_body,
                text_body=text_body,
                administration=administration,
                sent_by=created_by,
            )

            if result.get("success"):
                logger.info(
                    f"Tenant-added notification sent to {email} for '{administration}'"
                )
            else:
                logger.warning(
                    f"Failed to send tenant-added notification to {email}: "
                    f"{result.get('error')}"
                )
        except Exception as exc:
            logger.warning(
                f"Failed to send tenant-added notification to {email}: {exc}"
            )
