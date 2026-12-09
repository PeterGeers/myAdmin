"""Unit tests for the OAuth callback's parent-window origin allowlist.

Covers security-assessment-2026-12-08 task 7 (RT-3): the callback page used to call
``window.opener.postMessage(payload, '*')``, which hands the Google authorization
``code`` to ANY window that opened the URL — a confused-deputy route to a tenant's
Drive tokens. It now posts once per allow-listed origin (the CORS allowlist from
``ALLOWED_ORIGINS``, mirroring ``app.py``) plus the popup's own origin.

These are pure-function/behaviour tests: no Flask app, no network.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from routes import tenant_admin_credentials as mod
from routes.tenant_admin_credentials import (
    _DEFAULT_ALLOWED_ORIGINS,
    _DEV_PARENT_ORIGINS,
    _oauth_parent_origins,
    _parent_notify_script,
)

MODULE_SOURCE = Path(mod.__file__).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _reset_origin_warning(monkeypatch):
    """Reset the module's one-time warning latch so each test starts clean."""
    monkeypatch.setattr(mod, "_origin_warning_logged", False)
    yield


class TestParentOriginsAllowlist:
    """``_oauth_parent_origins`` mirrors the CORS allowlist and fails closed."""

    def test_uses_the_configured_allowlist_in_production(self, monkeypatch):
        """In production the list is exactly ALLOWED_ORIGINS — no dev origins."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example,https://b.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        assert _oauth_parent_origins() == ["https://a.example", "https://b.example"]

    def test_adds_dev_origins_outside_production(self, monkeypatch):
        """TEST/dev keeps the localhost SPA origins working."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "test")

        origins = _oauth_parent_origins()

        assert origins[0] == "https://a.example"
        assert set(_DEV_PARENT_ORIGINS) <= set(origins)

    def test_falls_back_to_the_documented_default(self, monkeypatch):
        """An unset ALLOWED_ORIGINS uses the same default app.py uses."""
        monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        origins = _oauth_parent_origins()

        assert origins == [
            origin for origin in _DEFAULT_ALLOWED_ORIGINS.split(",") if origin
        ]

    def test_empty_allowlist_fails_closed_and_warns_once(self, monkeypatch, caplog):
        """No configured origin means nobody is notified — and that is logged once."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        with caplog.at_level("WARNING"):
            first = _oauth_parent_origins()
            second = _oauth_parent_origins()

        assert first == []
        assert second == []
        warnings = [r for r in caplog.records if "ALLOWED_ORIGINS is empty" in r.message]
        assert len(warnings) == 1


class TestParentNotifyScript:
    """The injected script must never broadcast to an arbitrary opener."""

    def test_never_targets_a_wildcard_origin(self, monkeypatch):
        """The payload goes to named origins only — ``'*'`` must not appear as a target."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        script = _parent_notify_script("{type: 'oauth_success', code: 'c'}")

        assert "postMessage(payload, origin)" in script
        assert "'*'" not in script
        assert '"*"' not in script

    def test_embeds_every_allowlisted_origin(self, monkeypatch):
        """Each allow-listed origin is carried in the target list."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example,https://b.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        script = _parent_notify_script("{type: 'oauth_error', error: 'x'}")

        assert '"https://a.example"' in script
        assert '"https://b.example"' in script

    def test_includes_the_popups_own_origin(self, monkeypatch):
        """A same-origin SPA (Flask serving the built frontend) keeps working."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        script = _parent_notify_script("{type: 'oauth_error', error: 'x'}")

        assert "window.location.origin" in script

    def test_tolerates_a_missing_opener(self, monkeypatch):
        """A callback opened without an opener must not throw before window.close()."""
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example")
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

        script = _parent_notify_script("{type: 'oauth_error', error: 'x'}")

        assert "if (!window.opener) { return; }" in script


class TestCallbackSourceHasNoWildcardPostMessage:
    """Source-level guard: the wildcard target must not come back."""

    def test_the_module_never_posts_to_a_wildcard_target(self):
        """Any wildcard postMessage target reappearing in this module fails the build.

        Asserted on the source text deliberately: the target lives in an inline JS
        template string, so there is no function to call — this is the only place the
        guard can live.
        """
        assert "postMessage(payload, origin)" in MODULE_SOURCE, (
            "The OAuth callback must post to the resolved origin variable, not a "
            "literal target (task 7 / RT-3)."
        )
        assert ", '*')" not in MODULE_SOURCE, (
            "The OAuth callback must never postMessage with a wildcard target — it "
            "would hand the Google authorization code to any opener (task 7 / RT-3)."
        )

    def test_the_success_payload_still_carries_code_and_state(self):
        """The allowlist change must not drop the values the parent window needs."""
        assert "type: 'oauth_success'" in MODULE_SOURCE
        assert "safe_code_js" in MODULE_SOURCE
        assert "safe_state_js" in MODULE_SOURCE