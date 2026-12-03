"""The shared ``scalability`` Flask blueprint (ONE object, two route slices).

Split out of ``scalability_routes.py`` (code-quality-fixes-2026-12-01 task 14) so that
module could be divided along its cohesion seam — ``scalability_routes`` (the GET
monitoring reads + the manager global) and ``scalability_action_routes`` (the POST load
test + optimization sweep) — WITHOUT creating a second blueprint. Both slices decorate
this one object, so the blueprint NAME stays ``scalability``, every endpoint name stays
``scalability.<view>`` and ``app.py`` keeps its single ``register_blueprint`` call.

``app.py`` still imports ``scalability_bp`` from ``scalability_routes`` (re-export), so
no importer moved.
"""

from flask import Blueprint

scalability_bp = Blueprint("scalability", __name__)

__all__ = ["scalability_bp"]
