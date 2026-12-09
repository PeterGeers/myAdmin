"""
PreTokenGen layer packaging assertion - the vendored ``auth.*`` closure is COMPLETE.

2026-12-09 incident: ``backend/src/auth/cognito_utils.py`` imports
``auth.cognito_base64`` / ``auth.cognito_responses`` / ``auth.cognito_roles`` (added in
``cbb6c18a``), but ``sam/pretokengen/layer/Makefile`` vendored only ``cognito_utils`` plus
the two entitlement modules. The gap stayed inert while the deployed layer predated that
refactor; the first ``sam deploy`` afterwards shipped the incomplete layer and every Cognito
login in TEST failed with ``Unable to import module 'sam.pretokengen.handler': No module
named 'auth.cognito_base64'``.

These are BUILD assertions against the Makefile recipe (steering 39 change-with-tests): they
pin the packaging contract without running the slow pip-install build, so a future edit that
drops a module from the closure fails here instead of breaking token issuance.

Validates: steering 35 (SAM layer least-surface) + the 2026-12-09 login regression.
"""

from __future__ import annotations

import ast
import os
import re

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
_MAKEFILE = os.path.join(_REPO_ROOT, "sam", "pretokengen", "layer", "Makefile")
_AUTH_DIR = os.path.join(_REPO_ROOT, "backend", "src", "auth")

# The modules the Lambda handler imports directly from the shared auth package; the
# transitive ``auth.*`` closure is walked from here (do not hand-maintain the full set).
_ENTRY_AUTH_MODULES = (
    "cognito_utils",
    "entitlement_claim_codec",
    "entitlement_resolver",
)

# The exact three that were missing when TEST login broke.
_HELPERS_THAT_BROKE_LOGIN = ("cognito_base64", "cognito_responses", "cognito_roles")


def _makefile_text() -> str:
    with open(_MAKEFILE, encoding="utf-8") as fh:
        return fh.read()


def _recipe_lines() -> list[str]:
    """The Makefile's executed recipe lines (tab-indented); comments are dropped.

    A recipe line is prefixed with a hard TAB. Comment lines are NOT executed, so a module
    named only in an explanatory comment must not count as "the build ships it".
    """
    lines: list[str] = []
    for raw in _makefile_text().splitlines():
        if not raw.startswith("\t"):
            continue
        stripped = raw.lstrip("\t")
        if stripped.lstrip().startswith("#"):
            continue
        lines.append(stripped)
    return lines


def _vendored_python_paths() -> set[str]:
    """Layer-relative paths (``auth/x.py``) that an executed ``cp`` writes under python/."""
    pattern = re.compile(r'"[^"]*/python/([^"]+)"')
    paths: set[str] = set()
    for line in _recipe_lines():
        if not line.startswith("cp "):
            continue
        match = pattern.search(line)
        if match:
            paths.add(match.group(1))
    return paths


def _auth_imports(module: str) -> set[str]:
    """Sibling ``auth.*`` submodules imported at MODULE level by ``auth/<module>.py``.

    Only the module's top-level statements count: those are the imports that execute when
    the Lambda imports the handler, i.e. exactly what must be present in the layer for the
    cold start to survive. Function-level (lazy) imports are deliberately excluded - they
    belong to call paths the PreTokenGen handler never takes (token verification, Flask
    decorators, role caches). One of them imports ``flask``, so vendoring every transitively
    mentioned module would breach the layer's least-surface rule and inject the Flask plane.
    """
    path = os.path.join(_AUTH_DIR, f"{module}.py")
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    found: set[str] = set()
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module == "auth":
            found.update(alias.name for alias in node.names)
        elif (node.module or "").startswith("auth."):
            found.add(node.module.split(".", 1)[1])
    return found


def _auth_closure() -> set[str]:
    """Transitive module-level ``auth.*`` closure of the handler's entry imports."""
    closure: set[str] = set()
    pending = list(_ENTRY_AUTH_MODULES)
    while pending:
        module = pending.pop()
        if module in closure:
            continue
        closure.add(module)
        pending.extend(_auth_imports(module) - closure)
    return closure


def test_every_auth_module_in_the_handler_closure_is_vendored():
    """Each module reachable from the handler's auth imports has its own ``cp`` line."""
    vendored = _vendored_python_paths()
    missing = sorted(m for m in _auth_closure() if f"auth/{m}.py" not in vendored)
    assert missing == [], (
        "The PreTokenGen layer must vendor the FULL auth.* closure the handler imports; "
        f"missing from the Makefile recipe: {missing!r}. This is the 2026-12-09 regression "
        "that broke Cognito login in TEST (No module named 'auth.cognito_base64')."
    )


def test_the_three_helpers_that_broke_login_are_vendored():
    """Explicit guard for the exact modules behind the 2026-12-09 outage."""
    vendored = _vendored_python_paths()
    missing = [m for m in _HELPERS_THAT_BROKE_LOGIN if f"auth/{m}.py" not in vendored]
    assert missing == [], f"Regression guard: these auth helpers must ship: {missing!r}"


def test_top_level_domain_errors_module_is_vendored():
    """``services/module_registry.py`` imports top-level ``domain_errors`` (not services.*)."""
    vendored = _vendored_python_paths()
    assert "domain_errors.py" in vendored, (
        "services.module_registry imports `domain_errors` as a TOP-LEVEL module, so the "
        "layer must ship domain_errors.py at python/ root; otherwise the handler raises "
        "ModuleNotFoundError: No module named 'domain_errors'."
    )
