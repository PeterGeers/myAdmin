"""
ParameterService: Resolves flat key-value parameters with scope inheritance and caching.

Scope resolution order: user -> role -> tenant -> system.
Secrets are encrypted/decrypted via CredentialService delegation.
Cache is in-process dict with write-through invalidation.

Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8
Reference: .kiro/specs/parameter-driven-config/design.md
"""

import json
import logging
from typing import Any

from domain_errors import ValidationError
from services.parameter_code_defaults import CODE_DEFAULTS

logger = logging.getLogger(__name__)

VALID_SCOPES = ("system", "tenant", "role", "user")
VALID_VALUE_TYPES = ("string", "number", "boolean", "json")
SCOPE_CHAIN = ["user", "role", "tenant", "system"]


class ParameterService:
    """Resolves flat key-value parameters by walking the scope inheritance chain."""

    def __init__(self, db, credential_service=None):
        self._cache: dict[tuple, Any] = {}
        self.db = db
        self.credential_service = credential_service

    def get_param(
        self,
        namespace: str,
        key: str,
        tenant: str | None = None,
        role: str | None = None,
        user: str | None = None,
    ) -> Any:
        """
        Resolve parameter value by walking scope chain: user -> role -> tenant -> system.
        Falls back to CODE_DEFAULTS at system scope when no DB value exists.
        Returns None if no value found at any scope.
        """
        scope_lookups = [
            ("user", user),
            ("role", role),
            ("tenant", tenant),
            ("system", "_system_"),
        ]

        for scope, scope_id in scope_lookups:
            if scope_id is None:
                continue
            cache_key = (scope, scope_id, namespace, key)
            if cache_key in self._cache:
                return self._cache[cache_key]

            value = self._resolve_from_db(scope, scope_id, namespace, key)
            if value is not None:
                self._cache[cache_key] = value
                return value

        # Fallback: check CODE_DEFAULTS (acts as system scope)
        code_default = CODE_DEFAULTS.get((namespace, key))
        if code_default is not None:
            return code_default["value"]

        return None

    def get_param_revision(
        self,
        namespace: str,
        key: str,
        tenant: str | None = None,
        role: str | None = None,
        user: str | None = None,
    ) -> Any:
        """Return the per-param revision (``updated_at``) of the resolved row, else None.

        Reads the ``updated_at`` timestamp of the FIRST scope row that actually
        resolves the ``get_param`` value (walking the same user -> role -> tenant
        chain, skipping any scope whose id is ``None``). This is the per-parameter
        freshness signal the governance projection needs to fix the "version-bump
        trap": the ``members.*`` config rows must bump their projected ``version``
        when a param is EDITED even though the tenant row was not touched, so the
        version-guarded conditional put in ``ProjectionSync`` actually writes the
        change instead of silently skipping it.

        ``updated_at`` is the ``parameters`` table's ``ON UPDATE CURRENT_TIMESTAMP``
        column: it advances on a genuine value change and is stable on an unchanged
        re-sync — exactly the monotonic-yet-idempotent property the conditional
        write relies on (R5.6). It is READ-ONLY (a plain SELECT); this method never
        writes MySQL, so the sync's one-directional guarantee is preserved.

        Returns ``None`` when the value comes from a ``CODE_DEFAULTS`` fallback (no
        DB row to date-stamp) or when no scope resolves — callers treat that as "no
        per-param revision" and fall back to the tenant-row version.
        """
        scope_lookups = [
            ("user", user),
            ("role", role),
            ("tenant", tenant),
            ("system", "_system_"),
        ]
        for scope, scope_id in scope_lookups:
            if scope_id is None:
                continue
            revision = self._resolve_revision_from_db(scope, scope_id, namespace, key)
            if revision is not None:
                return revision
        return None

    def set_param(
        self,
        scope: str,
        scope_id: str,
        namespace: str,
        key: str,
        value: Any,
        value_type: str = "string",
        is_secret: bool = False,
        created_by: str | None = None,
    ) -> None:
        """
        Write parameter value at specified scope. Invalidates cache for this key.
        Encrypts value via CredentialService if is_secret=True.
        """
        if scope not in VALID_SCOPES:
            raise ValidationError(
                f"Invalid scope '{scope}'. Valid scopes: {', '.join(VALID_SCOPES)}"
            )
        if value_type not in VALID_VALUE_TYPES:
            raise ValidationError(
                f"Invalid value_type '{value_type}'. Valid types: {', '.join(VALID_VALUE_TYPES)}"
            )

        self._validate_value_type(value, value_type)

        store_value = value
        if is_secret:
            if self.credential_service is None:
                raise RuntimeError(
                    "CredentialService is required for secret parameters"
                )
            store_value = self.credential_service.encrypt_credential(value)

        json_value = json.dumps(store_value)

        upsert_sql = """
            INSERT INTO parameters (scope, scope_id, namespace, `key`, value, value_type, is_secret, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                value = VALUES(value),
                value_type = VALUES(value_type),
                is_secret = VALUES(is_secret),
                created_by = VALUES(created_by)
        """
        self.db.execute_query(
            upsert_sql,
            (
                scope,
                scope_id,
                namespace,
                key,
                json_value,
                value_type,
                is_secret,
                created_by,
            ),
            fetch=False,
            commit=True,
        )
        self._invalidate_cache(namespace, key)

    def delete_param(self, scope: str, scope_id: str, namespace: str, key: str) -> bool:
        """Delete parameter override at specified scope. Invalidates cache."""
        if scope not in VALID_SCOPES:
            raise ValidationError(
                f"Invalid scope '{scope}'. Valid scopes: {', '.join(VALID_SCOPES)}"
            )

        delete_sql = """
            DELETE FROM parameters
            WHERE scope = %s AND scope_id = %s AND namespace = %s AND `key` = %s
        """
        result = self.db.execute_query(
            delete_sql, (scope, scope_id, namespace, key), fetch=False, commit=True
        )
        self._invalidate_cache(namespace, key)
        return result is not None and result > 0

    def get_params_by_namespace(self, namespace: str, tenant: str) -> list[dict]:
        """
        Return all parameters in a namespace for a tenant, with scope origin indicator.
        Used by the admin API to show where each value comes from.

        Merges three sources:
        1. Tenant-scope DB rows  (scope_origin = 'tenant')
        2. System-scope DB rows  (scope_origin = 'system')
        3. CODE_DEFAULTS entries  (scope_origin = 'system', id = None)

        Tenant-scope rows take precedence over system-scope rows and code defaults.
        System-scope DB rows take precedence over code defaults for the same key.
        Code defaults that have no DB row at all are included with scope_origin 'system'.
        """
        query = """
            SELECT id, scope, scope_id, namespace, `key`, value, value_type, is_secret
            FROM parameters
            WHERE namespace = %s AND (
                (scope = 'tenant' AND scope_id = %s)
                OR scope = 'system'
            )
            ORDER BY `key`, FIELD(scope, 'tenant', 'system')
        """
        rows = self.db.execute_query(query, (namespace, tenant), fetch=True)

        seen_keys: dict[str, bool] = {}
        results: list[dict] = []

        # Process DB rows first (tenant rows come before system rows due to ORDER BY)
        for row in rows:
            key = row["key"]
            if key in seen_keys:
                continue
            seen_keys[key] = True

            raw_value = row["value"]
            parsed = self._parse_json_value(raw_value)

            if row["is_secret"] and self.credential_service:
                try:
                    parsed = self.credential_service.decrypt_credential(parsed)
                except Exception:
                    logger.warning(
                        "Failed to decrypt secret param %s.%s", namespace, key
                    )

            results.append(
                {
                    "id": row["id"],
                    "namespace": namespace,
                    "key": key,
                    "value": parsed,
                    "value_type": row["value_type"],
                    "scope_origin": row["scope"],
                    "is_secret": bool(row["is_secret"]),
                    "has_code_default": (namespace, key) in CODE_DEFAULTS,
                }
            )

        # Merge CODE_DEFAULTS entries that have no matching DB row
        for (ns, key), default_def in CODE_DEFAULTS.items():
            if ns != namespace:
                continue
            if key in seen_keys:
                continue
            seen_keys[key] = True
            results.append(
                {
                    "id": None,
                    "namespace": namespace,
                    "key": key,
                    "value": default_def["value"],
                    "value_type": default_def["value_type"],
                    "scope_origin": "system",
                    "is_secret": False,
                    "has_code_default": True,
                }
            )

        return results

    def seed_module_params(self, tenant: str, module_name: str) -> int:
        """
        Seed required parameters for a module from ModuleRegistry defaults.
        Only seeds params that don't already have a tenant-level value.
        Returns count of params seeded.
        """
        from services.module_registry import MODULE_REGISTRY

        module = MODULE_REGISTRY.get(module_name)
        if not module:
            logger.warning("Module '%s' not found in MODULE_REGISTRY", module_name)
            return 0

        seeded = 0
        for param_key, param_def in module.get("required_params", {}).items():
            parts = param_key.split(".", 1)
            namespace = parts[0] if len(parts) > 1 else "general"
            key = parts[1] if len(parts) > 1 else parts[0]

            existing = self._resolve_from_db("tenant", tenant, namespace, key)
            if existing is not None:
                continue

            default = param_def.get("default")
            if default is None:
                continue

            value_type = param_def.get("type", "string")
            self.set_param(
                "tenant",
                tenant,
                namespace,
                key,
                default,
                value_type=value_type,
                created_by="module_seed",
            )
            seeded += 1

        return seeded

    def invalidate_namespace(self, namespace: str, tenant: str | None = None) -> None:
        """Drop cached values for a whole ``namespace`` (optionally one tenant).

        The governance projection sync (:class:`services.projection_sync.ProjectionSync`)
        is a long-lived, process-wide singleton: its ``ParameterService`` is built once
        and REUSED across every on-change sync for the life of the Flask process. Because
        :meth:`get_param` memoises resolved values in :attr:`_cache`, a value read during
        one sync run stays cached, so a LATER sync run can serialize STALE content even
        though a tenant admin has since edited the param through a DIFFERENT service
        instance (the save route's own ``ParameterService``, whose write-through
        invalidation never reaches this one). Meanwhile :meth:`get_param_revision` is
        UNCACHED and reads the fresh ``updated_at`` — so the projected row's ``version``
        advances while its CONTENT lags: the version/content desync (the "wedge").

        This seam lets the sync start each run from a coherent (non-stale) source: before
        building a tenant's ``config#*`` rows it drops this service's cached ``members.*``
        values for that tenant, so the builders re-read the CURRENT value and the built
        content always matches the (equally current) version. READ-ONLY cache maintenance —
        no MySQL I/O — so the sync's one-directional guarantee is untouched.

        Args:
            namespace: The parameter namespace to evict (e.g. ``"members"``).
            tenant: When given, evict only that tenant's cached values in the
                namespace (the ``("tenant", tenant, namespace, …)`` cache keys);
                when ``None``, evict every scope's entries in the namespace.
        """
        keys_to_remove = [
            k
            for k in self._cache
            if k[2] == namespace
            and (tenant is None or (k[0] == "tenant" and k[1] == tenant))
        ]
        for k in keys_to_remove:
            del self._cache[k]

    def _invalidate_cache(self, namespace: str, key: str) -> None:
        """Remove all cache entries matching this namespace+key across all scopes."""
        keys_to_remove = [k for k in self._cache if k[2] == namespace and k[3] == key]
        for k in keys_to_remove:
            del self._cache[k]

    def _resolve_revision_from_db(
        self, scope: str, scope_id: str, namespace: str, key: str
    ) -> Any:
        """Return the ``updated_at`` of a specific scope+key row, or ``None`` if absent.

        READ-ONLY (a single parameterized SELECT, no write) — mirrors
        :meth:`_resolve_from_db` but reads the per-row freshness column
        (``updated_at``, the table's ``ON UPDATE CURRENT_TIMESTAMP``) rather than the
        value. Used by :meth:`get_param_revision` to supply the per-parameter version
        the governance projection needs. Not cached: it backs a projection sync run
        that must observe the latest edit, and the value cache would otherwise mask a
        fresh ``updated_at`` after a save.
        """
        query = """
            SELECT updated_at FROM parameters
            WHERE scope = %s AND scope_id = %s AND namespace = %s AND `key` = %s
            LIMIT 1
        """
        rows = self.db.execute_query(
            query, (scope, scope_id, namespace, key), fetch=True
        )
        if not rows:
            return None
        return rows[0].get("updated_at")

    def _resolve_from_db(
        self, scope: str, scope_id: str, namespace: str, key: str
    ) -> Any:
        """Query the parameters table for a specific scope+key combination."""
        query = """
            SELECT value, is_secret FROM parameters
            WHERE scope = %s AND scope_id = %s AND namespace = %s AND `key` = %s
            LIMIT 1
        """
        rows = self.db.execute_query(
            query, (scope, scope_id, namespace, key), fetch=True
        )
        if not rows:
            return None

        row = rows[0]
        parsed = self._parse_json_value(row["value"])

        if row["is_secret"] and self.credential_service:
            try:
                parsed = self.credential_service.decrypt_credential(parsed)
            except Exception:
                logger.warning(
                    "Failed to decrypt secret param %s.%s at scope %s",
                    namespace,
                    key,
                    scope,
                )

        return parsed

    @staticmethod
    def _parse_json_value(raw) -> Any:
        """Parse a JSON-encoded value from the database."""
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return raw
        return raw

    @staticmethod
    def _validate_value_type(value: Any, value_type: str) -> None:
        """Validate that value matches the declared value_type."""
        if value_type == "string" and not isinstance(value, str):
            raise ValidationError(f"Expected string value, got {type(value).__name__}")
        elif value_type == "number" and not isinstance(value, (int, float)):
            raise ValidationError(f"Expected number value, got {type(value).__name__}")
        elif value_type == "boolean" and not isinstance(value, bool):
            raise ValidationError(f"Expected boolean value, got {type(value).__name__}")
        elif value_type == "json" and not isinstance(value, (dict, list)):
            raise ValidationError(
                f"Expected json value (dict or list), got {type(value).__name__}"
            )
