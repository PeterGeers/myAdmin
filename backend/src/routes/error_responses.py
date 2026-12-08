"""Shared error-response helper for route blueprints.

Centralises the one error-handling pattern every Flask route repeats in its
``except Exception`` block. The old convention returned ``str(e)`` straight to
the client::

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

That leaks internal exception text (table names, file paths, library versions,
stack frames) to the caller — flagged uniformly by CodeQL
``py/stack-trace-exposure`` and revised in steering ``30-backend-api-flask-mysql``.

The replacement logs the **full** exception (with stack) server-side under a
generated correlation ``error_id`` and returns only a **generic** message plus
that id to the client, keeping the same response shape and HTTP status::

    from routes.error_responses import error_response

    except Exception as e:
        return error_response(e, "Failed to save bookings", status=500)

Returns a ``(jsonify(body), status)`` tuple so handlers keep ``return``-ing it
exactly as before. The client sees::

    {"success": False, "error": "Failed to save bookings", "error_id": "<uuid>"}

and the server log carries the full traceback keyed by the same ``error_id`` so
support can tie a user-reported failure to the exact server-side event without
exposing internals.

Two legacy response shapes are supported:

* ``include_success=True`` (default) -> ``{"success": False, "error": ..., "error_id": ...}``
* ``include_success=False`` -> bare ``{"error": ..., "error_id": ...}`` (the shape the
  sysadmin role endpoints historically used).

``error_payload`` returns the plain ``dict`` (no ``jsonify``) for callers that
build the response themselves — e.g. Server-Sent-Events generators that
``json.dumps`` an error frame rather than returning a Flask response.

``handle_route_errors`` is the DECORATOR form of the same contract, for the far more
common case where a handler wraps its whole body in ``try: ... except Exception as e:
logger.error(...); return <error response>``. Applied directly above the view (so it
sits INSIDE the auth decorators and only ever sees body failures):

    @zzp_bp.route("/api/zzp/vehicles", methods=["POST"])
    @cognito_required(required_permissions=["zzp_crud"])
    @handle_route_errors("An internal error occurred", include_error_id=False)
    def create_vehicle(tenant):
        ...

``include_error_id=False`` reproduces the legacy bare ``{"success": False, "error": ...}``
shape (no correlation id) that a handful of route modules still serve; leave it at the
default ``True`` for the full ``error_response`` envelope.
"""

from __future__ import annotations

import functools
import logging
import uuid
from collections.abc import Callable
from typing import Any

from flask import jsonify

from domain_errors import DomainError, ValidationError

logger = logging.getLogger(__name__)

# Generic, caller-safe fallback when no specific client message is supplied.
_DEFAULT_CLIENT_MESSAGE = "An internal error occurred. Please try again later."


def _log_and_build(
    exc: BaseException,
    client_message: str,
    *,
    include_success: bool,
    log_context: str | None,
) -> dict[str, Any]:
    """Log ``exc`` with a full stack under a fresh ``error_id`` and build the body."""
    error_id = uuid.uuid4().hex
    context = f"{log_context}: " if log_context else ""
    # exc_info=exc records the full traceback server-side (the exception object is
    # passed explicitly so this is valid even outside an active except block, per
    # ruff LOG014); the client never sees it.
    logger.error(
        "%s[error_id=%s] %s: %s",
        context,
        error_id,
        type(exc).__name__,
        exc,
        exc_info=exc,
    )

    body: dict[str, Any] = {}
    if include_success:
        body["success"] = False
    body["error"] = client_message or _DEFAULT_CLIENT_MESSAGE
    body["error_id"] = error_id
    return body


def error_payload(
    exc: BaseException,
    client_message: str = _DEFAULT_CLIENT_MESSAGE,
    *,
    include_success: bool = True,
    log_context: str | None = None,
) -> dict[str, Any]:
    """Log the exception server-side and return the generic error **dict**.

    Use this when you need the raw body (not a Flask response) — e.g. an SSE
    generator that ``json.dumps`` an error frame.

    Args:
        exc: The caught exception. Logged in full (with stack) server-side.
        client_message: Generic, caller-safe message returned to the client.
            Never include ``str(exc)`` here.
        include_success: When ``True`` (default) prefix the body with
            ``"success": False``; when ``False`` return the bare
            ``{"error": ..., "error_id": ...}`` shape.
        log_context: Optional short label for the server log line (e.g. the
            handler name) to aid triage.

    Returns:
        A dict containing ``error`` (the generic message), ``error_id`` (a fresh
        correlation id, also logged), and — unless ``include_success=False`` —
        ``success: False``.
    """
    return _log_and_build(
        exc,
        client_message,
        include_success=include_success,
        log_context=log_context,
    )


def error_response(
    exc: BaseException,
    client_message: str = _DEFAULT_CLIENT_MESSAGE,
    *,
    status: int = 500,
    include_success: bool = True,
    log_context: str | None = None,
) -> tuple[Any, int]:
    """Log the exception server-side and return a ``(jsonify(body), status)`` tuple.

    Drop-in replacement for::

        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    rewritten as::

        except Exception as e:
            return error_response(e, "Human-readable generic message", status=500)

    Args:
        exc: The caught exception. Logged in full (with stack) server-side.
        client_message: Generic, caller-safe message returned to the client.
            Never include ``str(exc)`` here.
        status: HTTP status code (unchanged from the old convention — typically
            500 for unexpected errors).
        include_success: When ``True`` (default) include ``"success": False`` in
            the body; when ``False`` return the bare ``{"error": ...}`` shape used
            by the sysadmin role endpoints.
        log_context: Optional short label for the server log line.

    Returns:
        ``(flask.Response, status)`` ready to ``return`` from a route handler.
    """
    body = _log_and_build(
        exc,
        client_message,
        include_success=include_success,
        log_context=log_context,
    )
    return jsonify(body), status


def domain_error_response(
    exc: DomainError,
    *,
    include_success: bool = True,
) -> tuple[Any, int]:
    """Answer a deliberate :class:`~domain_errors.DomainError` with its caller-safe text.

    The body is ``{"success": False, "error": exc.message}`` at ``exc.default_status`` — the
    same shape these routes answered before, except the message comes from an explicit
    attribute the handler set rather than from ``str(exc)``. That is the whole point: the
    text is still the caller's, but the *exception's stringification* no longer reaches the
    response (CodeQL ``py/stack-trace-exposure``).

    No ``error_id`` is emitted: nothing went wrong internally, so there is no server-side
    event to correlate. Use ``error_response`` for the unexpected-error path instead.

    Args:
        exc: The caught domain error (already validated as caller-safe at raise time).
        include_success: Include ``"success": False`` (default) or return the bare
            ``{"error": ...}`` shape some legacy blueprints serve.

    Returns:
        ``(flask.Response, status)`` ready to ``return`` from a route handler.
    """
    body: dict[str, Any] = {"success": False} if include_success else {}
    body["error"] = exc.message
    return jsonify(body), exc.default_status


_GENERIC_INVALID_INPUT = "Invalid request parameter"


def value_error_response(exc: BaseException) -> tuple[Any, int]:
    """Answer any caught ``ValueError`` without echoing the exception's text.

    This is the migration shim for the ``except ValueError as ve:
    return jsonify({"error": str(ve)}), 400`` pattern that produced 60+ of the
    ``py/stack-trace-exposure`` alerts (security-assessment-2026-12-08 task 8).

    Two cases, one call site:

    * a :class:`~domain_errors.DomainError` (the service was migrated) carries an explicit
      caller-safe ``message`` — answer with it at its own ``default_status``;
    * a plain ``ValueError`` (input coercion such as ``int("abc")`` on a path param) has no
      caller-safe message at all — its stringification is Python internals — so a generic
      400 is returned instead. That is strictly better than today's behaviour, which showed
      the client ``invalid literal for int() with base 10: 'abc'``.

    Args:
        exc: The caught exception (pass the bound name, never ``str(...)``).

    Returns:
        ``(flask.Response, status)`` ready to ``return`` from a route handler.
    """
    if isinstance(exc, DomainError):
        return domain_error_response(exc)
    return domain_error_response(ValidationError(_GENERIC_INVALID_INPUT))


def handle_route_errors(
    client_message: str = _DEFAULT_CLIENT_MESSAGE,
    *,
    status: int = 500,
    include_success: bool = True,
    include_error_id: bool = True,
    log_context: str | Callable[[tuple, dict], str] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator form of :func:`error_response`: one shared ``except`` for a handler.

    Replaces the copy-pasted envelope every route used to carry around its body::

        def create_vehicle(...):
            try:
                ...
            except Exception as e:
                logger.error("create_vehicle error for %s: %s", tenant, e)
                return jsonify({"success": False, "error": "An internal error occurred"}), 500

    with a single declaration::

        @handle_route_errors(
            "An internal error occurred",
            include_error_id=False,
            log_context=lambda args, kwargs: f"create_vehicle error for {kwargs.get('tenant')}",
        )
        def create_vehicle(...):
            ...

    Apply it DIRECTLY ABOVE the view function, i.e. BELOW ``@cognito_required`` /
    ``@tenant_required``. Those decorators inject ``user_email`` / ``user_roles`` /
    ``tenant`` / ``user_tenants`` as keyword arguments *before* calling the wrapped
    function, so an outermost error decorator would turn a 401/403 into a 500. As the
    innermost decorator it sees exactly what the old ``try`` block saw: the handler body.

    Args:
        client_message: Generic, caller-safe message returned to the client. Never
            pass ``str(exc)`` here.
        status: HTTP status code (default 500, matching every migrated site).
        include_success: Include ``"success": False`` in the body (default), or return
            the bare ``{"error": ...}`` shape.
        include_error_id: ``True`` (default) returns the full :func:`error_response`
            envelope (``error`` + ``error_id``, id also logged). ``False`` reproduces
            the legacy two-key ``{"success": False, "error": ...}`` shape that the zzp
            blueprints still serve; the exception is still logged with its stack, but
            without a client-visible correlation id.
        log_context: Static label for the server log line, or a callable
            ``(args, kwargs) -> str`` evaluated at failure time so the log keeps the
            request context (tenant / record id) the old per-handler log line carried.
            Defaults to the view function's name.

    Returns:
        A decorator that returns ``(flask.Response, status)`` on any uncaught exception.
    """

    def decorator(view: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(view)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return view(*args, **kwargs)
            except Exception as exc:
                context = (
                    log_context(args, kwargs) if callable(log_context) else log_context
                )
                context = context or view.__name__
                if include_error_id:
                    return error_response(
                        exc,
                        client_message,
                        status=status,
                        include_success=include_success,
                        log_context=context,
                    )
                # Legacy bare shape: no client-visible correlation id, but the
                # server log still carries the message and the full stack.
                logger.error("%s: %s", context, exc, exc_info=exc)
                body: dict[str, Any] = {"success": False} if include_success else {}
                body["error"] = client_message or _DEFAULT_CLIENT_MESSAGE
                return jsonify(body), status

        return wrapper

    return decorator


def legacy_handle_route_errors(
    operation: str,
    *context_fields: str,
    status: int = 500,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Preset of :func:`handle_route_errors` for the legacy two-key route modules.

    The zzp blueprints serve ``{"success": False, "error": "An internal error occurred"}``
    (no ``error_id``) and each used to log ``<operation> error for <field>/<field>: <exc>``.
    This collapses that whole convention into a one-line declaration::

        @legacy_handle_route_errors("update_vehicle", "tenant", "vehicle_id")
        def update_vehicle(...):

    which logs exactly ``update_vehicle error for <tenant>/<vehicle_id>`` plus the stack,
    and returns the same two-key body with ``status`` (500 by default).

    Args:
        operation: The view/operation name used in the server log line.
        *context_fields: Handler parameter names (injected by ``@tenant_required`` etc.)
            to render after ``for``, joined by ``/`` — the same shape the hand-written
            log lines carried.
        status: HTTP status code for the error response.
    """

    def _context(args: tuple, kwargs: dict) -> str:
        rendered = (
            "/".join(str(kwargs.get(field)) for field in context_fields)
            if context_fields
            else ""
        )
        return f"{operation} error for {rendered}" if rendered else f"{operation} error"

    return handle_route_errors(
        "An internal error occurred",
        status=status,
        include_error_id=False,
        log_context=_context,
    )
