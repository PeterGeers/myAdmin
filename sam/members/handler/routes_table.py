"""The single-source route table — composed from three cohesion slices.

Ordering is the CONTRACT: the router returns the FIRST matching route for a method, so the
literal-before-placeholder rules (``/members/config/fields`` before ``/members/config/{configId}``,
``/members/me`` before ``/members/{member_id}``) depend on the exact declaration order. The three
slices are therefore concatenated in their ORIGINAL order — admin/config surface, then the
analytics/mail surface, then the member-record surface — so ``ROUTES`` is byte-for-byte the same
sequence as before the split (code-quality-fixes-2026-12-01 task 14), and the import-time
duplicate/gate check in ``routes.py`` still runs over the whole union.

Split out of this module purely for length: each slice is a cohesive group of routes a reviewer
can read without scrolling through the other two surfaces.
"""

from __future__ import annotations

from ._routes_spec import RouteSpec
from .routes_table_admin import ROUTES as _ADMIN_ROUTES
from .routes_table_analytics import ROUTES as _ANALYTICS_ROUTES
from .routes_table_member import ROUTES as _MEMBER_ROUTES

# Concatenated in original declaration order — do NOT sort or regroup.
ROUTES: tuple[RouteSpec, ...] = _ADMIN_ROUTES + _ANALYTICS_ROUTES + _MEMBER_ROUTES
