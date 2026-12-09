"""Unit tests for ``runtime_flags.resolve_debug_flag``.

Covers security-assessment-2026-12-08 task 2 (RT-5): ``FLASK_DEBUG`` must fail
closed (default OFF), accept the usual truthy spellings, and be hard-off in any
production environment regardless of what ``FLASK_DEBUG`` says.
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

from runtime_flags import resolve_debug_flag


class TestDebugFlagFailsClosed:
    """The default must be OFF — this is the security fix."""

    def test_unset_flask_debug_is_off(self):
        """An environment that never sets FLASK_DEBUG does NOT get the debugger."""
        assert resolve_debug_flag({}) is False

    @pytest.mark.parametrize("value", ["", "  ", "false", "False", "0", "no", "off"])
    def test_falsey_values_are_off(self, value):
        """Anything that is not an explicit opt-in stays off."""
        assert resolve_debug_flag({"FLASK_DEBUG": value}) is False


class TestDebugFlagOptIn:
    """An explicit opt-in still works (``.env.example`` uses ``FLASK_DEBUG=1``)."""

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "True", " yes ", "on"])
    def test_truthy_values_are_on_outside_production(self, value):
        assert resolve_debug_flag({"FLASK_DEBUG": value}) is True


class TestProductionIsHardOff:
    """A production environment name wins over FLASK_DEBUG."""

    @pytest.mark.parametrize(
        "env_name",
        [
            {"RAILWAY_ENVIRONMENT": "production"},
            {"RAILWAY_ENVIRONMENT": "PRODUCTION"},
            {"FLASK_ENV": "production"},
            {"APP_ENV": "prod"},
            {"ENVIRONMENT": "production"},
        ],
    )
    def test_production_environment_forces_debug_off(self, env_name):
        assert resolve_debug_flag({**env_name, "FLASK_DEBUG": "true"}) is False

    def test_non_production_railway_environment_still_allows_opt_in(self):
        """TEST/staging is not production — an explicit opt-in is honoured there."""
        assert resolve_debug_flag(
            {"RAILWAY_ENVIRONMENT": "test", "FLASK_DEBUG": "true"}
        ) is True


class TestEnvironmentResolution:
    """The no-argument form reads the process environment."""

    def test_reads_os_environ_by_default(self, monkeypatch):
        monkeypatch.setenv("FLASK_DEBUG", "true")
        monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)

        assert resolve_debug_flag() is True

    def test_os_environ_defaults_off_when_unset(self, monkeypatch):
        monkeypatch.delenv("FLASK_DEBUG", raising=False)

        assert resolve_debug_flag() is False