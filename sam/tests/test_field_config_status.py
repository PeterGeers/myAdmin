"""
Members config redesign — Phase 0 step 3 (impact-analysis §2 / risk #6): the config
loaded-version status SURFACE on ``GET /members/field-config`` so the authoring UI can show
*which version the module is serving* per ``config#*`` row.

> **Scope note (Members/05):** these ``config#*`` rows are SAM-authored, not projected from Flask
> (Members/02 + 04). The *projection* status the Tenant Admin banner presents is a different
> surface — ``role#`` / ``scopegrant#``, served by ``GET /api/tenant-admin/projection/status``.

The READ half ships in ``MembersProjectionReader.get_config_status`` — it resolves each
projected ``config#*`` row's monotonic ``version`` (or ``None`` when never delivered), covered
in ``test_members_projection_reader.py``. These tests pin the two server halves that wire it
THROUGH the Members edge, mirroring the sibling ``mail_enabled`` wiring 1:1:

1. **Domain** — :meth:`MembershipService.get_field_config` surfaces a top-level
   ``config_status`` map sourced from the injected
   :class:`~sam.members.domain.config_status.ConfigStatusProvider`, keyed by the verified
   ``tenant_id``. Empty-is-valid: a service built with NO provider reports every config id as
   ``None`` (not yet delivered). The config stays JSON-serializable.

2. **Edge provider seam** — the module edge's :class:`_ProjectionConfigStatusProvider` reads a
   fresh projection reader (or the ``_CONFIG_STATUS_PROVIDER_OVERRIDE`` test seam), mirroring
   the mail-gate / view-contexts seams, so a re-projected ``config#*`` edit reflects without
   rebuilding the service.

A tiny in-memory fake repository (reused from the sibling field-config test) + a
:class:`~sam.members.domain.config_status.StaticConfigStatusProvider` back the service — no
boto3, no AWS, no MySQL (the status is read from the projection, never a live cross-plane call).
"""

from __future__ import annotations

import json
import os
import sys

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from services import projection_schema as schema

from sam.members.domain.config_status import StaticConfigStatusProvider
from sam.members.domain.field_resolver import StaticOverlayProvider
from sam.members.domain.membership_service import MembershipService
from sam.members.handler import app

# Reuse the field-config test's in-memory fake catalog repo + entry helper.
from sam.tests.test_field_config_endpoint import FakeCatalogRepository, _entry


@pytest.fixture()
def repo() -> FakeCatalogRepository:
    r = FakeCatalogRepository()
    r.add_type("h-dcn", _entry("h-dcn", "gewoon", order=10))
    r.add_type("other", _entry("other", "member", order=10))
    return r


# ---------------------------------------------------------------------------
# (1) Domain — MembershipService.get_field_config surfaces config_status
# ---------------------------------------------------------------------------


class TestGetFieldConfigSurfacesConfigStatus:
    def test_config_status_reflects_delivered_versions(self, repo):
        """A tenant with projected rows surfaces each config id's delivered version."""
        service = MembershipService(
            repo,
            overlay_provider=StaticOverlayProvider({}),
            config_status_provider=StaticConfigStatusProvider(
                {
                    "h-dcn": {
                        "scope": 5,
                        "fields": "2026-10-12T09:00:00",
                        # mail intentionally absent → the module has no loaded version yet.
                        # (`views` is retired — Members/05 T5.2; it is not a config id at all.)
                    }
                }
            ),
        )
        status = service.get_field_config("h-dcn")["config_status"]

        assert status["scope"] == 5
        assert status["fields"] == "2026-10-12T09:00:00"
        assert status["mail"] is None
        # The retired config#views row is not reported at all (Members/05 R1.3/5.2).
        assert "views" not in status

    def test_config_status_defaults_all_none_with_no_provider_wired(self, repo):
        """Empty-is-valid: a service built with NO provider reports every id un-delivered."""
        service = MembershipService(repo, overlay_provider=StaticOverlayProvider({}))
        status = service.get_field_config("h-dcn")["config_status"]

        assert status == {"scope": None, "fields": None, "mail": None}

    def test_config_status_is_per_tenant(self, repo):
        """Status is resolved per the verified tenant_id — no cross-tenant bleed."""
        service = MembershipService(
            repo,
            overlay_provider=StaticOverlayProvider({}),
            config_status_provider=StaticConfigStatusProvider({"h-dcn": {"scope": 9}}),
        )

        assert service.get_field_config("h-dcn")["config_status"]["scope"] == 9
        # 'other' has no entry → all-None even though h-dcn is delivered.
        assert service.get_field_config("other")["config_status"]["scope"] is None

    def test_field_config_with_status_is_json_serializable(self, repo):
        """The surfaced status keeps the payload pure-JSON (the edge json.dumps it)."""
        service = MembershipService(
            repo,
            overlay_provider=StaticOverlayProvider({}),
            config_status_provider=StaticConfigStatusProvider(
                {"h-dcn": {"scope": 1, "fields": 2, "mail": 4}}
            ),
        )
        dumped = json.dumps(service.get_field_config("h-dcn"))
        assert '"config_status"' in dumped


# ---------------------------------------------------------------------------
# (2) Edge provider seam — _ProjectionConfigStatusProvider + the test override
# ---------------------------------------------------------------------------


class TestEdgeConfigStatusProviderSeam:
    def test_provider_delegates_to_the_test_override_when_set(self, monkeypatch):
        """The edge provider honours the _CONFIG_STATUS_PROVIDER_OVERRIDE seam (no AWS)."""
        monkeypatch.setattr(
            app,
            "_CONFIG_STATUS_PROVIDER_OVERRIDE",
            StaticConfigStatusProvider({"h-dcn": {"scope": 7}}),
        )
        provider = app._ProjectionConfigStatusProvider()

        assert provider.get_config_status("h-dcn")["scope"] == 7
        # A tenant the override does not know → all-None (empty-is-valid).
        assert provider.get_config_status("other")["scope"] is None

    def test_default_edge_provider_is_wired_into_the_service(self):
        """The module-level config-status provider satisfies the ConfigStatusProvider seam."""
        assert hasattr(app._CONFIG_STATUS_PROVIDER, "get_config_status")


class TestConfigStatusIdSet:
    """The static provider's id set must equal the ids the REAL reader reports (Members/05 T3.3).

    ``config#views`` was retired (Phase 2 R5.3/R5.5); a static provider that still lists it could
    make a test render a row the deployed module can never produce. Pinning the two sets to each
    other and to ``projection_schema`` keeps the seam honest.
    """

    def test_static_ids_are_the_three_sam_authored_config_rows(self):
        assert StaticConfigStatusProvider._CONFIG_IDS == (
            schema.CONFIG_ID_SCOPE,
            schema.CONFIG_ID_FIELDS,
            schema.CONFIG_ID_MAIL,
        )

    def test_static_ids_never_include_the_retired_views_row(self):
        assert schema.CONFIG_ID_VIEWS not in StaticConfigStatusProvider._CONFIG_IDS

    def test_static_ids_match_what_the_reader_reports(self):
        from sam.members.repository.projection_config_reader import (
            MembersProjectionReader,
        )
        from sam.tests.test_members_projection_reader import FakeTable

        status = MembersProjectionReader(table=FakeTable()).get_config_status("h-dcn")
        assert tuple(status) == StaticConfigStatusProvider._CONFIG_IDS

    def test_static_provider_still_emits_a_complete_status_for_an_unknown_tenant(self):
        """Empty-is-valid: every id present, all ``None`` — the SPA can render a row per id."""
        status = StaticConfigStatusProvider().get_config_status("unconfigured")
        assert status == {"scope": None, "fields": None, "mail": None}
        assert callable(app._CONFIG_STATUS_PROVIDER.get_config_status)
