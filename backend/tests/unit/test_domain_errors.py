"""Unit tests for ``domain_errors`` + the ``value_error_response`` shim.

security-assessment-2026-12-08 task 8 (the 69 deliberate validation messages).

The properties that matter, in order:

1. **``DomainError`` IS a ``ValueError``** — this is the staging safety net. A route family
   can be migrated one at a time and no partially-migrated tree can turn a deliberate 400
   into a 500, because every legacy ``except ValueError`` still catches a ``DomainError``.
2. The caller-safe ``message`` is an explicit attribute, and it is what the response carries
   — never ``str(exc)`` of the *original* exception.
3. A plain ``ValueError`` (input coercion) answers a *generic* 400: its Python text
   ("invalid literal for int() ...") is internals, not a caller-safe message.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from flask import Flask

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from domain_errors import (  # noqa: E402
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from routes.error_responses import (  # noqa: E402
    domain_error_response,
    value_error_response,
)


@pytest.fixture(autouse=True)
def _flask_app_ctx():
    """A minimal app context so ``jsonify`` works (mirrors test_error_responses.py)."""
    app = Flask(__name__)
    with app.app_context():
        yield


class TestStagingSafety:
    """The properties that make a per-family migration safe."""

    def test_domain_error_is_a_value_error(self):
        """Every legacy ``except ValueError`` must still catch a migrated raise."""
        assert issubclass(DomainError, ValueError)
        assert issubclass(ValidationError, ValueError)
        assert issubclass(ConflictError, ValueError)
        assert issubclass(NotFoundError, ValueError)

    def test_a_legacy_handler_still_catches_a_domain_error(self):
        """Simulates an UNCONVERTED route catching a migrated service raise."""
        with pytest.raises(ValueError, match="amountGross is required"):
            raise ValidationError("amountGross is required")

    def test_message_and_str_agree_for_logging(self):
        """``str(e)`` still works for a server-side log line (it is our own text)."""
        exc = ValidationError("amountGross is required")

        assert exc.message == "amountGross is required"
        assert str(exc) == "amountGross is required"

    def test_optional_machine_readable_code(self):
        """A stable code is carried separately from the prose."""
        exc = NotFoundError("Vehicle 42 not found", code="vehicle_not_found")

        assert exc.code == "vehicle_not_found"
        assert exc.message == "Vehicle 42 not found"


class TestStatuses:
    """``default_status`` is what the route answers with."""

    @pytest.mark.parametrize(
        ("error_class", "expected"),
        [(ValidationError, 400), (NotFoundError, 404), (ConflictError, 409)],
    )
    def test_default_status_per_class(self, error_class, expected):
        assert error_class.default_status == expected
        assert DomainError.default_status == 400


class TestDomainErrorResponse:
    """The response carries the explicit message, at the class's status."""

    def test_body_and_status(self):
        response, status = domain_error_response(ValidationError("amountGross is required"))

        body = json.loads(response.get_data())
        assert status == 400
        assert body["success"] is False
        assert body["error"] == "amountGross is required"

    def test_no_error_id_for_a_deliberate_error(self):
        """Nothing went wrong internally, so there is no server-side event to correlate."""
        response, _ = domain_error_response(ValidationError("x"))

        assert "error_id" not in json.loads(response.get_data())

    def test_bare_shape_when_success_is_omitted(self):
        """The sysadmin-era ``{'error': ...}`` shape is still available."""
        response, _ = domain_error_response(
            ValidationError("nope"), include_success=False
        )

        body = json.loads(response.get_data())
        assert "success" not in body
        assert body["error"] == "nope"


class TestValueErrorResponseShim:
    """``value_error_response`` replaces ``jsonify({'error': str(ve)})``."""

    def test_domain_error_answers_with_its_message(self):
        response, status = value_error_response(ValidationError("Invalid trip_date format"))

        body = json.loads(response.get_data())
        assert status == 400
        assert body["error"] == "Invalid trip_date format"

    def test_plain_value_error_answers_generic_and_never_echoes_python_internals(self):
        """``int('abc')`` must not reach the client."""
        try:
            int("abc")  # noqa: PLW0127 - deliberate: we need the real ValueError
        except ValueError as exc:
            response, status = value_error_response(exc)
        else:  # pragma: no cover - int("abc") always raises
            pytest.fail("expected ValueError")

        body = json.loads(response.get_data())
        assert status == 400
        assert body["error"] == "Invalid request parameter"
        assert "invalid literal" not in json.dumps(body)
        assert "abc" not in json.dumps(body)