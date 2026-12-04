"""
code-quality-fixes-2026-12-03 task 24 — the split edge's SEAM contract.

The Members edge was split into :mod:`sam.members.handler._providers` (the projection-backed
provider ADAPTERS + the ``_scope_*`` resolvers) and
:mod:`sam.members.handler.authorization_scope` (the scope machinery), with ``app`` /
``authorization`` re-exporting every moved name — steering 35 rule 7: **a split child is
exercised THROUGH its parent, or it is a gap**.

These pin the two properties the split could silently break:

1. **The ``app`` override slots still win.** ``app`` owns
   ``_SCOPE_CONFIG_PROVIDER_OVERRIDE`` / ``_SCOPE_GRANTS_READER_OVERRIDE`` /
   ``_OVERLAY_PROVIDER_OVERRIDE`` … and ``_new_projection_reader`` — the seam
   ``sam/tests/conftest.py`` and the parity harness rebind. Every moved adapter resolves them
   through ``app`` at CALL time, so rebinding ``app.<name>`` after import still takes effect.
   This includes the ``_scope_grants_reader()`` FALLBACK branch, which is only reached when no
   grants override is installed and the config provider is config-only — the branch whose
   coverage gap let a stale-binding regression through the first time.
2. **The re-export surface is intact.** Every name the pre-split modules defined is still
   reachable through ``app`` / ``authorization`` (identity-checked against the child module).

Validates: steering 35 rule 7 (split-child coverage) + steering 39 (one composition point).
"""

from __future__ import annotations

from sam.members.handler import _providers, app, authorization_scope
from sam.members.handler import authorization as auth

# ── 1. The app-owned override slots still win (read at CALL time) ──────────────────────


def test_scope_grants_reader_falls_back_to_a_fresh_reader(monkeypatch):
    """No grants override → a FRESH reader from ``app._new_projection_reader`` (R5).

    This is the branch a stale import-time binding would break: the resolver must read the
    ``app`` slot and fall through to ``app._new_projection_reader``.
    """
    sentinel = object()
    monkeypatch.setattr(app, "_SCOPE_GRANTS_READER_OVERRIDE", None)
    monkeypatch.setattr(app, "_new_projection_reader", lambda: sentinel)

    assert app._scope_grants_reader() is sentinel
    # …and through the authorization facade's own accessor (a different call site).
    assert auth._scope_grants_reader() is sentinel


def test_scope_grants_reader_honours_the_app_override(monkeypatch):
    reader = object()
    monkeypatch.setattr(app, "_SCOPE_GRANTS_READER_OVERRIDE", reader)

    assert app._scope_grants_reader() is reader
    assert auth._scope_grants_reader() is reader


def test_scope_config_provider_honours_the_app_override(monkeypatch):
    provider = object()
    monkeypatch.setattr(app, "_SCOPE_CONFIG_PROVIDER_OVERRIDE", provider)

    assert app._scope_config_provider() is provider


def test_scope_config_provider_falls_back_to_a_fresh_reader(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(app, "_SCOPE_CONFIG_PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(app, "_new_projection_reader", lambda: sentinel)

    assert app._scope_config_provider() is sentinel


def test_overlay_adapter_reads_the_app_override_at_call_time(monkeypatch):
    class _FakeOverlay:
        def get_overlay(self, tenant_id):
            return f"overlay:{tenant_id}"

    monkeypatch.setattr(app, "_OVERLAY_PROVIDER_OVERRIDE", _FakeOverlay())

    assert app._OVERLAY_PROVIDER.get_overlay("h-dcn") == "overlay:h-dcn"


def test_mail_gate_adapter_reads_the_app_override_at_call_time(monkeypatch):
    class _FakeGate:
        def is_mail_enabled(self, _tenant_id):
            return True

    monkeypatch.setattr(app, "_MAIL_GATE_PROVIDER_OVERRIDE", _FakeGate())

    assert app._MAIL_GATE_PROVIDER.is_mail_enabled("h-dcn") is True


def test_config_status_adapter_reads_the_app_override_at_call_time(monkeypatch):
    class _FakeStatus:
        def get_config_status(self, _tenant_id):
            return {"config#fields": 3}

    monkeypatch.setattr(app, "_CONFIG_STATUS_PROVIDER_OVERRIDE", _FakeStatus())

    assert app._CONFIG_STATUS_PROVIDER.get_config_status("h-dcn") == {
        "config#fields": 3
    }


# ── 2. The re-export surface is intact ─────────────────────────────────────────────────

_MOVED_SCOPE_NAMES = (
    "_ScopeGrantsReader",
    "_gating_dimension_key",
    "_scope_access_from_grant",
    "_resolve_scope_access",
    "_resolve_scope_access_for_admin",
    "_resolve_scope_access_for_schedule",
    "_scopes_are_all_regions",
    "_config_provider_override",
    "_grants_reader_override",
    "_scope_config_provider",
    "_scope_grants_reader",
)

_MOVED_PROVIDER_NAMES = (
    "_ProjectionOverlayProvider",
    "_ProjectionScopeConfigProvider",
    "_ProjectionMailGateProvider",
    "_ProjectionMailConfigProvider",
    "_ProjectionConsentNoticeProvider",
    "_ProjectionConfigStatusProvider",
    "_ProjectionDefaultPageSizeProvider",
    "_ProjectionFormSlugProvider",
    "_ProjectionMembershipFeesProvider",
    "_OVERLAY_PROVIDER",
    "_SCOPE_CONFIG_PROVIDER_FOR_SERVICE",
    "_MAIL_GATE_PROVIDER",
    "_MAIL_CONFIG_PROVIDER",
    "_CONSENT_NOTICE_PROVIDER",
    "_CONFIG_STATUS_PROVIDER",
    "_DEFAULT_PAGE_SIZE_PROVIDER",
    "_FORM_SLUG_PROVIDER",
    "_MEMBERSHIP_FEES_PROVIDER",
    "_scope_config_provider",
    "_scope_grants_reader",
)


def test_authorization_reexports_the_scope_child():
    for name in _MOVED_SCOPE_NAMES:
        assert hasattr(auth, name), f"authorization lost {name}"
        assert getattr(auth, name) is getattr(authorization_scope, name), name


def test_app_reexports_the_provider_adapters():
    for name in _MOVED_PROVIDER_NAMES:
        assert hasattr(app, name), f"app lost {name}"
        assert getattr(app, name) is getattr(_providers, name), name
