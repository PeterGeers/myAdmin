"""Property-based tests for the paired-device edge (B4b — Phase 3, properties P1–P4).

Uses Hypothesis to verify the correctness properties from design.md §7:

- **P1** For any accepted create, the stored `administration` equals the token's — `administration` and
  `created_by` in the body are refused outright, and a `vehicle_id` is honoured only when the token's
  administration owns it (the screen carries the selector; parity approved 2026-12-11).
- **P2** Replaying an accepted payload N times yields exactly one row and the same `trip_id`.
- **P3** A revoked or expired token never writes; a pending/unknown token never authenticates.
- **P4** A body over the cap never reaches the JSON parser.

The guard under test is the real decorator; only the database, the module check and the trip service
are mocked, so the 401/403/413 paths are exercised through a real Flask client.

Rate limiting is deliberately **not** under test here (see `_edge_throttle_off`): it is a property of the
shared limiter, not of the guard, and leaving it on would make these properties depend on how many other
suites ran in the same process.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §7
"""

import json
import os
import sys
from unittest.mock import Mock, patch

import pytest
from flask import Flask
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from routes.zzp_device_public_routes import (
    DEVICE_HEADER,
    zzp_device_public_bp,
)
from services.zzp_device_token_service import TOKEN_MARKER
from services.zzp_device_token_service import (
    DeviceTokenService as RealDeviceTokenService,
)
from shared_limiter import limiter

TENANT = "TestTenant"
TOKEN_FIXTURE = f"{TOKEN_MARKER}property"
DEVICE_ROW = {
    "id": 11,
    "administration": TENANT,
    "vehicle_id": 3,
    "label": "Van 1",
    "token_prefix": f"{TOKEN_MARKER}abcd1234",
    "scopes": json.dumps(["trips:create", "context:read"]),
    "last_used_at": None,
}

VALID_TRIP = {
    "client_uuid": "6f1c3a9e-6f5b-4a4f-9c2e-3d1b7a8e5f01",
    "trip_date": "2026-12-11",
    "start_address": "A",
    "end_address": "B",
    "start_odometer": 128450,
    "end_odometer": 128487,
    "trip_category": "Zakelijk",
    "trip_purpose": "Klantbezoek",
}

CAP = 8192


@pytest.fixture(autouse=True)
def _edge_throttle_off():
    """Hermetic against the process-wide limiter.

    `shared_limiter.limiter` is a singleton whose `enabled` flag is set the first time any suite calls
    `limiter.init_app(app)` — `tests/api/test_signup_routes.py` does exactly that, and it runs earlier in
    a full-suite invocation. From that moment every later request is enforced against one shared
    `memory://` counter, and P1 alone makes 60 posts on a single token, so the "20 per minute" budget is
    spent mid-test and the expected 400/413 comes back as a 429 — this is what the Full Test Suite
    caught (`assert 429 == 400`, `assert 429 == 413`) while every isolated run stayed green.

    These properties are about the guard, not about throttling, so enforcement is switched off for the
    duration and restored afterwards. The limiter itself is covered by its own route tests.
    """
    previous = limiter.enabled
    limiter.enabled = False
    yield
    limiter.enabled = previous


def _db(device=DEVICE_ROW, trips=None, vehicles=None):
    """A DatabaseManager stand-in that dispatches on the SQL it is handed."""

    def execute_query(sql, params=None, **kwargs):
        if "FROM zzp_device_tokens" in sql:
            return [device] if device else []
        if "FROM zzp_trips" in sql:
            return trips(sql, params) if callable(trips) else (trips or [])
        if "FROM zzp_vehicles" in sql:
            return vehicles if vehicles is not None else []
        return []

    return Mock(execute_query=Mock(side_effect=execute_query))


def _post(payload, token=TOKEN_FIXTURE, db=None, service=None, raw=None):
    """POST to the create route with the guard's collaborators mocked; returns (response, service)."""
    service = service or Mock(
        create_trip=Mock(
            return_value={
                "success": True,
                "data": {"id": 4711, "distance_km": 37, "end_odometer": 128487},
            }
        )
    )
    db = db if db is not None else _db()
    real = RealDeviceTokenService(db=db)
    ctx = {
        "DatabaseManager": Mock(return_value=db),
        "has_module": Mock(return_value=True),
        "TripService": Mock(return_value=service),
        "DeviceTokenService": Mock(
            return_value=Mock(verify=Mock(side_effect=real.verify), touch=Mock())
        ),
    }
    app = Flask(__name__)
    app.register_blueprint(zzp_device_public_bp)
    client = app.test_client()
    headers = {} if token is None else {DEVICE_HEADER: token}
    with patch.multiple("routes.zzp_device_public_routes", **ctx):
        if raw is not None:
            return (
                client.post(
                    "/api/public/zzp/trips",
                    headers=headers,
                    data=raw,
                    content_type="application/json",
                ),
                service,
            )
        return client.post(
            "/api/public/zzp/trips", headers=headers, json=payload
        ), service


class TestProperties:
    @given(foreign=st.text(min_size=1, max_size=24))
    @settings(
        max_examples=30,
        deadline=None,
        suppress_health_check=[HealthCheck.function_scoped_fixture],
    )
    def test_p1_identity_comes_from_the_token_never_the_body(self, foreign):
        """P1: `administration`/`created_by` are refused outright, and a vehicle the token's
        administration does not own is refused — while a vehicle it **does** own is honoured (the
        screen has the selector; parity approved 2026-12-11). The tenant is always the token's."""
        for key in ("administration", "created_by"):
            response, service = _post({**VALID_TRIP, key: foreign})
            assert response.status_code == 400, key
            assert response.get_json()["code"] == "VALIDATION_FAILED"
            service.create_trip.assert_not_called()

        # Not in this administration → never a write.
        response, service = _post(
            {**VALID_TRIP, "vehicle_id": 999}, db=_db(vehicles=[])
        )
        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"
        service.create_trip.assert_not_called()

        # Owned by the token's administration → honoured, and still attributed to its tenant.
        response, service = _post(
            {**VALID_TRIP, "vehicle_id": 7}, db=_db(vehicles=[{"id": 7}])
        )
        assert response.status_code == 201
        assert service.create_trip.call_args.args[0] == TENANT
        assert service.create_trip.call_args.args[1]["vehicle_id"] == 7

    @given(replays=st.integers(min_value=2, max_value=6))
    @settings(max_examples=10, deadline=None)
    def test_p2_replaying_n_times_stores_exactly_one_row(self, replays):
        """P2: the same payload N times yields one row and one trip_id."""
        written = {}

        def trips(sql, params):
            # The probe answers from what has actually been written.
            return list(written.values())

        def create_trip(*args, **kwargs):
            written[kwargs["client_uuid"]] = {
                "id": 4711,
                "start_odometer": 128450,
                "end_odometer": 128487,
                "distance_km": 37,
            }
            return {
                "success": True,
                "data": {"id": 4711, "distance_km": 37, "end_odometer": 128487},
            }

        service = Mock(create_trip=Mock(side_effect=create_trip))
        statuses, trip_ids = [], set()
        for _ in range(replays):
            response, _ = _post(VALID_TRIP, db=_db(trips=trips), service=service)
            statuses.append(response.status_code)
            body = response.get_json()
            if body.get("data"):
                trip_ids.add(body["data"]["trip_id"])

        assert statuses[0] == 201
        assert all(status == 200 for status in statuses[1:]), statuses
        assert service.create_trip.call_count == 1, (
            "a replay must not write a second row"
        )
        assert trip_ids == {4711}

    @given(
        token=st.text(
            alphabet=st.characters(min_codepoint=33, max_codepoint=126), max_size=48
        )
    )
    @settings(max_examples=40, deadline=None)
    def test_p3_unresolvable_tokens_never_write(self, token):
        """P3: anything `verify` cannot resolve is 401 and writes nothing.

        The alphabet excludes CR/LF: HTTP itself refuses to carry those as a header value, so
        generating them would test the transport rather than the guard.
        """
        response, service = _post(VALID_TRIP, token=token, db=_db(device=None))
        assert response.status_code == 401
        assert response.get_json()["code"] == "DEVICE_TOKEN_INVALID"
        service.create_trip.assert_not_called()

    @given(
        scopes=st.sampled_from(
            [
                json.dumps([]),
                json.dumps(["context:read"]),
                json.dumps(["context:read", "trips:read"]),
            ]
        )
    )
    @settings(max_examples=5, deadline=None)
    def test_p3b_a_token_without_the_scope_never_writes(self, scopes):
        """P3: a valid-but-under-scoped token is refused before any write."""
        response, service = _post(
            VALID_TRIP, db=_db(device=dict(DEVICE_ROW, scopes=scopes))
        )
        assert response.status_code == 403
        assert response.get_json()["code"] == "DEVICE_SCOPE_DENIED"
        service.create_trip.assert_not_called()

    @given(size=st.integers(min_value=CAP + 1, max_value=CAP * 2))
    @settings(max_examples=10, deadline=None)
    def test_p4_an_over_cap_body_never_reaches_the_parser(self, size):
        """P4: the size check happens before the JSON parser is handed the body."""
        real_loads = json.loads
        seen = []

        def spy(raw, *args, **kwargs):
            seen.append(raw)
            return real_loads(raw, *args, **kwargs)

        with patch("routes.zzp_device_public_routes.json.loads", side_effect=spy):
            response, service = _post(None, raw='{"notes": "' + ("x" * size) + '"}')

        assert response.status_code == 413
        assert response.get_json()["code"] == "PAYLOAD_TOO_LARGE"
        assert not [item for item in seen if len(str(item)) > CAP]
        service.create_trip.assert_not_called()
