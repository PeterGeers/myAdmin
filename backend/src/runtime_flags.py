"""Runtime startup flags for the Flask entrypoint.

Deliberately separate from ``app.py``: importing ``app`` has side effects
(blueprint registration, service construction, AWS clients), so a pure flag
resolver that a unit test can call must not drag that import graph in.

Introduced by ``.kiro/specs/Common/Security/security-assessment-2026-12-08``
task 2 (RT-5).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

#: Values that mean "on" for a boolean env var (the convention ``flask run`` uses).
TRUTHY = frozenset({"1", "true", "yes", "on"})

#: Any of these environment names is never allowed to run with the debugger on.
PRODUCTION_ENVIRONMENTS = frozenset({"production", "prod"})


def resolve_debug_flag(env: Mapping[str, str] | None = None) -> bool:
    """Resolve whether the Flask development server starts with debug enabled.

    Two deliberate behaviours, both introduced by security-assessment-2026-12-08
    task 2 (RT-5):

    * **Fail closed** — ``FLASK_DEBUG`` now defaults to **off**. The previous
      default was ``"true"``, so an environment that forgot to set the variable
      started the Werkzeug interactive debugger (tracebacks plus a live console)
      bound to ``0.0.0.0``. The opt-in is explicit now; ``1``/``true``/``yes``/
      ``on`` all count as on, so ``FLASK_DEBUG=1`` in ``.env.example`` keeps
      working as intended.
    * **Production is hard-off** — a production environment name forces
      ``False`` even when ``FLASK_DEBUG`` was set, because debug-on in production
      is never intentional.

    Production does not take this path at all — Railway starts the app with
    ``waitress-serve src.wsgi:app``, which never calls ``app.run``. This flag only
    governs the ``python src/app.py`` development entrypoint.

    Args:
        env: Mapping to read (defaults to ``os.environ``); injectable for tests.

    Returns:
        ``True`` only for an explicit opt-in outside a production environment.
    """
    source = os.environ if env is None else env

    for name in ("RAILWAY_ENVIRONMENT", "FLASK_ENV", "APP_ENV", "ENVIRONMENT"):
        if (source.get(name) or "").strip().lower() in PRODUCTION_ENVIRONMENTS:
            return False

    return (source.get("FLASK_DEBUG") or "").strip().lower() in TRUTHY


__all__ = ["PRODUCTION_ENVIRONMENTS", "TRUTHY", "resolve_debug_flag"]
