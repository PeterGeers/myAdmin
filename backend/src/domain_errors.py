"""Deliberate, caller-safe domain errors.

Why this module exists
----------------------
Routes used to answer validated business failures like this::

    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400

The message was *meant* for the caller (``"amountGross is required"``), but ``str(exc)`` is
indistinguishable from a stack-trace leak — to a reviewer and to CodeQL
(``py/stack-trace-exposure``). **69 of the 84 open alerts** in
``.kiro/specs/Common/Security/security-assessment-2026-12-08`` were exactly this shape.

A :class:`DomainError` carries the caller-safe text as an explicit attribute, so the route
answers with ``exc.message`` — a value the handler chose deliberately — instead of the
exception's stringification.

Staging safety
--------------
``DomainError`` subclasses **ValueError** on purpose. Every legacy ``except ValueError`` and
every ``pytest.raises(ValueError)`` keeps working unchanged, so one route family can be
migrated at a time and a partially-migrated tree can never turn a deliberate 400 into a 500.
A service that still raises plain ``ValueError`` is still caught by an unconverted route.

Migrating one family
--------------------
1. In every service that family reaches, ``raise ValueError(msg)`` -> ``raise ValidationError(msg)``.
2. In the route, ``except ValueError as ve: ... str(ve)`` -> ``except DomainError as e:
   return domain_error_response(e)`` (helper in ``routes/error_responses.py``).
3. Keep the message text and the HTTP status EXACTLY as they were. The goal here is removing
   the taint, not re-designing REST semantics — ``NotFoundError``/``ConflictError`` exist for
   that later pass (e.g. ``pivot_routes.py`` currently branches on ``"already exists" in
   msg``, which typed errors will replace with ``except ConflictError``).
"""

from __future__ import annotations


class DomainError(ValueError):
    """A deliberate, caller-safe failure.

    Attributes:
        message: The text the client is allowed to see. Never built from
            ``str(exc)``/``exc.args`` of another exception.
        code: Optional stable machine-readable code (e.g. ``"vehicle_not_found"``)
            for clients that must not parse prose.
        default_status: HTTP status this class answers with when the route does not
            override it.
    """

    default_status = 400

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class ValidationError(DomainError):
    """The caller sent something the domain rejects (400)."""

    default_status = 400


class NotFoundError(DomainError):
    """The addressed record does not exist for this tenant (404)."""

    default_status = 404


class ConflictError(DomainError):
    """The request conflicts with existing state, e.g. "already exists" (409)."""

    default_status = 409


__all__ = ["ConflictError", "DomainError", "NotFoundError", "ValidationError"]
