"""
Tenant Provisioning Service

Shared logic for creating a new tenant, used by both:
- SysAdmin UI (sysadmin_tenants.py)
- Provisioning script (scripts/provision_tenant.py)
- SysAdmin provisioning API (sysadmin_provisioning.py)

Handles:
1. Insert tenant record (idempotent)
2. Insert tenant modules (idempotent — skips existing, inserts missing)
3. Load chart of accounts from JSON template (idempotent — skips if rows exist)
4. Create initial admin user (idempotent — skips if user_tenant_roles row exists)

Returns a results dict with created/skipped status per step so callers
can report exactly what happened.
"""

import json
import logging
import os
from pathlib import Path

from services.parameter_service import ParameterService
from services.tenant_provisioning_admin_user import TenantProvisioningAdminUserMixin

logger = logging.getLogger(__name__)

# Path to chart of accounts JSON templates
_TEMPLATE_DIR = Path(__file__).parent.parent / "templates" / "chart_of_accounts"


class TenantProvisioningService(TenantProvisioningAdminUserMixin):
    """Shared tenant provisioning logic."""

    def __init__(self, db_manager):
        self.db = db_manager

    def create_and_provision_tenant(
        self,
        administration: str,
        display_name: str,
        contact_email: str,
        modules: list,
        created_by: str,
        locale: str = "nl",
        phone_number: str | None = None,
        street: str | None = None,
        city: str | None = None,
        zipcode: str | None = None,
        country: str = "Netherlands",
        initial_admin_email: str | None = None,
    ) -> dict:
        """
        Create and provision a new tenant.

        Idempotent — safe to rerun if a previous attempt partially completed.
        Each step checks before acting and skips if already done.

        Args:
            administration: Unique tenant identifier (PascalCase, alphanumeric)
            display_name:   Human-readable tenant name
            contact_email:  Primary contact email
            modules:        List of module names (e.g. ['FIN', 'STR', 'TENADMIN'])
            created_by:     Email of the user performing the action
            locale:         'nl' or 'en' — determines chart of accounts language
            phone_number:   Optional contact phone
            street:         Optional street address
            city:           Optional city
            zipcode:        Optional zipcode
            country:        Country (default: Netherlands)
            initial_admin_email: Optional email for the initial Tenant_Admin user.
                                 When provided, creates the admin user after
                                 infrastructure provisioning.  When None or empty,
                                 the admin-user step is skipped entirely.

        Returns:
            {
                'tenant':  'created' | 'skipped',
                'modules': [{'name': 'FIN', 'status': 'created' | 'skipped'}, ...],
                'chart':   'created' | 'skipped' | 'failed',
                'chart_rows': int,
                'warnings': [],
                'initial_admin': {              # only present when initial_admin_email provided
                    'status': 'created' | 'existing_user' | 'skipped' | 'failed',
                    'warning': optional str
                }
            }
        """
        results = {
            "tenant": None,
            "modules": [],
            "chart": None,
            "chart_rows": 0,
            "warnings": [],
        }

        # Ensure TENADMIN is always included
        if "TENADMIN" not in modules:
            modules = list(modules) + ["TENADMIN"]

        # Step 1: Insert tenant record
        results["tenant"] = self._insert_tenant(
            administration,
            display_name,
            contact_email,
            created_by,
            phone_number,
            street,
            city,
            zipcode,
            country,
        )

        # Step 2: Insert modules
        results["modules"] = self._insert_modules(administration, modules)

        # Step 2b: Seed module parameters
        param_service = ParameterService(self.db)
        params_seeded = 0
        for module in modules:
            params_seeded += param_service.seed_module_params(administration, module)

        # Seed storage params (only when S3_SHARED_BUCKET is configured)
        s3_bucket = os.getenv("S3_SHARED_BUCKET")
        if s3_bucket:
            param_service.set_param(
                "tenant",
                administration,
                "storage",
                "invoice_provider",
                "s3_shared",
                value_type="string",
                created_by="provisioning",
            )
            param_service.set_param(
                "tenant",
                administration,
                "storage",
                "s3_shared_bucket",
                s3_bucket,
                value_type="string",
                created_by="provisioning",
            )
            params_seeded += 2
        results["params_seeded"] = params_seeded

        # Step 2c: Initiate SES email verification (non-blocking)
        try:
            from services.email_verification_service import EmailVerificationService

            verification_service = EmailVerificationService(db_manager=self.db)
            verification_result = verification_service.initiate_verification(
                administration=administration, email=contact_email
            )
            results["email_verification"] = verification_result
            if verification_result.get("success"):
                logger.info(
                    f"Email verification initiated for '{contact_email}' "
                    f"(tenant: {administration})"
                )
            else:
                logger.warning(
                    f"Email verification initiation returned non-success for "
                    f"'{contact_email}' (tenant: {administration}): "
                    f"{verification_result.get('error')}"
                )
        except Exception:
            logger.warning(
                "Email verification initiation failed for '%s' "
                "(tenant: %s) — provisioning continues",
                contact_email,
                administration,
                exc_info=True,
            )
            results["email_verification"] = {
                "success": False,
                "status": "failed",
                "error": "Email verification could not be initiated.",
            }

        # Step 3: Load chart of accounts from JSON template
        chart_result = self._load_chart_of_accounts(
            administration, locale, results["warnings"]
        )
        results["chart"] = chart_result["status"]
        results["chart_rows"] = chart_result["rows"]

        # Step 4: Create initial admin user (optional)
        if initial_admin_email and initial_admin_email.strip():
            try:
                admin_result = self.create_initial_admin_user(
                    administration=administration,
                    email=initial_admin_email.strip(),
                    created_by=created_by,
                    locale=locale,
                )
                results["initial_admin"] = admin_result
            except Exception as e:
                logger.warning(
                    f"Initial admin user creation failed for '{administration}': {e}"
                )
                results["initial_admin"] = {
                    "status": "failed",
                    "warning": str(e),
                }
                results["warnings"].append(f"Initial admin user creation failed: {e}")

        admin_status = (
            f", initial_admin={results['initial_admin']['status']}"
            if "initial_admin" in results
            else ""
        )
        logger.info(
            f"Provisioning complete for '{administration}': "
            f"tenant={results['tenant']}, "
            f"chart={results['chart']} ({results['chart_rows']} rows)"
            f"{admin_status}"
        )

        # S3 R5.7 — on-change projection sync trigger. Provisioning has mutated
        # the governance system-of-record (tenants / tenant_modules /
        # user_tenant_roles) and everything above has committed, so signal a
        # projection sync for the affected tenant. Best-effort: a failure here
        # never breaks provisioning — the periodic reconciliation backstops it.
        from services.projection_sync_trigger import enqueue_sync

        enqueue_sync(administration)

        return results

    def _insert_tenant(
        self,
        administration,
        display_name,
        contact_email,
        created_by,
        phone_number,
        street,
        city,
        zipcode,
        country,
    ) -> str:
        """Insert tenant record. Returns 'created' or 'skipped'."""
        existing = self.db.execute_query(
            "SELECT administration FROM tenants WHERE administration = %s",
            (administration,),
            fetch=True,
        )
        if existing:
            logger.info(f"Tenant '{administration}' already exists — skipping insert")
            return "skipped"

        self.db.execute_query(
            """
            INSERT INTO tenants (
                administration, display_name, status, contact_email,
                phone_number, street, city, zipcode, country,
                created_at, updated_at, updated_by
            ) VALUES (%s, %s, 'active', %s, %s, %s, %s, %s, %s, NOW(), NOW(), %s)
            """,
            (
                administration,
                display_name,
                contact_email,
                phone_number,
                street,
                city,
                zipcode,
                country,
                created_by,
            ),
            commit=True,
        )
        logger.info(f"Tenant '{administration}' inserted")
        return "created"

    def _insert_modules(self, administration: str, modules: list) -> list:
        """Insert modules, skipping any that already exist.

        Backing-agnostic: writes ``tenant_modules`` rows without inspecting each
        module's backing kind, so provisioning a ``sam``-backed module is identical
        to provisioning an in-process ``flask`` one.
        """
        results = []
        for module in modules:
            existing = self.db.execute_query(
                """
                SELECT id FROM tenant_modules
                WHERE administration = %s AND module_name = %s
                """,
                (administration, module),
                fetch=True,
            )
            if existing:
                logger.info(
                    f"Module '{module}' already exists for '{administration}' — skipping"
                )
                results.append({"name": module, "status": "skipped"})
            else:
                self.db.execute_query(
                    """
                    INSERT INTO tenant_modules (administration, module_name, is_active, created_at)
                    VALUES (%s, %s, TRUE, NOW())
                    """,
                    (administration, module),
                    commit=True,
                )
                logger.info(f"Module '{module}' inserted for '{administration}'")
                results.append({"name": module, "status": "created"})
        return results

    def _load_chart_of_accounts(
        self, administration: str, locale: str, warnings: list
    ) -> dict:
        """
        Load chart of accounts from JSON template and insert for tenant.
        Skips if the tenant already has chart rows.
        Falls back to 'nl' if the requested locale template doesn't exist.

        Returns {'status': 'created'|'skipped'|'failed', 'rows': int}
        """
        # Check if chart already exists for this tenant
        count_result = self.db.execute_query(
            "SELECT COUNT(*) as cnt FROM rekeningschema WHERE administration = %s",
            (administration,),
            fetch=True,
        )
        existing_count = count_result[0]["cnt"] if count_result else 0
        if existing_count > 0:
            logger.info(
                f"Chart of accounts already exists for '{administration}' "
                f"({existing_count} rows) — skipping"
            )
            return {"status": "skipped", "rows": existing_count}

        # Resolve template path with locale fallback
        template_path = _TEMPLATE_DIR / f"{locale}.json"
        if not template_path.exists():
            fallback = _TEMPLATE_DIR / "nl.json"
            if fallback.exists():
                msg = (
                    f"Chart template for locale '{locale}' not found, "
                    f"falling back to 'nl'"
                )
                logger.warning(msg)
                warnings.append(msg)
                template_path = fallback
            else:
                msg = (
                    f"Chart of accounts template not found at {template_path}. "
                    f"Tenant '{administration}' has no chart — add manually."
                )
                logger.error(msg)
                warnings.append(msg)
                return {"status": "failed", "rows": 0}

        # Load and insert
        try:
            with open(template_path, encoding="utf-8") as f:
                accounts = json.load(f)

            inserted = 0
            for account in accounts:
                self.db.execute_query(
                    """
                    INSERT INTO rekeningschema
                        (Account, AccountLookup, AccountName, SubParent, Parent,
                         VW, Belastingaangifte, administration, Pattern, parameters)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        account["Account"],
                        account.get("AccountLookup"),
                        account["AccountName"],
                        account["SubParent"],
                        account["Parent"],
                        account["VW"],
                        account.get("Belastingaangifte"),
                        administration,
                        account.get("Pattern", False),
                        json.dumps(account["parameters"])
                        if account.get("parameters")
                        else None,
                    ),
                    commit=True,
                )
                inserted += 1

            logger.info(
                f"Chart of accounts loaded for '{administration}': "
                f"{inserted} rows from {template_path.name}"
            )
            return {"status": "created", "rows": inserted}

        except Exception as e:
            msg = (
                f"Failed to load chart of accounts for '{administration}': {e}. "
                f"Add chart manually."
            )
            logger.error(msg)
            warnings.append(msg)
            return {"status": "failed", "rows": 0}
