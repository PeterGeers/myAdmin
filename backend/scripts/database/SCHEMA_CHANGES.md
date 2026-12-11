# Database Schema Changes - Year-End Closure

## Overview

This document tracks database schema changes for the year-end closure feature.

## Changes

### 1. Add the device columns to `zzp_trips` and the `device_create` audit action (B4b — paired-device edge)

**Date**: 2026-12-11
**Migration Script**: `apply_zzp_trip_device_columns_migration.py`
**Purpose**: make a create from a paired phone **idempotent** (`client_uuid`, unique per administration),
**distinguishable** from an app-created trip (`source`), and **auditable as such**
(`zzp_trip_audit.action = 'device_create'`). Additive only — no row is rewritten; existing rows read
`source='app'`, `client_uuid=NULL`, and no audit row carries the new action.

```sql
ALTER TABLE zzp_trips
  ADD COLUMN client_uuid CHAR(36) NULL AFTER created_by,
  ADD COLUMN source ENUM('app','device') NOT NULL DEFAULT 'app' AFTER client_uuid,
  ADD UNIQUE KEY uq_trip_client_uuid (administration, client_uuid);

-- R2.8: the action ENUM is extended, never replaced. Appending a value at the END is an in-place,
-- instant ALTER in MySQL 8+ (no table rebuild, no row rewrite); the charset/collation/`NOT NULL`
-- are restated to match the existing definition exactly.
ALTER TABLE zzp_trip_audit
  MODIFY COLUMN action ENUM('created','updated','cancelled','device_create')
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL;
```

**Why the unique index is safe**: MySQL allows many `NULL`s in a UNIQUE index, so app-created trips
(`client_uuid IS NULL`) never collide; only a replayed device create meets `uq_trip_client_uuid`, and
the edge then answers `200` with the existing trip instead of writing a second row (R2.7).

**Idempotency**: the script probes `information_schema.COLUMNS` per column, `information_schema.STATISTICS`
per index, and the current ENUM values for the audit action; a re-run prints `already exists - skipped`
(or `already allowed … - skipped`).

**Rollback**:

```sql
ALTER TABLE zzp_trips DROP INDEX uq_trip_client_uuid;
ALTER TABLE zzp_trips DROP COLUMN source, DROP COLUMN client_uuid;

-- Only once no row carries the action — MySQL refuses to shrink an ENUM that is in use:
UPDATE zzp_trip_audit SET action = 'created' WHERE action = 'device_create';
ALTER TABLE zzp_trip_audit
  MODIFY COLUMN action ENUM('created','updated','cancelled')
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL;
```

### 0. Create zzp_device_tokens (B2 — device pairing)

**Date**: 2026-12-10
**Migration Script**: `apply_zzp_device_tokens_migration.py`
**Purpose**: hold the per-vehicle device credential used by a paired phone (ZZP trip registration).
Additive only — no existing table, column or data is modified.

```sql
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Invariants**

- `token_hash` is SHA-256 hex; the plaintext token is never stored.
- `uq_device_token_hash` — one row per credential.
- `active_vehicle_id` + `uq_active_device_per_vehicle` — **exactly one ACTIVE device per vehicle**;
  revoking a row (setting `revoked_at`) removes it from the index, so a new pairing can take the slot.
- `fk_device_vehicle` — a device cannot outlive its vehicle row.

**Rollback**

```sql
DROP TABLE zzp_device_tokens;
```

Safe at any time: nothing else references the table, and reverting the code leaves an unused table.

### 1. Add parameters Column to rekeningschema Table

**Date**: 2026-03-01  
**Migration Script**: `add_parameters_column.sql`  
**Purpose**: Support flexible account configuration for year-end closure and future features

**Change Details**:

```sql
ALTER TABLE rekeningschema
ADD COLUMN parameters JSON DEFAULT NULL
COMMENT 'JSON configuration for account roles';
```

**Column Specification**:

- **Name**: `parameters`
- **Type**: `JSON`
- **Nullable**: `YES`
- **Default**: `NULL`
- **Comment**: JSON configuration for account roles (e.g., {"roles": ["equity_result", "pl_closing"]})

**Index Added**:

```sql
CREATE INDEX idx_parameters_roles ON rekeningschema
((CAST(JSON_EXTRACT(parameters, '$.roles') AS CHAR(255) ARRAY)));
```

This index improves performance when querying accounts by role.

## JSON Structure

### Parameters Column Format

```json
{
  "roles": ["role_name_1", "role_name_2"]
}
```

### Supported Roles

For year-end closure:

- `equity_result` - Equity result account (e.g., 3080) - VW='N'
- `pl_closing` - P&L closing account (e.g., 8099) - VW='Y'
- `interim_opening_balance` - Interim account for opening balances (e.g., 2001) - VW='N'

Future features may add additional roles (e.g., VAT, tourist tax).

### Example Values

**Single role**:

```json
{ "roles": ["equity_result"] }
```

**Multiple roles**:

```json
{ "roles": ["equity_result", "interim_opening_balance"] }
```

**No roles** (default):

```json
null
```

## Usage Examples

### Setting Account Roles

```sql
-- Set equity result account
UPDATE rekeningschema
SET parameters = JSON_OBJECT('roles', JSON_ARRAY('equity_result'))
WHERE Account = '3080' AND administration = 'MyTenant';

-- Set P&L closing account
UPDATE rekeningschema
SET parameters = JSON_OBJECT('roles', JSON_ARRAY('pl_closing'))
WHERE Account = '8099' AND administration = 'MyTenant';

-- Set interim account
UPDATE rekeningschema
SET parameters = JSON_OBJECT('roles', JSON_ARRAY('interim_opening_balance'))
WHERE Account = '2001' AND administration = 'MyTenant';

-- Set multiple roles
UPDATE rekeningschema
SET parameters = JSON_OBJECT('roles', JSON_ARRAY('equity_result', 'interim_opening_balance'))
WHERE Account = '3080' AND administration = 'MyTenant';
```

### Querying by Role

```sql
-- Find equity result account
SELECT Account, AccountName, VW, parameters
FROM rekeningschema
WHERE administration = 'MyTenant'
AND JSON_CONTAINS(parameters->'$.roles', '"equity_result"')
LIMIT 1;

-- Find all accounts with any role
SELECT Account, AccountName, parameters
FROM rekeningschema
WHERE administration = 'MyTenant'
AND parameters IS NOT NULL;

-- Extract roles from parameters
SELECT Account, AccountName,
       JSON_EXTRACT(parameters, '$.roles') as roles
FROM rekeningschema
WHERE administration = 'MyTenant'
AND parameters IS NOT NULL;
```

### Python Helper Function

```python
def get_account_by_role(cursor, administration, role):
    """
    Get account code by role name.

    Args:
        cursor: Database cursor
        administration: Tenant identifier
        role: Role name (e.g., 'equity_result')

    Returns:
        Account code or None if not found
    """
    import json

    cursor.execute("""
        SELECT Account, AccountName, VW
        FROM rekeningschema
        WHERE administration = %s
        AND JSON_CONTAINS(parameters->'$.roles', %s)
        LIMIT 1
    """, (administration, json.dumps(role)))

    result = cursor.fetchone()
    return result['Account'] if result else None
```

## Testing

### Run Migration

```bash
# Connect to MySQL
docker-compose exec mysql mysql -u peter -p myAdmin_test

# Run migration
source /path/to/add_parameters_column.sql

# Verify
DESCRIBE rekeningschema;
```

### Run Tests

```bash
# In container
docker-compose exec backend bash
cd /app
source .venv/bin/activate

# Run test script
python scripts/database/test_parameters_column.py
```

Expected output:

```
============================================================
Testing parameters JSON column in rekeningschema
============================================================
Testing parameters column existence...
✓ Parameters column exists
  Type: json
  Nullable: YES
  Comment: JSON configuration for account roles

Testing JSON operations...
  Using test account: 1000 (Bank Account)

  Test 1: Setting JSON value...
  ✓ JSON value set

  Test 2: Reading JSON value...
  ✓ Parameters: {"roles": ["test_role"]}
  ✓ Roles: ["test_role"]

  Test 3: JSON_CONTAINS query...
  ✓ Found 1 account(s) with 'test_role'

  Test 4: Setting multiple roles...
  ✓ Multiple roles: {"roles": ["equity_result", "test_role"]}

  Test 5: Clearing parameters...
  ✓ Parameters cleared

Testing get_account_by_role helper function...
  ✓ Found account for role 'equity_result': 1000 (Bank Account)
    VW: N
    Parameters: {"roles": ["equity_result"]}

============================================================
Test Summary
============================================================
✓ PASS: Column exists
✓ PASS: JSON operations
✓ PASS: Helper function

============================================================
All tests passed!
```

## Rollback

If needed, the change can be rolled back:

```sql
-- Remove index
DROP INDEX idx_parameters_roles ON rekeningschema;

-- Remove column
ALTER TABLE rekeningschema DROP COLUMN parameters;
```

## Performance Considerations

- JSON column adds minimal storage overhead (NULL for most accounts)
- Index on roles array improves query performance
- JSON operations are efficient in MySQL 8.0+
- Typical query time: < 1ms for finding account by role

## Compatibility

- **MySQL Version**: 8.0+ (required for JSON support)
- **Backward Compatibility**: Existing queries not affected (new column is nullable)
- **Forward Compatibility**: Extensible for future features (VAT, tourist tax, etc.)

## Migration Checklist

- [x] Create migration SQL script
- [x] Create test script
- [x] Document schema changes
- [ ] Test on development database
- [ ] Test on staging database
- [ ] Deploy to production
- [ ] Verify in production

## Related Files

- Migration: `backend/scripts/database/add_parameters_column.sql`
- Tests: `backend/scripts/database/test_parameters_column.py`
- Documentation: This file
- Design: `.kiro/specs/FIN/Year end closure/design-migration.md`
- Requirements: `.kiro/specs/FIN/Year end closure/requirements.md`
