"""
Scoped Test Runner — change-based test selection
================================================

Runs only the tests affected by a set of changed files, using the dependency
map produced by :mod:`dependency_mapper`.  Selection is **plane-partitioned**
(Flask/MySQL, SAM, frontend) and exact: a changed test file selects itself, a
source change resolves through the map, and a source change that cannot be
resolved is **refused** with the command that fixes it — a change is never
expanded into its sibling directory's tests.

Supersedes Requirement 3.5 of the Test Maintenance Framework (the old "run
everything in the changed file's directory" fallback).  Spec:
``.kiro/specs/Common/Frameworks/test-maintenance-framework/scoped-runner-plane-safe-selection/``.

Backend tests are executed via ``pytest``; frontend tests via
``npx vitest --related``.  Only stdlib + :mod:`dependency_mapper` dependencies
are used.

Requirements: framework 3.1-3.5 (3.5 superseded) + plane-safe selection.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Optional

from .dependency_mapper import (
    DEFAULT_MAP_PATH,
    DependencyMap,
    DependencyMapper,
    repo_root,
    resolve_map_path,
    save_dependency_map,
)

logger = logging.getLogger(__name__)


# Default path for the persisted dependency map JSON.

_DEFAULT_MAP_PATH = DEFAULT_MAP_PATH


# Timeout for individual test runner processes (seconds).

_TEST_TIMEOUT = 600

# On Windows, npx must be invoked as 'npx.cmd' without shell=True.
_NPX = "npx.cmd" if platform.system() == "Windows" else "npx"

# ---------------------------------------------------------------------------
# Planes and selection (design §3)
# ---------------------------------------------------------------------------


class Plane(str, Enum):
    """The execution plane a repository path belongs to (steering 34/35)."""

    FLASK = "flask"
    SAM = "sam"
    FRONTEND = "frontend"
    OTHER = "other"


# Path prefix -> plane.  Checked in order; a path belongs to at most one plane.
_PLANE_PREFIXES: tuple[tuple[str, Plane], ...] = (
    ("backend/", Plane.FLASK),
    ("sam/", Plane.SAM),
    ("frontend/", Plane.FRONTEND),
)

# vitest test-file suffixes (steering 33).
_FRONTEND_TEST_SUFFIXES = (".test.ts", ".test.tsx")

# Frozen refusal text (design §4, contract v1): names the map and both builders.
_NO_MAP_REFUSAL = (
    "REFUSED: no dependency map at {map_path}; build it with "
    "'python -m backend.scripts.test_maintenance.scoped_runner --build-map' "
    "(or 'python -m backend.scripts.test_maintenance.scanner --baseline')"
)

# Reasons recorded against a change the runner will not run (free text).
_REASON_SAM_NOT_MAPPED = "SAM plane: not covered by the dependency map"
_REASON_OTHER_PATH = "not a test-bearing path (docs/config)"
_REASON_NO_MAPPED_TEST = "no test mapped in the dependency map"


def _normalise_path(path: str) -> str:
    """Return *path* in forward-slash, root-relative form."""
    normalised = str(Path(path)).replace("\\", "/")
    return normalised.removeprefix("./")


def classify(path: str) -> Plane:
    """Return the :class:`Plane` *path* belongs to (design §3).

    Classification is by path prefix only, so it is independent of the process
    working directory.
    """
    normalised = _normalise_path(path)
    for prefix, plane in _PLANE_PREFIXES:
        if normalised.startswith(prefix):
            return plane
    return Plane.OTHER


def is_test(path: str, plane: Plane) -> bool:
    """True when *path* is itself a test file of *plane* (design §3).

    This is the exact, map-free half of selection: a changed test file always
    runs itself.
    """
    normalised = _normalise_path(path)
    name = PurePosixPath(normalised).name
    if plane is Plane.FLASK:
        return (
            normalised.startswith("backend/tests/")
            and name.startswith("test_")
            and name.endswith(".py")
        )
    if plane is Plane.SAM:
        return (
            normalised.startswith("sam/tests/")
            and name.startswith("test_")
            and name.endswith(".py")
        )
    if plane is Plane.FRONTEND:
        return name.endswith(_FRONTEND_TEST_SUFFIXES)
    return False





# ---------------------------------------------------------------------------
# Workspace paths and child environments (design §4 "Path base")
# ---------------------------------------------------------------------------


def _repo_root() -> Path:
    """Return the repository root, derived from this module's location.

    Never ``os.getcwd()``: the runner is invoked from the repo root *and* from
    ``backend/`` (pre-push), and both must resolve the same map and the same
    plane directories.
    """
    # backend/scripts/test_maintenance/scoped_runner.py -> <repo>
    return repo_root()


# Directory of each plane, relative to the repository root.
_PLANE_DIRS = {
    Plane.FLASK: "backend",
    Plane.SAM: "sam",
    Plane.FRONTEND: "frontend",
}


def _rebase_paths(paths: list[str], plane: Plane) -> list[str]:
    """Re-base repo-root-relative *paths* onto the plane directory.

    pytest/vitest resolve arguments against the child's cwd, so a selection
    stored as ``backend/tests/unit/test_x.py`` must reach the flask child as
    ``tests/unit/test_x.py``.
    """
    prefix = f"{_PLANE_DIRS[plane]}/"
    return [path.removeprefix(prefix) for path in paths]


def _plane_env(plane: Plane, root: Path) -> dict[str, str] | None:
    """Return the child environment for *plane* (``None`` = inherit).

    The SAM plane gets the repository root on ``PYTHONPATH`` so its tests import
    ``members.*`` exactly as the SAM suite does (``sam/pytest.ini``); the flask
    plane inherits, and resolves ``src.*`` from ``backend/tests/conftest.py``.
    """
    if plane is not Plane.SAM:
        return None

    env = dict(os.environ)
    inherited = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join(
        [str(root)] + ([inherited] if inherited else [])
    )
    return env


def _pytest_counts(output: str) -> tuple[int, int, int, int]:
    """Return ``(executed, passed, failed, errors)`` from pytest ``-q`` output.

    Errors are counted separately from failures so the exit class can tell a
    tooling problem from a red test (design §4 rule 1); ``_parse_pytest_summary``
    keeps its 3-tuple shape for the existing callers.
    """
    passed = sum(int(m.group(1)) for m in re.finditer(r"(\d+)\s+passed", output))
    failed = sum(int(m.group(1)) for m in re.finditer(r"(\d+)\s+failed", output))
    errors = sum(int(m.group(1)) for m in re.finditer(r"(\d+)\s+error", output))
    return passed + failed + errors, passed, failed, errors

# ---------------------------------------------------------------------------

def _classify_plane_outcome(plane_result: PlaneResult) -> str:
    """Return the plane's outcome class from its counts **and** return code.

    ``failed > 0`` is a red test whatever the rc; otherwise an ``errors`` count
    or a non-{0,1} rc is tooling (design §4 rule 1 — a collection/session/guard
    error can arrive as rc ``1``, verified in T0.2).
    """
    if plane_result.returncode is None:
        return "skipped"
    if plane_result.failed:
        return "failed"
    if plane_result.errors:
        return "tooling_error"
    return "passed" if plane_result.returncode == 0 else "tooling_error"


def _stamp_outcome(plane_result: PlaneResult) -> PlaneResult:
    """Set ``outcome`` on *plane_result* and return it."""
    plane_result.outcome = _classify_plane_outcome(plane_result)
    return plane_result


def _exit_code_from_planes(planes: list[PlaneResult]) -> int:
    """Runner exit code from the plane outcomes (contract §4 precedence)."""
    if any(plane.outcome == "tooling_error" for plane in planes):
        return 2
    if any(plane.outcome == "failed" for plane in planes):
        return 1
    return 0

# Data structures

# ---------------------------------------------------------------------------


@dataclass
class PlaneResult:
    """Outcome of one plane's child process (design §5).

    ``outcome``/``detail`` are wired by T4.2/T4.3; until then ``returncode`` and
    the parsed counts carry the information.
    """

    plane: Plane
    selected: int = 0
    executed: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    returncode: int | None = None
    outcome: str = "skipped"
    detail: str = ""
    process: subprocess.CompletedProcess | None = None


@dataclass
class RunResult:
    """Result of a scoped (or full) test run."""

    backend_result: subprocess.CompletedProcess | None = None
    frontend_result: subprocess.CompletedProcess | None = None
    planes: list[PlaneResult] = field(default_factory=list)
    untested_changes: list[tuple[str, str]] = field(default_factory=list)
    refusal: str | None = None
    exit_code: int = 0
    duration_seconds: float = 0.0

    @property
    def tests_executed(self) -> int:
        """Executed count, aggregated over the plane children."""
        return sum(plane.executed for plane in self.planes)

    @property
    def tests_passed(self) -> int:
        """Passed count, aggregated over the plane children."""
        return sum(plane.passed for plane in self.planes)

    @property
    def tests_failed(self) -> int:
        """Real test failures, aggregated over the plane children.

        Collection/session errors are counted in ``errors``, not here: they map
        to the tooling exit class, never to "tests failed" (design §4 rule 1).
        """
        return sum(plane.failed for plane in self.planes)

    @property
    def tests_errors(self) -> int:
        """Collection/session errors, aggregated over the plane children."""
        return sum(plane.errors for plane in self.planes)


@dataclass
class Selection:
    """Plane-partitioned outcome of scoped test selection (design §3).

    ``untested`` pairs a path with the *reason* it cannot run, so a reader can
    tell "the SAM plane is not mapped" from "no test in the map covers this".
    ``refusal`` carries the actionable message when scoping is impossible; it is
    set instead of guessing (never a directory expansion).
    """

    backend: set[str] = field(default_factory=set)
    sam: set[str] = field(default_factory=set)
    frontend: set[str] = field(default_factory=set)
    untested: list[tuple[str, str]] = field(default_factory=list)
    refusal: str | None = None

    @property
    def is_empty(self) -> bool:
        """True when nothing at all would run."""
        return not (self.backend or self.sam or self.frontend)


# ---------------------------------------------------------------------------
# ScopedTestRunner
# ---------------------------------------------------------------------------

class ScopedTestRunner:

    """Executes tests scoped to changed files.


    Uses the dependency map JSON produced by

    :class:`~backend.scripts.test_maintenance.dependency_mapper.DependencyMapper`

    to resolve which test files correspond to a set of changed source files.

    When the map is missing or corrupted, only exact self-selection is possible

    (a changed test file runs itself); a source change that cannot be resolved is

    refused rather than expanded into its directory's tests.
    """


    def __init__(self, dependency_map_path: str = None) -> None:

        self._map_path = str(resolve_map_path(dependency_map_path))

        self._dep_map: Optional[DependencyMap] = None

        self._map_loaded = False

        self._load_dependency_map()


    # -- public API ---------------------------------------------------------


    def run(
        self,
        changed_files: list[str],
        full: bool = False,
    ) -> RunResult:
        """Run tests for changed files.

        Args:
            changed_files: List of changed file paths (relative to project root).
            full: If ``True``, run the complete test suite instead.

        Returns:
            A :class:`RunResult` summarising the execution.
        """
        start = time.monotonic()

        if full:
            return self._run_full_suite(start)

        normalised = [self._normalise(f) for f in changed_files]
        selection = self._select_tests(normalised)

        result = RunResult(
            untested_changes=list(selection.untested),
            refusal=selection.refusal,
        )

        # Refuse-first (Requirement 4.1): a refusal never spawns a child.
        if selection.refusal is not None:
            logger.error("%s", selection.refusal)
            result.exit_code = 3
            result.duration_seconds = round(time.monotonic() - start, 2)
            return result

        # One child per plane, fixed order, each under its own cwd/env (design D2).
        # Every selected plane is attempted, even when an earlier one fails.
        if selection.backend:
            result.planes.append(self._run_backend_tests(sorted(selection.backend)))

        if selection.sam:
            result.planes.append(self._run_sam_tests(sorted(selection.sam)))

        if selection.frontend:
            result.planes.append(
                self._run_frontend_tests(sorted(selection.frontend))
            )

        for plane_result in result.planes:
            if plane_result.plane is Plane.FLASK:
                result.backend_result = plane_result.process
            elif plane_result.plane is Plane.FRONTEND:
                result.frontend_result = plane_result.process

        result.exit_code = _exit_code_from_planes(result.planes)
        result.duration_seconds = round(time.monotonic() - start, 2)
        return result


    # -- subprocess wrappers (one child per plane) --------------------------

    def _run_backend_tests(self, test_files: list[str]) -> PlaneResult:
        """Run the single FLASK-plane pytest child."""
        # Only -x is added: verbosity comes from backend/pytest.ini (its `-v`
        # plus our `-q` cancelled out; adding `-q` on top of an ini that sets
        # `-q` yields `-qq`, which deletes the summary line we parse).
        return self._run_pytest_plane(
            Plane.FLASK,
            pytest_args=["-x"],
            test_files=test_files,
        )

    def _run_sam_tests(self, test_files: list[str]) -> PlaneResult:
        """Run the single SAM-plane pytest child (repo root on ``PYTHONPATH``)."""
        # See _run_backend_tests: no verbosity flag, sam/pytest.ini sets `-q`.
        return self._run_pytest_plane(
            Plane.SAM,
            pytest_args=["-x"],
            test_files=test_files,
        )

    def _run_pytest_plane(
        self,
        plane: Plane,
        pytest_args: list[str],
        test_files: list[str],
    ) -> PlaneResult:
        """Spawn *plane*'s one pytest child under that plane's own ``cwd``/env.

        ``test_files`` are repo-root-relative and are re-based onto the plane
        directory, because pytest resolves arguments against the cwd (design §4).
        """
        root = _repo_root()
        argv = [
            sys.executable,
            "-m",
            "pytest",
            *pytest_args,
            *_rebase_paths(sorted(test_files), plane),
        ]
        cwd = str(root / _PLANE_DIRS[plane])
        env = _plane_env(plane, root)

        logger.info("Running %s tests (cwd=%s): %s", plane.value, cwd, " ".join(argv))

        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=_TEST_TIMEOUT,
                cwd=cwd,
                env=env,
                check=False,
            )
        except FileNotFoundError:
            return self._spawn_failure(
                plane, len(test_files), "pytest not found. Install with: pip install pytest"
            )
        except subprocess.TimeoutExpired:
            return self._spawn_failure(
                plane,
                len(test_files),
                f"Test execution timed out after {_TEST_TIMEOUT}s",
            )

        executed, passed, failed, errors = _pytest_counts(proc.stdout or "")
        if test_files and not executed and proc.returncode == 0:
            # A green rc with no parseable summary means the child's output was
            # suppressed (e.g. `-qq`), not that it ran nothing — say so loudly.
            logger.warning(
                "plane=%s: %d file(s) selected but pytest reported no results; "
                "counts are unreliable (is its output suppressed?)",
                plane.value,
                len(test_files),
            )
        return _stamp_outcome(
            PlaneResult(
                plane=plane,
                selected=len(test_files),
                executed=executed,
                passed=passed,
                failed=failed,
                errors=errors,
                returncode=proc.returncode,
                process=proc,
            )
        )

    def _run_frontend_tests(self, changed_files: list[str]) -> PlaneResult:
        """Run the single FRONTEND-plane vitest child (``--related``)."""
        return self._spawn_vitest(
            ["vitest", "--related", "--run"]
            + _rebase_paths(sorted(changed_files), Plane.FRONTEND),
            selected=len(changed_files),
        )

    def _spawn_vitest(self, vitest_args: list[str], selected: int) -> PlaneResult:
        """Spawn vitest under ``frontend/`` with the given argument tail."""
        cwd = str(_repo_root() / _PLANE_DIRS[Plane.FRONTEND])
        argv = [_NPX, *vitest_args]

        logger.info("Running frontend tests (cwd=%s): %s", cwd, " ".join(argv))

        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=_TEST_TIMEOUT,
                cwd=cwd,
                check=False,
            )
        except FileNotFoundError:
            return self._spawn_failure(
                Plane.FRONTEND,
                selected,
                "vitest not found. Install with: npm install -D vitest",
            )
        except subprocess.TimeoutExpired:
            return self._spawn_failure(
                Plane.FRONTEND,
                selected,
                f"Test execution timed out after {_TEST_TIMEOUT}s",
            )

        executed, passed, failed = _parse_vitest_summary(proc.stdout or "")
        return _stamp_outcome(
            PlaneResult(
                plane=Plane.FRONTEND,
                selected=selected,
                executed=executed,
                passed=passed,
                failed=failed,
                returncode=proc.returncode,
                process=proc,
            )
        )

    @staticmethod
    def _spawn_failure(plane: Plane, selected: int, detail: str) -> PlaneResult:
        """A plane whose child could not start or timed out (rc 2, no counts)."""
        logger.error("%s", detail)
        return _stamp_outcome(
            PlaneResult(
                plane=plane,
                selected=selected,
                returncode=2,
                detail=detail,
            )
        )



    # -- private helpers: test selection ------------------------------------


    def _select_tests(self, changed_files: list[str]) -> Selection:
        """Partition *changed_files* into per-plane test selections (design §3).

        Supersedes Requirement 3.5 of the framework (the old directory
        fallback): a source change is never expanded into its sibling
        directory's tests.  It resolves through the map, is reported with a
        reason, or — when the map cannot help — is refused via
        :attr:`Selection.refusal`.

        Invariants (design §6):
          * every selected test path stays inside the plane that produced it;
          * ``Plane.SAM`` sources never select tests through the Flask
            heuristics (the map does not cover ``sam/``);
          * a changed test file selects itself exactly, with or without a map.
        """
        backend: set[str] = set()
        sam: set[str] = set()
        frontend: set[str] = set()
        untested: list[tuple[str, str]] = []
        unresolved_code: list[str] = []

        for f in changed_files:
            plane = classify(f)

            # 1. A changed test file is its own exact coverage (map-free).
            if is_test(f, plane):
                if plane is Plane.FLASK:
                    backend.add(f)
                elif plane is Plane.SAM:
                    sam.add(f)
                else:
                    frontend.add(f)
                continue

            # 2. SAM sources are reported, never guessed (design D4).
            if plane is Plane.SAM:
                untested.append((f, _REASON_SAM_NOT_MAPPED))
                continue

            # 3. Paths outside the test-bearing planes carry no expectation.
            if plane is Plane.OTHER:
                untested.append((f, _REASON_OTHER_PATH))
                continue

            # 4. Map lookup, confined to the plane's own bucket.
            mapped = None
            if self._dep_map is not None:
                if plane is Plane.FLASK:
                    mapped = self._dep_map.backend.get(f)
                else:  # Plane.FRONTEND
                    mapped = self._dep_map.frontend.get(f)

            if mapped:
                if plane is Plane.FLASK:
                    # P2: a map entry may never leave its plane. The mapper only
                    # writes flask-plane tests; an inconsistent entry is dropped
                    # rather than allowed to pollute another process.
                    safe = {t for t in mapped if classify(t) is Plane.FLASK}
                    dropped = len(mapped) - len(safe)
                    if dropped:
                        logger.warning(
                            "Dropping %d dependency-map entr%s for %s: not in the "
                            "flask plane",
                            dropped,
                            "y" if dropped == 1 else "ies",
                            f,
                        )
                    if safe:
                        backend.update(safe)
                        continue
                else:
                    # vitest --related wants the *source* file.
                    frontend.add(f)
                    continue

            unresolved_code.append(f)

        if not self._map_loaded and unresolved_code:
            return Selection(
                backend=backend,
                sam=sam,
                frontend=frontend,
                untested=untested,
                refusal=_NO_MAP_REFUSAL.format(map_path=self._map_path),
            )

        untested.extend((f, _REASON_NO_MAPPED_TEST) for f in unresolved_code)
        return Selection(
            backend=backend,
            sam=sam,
            frontend=frontend,
            untested=sorted(untested),
        )


    # -- private helpers: full suite ----------------------------------------


    def _run_full_suite(self, start: float) -> RunResult:
        """Run the complete backend and frontend suites (``--full``)."""
        result = RunResult()

        backend = self._run_pytest_plane(
            Plane.FLASK,
            pytest_args=["-q", "--tb=short", "--ignore=tests/manual"],
            test_files=[],
        )
        result.planes.append(backend)
        result.backend_result = backend.process

        frontend = self._spawn_vitest(["vitest", "--run"], selected=0)
        result.planes.append(frontend)
        result.frontend_result = frontend.process

        result.exit_code = _exit_code_from_planes(result.planes)
        result.duration_seconds = round(time.monotonic() - start, 2)
        return result


    # -- private helpers: dependency map loading ----------------------------


    def _load_dependency_map(self) -> None:

        """Load the dependency map JSON, or set fallback mode on failure."""

        path = Path(self._map_path)

        if not path.is_file():

            logger.warning(

                "Dependency map not found at %s — exact self-selection only "
                "(source changes will be refused).",

                self._map_path,

            )
            return


        try:

            data = json.loads(path.read_text(encoding="utf-8"))

            self._dep_map = DependencyMap(

                backend=data.get("backend", {}),

                frontend=data.get("frontend", {}),

                untested=data.get("untested", []),

            )

            self._map_loaded = True

            logger.info("Loaded dependency map (version %s).", data.get("version"))

        except (json.JSONDecodeError, KeyError, TypeError) as exc:

            logger.warning(

                "Failed to parse dependency map at %s (%s) — treated as absent.",

                self._map_path,

                exc,

            )




    # -- private helpers: utilities -----------------------------------------


    @staticmethod
    def _normalise(path: str) -> str:
        """Normalise *path* to root-relative, forward-slash form.

        Relative input is taken as root-relative (the documented form); an
        absolute path under the repository is re-rooted, so classification is
        identical however the caller expressed the path.
        """
        candidate = Path(path)
        if candidate.is_absolute():
            try:
                return candidate.resolve().relative_to(_repo_root()).as_posix()
            except ValueError:
                return candidate.resolve().as_posix()
        return _normalise_path(path)



# ---------------------------------------------------------------------------

# Output parsers

# ---------------------------------------------------------------------------


def _parse_pytest_summary(output: str) -> tuple[int, int, int]:

    """Extract (executed, passed, failed) from pytest ``-q`` output.


    Typical last line: ``5 passed, 2 failed in 1.23s``
    """

    executed = 0

    passed = 0

    failed = 0


    # Match patterns like "5 passed", "2 failed", "1 error"

    for match in re.finditer(r"(\d+)\s+(passed|failed|error)", output):

        count = int(match.group(1))

        kind = match.group(2)

        executed += count

        if kind == "passed":

            passed += count

        elif kind in ("failed", "error"):

            failed += count


    return executed, passed, failed



def _parse_vitest_summary(output: str) -> tuple[int, int, int]:

    """Extract (executed, passed, failed) from vitest output.


    Typical lines:

        ``Tests  5 passed | 1 failed (6)``

        ``Tests  3 passed (3)``
    """

    executed = 0

    passed = 0

    failed = 0


    pass_match = re.search(r"(\d+)\s+passed", output)

    fail_match = re.search(r"(\d+)\s+failed", output)

    total_match = re.search(r"\((\d+)\)", output)


    if pass_match:

        passed = int(pass_match.group(1))

    if fail_match:

        failed = int(fail_match.group(1))

    if total_match:

        executed = int(total_match.group(1))

    else:

        executed = passed + failed


    return executed, passed, failed



# ---------------------------------------------------------------------------

# Git helpers

# ---------------------------------------------------------------------------


def _get_git_changed_files() -> list[str]:

    """Return files changed relative to HEAD using ``git diff``."""

    try:

        proc = subprocess.run(

            ["git", "diff", "--name-only", "HEAD"],

            capture_output=True,

            text=True,

            timeout=30,

        )

        if proc.returncode != 0:

            logger.error("git diff failed: %s", proc.stderr.strip())

            return []

        return [

            line.strip()

            for line in proc.stdout.splitlines()

            if line.strip()

        ]

    except FileNotFoundError:

        logger.error("git is not installed or not on PATH.")

        return []

    except subprocess.TimeoutExpired:

        logger.error("git diff timed out.")

        return []



# ---------------------------------------------------------------------------

# CLI

# ---------------------------------------------------------------------------


def _build_and_save_map(map_path: str | Path | None = None) -> int:
    """Build and persist the backend dependency map (``--build-map``, design §4).

    Returns the process exit code: ``0`` saved, ``2`` could not write.
    """
    root = repo_root()
    mapper = DependencyMapper()

    try:
        dep_map = mapper.build_backend_map(
            source_dir=str(root / "backend" / "src"),
            test_dir=str(root / "backend" / "tests"),
        )
        target = save_dependency_map(mapper, map_path)
    except OSError as exc:
        print(f"ERROR: could not write the dependency map: {exc}", file=sys.stderr)
        return 2

    print(f"saved {target} ({len(dep_map.backend)} entries)")
    return 0

def _summary_lines(result: RunResult) -> list[str]:
    """Return the frozen summary lines (design §4) for *result*.

    Exactly three ``plane=`` lines in the fixed order FLASK/SAM/FRONTEND, one
    ``untested=`` line per unrunnable change, then the additive ``Failed:`` /
    ``duration=`` lines, with ``exit=`` last. ``Failed: <n>`` appears only for
    real failing tests — never for a tooling result or a refusal.
    """
    by_plane = {plane_result.plane: plane_result for plane_result in result.planes}
    lines: list[str] = []

    if result.refusal is not None:
        lines.append(result.refusal)

    for plane in (Plane.FLASK, Plane.SAM, Plane.FRONTEND):
        plane_result = by_plane.get(plane)
        if plane_result is None:
            plane_result = PlaneResult(plane=plane)

        rc = "-" if plane_result.returncode is None else str(plane_result.returncode)
        fields = [
            f"plane={plane.value}",
            f"selected={plane_result.selected}",
            f"executed={plane_result.executed}",
            f"passed={plane_result.passed}",
            f"failed={plane_result.failed}",
            f"errors={plane_result.errors}",
            f"rc={rc}",
            f"outcome={plane_result.outcome}",
        ]
        if plane_result.detail:
            fields.append(f"detail={plane_result.detail}")
        if result.refusal is not None:
            fields.append("reason=no usable dependency map")
        lines.append("  " + "  ".join(fields))

    for path, reason in result.untested_changes:
        lines.append(f"  untested={path} ({reason})")

    if result.tests_failed:
        lines.append(f"  Failed: {result.tests_failed}")

    lines.append(f"  duration={result.duration_seconds}s")
    lines.append(f"  exit={result.exit_code}")
    return lines

def _build_parser() -> argparse.ArgumentParser:

    """Build the argument parser for the CLI."""

    parser = argparse.ArgumentParser(

        prog="scoped_runner",

        description="Run tests scoped to changed files.",

    )

    parser.add_argument(

        "files",

        nargs="*",

        help="Changed file paths (relative to project root).",

    )

    parser.add_argument(

        "--full",

        action="store_true",

        default=False,

        help="Run the complete test suite instead of scoped tests.",

    )

    parser.add_argument(

        "--git-diff",

        action="store_true",

        default=False,

        dest="git_diff",

        help="Auto-detect changed files from git diff HEAD.",

    )

    parser.add_argument(

        "--map",

        default=None,

        dest="map_path",

        help="Path to the dependency map JSON file.",

    )

    parser.add_argument(

        "--build-map",

        action="store_true",

        default=False,

        dest="build_map",

        help="Build and persist the dependency map, then exit.",

    )
    return parser



def main(argv: list[str] | None = None) -> int:

    """CLI entry point.


    Returns:

        Exit code: 0 = all tests passed, 1 = failures, 2 = runner error.
    """

    logging.basicConfig(

        level=logging.INFO,

        format="%(levelname)s: %(message)s",

    )


    parser = _build_parser()

    args = parser.parse_args(argv)


    if args.build_map:

        if args.full:

            parser.print_usage()

            print("error: --build-map and --full are mutually exclusive")

            return 2

        return _build_and_save_map(args.map_path)


    # Determine changed files.

    changed_files: list[str] = []

    if args.full:

        # --full ignores file arguments.
        pass

    elif args.git_diff:

        changed_files = _get_git_changed_files()

        if not changed_files:

            print("No changed files detected from git diff.")

            return 0

        print(f"Detected {len(changed_files)} changed file(s) from git.")

    elif args.files:

        changed_files = args.files

    else:

        parser.print_help()

        return 2


    runner = ScopedTestRunner(dependency_map_path=args.map_path)

    result = runner.run(changed_files=changed_files, full=args.full)


    # Print the frozen summary block (design §4): stdout, `exit=` last.
    print()
    print("=" * 60)
    print("Scoped Test Runner — Summary")
    print("=" * 60)
    for line in _summary_lines(result):
        print(line)
    print("=" * 60)

    return result.exit_code



if __name__ == "__main__":

    sys.exit(main())

