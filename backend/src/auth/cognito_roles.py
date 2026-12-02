"""Cognito group -> permission mapping and the permission checks (Flask auth plane).

Extracted VERBATIM from :mod:`auth.cognito_utils` (code-quality-fixes-2026-12-01 task 11):
a pure structural move, no behaviour change. The table is DATA (pools/groups are
configuration); the two checks below are the only readers. Kept together so a group
change and the gate that enforces it are edited in one place.

Re-exported by ``auth.cognito_utils`` so the existing import surface is unchanged.
"""

from typing import Any

from auth.cognito_responses import create_error_response

__all__ = [
    "ROLE_PERMISSIONS",
    "get_permissions_for_roles",
    "validate_permissions",
]


# Role-based permission mapping
# Official Cognito Groups only - no legacy roles
ROLE_PERMISSIONS = {
    # Super Admin - Full system access (wildcard permission)
    "Administrators": ["*"],  # Legacy admin role with full access
    "System_CRUD": ["*"],  # System-level CRUD with full access
    # Tenant Administration - tenant-level admin access
    "Tenant_Admin": [
        "tenant_admin",
        "tenant_config",
        "tenant_users",
        "tenant_modules",
        "tenant_settings",
        "tenant_credentials",
        "tenant_storage",
        "storage_manage",
        "storage_read",
        "storage_write",
    ],
    # System Administration - system config ONLY, NO user data access
    "SysAdmin": [
        "system_config",
        "system_logs",
        "system_audit",
        "system_read",
        "cache_manage",
        "templates_manage",
        "users_manage",
        "scalability_read",
        "performance_read",
        "debug_access",
        "admin_manage",
        "storage_manage",
        "storage_read",
        "storage_write",
    ],
    # Finance Module - Financial data access (invoices, transactions, banking, reports)
    "Finance_CRUD": [
        "finance_create",
        "finance_read",
        "finance_update",
        "finance_delete",
        "finance_list",
        "finance_export",
        "finance_write",
        "invoices_create",
        "invoices_read",
        "invoices_update",
        "invoices_delete",
        "invoices_list",
        "invoices_export",
        "transactions_create",
        "transactions_read",
        "transactions_update",
        "transactions_delete",
        "transactions_list",
        "transactions_export",
        "banking_read",
        "banking_process",
        "btw_read",
        "btw_process",
        "actuals_read",
        "actuals_update",
        "reports_read",
        "reports_list",
        "reports_export",
    ],
    "Finance_Read": [
        "finance_read",
        "finance_list",
        "invoices_read",
        "invoices_list",
        "transactions_read",
        "transactions_list",
        "banking_read",
        "actuals_read",
        "reports_read",
        "reports_list",
    ],
    "Finance_Export": [
        "finance_export",
        "invoices_export",
        "transactions_export",
        "reports_read",
        "reports_export",
        "actuals_read",
    ],
    # STR Module - Short-term rental data access (bookings, pricing, STR reports)
    "STR_CRUD": [
        "str_create",
        "str_read",
        "str_update",
        "str_delete",
        "str_list",
        "str_export",
        "bookings_create",
        "bookings_read",
        "bookings_update",
        "bookings_delete",
        "bookings_list",
        "bookings_export",
        "reports_read",
        "reports_list",
        "reports_export",
    ],
    "STR_Read": [
        "str_read",
        "str_list",
        "bookings_read",
        "bookings_list",
        "reports_read",
        "reports_list",
    ],
    "STR_Export": ["str_export", "bookings_export", "reports_read", "reports_export"],
    # ZZP Module - Freelancer administration (invoicing, contacts, time tracking, debtors)
    "ZZP_Read": [
        "zzp_read",
        "zzp_list",
    ],
    "ZZP_CRUD": [
        "zzp_read",
        "zzp_list",
        "zzp_crud",
        "zzp_export",
        "zzp_tenant",
    ],
    "ZZP_Export": [
        "zzp_read",
        "zzp_list",
        "zzp_export",
    ],
    # Members Module (S5) — generic membership administration (sam-backed).
    # The capability VOCABULARY is owned by the Members handler routes
    # (sam/members/handler/routes.py: CAP_MEMBERS_READ/WRITE/EXPORT/ADMIN), which
    # the handler edge (task 3.0) gates on via has_capability. These mappings make
    # the shared resolver (auth.entitlement_resolver) expand each Members role into
    # exactly those capability tokens, so the entitlement carried by the token /
    # projection answers has_capability("members:*") correctly for an entitled
    # tenant (S5 C7, R4.2/R6.1). Follows the <Module>_<Action> role convention:
    # Read = read-only; CRUD = full incl. admin/export; Export = read + export.
    "Members_Read": [
        "members:read",
    ],
    "Members_CRUD": [
        "members:read",
        "members:write",
        "members:export",
        "members:admin",
    ],
    "Members_Export": [
        "members:read",
        "members:export",
    ],
}


def get_permissions_for_roles(user_roles: list[str]) -> list[str]:
    """
    Get all permissions for given roles

    Args:
        user_roles: List of user's roles

    Returns:
        list: List of permissions
    """
    permissions = set()

    for role in user_roles:
        role_perms = ROLE_PERMISSIONS.get(role, [])

        # If role has wildcard permission, grant all access
        if "*" in role_perms:
            return ["*"]

        permissions.update(role_perms)

    return list(permissions)


def validate_permissions(
    user_roles: list[str], required_permissions: list[str]
) -> tuple[bool, dict[str, Any] | None]:
    """
    Validate user has required permissions based on their roles

    Args:
        user_roles: List of user's Cognito groups (roles)
        required_permissions: List of required permissions for the operation

    Returns:
        tuple: (is_authorized, error_response)
            - is_authorized: True if user has all required permissions
            - error_response: Error response dict if not authorized, None otherwise
    """
    if not user_roles:
        return False, create_error_response(403, "No roles assigned to user")

    if not required_permissions:
        # No specific permissions required, just need to be authenticated
        return True, None

    # Get all permissions for user's roles
    user_permissions = get_permissions_for_roles(user_roles)

    # Check for wildcard permission (full access)
    if "*" in user_permissions:
        return True, None

    # Check if user has all required permissions
    missing_permissions = [
        perm for perm in required_permissions if perm not in user_permissions
    ]

    if missing_permissions:
        return False, create_error_response(
            403,
            "Insufficient permissions",
            f"Missing permissions: {', '.join(missing_permissions)}",
        )

    return True, None
