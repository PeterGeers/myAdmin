"""The shared ``str`` Flask blueprint (ONE object, two route slices).

Split out of ``routes/str_routes.py`` (code-quality-fixes-2026-12-01 task 14) so the
file could be divided along its cohesion seam — ``str_routes`` (upload / save / payout /
summary) and ``str_pricing_routes`` (the five ``/api/pricing/*`` endpoints) — WITHOUT a
second blueprint. Both slices decorate this one object, so the blueprint NAME stays
``str``, every endpoint name stays ``str.<view>`` and ``app.py`` keeps its single
``register_blueprint(str_bp)`` call per test and per process.

``app.py`` still imports ``str_bp`` from ``routes.str_routes`` (re-export), so no
importer moved.
"""

from flask import Blueprint

str_bp = Blueprint("str", __name__)

__all__ = ["str_bp"]
