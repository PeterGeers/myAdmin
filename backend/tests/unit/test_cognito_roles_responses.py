"""Direct tests for the two extracted auth helpers (code-quality 2026-12-03 task 10).

``auth.cognito_roles`` (the role -> permission table + the two gates) and
``auth.cognito_responses`` (the Lambda-style response builders) are re-exported by
``auth.cognito_utils`` and exercised indirectly through its suite, so they showed up as
name-level test gaps. These tests pin their own contract directly — the permission table is
DATA and a wrong edit is a silent authorisation change, and the CORS credential invariant is
a security property that must not drift.
"""

import json

from auth.cognito_responses import (
    cors_headers,
    create_error_response,
    create_success_response,
    handle_options_request,
)
from auth.cognito_roles import (
    ROLE_PERMISSIONS,
    get_permissions_for_roles,
    validate_permissions,
)


class TestGetPermissionsForRoles:
    def test_wildcard_role_grants_everything_and_short_circuits(self):
        assert get_permissions_for_roles(["Administrators"]) == ["*"]
        assert get_permissions_for_roles(["System_CRUD"]) == ["*"]
        # A wildcard in ANY role short-circuits the whole set.
        assert get_permissions_for_roles(["Finance_Read", "Administrators"]) == ["*"]

    def test_roles_union_without_duplicates(self):
        perms = get_permissions_for_roles(["Finance_Read", "STR_Read"])
        assert perms.count("reports_read") == 1
        assert {"finance_read", "reports_read", "str_read"} <= set(perms)

    def test_unknown_role_contributes_nothing(self):
        assert get_permissions_for_roles(["Not_A_Role"]) == []
        assert get_permissions_for_roles([]) == []

    def test_members_roles_map_to_the_capability_vocabulary(self):
        # The Members capability tokens are what has_capability() checks on the SAM edge.
        assert ROLE_PERMISSIONS["Members_Read"] == ["members:read"]
        assert "members:admin" in ROLE_PERMISSIONS["Members_CRUD"]
        assert "members:admin" not in ROLE_PERMISSIONS["Members_Export"]


class TestValidatePermissions:
    def test_no_roles_is_forbidden_with_the_error_body(self):
        ok, response = validate_permissions([], ["finance_read"])
        assert ok is False
        assert response["statusCode"] == 403
        assert json.loads(response["body"])["error"] == "No roles assigned to user"

    def test_no_required_permissions_only_needs_authentication(self):
        assert validate_permissions(["Finance_Read"], []) == (True, None)
        # Even an unknown role passes when nothing specific is required.
        assert validate_permissions(["Any_Authenticated_User"], []) == (True, None)

    def test_wildcard_role_passes_any_requirement(self):
        assert validate_permissions(["SysAdmin"], ["finance_write"])[0] is False
        assert validate_permissions(["Administrators"], ["finance_write"]) == (
            True,
            None,
        )

    def test_missing_permissions_are_named_without_leaking_anything_else(self):
        ok, response = validate_permissions(
            ["Finance_Read"], ["finance_read", "finance_write"]
        )
        assert ok is False
        body = json.loads(response["body"])
        assert body["error"] == "Insufficient permissions"
        assert body["details"] == "Missing permissions: finance_write"

    def test_all_requirements_present_passes(self):
        assert validate_permissions(["STR_CRUD"], ["bookings_create", "str_read"]) == (
            True,
            None,
        )


class TestResponseBuilders:
    def test_cors_headers_keep_the_credentials_invariant(self):
        headers = cors_headers()
        assert headers["Access-Control-Allow-Origin"] == "*"
        # F3: the wildcard origin is only safe while credentials stay disabled.
        assert headers["Access-Control-Allow-Credentials"] == "false"
        # R2 (S2): roles never come from a client header.
        assert "X-Enhanced-Groups" not in headers["Access-Control-Allow-Headers"]

    def test_error_response_shape(self):
        response = create_error_response(403, "No", "detail")
        assert response["statusCode"] == 403
        assert response["headers"]["Content-Type"] == "application/json"
        assert json.loads(response["body"]) == {"error": "No", "details": "detail"}

    def test_error_response_omits_empty_details(self):
        assert json.loads(create_error_response(401, "Nope")["body"]) == {
            "error": "Nope"
        }

    def test_success_response_serialises_objects_and_passes_strings(self):
        assert json.loads(create_success_response({"a": 1})["body"]) == {"a": 1}
        assert create_success_response("raw-body")["body"] == "raw-body"
        assert create_success_response({}, status_code=201)["statusCode"] == 201

    def test_options_preflight(self):
        response = handle_options_request()
        assert response["statusCode"] == 200
        assert response["body"] == ""
        assert response["headers"] == cors_headers()
