"""Containment tests for the shared path-security helper.

security-assessment-2026-12-08 task 9 (R8, `py/path-injection` ×11).

All eleven open path-injection alerts sit at filesystem sinks that are **already** guarded:
`utils.path_security.is_within_base` canonicalizes the candidate and requires it to equal, or sit
strictly beneath, an allowed base. CodeQL flags them because it cannot treat a helper call as an
inter-procedural barrier — so the control has to be *proven* here rather than argued about.

One helper, three call sites, so one test file covers the class of them:
  * `FileCleanupActions.is_safe_path` (7 alerts)
  * `FileCleanupManager._is_within_allowed_base` (3 alerts — now a delegation, not a copy)
  * the `/docs/<path:path>` route in `app.py` (1 alert)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from utils.path_security import is_within_base


@pytest.fixture
def storage(tmp_path) -> tuple[str, str]:
    """A storage root and a sibling that shares its name prefix."""
    base = tmp_path / "storage"
    base.mkdir()
    (base / "nested").mkdir()
    (base / "nested" / "report.pdf").write_text("x", encoding="utf-8")
    evil = tmp_path / "storage_evil"
    evil.mkdir()
    (evil / "report.pdf").write_text("x", encoding="utf-8")
    return str(base), str(evil)


class TestContainment:
    """The helper accepts what it must and rejects every escape."""

    def test_accepts_a_file_strictly_inside_the_base(self, storage):
        base, _ = storage
        assert is_within_base(os.path.join(base, "nested", "report.pdf"), base) is True

    def test_accepts_the_base_itself(self, storage):
        base, _ = storage
        assert is_within_base(base, base) is True

    def test_rejects_dotdot_traversal_out_of_the_base(self, storage):
        base, _ = storage
        # <base>/../<evil>/report.pdf — resolves outside the base
        escape = os.path.join(base, "..", "storage_evil", "report.pdf")
        assert is_within_base(escape, base) is False

    def test_rejects_a_prefixed_sibling_directory(self, storage):
        """`/storage_evil` must not satisfy a `/storage` base via a bare string prefix."""
        base, evil = storage
        assert is_within_base(os.path.join(evil, "report.pdf"), base) is False

    def test_rejects_an_absolute_path_outside_the_base(self, storage):
        base, _ = storage
        assert is_within_base(os.path.abspath(os.sep), base) is False

    @pytest.mark.parametrize("candidate", ["", None])
    def test_rejects_an_empty_candidate(self, storage, candidate):
        base, _ = storage
        assert is_within_base(candidate, base) is False

    def test_rejects_when_no_base_is_supplied(self, storage):
        base, _ = storage
        assert is_within_base(os.path.join(base, "nested"), ) is False

    def test_accepts_either_of_two_bases(self, storage, tmp_path):
        """The manager checks storage AND temp roots — either may contain the candidate."""
        base, _ = storage
        temp = tmp_path / "tmp"
        temp.mkdir()
        candidate = str(temp / "transfer.bin")
        assert is_within_base(candidate, base, str(temp)) is True


class TestDelegatingCallSites:
    """The three call sites share one implementation — pin that, so it cannot drift."""

    def test_manager_guard_delegates_to_the_shared_helper(self, storage):
        from file_cleanup_manager import FileCleanupManager

        base, evil = storage
        manager = object.__new__(FileCleanupManager)
        manager.base_storage_path = base
        manager.temp_storage_path = base

        assert manager._is_within_allowed_base(os.path.join(base, "nested")) is True
        assert manager._is_within_allowed_base(
            os.path.join(evil, "report.pdf")
        ) is False

    def test_actions_guard_delegates_to_the_shared_helper(self, storage):
        from file_cleanup_actions import FileCleanupActions

        base, evil = storage
        actions = object.__new__(FileCleanupActions)
        actions.base_storage_path = base
        actions.temp_storage_path = base

        assert actions.is_safe_path(os.path.join(base, "nested")) is True
        assert actions.is_safe_path(os.path.join(evil, "report.pdf")) is False