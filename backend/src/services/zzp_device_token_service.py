"""DeviceTokenService (B2 — device pairing).

Mints, lists, revokes and verifies the per-vehicle device credential held by a paired
phone. The plaintext token is returned **once** at mint time and never stored: the table
keeps only its SHA-256 hash and a display/log prefix.

Business rules
- Exactly one **active** device per vehicle (DB-enforced by ``active_vehicle_id`` +
  ``uq_active_device_per_vehicle``); pairing a vehicle replaces the active device, whose
  row is kept with ``revoked_at``/``revoked_by`` for history.
- A token is usable only while ``revoked_at IS NULL`` and ``expires_at > UTC_TIMESTAMP()``.
- Per-tenant cap of active devices (``zzp_ritten.max_devices``, default 5).

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §2–§3
"""

import hashlib
import json
import secrets
import string
from typing import Any

from domain_errors import ValidationError

TOKEN_MARKER = "zzpd_v1_"
TOKEN_BYTES = 32
TOKEN_PREFIX_LEN = len(TOKEN_MARKER) + 8  # e.g. "zzpd_v1_xxxxxxxxx"
DEFAULT_TTL_DAYS = 180
DEFAULT_MAX_ACTIVE = 5
# `trips:create` is the write; `context:read` is the prefill read the paired phone needs before it can
# fill the form (B2 requirements R1.4: "fixed at ["trips:create"] for now; B4b may extend it").
SCOPES = ["trips:create", "context:read"]
MAX_LABEL_LEN = 100


def _hash(token: str) -> str:
    """SHA-256 hex of the token — the only form that is ever persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _normalise_label(label: Any) -> str:
    value = label.strip() if isinstance(label, str) else ""
    if not value:
        raise ValidationError("label is required")
    if len(value) > MAX_LABEL_LEN:
        raise ValidationError(f"label must be at most {MAX_LABEL_LEN} characters")
    return value


def _device_code(length: int = 8) -> str:
    """Human-friendly suffix for the display prefix (unambiguous alphabet)."""
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


class DeviceTokenService:
    """Device credential lifecycle, scoped by tenant."""

    def __init__(self, db: Any, parameter_service: Any = None) -> None:
        self.db = db
        self.parameter_service = parameter_service

    # ── mint ──────────────────────────────────────────────────────────

    def mint(
        self,
        tenant: str,
        vehicle_id: int,
        label: str,
        created_by: str,
        ttl_days: int = DEFAULT_TTL_DAYS,
    ) -> dict:
        """Pair a device with a vehicle.

        Retires the vehicle's active device first (the row is kept for history), then
        inserts the new one. Returns the row plus the plaintext ``token`` — the only
        moment it exists outside the caller's storage.
        """
        clean_label = _normalise_label(label)
        vehicle = self._get_vehicle(tenant, vehicle_id)
        if not vehicle or not vehicle.get("is_active", True):
            raise ValidationError(f"Vehicle {vehicle_id} not found or inactive")

        self._assert_under_cap(tenant)

        # One ACTIVE device per vehicle: retire the incumbent before minting.
        self.db.execute_query(
            """
            UPDATE zzp_device_tokens
               SET revoked_at = UTC_TIMESTAMP(), revoked_by = %s
             WHERE administration = %s AND vehicle_id = %s AND revoked_at IS NULL
            """,
            (f"replaced-by:{created_by}", tenant, int(vehicle_id)),
            fetch=False,
            commit=True,
        )

        token = f"{TOKEN_MARKER}{secrets.token_urlsafe(TOKEN_BYTES)}"
        prefix = f"{TOKEN_MARKER}{_device_code()}"[:TOKEN_PREFIX_LEN]

        self.db.execute_query(
            """
            INSERT INTO zzp_device_tokens
                (administration, vehicle_id, created_by, label, token_hash,
                 token_prefix, scopes, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s,
                    DATE_ADD(UTC_TIMESTAMP(), INTERVAL %s DAY))
            """,
            (
                tenant,
                int(vehicle_id),
                created_by,
                clean_label,
                _hash(token),
                prefix,
                json.dumps(SCOPES),
                int(ttl_days),
            ),
            fetch=False,
            commit=True,
        )

        row = self.db.execute_query(
            """
            SELECT id, administration, vehicle_id, created_by, label, token_prefix,
                   scopes, expires_at, created_at
              FROM zzp_device_tokens
             WHERE token_hash = %s
            """,
            (_hash(token),),
        )[0]

        return {"token": token, "device": row}

    # ── read ──────────────────────────────────────────────────────────

    def list_devices(self, tenant: str) -> list[dict]:
        """All devices of a tenant, newest first, without hash or plaintext."""
        rows = self.db.execute_query(
            """
            SELECT t.id, t.vehicle_id, v.license_plate AS vehicle_label, t.label,
                   t.token_prefix, t.created_at, t.expires_at, t.last_used_at,
                   t.revoked_at, t.revoked_by,
                   CASE
                     WHEN t.revoked_at IS NOT NULL THEN 'revoked'
                     WHEN t.expires_at <= UTC_TIMESTAMP() THEN 'expired'
                     ELSE 'active'
                   END AS state
              FROM zzp_device_tokens t
              LEFT JOIN zzp_vehicles v ON v.id = t.vehicle_id
             WHERE t.administration = %s
             ORDER BY t.created_at DESC, t.id DESC
            """,
            (tenant,),
        )
        return list(rows or [])

    def get_active_for_vehicle(self, tenant: str, vehicle_id: int) -> dict | None:
        """The vehicle's current active device, or None."""
        rows = self.db.execute_query(
            """
            SELECT id, label, token_prefix, created_at, expires_at
              FROM zzp_device_tokens
             WHERE administration = %s AND vehicle_id = %s AND revoked_at IS NULL
            """,
            (tenant, int(vehicle_id)),
        )
        return rows[0] if rows else None

    # ── revoke ────────────────────────────────────────────────────────

    def revoke(self, tenant: str, token_id: int, revoked_by: str) -> dict:
        """Soft-revoke a device. Idempotent: revoking twice returns the same row."""
        rows = self.db.execute_query(
            "SELECT id, revoked_at, revoked_by FROM zzp_device_tokens"
            " WHERE administration = %s AND id = %s",
            (tenant, int(token_id)),
        )
        if not rows:
            raise ValidationError(f"Device {token_id} not found")

        if rows[0]["revoked_at"] is None:
            self.db.execute_query(
                """
                UPDATE zzp_device_tokens
                   SET revoked_at = UTC_TIMESTAMP(), revoked_by = %s
                 WHERE administration = %s AND id = %s AND revoked_at IS NULL
                """,
                (revoked_by, tenant, int(token_id)),
                fetch=False,
                commit=True,
            )
            rows = self.db.execute_query(
                "SELECT id, revoked_at, revoked_by FROM zzp_device_tokens"
                " WHERE administration = %s AND id = %s",
                (tenant, int(token_id)),
            )

        return rows[0]

    # ── verify (consumed by B4b) ──────────────────────────────────────

    def verify(self, token: str) -> dict | None:
        """Resolve a plaintext token to its device context, or None.

        None covers unknown, revoked and expired identically, so a caller cannot use
        this as an oracle.
        """
        if not isinstance(token, str) or not token.startswith(TOKEN_MARKER):
            return None

        rows = self.db.execute_query(
            """
            SELECT id, administration, vehicle_id, label, token_prefix, scopes, last_used_at
              FROM zzp_device_tokens
             WHERE token_hash = %s
               AND revoked_at IS NULL
               AND expires_at > UTC_TIMESTAMP()
            """,
            (_hash(token),),
        )
        return rows[0] if rows else None

    def touch(self, token_id: int) -> None:
        """Record use (best effort; called by B4b after a successful write)."""
        self.db.execute_query(
            "UPDATE zzp_device_tokens SET last_used_at = UTC_TIMESTAMP() WHERE id = %s",
            (int(token_id),),
            fetch=False,
            commit=True,
        )

    # ── internals ─────────────────────────────────────────────────────

    def _get_vehicle(self, tenant: str, vehicle_id: int) -> dict | None:
        rows = self.db.execute_query(
            "SELECT id, is_active FROM zzp_vehicles WHERE administration = %s AND id = %s",
            (tenant, int(vehicle_id)),
        )
        return rows[0] if rows else None

    def _max_active(self, tenant: str) -> int:
        if not self.parameter_service:
            return DEFAULT_MAX_ACTIVE
        try:
            value = self.parameter_service.get_parameter(
                tenant, "zzp_ritten.max_devices"
            )
        except Exception:  # a missing parameter must never block minting
            return DEFAULT_MAX_ACTIVE
        try:
            return int(value)
        except (TypeError, ValueError):
            return DEFAULT_MAX_ACTIVE

    def _assert_under_cap(self, tenant: str) -> None:
        rows = self.db.execute_query(
            """
            SELECT COUNT(*) AS n
              FROM zzp_device_tokens
             WHERE administration = %s AND revoked_at IS NULL
               AND expires_at > UTC_TIMESTAMP()
            """,
            (tenant,),
        )
        if rows and int(rows[0]["n"]) >= self._max_active(tenant):
            raise ValidationError(
                f"Device limit reached ({self._max_active(tenant)} active devices)"
            )
