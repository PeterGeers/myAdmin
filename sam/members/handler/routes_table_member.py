"""Member-record surface (``/members/{member_id}`` CRUD, memberships, delegates,
payments). Part of the route map: one cohesion slice of the table, composed by
``routes_table.ROUTES`` in ORIGINAL DECLARATION ORDER (task 14 split).
"""

from __future__ import annotations

from ._routes_spec import (
    CAP_MEMBERS_ADMIN,
    CAP_MEMBERS_READ,
    CAP_MEMBERS_WRITE,
    HttpMethod,
    RouteGroup,
    RouteSpec,
)

ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec(
        name="get_member",
        method=HttpMethod.GET,
        path="/members/{member_id}",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_READ,
        self_service=True,
        summary="Get a single member by id (own record allowed via self-service).",
    ),
    RouteSpec(
        name="update_member",
        method=HttpMethod.PUT,
        path="/members/{member_id}",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_WRITE,
        self_service=False,
        summary="Update a member record.",
    ),
    RouteSpec(
        name="delete_member",
        method=HttpMethod.DELETE,
        path="/members/{member_id}",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary="Delete a member record.",
    ),
    # ── Membership lifecycle (5) ──────────────────────────────────────────────────────
    # create · get · list · update · delete. The two transition routes (single + bulk) were
    # removed when the membership lifecycle engine was retired (spec
    # ``retire-members-status-lifecycle-engine``): status is now a plain tenant-driven field, so
    # a status change is an ordinary ``update_membership``/member edit, not a transition endpoint.
    RouteSpec(
        name="create_membership",
        method=HttpMethod.POST,
        path="/members/{member_id}/memberships",
        group=RouteGroup.MEMBERSHIP,
        capability=CAP_MEMBERS_WRITE,
        self_service=False,
        summary="Create a membership for a member.",
    ),
    RouteSpec(
        name="list_memberships",
        method=HttpMethod.GET,
        path="/members/{member_id}/memberships",
        group=RouteGroup.MEMBERSHIP,
        capability=CAP_MEMBERS_READ,
        self_service=True,
        summary="List a member's memberships.",
    ),
    RouteSpec(
        name="get_membership",
        method=HttpMethod.GET,
        path="/members/{member_id}/memberships/{membership_id}",
        group=RouteGroup.MEMBERSHIP,
        capability=CAP_MEMBERS_READ,
        self_service=True,
        summary="Get a single membership of a member.",
    ),
    RouteSpec(
        name="update_membership",
        method=HttpMethod.PUT,
        path="/members/{member_id}/memberships/{membership_id}",
        group=RouteGroup.MEMBERSHIP,
        capability=CAP_MEMBERS_WRITE,
        self_service=False,
        summary="Update a membership.",
    ),
    RouteSpec(
        name="delete_membership",
        method=HttpMethod.DELETE,
        path="/members/{member_id}/memberships/{membership_id}",
        group=RouteGroup.MEMBERSHIP,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary="Delete a membership.",
    ),
    # ── Delegates (2) ─────────────────────────────────────────────────────────────────
    RouteSpec(
        name="manage_delegates",
        method=HttpMethod.PUT,
        path="/members/{member_id}/delegates",
        group=RouteGroup.DELEGATE,
        capability=CAP_MEMBERS_WRITE,
        self_service=True,
        summary="Manage (set) a member's delegates.",
    ),
    RouteSpec(
        name="send_delegate_invitation",
        method=HttpMethod.POST,
        path="/members/{member_id}/delegates/invitations",
        group=RouteGroup.DELEGATE,
        capability=CAP_MEMBERS_WRITE,
        self_service=True,
        summary="Send an invitation to a prospective delegate.",
    ),
    # ── Payments — member-scoped (1) ──────────────────────────────────────────────────
    RouteSpec(
        name="get_member_payments",
        method=HttpMethod.GET,
        path="/members/{member_id}/payments",
        group=RouteGroup.PAYMENT,
        capability=CAP_MEMBERS_READ,
        self_service=True,
        summary="Get a member's payments.",
    ),
)
