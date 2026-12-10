"""Create the zzp_device_tokens table (B2 — device pairing).

Additive and idempotent: it creates ONE new table and touches nothing else.
`zzp_trips`, `zzp_trip_audit` and `zzp_vehicles` are not altered.

Rule: exactly one ACTIVE device per vehicle, enforced by the generated column
`active_vehicle_id` + its unique index (a revoked row drops out of the index).

Rollback: DROP TABLE zzp_device_tokens;

Usage:
    python backend/scripts/database/apply_zzp_device_tokens_migration.py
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

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS zzp_device_tokens (
  id                INT AUTO_INCREMENT PRIMARY KEY,
  administration    VARCHAR(100) NOT NULL,
  vehicle_id        INT          NOT NULL,
  created_by        VARCHAR(255) NOT NULL,
  label             VARCHAR(100) NOT NULL,
  token_hash        CHAR(64)     NOT NULL,
  token_prefix      VARCHAR(16)  NOT NULL,
  scopes            JSON         NOT NULL,
  last_used_at      DATETIME     NULL,
  revoked_at        DATETIME     NULL,
  revoked_by        VARCHAR(255) NULL,
  expires_at        DATETIME     NOT NULL,
  created_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  active_vehicle_id INT AS (CASE WHEN revoked_at IS NULL THEN vehicle_id END) STORED,
  UNIQUE KEY uq_device_token_hash (token_hash),
  UNIQUE KEY uq_active_device_per_vehicle (active_vehicle_id),
  KEY idx_device_admin (administration, revoked_at),
  CONSTRAINT fk_device_vehicle FOREIGN KEY (vehicle_id) REFERENCES zzp_vehicles(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def apply_migration() -> None:
    """Create zzp_device_tokens when missing, then verify its shape."""
    db = DatabaseManager()

    exists = bool(
        db.execute_query(
            """
            SELECT COUNT(*) AS n
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'zzp_device_tokens'
            """
        )[0]["n"]
    )

    if exists:
        print("Table 'zzp_device_tokens' already exists - nothing to do")
    else:
        db.execute_query(CREATE_SQL, fetch=False, commit=True)
        print("Created table 'zzp_device_tokens'")

    indexes = db.execute_query(
        """
        SELECT DISTINCT INDEX_NAME AS name
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'zzp_device_tokens'
          AND INDEX_NAME IN ('uq_device_token_hash', 'uq_active_device_per_vehicle')
        """
    )
    print(
        f"Guarantee indexes present: {sorted(row['name'] for row in indexes) or 'NONE'}"
    )

    rows = db.execute_query("SELECT COUNT(*) AS n FROM zzp_device_tokens")[0]["n"]
    print(f"Rows in zzp_device_tokens: {rows}")
    print("Migration completed successfully")


if __name__ == "__main__":
    apply_migration()
