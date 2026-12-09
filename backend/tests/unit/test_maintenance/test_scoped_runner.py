"""Unit tests for scoped_runner.py — change-based test selection.


Tests the ScopedTestRunner class, CLI argument parsing, output parsers,

dependency map loading, plane-partitioned selection, and refusal behaviour.


Requirements: framework 3.1, 3.5 (superseded) + plane-safe selection 1.1-1.5, 3.4, 4.1
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scripts.test_maintenance.dependency_mapper import (
    DependencyMap,
    DependencyMapper,
)

from scripts.test_maintenance.scoped_runner import (
    Plane,
    RunResult,
    ScopedTestRunner,
    _build_parser,
    _get_git_changed_files,
    _parse_pytest_summary,
    _parse_vitest_summary,
    _repo_root,
    resolve_map_path,
    classify,
    is_test,
    main,
)

# ---------------------------------------------------------------------------

# Helpers

# ---------------------------------------------------------------------------


def _write_dep_map(path: Path, backend: dict = None, frontend: dict = None) -> str:
    """Write a dependency map JSON and return its path as a string."""

    data = {
        "version": "1.0.0",
        "generated_at": "2025-01-01T00:00:00+00:00",
        "backend": backend or {},
        "frontend": frontend or {},
        "untested": [],
    }

    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    return str(path)


# ---------------------------------------------------------------------------

# 1. CLI argument parsing

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuildParser:
    """Test ``_build_parser()`` with various argument combinations."""

    def test_full_flag(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["--full"])

        assert args.full is True

        assert args.git_diff is False

        assert args.files == []

    def test_git_diff_flag(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["--git-diff"])

        assert args.git_diff is True

        assert args.full is False

    def test_custom_map_path(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["--map", "/custom/path.json", "file.py"])

        assert args.map_path == "/custom/path.json"

        assert args.files == ["file.py"]

    def test_positional_files(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["src/a.py", "src/b.py"])

        assert args.files == ["src/a.py", "src/b.py"]

        assert args.full is False

        assert args.git_diff is False

    def test_no_arguments(self) -> None:

        parser = _build_parser()

        args = parser.parse_args([])

        assert args.files == []

        assert args.full is False

        assert args.git_diff is False

        assert args.map_path is None

    def test_combined_flags(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["--full", "--map", "my-map.json"])

        assert args.full is True

        assert args.map_path == "my-map.json"

    def test_git_diff_with_map(self) -> None:

        parser = _build_parser()

        args = parser.parse_args(["--git-diff", "--map", "custom.json"])

        assert args.git_diff is True

        assert args.map_path == "custom.json"


# ---------------------------------------------------------------------------

# 2. Dependency map loading

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDependencyMapLoading:
    """Test loading valid JSON, missing file, and corrupted JSON."""

    def test_load_valid_map(self, tmp_path: Path) -> None:

        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={"backend/src/mod.py": ["backend/tests/unit/test_mod.py"]},
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)

        assert runner._map_loaded is True

        assert runner._dep_map is not None

        assert "backend/src/mod.py" in runner._dep_map.backend

    def test_load_missing_file(self, tmp_path: Path) -> None:

        runner = ScopedTestRunner(
            dependency_map_path=str(tmp_path / "nonexistent.json")
        )

        assert runner._map_loaded is False

        assert runner._dep_map is None

    def test_load_corrupted_json(self, tmp_path: Path) -> None:

        bad_file = tmp_path / "bad.json"

        bad_file.parent.mkdir(parents=True, exist_ok=True)

        bad_file.write_text("{invalid json!!!", encoding="utf-8")

        runner = ScopedTestRunner(dependency_map_path=str(bad_file))

        assert runner._map_loaded is False

        assert runner._dep_map is None

    def test_load_empty_file(self, tmp_path: Path) -> None:

        empty_file = tmp_path / "empty.json"

        empty_file.parent.mkdir(parents=True, exist_ok=True)

        empty_file.write_text("", encoding="utf-8")

        runner = ScopedTestRunner(dependency_map_path=str(empty_file))

        assert runner._map_loaded is False


# ---------------------------------------------------------------------------
# 3. Plane classification (design §3, Requirement 1.1)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPlaneClassification:
    """The path prefix decides the plane; the process cwd is irrelevant."""

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("backend/src/services/banking.py", Plane.FLASK),
            ("backend/tests/unit/test_banking.py", Plane.FLASK),
            ("sam/members/domain/config_status.py", Plane.SAM),
            ("sam/tests/test_scope_access.py", Plane.SAM),
            ("frontend/src/components/Widget.tsx", Plane.FRONTEND),
            (".kiro/specs/x/design.md", Plane.OTHER),
            ("scripts/hooks/pre-push", Plane.OTHER),
        ],
    )
    def test_classify_by_prefix(self, path: str, expected: Plane) -> None:
        assert classify(path) is expected

    def test_classify_strips_dot_slash(self) -> None:
        assert classify("./sam/tests/test_x.py") is Plane.SAM
        assert classify("./backend/src/mod.py") is Plane.FLASK

    @pytest.mark.parametrize(
        ("path", "plane", "expected"),
        [
            ("backend/tests/unit/test_mod.py", Plane.FLASK, True),
            ("backend/tests/unit/helper.py", Plane.FLASK, False),
            ("backend/tests/test_mod.py", Plane.FLASK, True),
            ("backend/src/tests/test_mod.py", Plane.FLASK, False),
            ("sam/tests/test_mod.py", Plane.SAM, True),
            ("sam/tests/fixtures/seed.py", Plane.SAM, False),
            ("frontend/src/A.test.tsx", Plane.FRONTEND, True),
            ("frontend/src/A.test.ts", Plane.FRONTEND, True),
            ("frontend/src/A.tsx", Plane.FRONTEND, False),
            (".kiro/specs/a.md", Plane.OTHER, False),
        ],
    )
    def test_is_test(self, path: str, plane: Plane, expected: bool) -> None:
        assert is_test(path, plane) is expected


# ---------------------------------------------------------------------------
# 3b. Exact self-selection and refusal (Requirements 1.2, 1.5, 3.4, 4.1)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExactSelfSelection:
    """A changed test file runs itself; a source change is never expanded."""

    def test_two_planes_two_buckets_no_map(self, tmp_path: Path) -> None:
        """2026-12-09 regression: test files in both planes, no map.

        The incident came from one mixed invocation; selection must hand the
        two planes two separate buckets, with no map present at all.
        """
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        assert runner._map_loaded is False

        selection = runner._select_tests(
            [
                "backend/tests/unit/test_maintenance/test_scoped_runner.py",
                "sam/tests/test_applicant_locale.py",
            ]
        )

        assert selection.backend == {
            "backend/tests/unit/test_maintenance/test_scoped_runner.py"
        }
        assert selection.sam == {"sam/tests/test_applicant_locale.py"}
        assert selection.frontend == set()
        assert selection.refusal is None
        assert not (selection.backend & selection.sam)

    def test_frontend_test_file_selects_itself(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))

        selection = runner._select_tests(["frontend/src/components/Widget.test.tsx"])

        assert selection.frontend == {"frontend/src/components/Widget.test.tsx"}
        assert selection.is_empty is False

    def test_source_change_without_map_is_refused(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))

        selection = runner._select_tests(["backend/src/services/banking.py"])

        assert selection.refusal is not None
        assert selection.refusal.startswith("REFUSED: no dependency map at ")
        assert "--build-map" in selection.refusal
        assert "--baseline" in selection.refusal
        assert selection.is_empty is True

    def test_sam_source_is_reported_not_guessed(self, tmp_path: Path) -> None:
        """SAM sources never resolve through the Flask heuristics (design D4)."""
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))

        selection = runner._select_tests(["sam/members/domain/config_status.py"])

        assert selection.refusal is None
        assert selection.is_empty is True
        assert selection.untested == [
            (
                "sam/members/domain/config_status.py",
                "SAM plane: not covered by the dependency map",
            )
        ]

    def test_non_code_path_is_informational_only(self, tmp_path: Path) -> None:
        """Docs/config changes run nothing and do not force a refusal."""
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))

        selection = runner._select_tests(
            [".kiro/specs/x/design.md", "scripts/hooks/pre-push"]
        )

        assert selection.refusal is None
        assert selection.is_empty is True
        assert [path for path, _reason in selection.untested] == [
            ".kiro/specs/x/design.md",
            "scripts/hooks/pre-push",
        ]

    def test_run_surfaces_the_refusal_without_running(self, tmp_path: Path) -> None:
        """Before T4.1 the refusal is recorded and logged, never silent."""
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))

        result = runner.run(["backend/src/services/banking.py"])

        assert result.refusal is not None
        assert result.backend_result is None
        assert result.tests_executed == 0


# ---------------------------------------------------------------------------
# 4. Selection with a dependency map (plane-confined)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSelectTestsWithMap:
    """A loaded map fills only the bucket of the plane that produced it."""

    def test_backend_selection(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={
                "backend/src/banking.py": [
                    "backend/tests/unit/test_banking.py",
                    "backend/tests/integration/test_banking_int.py",
                ],
                "backend/src/config.py": [
                    "backend/tests/unit/test_config.py",
                ],
            },
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)
        selection = runner._select_tests(["backend/src/banking.py"])

        assert selection.backend == {
            "backend/tests/unit/test_banking.py",
            "backend/tests/integration/test_banking_int.py",
        }
        assert selection.sam == set()
        assert selection.frontend == set()
        assert selection.untested == []
        assert selection.refusal is None

    def test_frontend_selection(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            frontend={
                "frontend/src/components/Widget.tsx": [
                    "frontend/src/components/Widget.test.tsx",
                ],
            },
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)
        selection = runner._select_tests(["frontend/src/components/Widget.tsx"])

        assert selection.backend == set()
        # vitest --related receives the *source* file, as before.
        assert selection.frontend == {"frontend/src/components/Widget.tsx"}
        assert selection.untested == []

    def test_unmapped_file_goes_to_untested(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(tmp_path / "dep-map.json")

        runner = ScopedTestRunner(dependency_map_path=map_path)
        selection = runner._select_tests(["backend/src/unknown.py"])

        assert selection.is_empty is True
        assert selection.untested == [
            ("backend/src/unknown.py", "no test mapped in the dependency map")
        ]
        assert selection.refusal is None

    def test_backend_map_entries_never_land_in_the_sam_bucket(
        self, tmp_path: Path
    ) -> None:
        """P2 at the selection level: a bucket only holds its own plane."""
        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={"backend/src/a.py": ["backend/tests/unit/test_a.py"]},
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)
        selection = runner._select_tests(["backend/src/a.py"])

        assert selection.backend == {"backend/tests/unit/test_a.py"}
        assert selection.sam == set()

    def test_mixed_backend_frontend_and_unmapped(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={"backend/src/a.py": ["backend/tests/unit/test_a.py"]},
            frontend={"frontend/src/B.tsx": ["frontend/src/B.test.tsx"]},
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)
        selection = runner._select_tests(
            ["backend/src/a.py", "frontend/src/B.tsx", "unknown/file.py"]
        )

        assert selection.backend == {"backend/tests/unit/test_a.py"}
        assert selection.frontend == {"frontend/src/B.tsx"}
        assert [path for path, _reason in selection.untested] == ["unknown/file.py"]


# ---------------------------------------------------------------------------
# 4b. One child per plane (Requirements 2.1-2.4, design D2)
# ---------------------------------------------------------------------------


class _RecordingRun:
    """`subprocess.run` stand-in that records argv/kwargs per child."""

    def __init__(self, outputs=None, returncodes=None):
        self.calls = []
        self._outputs = list(outputs or [])
        self._returncodes = list(returncodes or [])

    def __call__(self, argv, **kwargs):
        index = len(self.calls)
        self.calls.append((list(argv), dict(kwargs)))
        stdout = (
            self._outputs[index] if index < len(self._outputs) else "2 passed in 0.1s"
        )
        rc = self._returncodes[index] if index < len(self._returncodes) else 0
        return subprocess.CompletedProcess(
            args=argv, returncode=rc, stdout=stdout, stderr=""
        )


@pytest.mark.unit
class TestOneChildPerPlane:
    """The incident's shape: two planes, two test files, two processes."""

    def test_backend_and_sam_run_in_separate_processes(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun()

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(
                [
                    "backend/tests/unit/test_alpha.py",
                    "sam/tests/test_beta.py",
                ]
            )

        assert len(recorder.calls) == 2
        (be_argv, be_kwargs), (sam_argv, sam_kwargs) = recorder.calls

        assert be_kwargs["cwd"].endswith("/backend")
        assert sam_kwargs["cwd"].endswith("/sam")
        assert be_kwargs["env"] is None
        assert sam_kwargs["env"]["PYTHONPATH"].split(os.pathsep)[0] == str(_repo_root())

        # P1 at the process level: each argv holds only its own plane's paths.
        assert be_argv[:3] == [sys.executable, "-m", "pytest"]
        assert sam_argv[:3] == [sys.executable, "-m", "pytest"]

        be_paths = [arg for arg in be_argv if arg.endswith(".py")]
        sam_paths = [arg for arg in sam_argv if arg.endswith(".py")]
        assert be_paths == ["tests/unit/test_alpha.py"]
        assert sam_paths == ["tests/test_beta.py"]

        assert [plane.plane for plane in result.planes] == [Plane.FLASK, Plane.SAM]
        assert result.tests_executed == 4
        assert result.tests_failed == 0

    def test_only_the_selected_plane_is_spawned(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun()

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(["backend/tests/unit/test_solo.py"])

        assert len(recorder.calls) == 1
        assert result.planes[0].plane is Plane.FLASK

    def test_frontend_child_rebases_and_uses_frontend_cwd(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun(outputs=["3 passed (3)"])

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(["frontend/src/components/Widget.test.tsx"])

        ((argv, kwargs),) = recorder.calls
        assert kwargs["cwd"].endswith("/frontend")
        assert "src/components/Widget.test.tsx" in argv
        assert not any(arg.startswith("frontend/") for arg in argv)
        assert result.planes[0].plane is Plane.FRONTEND

    def test_both_planes_attempted_when_the_first_fails(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun(
            outputs=["3 failed in 0.1s", "2 passed in 0.1s"],
            returncodes=[1, 0],
        )

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(
                ["backend/tests/unit/test_alpha.py", "sam/tests/test_beta.py"]
            )

        assert len(recorder.calls) == 2
        assert [plane.returncode for plane in result.planes] == [1, 0]
        assert result.tests_failed == 3
        assert result.tests_passed == 2

    def test_refusal_spawns_no_child_and_exits_3(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun()

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(
                ["backend/src/services/thing.py", "backend/tests/unit/test_alpha.py"]
            )

        assert recorder.calls == []
        assert result.exit_code == 3
        assert result.refusal is not None
        assert result.planes == []

    def test_cli_returns_the_refusal_code(self, tmp_path: Path) -> None:
        recorder = _RecordingRun()

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            exit_code = main(
                ["--map", str(tmp_path / "missing.json"), "backend/src/thing.py"]
            )

        assert exit_code == 3
        assert recorder.calls == []


# ---------------------------------------------------------------------------

# 4c. Map lifecycle: resolve, build, persist (Requirements 3.1-3.3)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMapPathResolution:
    """The dependency-map path is anchored at the repository root."""

    def test_default_map_path_is_repo_rooted(self) -> None:
        expected = _repo_root() / "backend/tests/reports/dependency-map.json"
        assert resolve_map_path() == expected
        assert resolve_map_path(None) == expected
        assert ScopedTestRunner()._map_path == str(expected)

    def test_relative_override_resolves_against_the_root(self, monkeypatch) -> None:
        root = _repo_root()
        seen = set()

        for cwd in (root, root / "backend", root / "sam"):
            monkeypatch.chdir(cwd)
            seen.add(resolve_map_path("custom/map.json"))

        assert seen == {root / "custom/map.json"}

    def test_absolute_override_is_kept(self, tmp_path: Path) -> None:
        absolute = tmp_path / "map.json"
        assert resolve_map_path(absolute) == absolute

    def test_absolute_changed_path_is_rerooted(self) -> None:
        runner = ScopedTestRunner(dependency_map_path="/nonexistent/x.json")
        absolute = _repo_root() / "backend" / "tests" / "unit" / "test_alpha.py"

        assert runner._normalise(str(absolute)) == "backend/tests/unit/test_alpha.py"


@pytest.mark.unit
class TestBuildMapMode:
    """``--build-map`` writes the map the runner then finds (T3.2)."""

    def test_build_map_persists_a_parseable_map(self, tmp_path: Path, capsys) -> None:
        target = tmp_path / "map.json"
        canned = DependencyMap(
            backend={"backend/src/a.py": ["backend/tests/unit/test_a.py"]}
        )

        def fake_build(self, *args, **kwargs):
            # The real method leaves the built map on the mapper for save_map().
            self._map = canned
            return canned

        with patch.object(DependencyMapper, "build_backend_map", new=fake_build):
            exit_code = main(["--build-map", "--map", str(target)])

        assert exit_code == 0
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["backend"] == {"backend/src/a.py": ["backend/tests/unit/test_a.py"]}
        assert "version" in data and "generated_at" in data
        assert f"saved {target} (1 entries)" in capsys.readouterr().out

    def test_build_map_rejects_full(self) -> None:
        assert main(["--build-map", "--full"]) == 2

    def test_build_map_write_failure_returns_2(self, tmp_path: Path) -> None:
        canned = DependencyMap(backend={"backend/src/a.py": []})

        with (
            patch.object(DependencyMapper, "build_backend_map", return_value=canned),
            patch.object(
                DependencyMapper, "save_map", side_effect=OSError("disk full")
            ),
        ):
            exit_code = main(["--build-map", "--map", str(tmp_path / "m.json")])

        assert exit_code == 2


# ---------------------------------------------------------------------------

# 4d. Honest exit codes and the frozen summary (Requirements 4.3-4.6)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExitClassification:
    """The class comes from counts *and* rc - never from text alone (T0.2 §4)."""

    def _run_with(self, tmp_path: Path, output: str, returncode: int):
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun(outputs=[output], returncodes=[returncode])

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            return runner.run(["backend/tests/unit/test_alpha.py"])

    def test_rc1_with_failed_tests_is_exit_1(self, tmp_path: Path) -> None:
        result = self._run_with(tmp_path, "2 failed, 3 passed in 0.1s", returncode=1)

        assert result.exit_code == 1
        assert result.tests_failed == 2
        assert result.planes[0].outcome == "failed"

    def test_rc1_with_only_errors_is_exit_2(self, tmp_path: Path) -> None:
        """The T0.2 finding: a collection error can arrive as rc 1."""
        result = self._run_with(tmp_path, "1 error in 0.1s", returncode=1)

        assert result.exit_code == 2
        assert result.tests_failed == 0
        assert result.tests_errors == 1
        assert result.planes[0].outcome == "tooling_error"

    def test_rc2_is_exit_2(self, tmp_path: Path) -> None:
        result = self._run_with(tmp_path, "5 passed in 0.1s", returncode=2)

        assert result.exit_code == 2
        assert result.planes[0].outcome == "tooling_error"

    def test_rc1_without_counts_is_exit_2(self, tmp_path: Path) -> None:
        result = self._run_with(tmp_path, "", returncode=1)

        assert result.exit_code == 2

    def test_green_run_is_exit_0(self, tmp_path: Path) -> None:
        result = self._run_with(tmp_path, "5 passed in 0.1s", returncode=0)

        assert result.exit_code == 0
        assert result.planes[0].outcome == "passed"

    def test_tooling_error_outranks_a_failing_plane(self, tmp_path: Path) -> None:
        runner = ScopedTestRunner(dependency_map_path=str(tmp_path / "missing.json"))
        recorder = _RecordingRun(
            outputs=["1 failed in 0.1s", "3 passed in 0.1s"],
            returncodes=[1, 2],
        )

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            result = runner.run(
                ["backend/tests/unit/test_alpha.py", "sam/tests/test_beta.py"]
            )

        assert result.exit_code == 2
        assert [plane.outcome for plane in result.planes] == ["failed", "tooling_error"]

    def test_suppressed_child_output_warns(self, tmp_path: Path, caplog) -> None:
        """A green rc with no summary line is a warning, not a silent zero."""
        with caplog.at_level("WARNING"):
            self._run_with(tmp_path, "", returncode=0)

        assert any("reported no results" in record.message for record in caplog.records)


@pytest.mark.unit
class TestSummaryBlock:
    """The frozen summary shape (design §4)."""

    def _summary_key_lines(self, out: str) -> list[str]:
        prefixes = ("plane=", "untested=", "Failed:", "duration=", "exit=")
        return [
            line.strip()
            for line in out.splitlines()
            if line.strip().startswith(prefixes)
        ]

    def test_three_plane_lines_and_exit_last(self, tmp_path: Path, capsys) -> None:
        recorder = _RecordingRun(outputs=["2 passed in 0.1s"])

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            exit_code = main(
                [
                    "--map",
                    str(tmp_path / "missing.json"),
                    "backend/tests/unit/test_alpha.py",
                ]
            )

        out = capsys.readouterr().out
        keys = self._summary_key_lines(out)

        assert [k.split()[0] for k in keys if k.startswith("plane=")] == [
            "plane=flask",
            "plane=sam",
            "plane=frontend",
        ]
        assert keys[-1] == "exit=0"
        assert "Failed:" not in out
        assert exit_code == 0

    def test_tooling_result_has_no_failed_line(self, tmp_path: Path, capsys) -> None:
        recorder = _RecordingRun(outputs=["1 error in 0.1s"], returncodes=[1])

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            exit_code = main(
                [
                    "--map",
                    str(tmp_path / "missing.json"),
                    "backend/tests/unit/test_alpha.py",
                ]
            )

        out = capsys.readouterr().out

        assert exit_code == 2
        assert "Failed: 1" not in out
        assert "outcome=tooling_error" in out
        assert "exit=2" in out

    def test_failing_run_prints_the_failed_line(self, tmp_path: Path, capsys) -> None:
        recorder = _RecordingRun(
            outputs=["1 failed, 2 passed in 0.1s"], returncodes=[1]
        )

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            exit_code = main(
                [
                    "--map",
                    str(tmp_path / "missing.json"),
                    "backend/tests/unit/test_alpha.py",
                ]
            )

        out = capsys.readouterr().out

        assert exit_code == 1
        assert "Failed: 1" in out
        assert "exit=1" in out

    def test_refusal_block_shape(self, tmp_path: Path, capsys) -> None:
        recorder = _RecordingRun()

        with patch(
            "scripts.test_maintenance.scoped_runner.subprocess.run", new=recorder
        ):
            exit_code = main(
                ["--map", str(tmp_path / "missing.json"), "backend/src/services/a.py"]
            )

        out = capsys.readouterr().out
        keys = self._summary_key_lines(out)

        assert exit_code == 3
        assert recorder.calls == []
        assert "REFUSED: no dependency map at " in out
        assert "--build-map" in out and "--baseline" in out
        assert "reason=no usable dependency map" in out
        assert keys[-1] == "exit=3"
        assert "Failed:" not in out


# ---------------------------------------------------------------------------

# 5. pytest output parsing

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParsePytestSummary:
    """Test ``_parse_pytest_summary()`` with various output formats."""

    def test_passed_only(self) -> None:

        output = "5 passed in 1.23s"

        executed, passed, failed = _parse_pytest_summary(output)

        assert executed == 5

        assert passed == 5

        assert failed == 0

    def test_passed_and_failed(self) -> None:

        output = "3 passed, 2 failed in 2.50s"

        executed, passed, failed = _parse_pytest_summary(output)

        assert executed == 5

        assert passed == 3

        assert failed == 2

    def test_with_errors(self) -> None:

        output = "10 passed, 1 failed, 2 error in 5.00s"

        executed, passed, failed = _parse_pytest_summary(output)

        assert executed == 13

        assert passed == 10

        assert failed == 3  # 1 failed + 2 error

    def test_empty_output(self) -> None:

        executed, passed, failed = _parse_pytest_summary("")

        assert executed == 0

        assert passed == 0

        assert failed == 0

    def test_no_summary_line(self) -> None:

        output = "collecting ... \nsome random output\n"

        executed, passed, failed = _parse_pytest_summary(output)

        assert executed == 0

    def test_multiline_output(self) -> None:

        output = (
            "FAILED test_a.py::test_one\n"
            "FAILED test_b.py::test_two\n"
            "2 failed, 8 passed in 3.14s\n"
        )

        executed, passed, failed = _parse_pytest_summary(output)

        assert passed == 8

        assert failed == 2


# ---------------------------------------------------------------------------

# 6. vitest output parsing

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseVitestSummary:
    """Test ``_parse_vitest_summary()`` with various output formats."""

    def test_all_passed(self) -> None:

        output = "Tests  5 passed (5)"

        executed, passed, failed = _parse_vitest_summary(output)

        assert executed == 5

        assert passed == 5

        assert failed == 0

    def test_passed_and_failed(self) -> None:

        output = "Tests  3 passed | 2 failed (5)"

        executed, passed, failed = _parse_vitest_summary(output)

        assert executed == 5

        assert passed == 3

        assert failed == 2

    def test_empty_output(self) -> None:

        executed, passed, failed = _parse_vitest_summary("")

        assert executed == 0

        assert passed == 0

        assert failed == 0

    def test_no_total_in_parens(self) -> None:
        """When total is missing, executed = passed + failed."""

        output = "Tests  4 passed | 1 failed"

        executed, passed, failed = _parse_vitest_summary(output)

        assert executed == 5

        assert passed == 4

        assert failed == 1

    def test_only_failed(self) -> None:

        output = "Tests  3 failed (3)"

        executed, passed, failed = _parse_vitest_summary(output)

        assert executed == 3

        assert passed == 0

        assert failed == 3


# ---------------------------------------------------------------------------

# 7. main() function — CLI entry point

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMainFunction:
    """Test the CLI entry point with mocked subprocess."""

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_main_with_files(self, mock_run: MagicMock, tmp_path: Path) -> None:
        """Providing file arguments runs scoped tests."""

        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={"backend/src/mod.py": ["backend/tests/unit/test_mod.py"]},
        )

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="1 passed in 0.5s",
            stderr="",
        )

        exit_code = main(["--map", map_path, "backend/src/mod.py"])

        assert exit_code == 0

        assert mock_run.called

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_main_full_flag(self, mock_run: MagicMock, tmp_path: Path) -> None:
        """``--full`` runs the complete test suite."""

        map_path = _write_dep_map(tmp_path / "dep-map.json")

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="10 passed in 5.0s",
            stderr="",
        )

        exit_code = main(["--full", "--map", map_path])

        assert exit_code == 0

    def test_main_no_args_returns_2(self) -> None:
        """No arguments prints help and returns exit code 2."""

        exit_code = main([])

        assert exit_code == 2

    @patch("scripts.test_maintenance.scoped_runner._get_git_changed_files")
    def test_main_git_diff_no_changes(self, mock_git: MagicMock) -> None:
        """``--git-diff`` with no changes returns 0."""

        mock_git.return_value = []

        exit_code = main(["--git-diff"])

        assert exit_code == 0

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_main_with_failures_returns_1(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """When tests fail, main returns exit code 1."""

        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={"backend/src/mod.py": ["backend/tests/unit/test_mod.py"]},
        )

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="1 failed, 2 passed in 1.0s",
            stderr="",
        )

        exit_code = main(["--map", map_path, "backend/src/mod.py"])

        assert exit_code == 1


# ---------------------------------------------------------------------------

# 8. Edge cases

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEdgeCases:
    """Edge cases: empty changed files, all unmapped, mixed changes."""

    def test_empty_changed_files(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(tmp_path / "dep-map.json")
        runner = ScopedTestRunner(dependency_map_path=map_path)

        selection = runner._select_tests([])

        assert selection.is_empty is True
        assert selection.untested == []
        assert selection.refusal is None

    def test_all_files_unmapped(self, tmp_path: Path) -> None:
        map_path = _write_dep_map(tmp_path / "dep-map.json")
        runner = ScopedTestRunner(dependency_map_path=map_path)

        selection = runner._select_tests(["a.py", "b.py", "c.py"])

        assert selection.is_empty is True
        assert len(selection.untested) == 3

    def test_duplicate_tests_deduplicated(self, tmp_path: Path) -> None:
        """Two changed files mapping to the same test produce no duplicates."""

        map_path = _write_dep_map(
            tmp_path / "dep-map.json",
            backend={
                "backend/src/a.py": ["backend/tests/unit/test_shared.py"],
                "backend/src/b.py": ["backend/tests/unit/test_shared.py"],
            },
        )

        runner = ScopedTestRunner(dependency_map_path=map_path)

        selection = runner._select_tests(["backend/src/a.py", "backend/src/b.py"])

        # Should be a set with one entry, not duplicated
        assert len(selection.backend) == 1
        assert "backend/tests/unit/test_shared.py" in selection.backend

    def test_test_run_result_defaults(self) -> None:
        """TestRunResult has sensible defaults."""
        result = RunResult()

        assert result.tests_executed == 0

        assert result.tests_passed == 0

        assert result.tests_failed == 0

        assert result.untested_changes == []

        assert result.duration_seconds == 0.0

        assert result.backend_result is None

        assert result.frontend_result is None
        assert result.refusal is None

        assert result.planes == []

        assert result.exit_code == 0


# ---------------------------------------------------------------------------

# _get_git_changed_files

# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetGitChangedFiles:
    """Test git diff helper with mocked subprocess."""

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_returns_changed_files(self, mock_run: MagicMock) -> None:

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="backend/src/a.py\nbackend/src/b.py\n",
            stderr="",
        )

        result = _get_git_changed_files()

        assert result == ["backend/src/a.py", "backend/src/b.py"]

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_git_error_returns_empty(self, mock_run: MagicMock) -> None:

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="",
            stderr="fatal: not a git repo",
        )

        result = _get_git_changed_files()

        assert result == []

    @patch(
        "scripts.test_maintenance.scoped_runner.subprocess.run",
        side_effect=FileNotFoundError("git not found"),
    )
    def test_git_not_installed(self, mock_run: MagicMock) -> None:

        result = _get_git_changed_files()

        assert result == []

    @patch("scripts.test_maintenance.scoped_runner.subprocess.run")
    def test_empty_diff(self, mock_run: MagicMock) -> None:

        mock_run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="",
            stderr="",
        )

        result = _get_git_changed_files()

        assert result == []
