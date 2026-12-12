"""Add the device columns to `zzp_trips` and the device audit action (B4b — paired-device edge).

Additive and idempotent: it adds TWO nullable/defaulted columns and ONE unique index to
`zzp_trips`, and extends the `zzp_trip_audit.action` ENUM with `device_create`. Nothing else
is touched and no row is rewritten; existing rows read as `source='app'`,
`client_uuid=NULL`, and no audit row carries the new action.

Why: a paired phone retries after a tunnel, so a create must be idempotent. `client_uuid`
(new, unique per administration) is that key; `source` keeps device-created rows
distinguishable for corrections and Belastingdienst review; and the audit action
`device_create` keeps a device write distinguishable from an in-app create without
overloading `created` (R2.8). Appending an ENUM value is an in-place, instant ALTER in
MySQL 8+ — no table rebuild.

MySQL allows many NULLs in a UNIQUE index, which is exactly what we need: app-created trips
keep `client_uuid = NULL` and never collide.

Rollback:
    ALTER TABLE zzp_trips DROP INDEX uq_trip_client_uuid;
    ALTER TABLE zzp_trips DROP COLUMN source, DROP COLUMN client_uuid;
    -- only once no row carries the action (otherwise MySQL refuses to shrink the ENUM):
    --   UPDATE zzp_trip_audit SET action = 'created' WHERE action = 'device_create';
    ALTER TABLE zzp_trip_audit
      MODIFY COLUMN action ENUM('created','updated','cancelled')
        CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL;

Usage:
    cd backend && .venv/bin/python scripts/database/apply_zzp_trip_device_columns_migration.py
"""

import os
import sys

BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC_DIR = os.path.join(BACKEND_ROOT, "src")
for path in (SRC_DIR, BACKEND_ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

from dotenv import load_dotenv

# Load backend/.env so the DB credentials match what the app uses (docker-compose MySQL locally).
load_dotenv(os.path.join(BACKEND_ROOT, ".env"))

from database import DatabaseManager

COLUMNS = {
    "client_uuid": "ADD COLUMN client_uuid CHAR(36) NULL AFTER created_by",
    "source": "ADD COLUMN source ENUM('app','device') NOT NULL DEFAULT 'app' AFTER client_uuid",
}
INDEX_NAME = "uq_trip_client_uuid"
INDEX_SQL = f"ADD UNIQUE KEY {INDEX_NAME} (administration, client_uuid)"

# R2.8: a device write is auditable as such, without overloading the app's 'created'.
AUDIT_TABLE = "zzp_trip_audit"
AUDIT_ACTION_COLUMN = "action"
AUDIT_ACTION_DEVICE = "device_create"
AUDIT_ENUM_SUFFIX = "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL"


def _column_exists(db, column: str) -> bool:
    rows = db.execute_query(
        """
        SELECT COUNT(*) AS n
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'zzp_trips' AND COLUMN_NAME = %s
        """,
        (column,),
    )
    return bool(rows[0]["n"])


def _index_exists(db, index: str) -> bool:
    rows = db.execute_query(
        """
        SELECT COUNT(*) AS n
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'zzp_trips' AND INDEX_NAME = %s
        """,
        (index,),
    )
    return bool(rows[0]["n"])


def _enum_values(db, table: str, column: str) -> list[str] | None:
    """Current ENUM values of a column, or None when the column is absent / not an ENUM."""
    rows = db.execute_query(
        "SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (table, column),
    )
    if not rows:
        return None
    raw = rows[0]["t"]
    if isinstance(raw, bytes):
        raw = raw.decode()
    if not raw.startswith("enum("):
        return None
    return [value.strip().strip("'") for value in raw[len("enum(") : -1].split(",")]


def apply_migration() -> None:
    """Add the two columns and the unique index when missing, then verify the result."""
    db = DatabaseManager()

    for column, clause in COLUMNS.items():
        if _column_exists(db, column):
            print(f"Column 'zzp_trips.{column}' already exists - skipped")
            continue
        db.execute_query(f"ALTER TABLE zzp_trips {clause}", fetch=False, commit=True)
        print(f"Added column 'zzp_trips.{column}'")

    if _index_exists(db, INDEX_NAME):
        print(f"Index '{INDEX_NAME}' already exists - skipped")
    else:
        db.execute_query(f"ALTER TABLE zzp_trips {INDEX_SQL}", fetch=False, commit=True)
        print(f"Added index '{INDEX_NAME}'")

    actions = _enum_values(db, AUDIT_TABLE, AUDIT_ACTION_COLUMN)
    if actions is None:
        print(
            f"!! {AUDIT_TABLE}.{AUDIT_ACTION_COLUMN} is missing or not an ENUM - left alone"
        )
    elif AUDIT_ACTION_DEVICE in actions:
        print(
            f"'{AUDIT_ACTION_DEVICE}' already allowed on {AUDIT_TABLE}.action - skipped"
        )
    else:
        values = ", ".join(f"'{value}'" for value in [*actions, AUDIT_ACTION_DEVICE])
        db.execute_query(
            f"ALTER TABLE {AUDIT_TABLE} MODIFY COLUMN {AUDIT_ACTION_COLUMN} "
            f"ENUM({values}) {AUDIT_ENUM_SUFFIX}",
            fetch=False,
            commit=True,
        )
        print(f"Extended {AUDIT_TABLE}.action with '{AUDIT_ACTION_DEVICE}'")

    print(
        f"Audit actions now allowed: {_enum_values(db, AUDIT_TABLE, AUDIT_ACTION_COLUMN)}"
    )

    shape = db.execute_query(
        """
        SELECT COLUMN_NAME AS name, COLUMN_TYPE AS type, IS_NULLABLE AS nullable, COLUMN_DEFAULT AS dflt
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'zzp_trips'
          AND COLUMN_NAME IN ('client_uuid', 'source')
        ORDER BY ORDINAL_POSITION
        """
    )

    def _txt(value: object) -> object:
        """information_schema values can arrive as bytes; decode for readable output."""
        return value.decode() if isinstance(value, bytes) else value

    for row in shape:
        print(
            f"  {_txt(row['name'])}: {_txt(row['type'])} "
            f"null={_txt(row['nullable'])} default={_txt(row['dflt'])}"
        )

    indexes = db.execute_query(
        """
        SELECT DISTINCT INDEX_NAME AS name
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'zzp_trips'
          AND INDEX_NAME = %s
        """,
        (INDEX_NAME,),
    )
    print(
        f"Idempotency index present: {sorted(row['name'] for row in indexes) or 'NONE'}"
    )

    counts = db.execute_query(
        "SELECT COUNT(*) AS total, SUM(client_uuid IS NOT NULL) AS with_uuid FROM zzp_trips"
    )[0]
    print(f"Rows: {counts['total']} (with client_uuid: {counts['with_uuid'] or 0})")
    print("Migration completed successfully")


if __name__ == "__main__":
    apply_migration()
