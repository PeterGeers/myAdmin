"""AI model manifest loader (Flask plane) — the single source of AI model config.

Loads ``backend/src/services/ai_models.json`` (mirrored byte-identically at
``sam/shared/ai/ai_models.json``; a parity test asserts it) **at import time** and
validates it eagerly, so a broken manifest fails the app at boot rather than at
request time.

The manifest is a *data* file inside the deployment artifact — it is not fetched
remotely and never re-read per request; changing a model is a code change +
deploy (spec R1.9, design §4 "Load timing").

Backwards compatibility: ``services.ai_model_registry`` re-exports this module so
existing imports (``from services.ai_model_registry import resolver, RegistryError``)
and the ``Common/ai-model-registry`` tests keep working.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R1, R4; design §4).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

# ---------------------------------------------------------------------------
# Type aliases / constants
# ---------------------------------------------------------------------------

CostTier = Literal["free", "cheap", "paid"]

_VALID_COST_TIERS: tuple[str, ...] = ("free", "cheap", "paid")
_TIER_RANK: dict[str, int] = {"free": 0, "cheap": 1, "paid": 2}
_VALID_POLICIES: tuple[str, ...] = ("quality", "cost")

SUPPORTED_MANIFEST_VERSION = 1

# backend/src/services/ai/manifest.py -> backend/src/services/ai_models.json
MANIFEST_PATH: Path = Path(__file__).resolve().parent.parent / "ai_models.json"


# ---------------------------------------------------------------------------
# Exception
# ---------------------------------------------------------------------------


class RegistryError(Exception):
    """Raised for registry validation or resolution errors."""


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelEntry:
    """Immutable definition of a single AI model."""

    model_id: str
    cost_tier: CostTier
    max_tokens: int  # 1–16384
    default_timeout: int  # 1–300 seconds
    supports_vision: bool
    price_per_mtok: float | None = None  # average price per 1M tokens; None for retired
    retired: bool = False  # no longer offered by OpenRouter (see design §2)
    catalogue_verified_at: str | None = None


@dataclass(frozen=True)
class ModelOverride:
    """Per-model parameter overrides within a profile."""

    timeout: int | None = None  # 1–600 if specified
    max_tokens: int | None = None  # 1–16384 if specified


@dataclass(frozen=True)
class TaskProfile:
    """Named profile mapping a task type to an ordered fallback chain."""

    name: str
    fallback_chain: tuple  # Ordered tuple of model_id strings (1–10)
    overrides: dict[str, ModelOverride] = field(default_factory=dict)
    allowed_models: frozenset = frozenset()  # empty = unspecified (test fixtures only)
    max_cost_tier: CostTier = "paid"
    policy: str = "quality"  # informational: "quality" | "cost" (decision D9)


@dataclass(frozen=True)
class ResolvedModel:
    """Fully resolved model configuration for a consumer to use."""

    model_id: str
    timeout: int
    max_tokens: int
    cost_tier: CostTier
    supports_vision: bool


@dataclass(frozen=True)
class ManifestMeta:
    """Manifest header facts (version, catalogue evidence, free routers)."""

    version: int
    catalogue_verified_at: str | None
    catalogue_source: str | None
    free_routers: frozenset


# ---------------------------------------------------------------------------
# Validation functions (unchanged semantics from the legacy registry module)
# ---------------------------------------------------------------------------


def _validate_model_entry(entry: ModelEntry) -> None:
    """Validate a single ModelEntry's attributes.

    Raises RegistryError for:
    - cost_tier not in ("free", "cheap", "paid")
    - max_tokens not in [1, 16384]
    - default_timeout not in [1, 300]
    """
    if entry.cost_tier not in _VALID_COST_TIERS:
        raise RegistryError(
            f"Model '{entry.model_id}': cost_tier must be one of "
            f"{_VALID_COST_TIERS}, got '{entry.cost_tier}'"
        )

    if not (1 <= entry.max_tokens <= 16384):
        raise RegistryError(
            f"Model '{entry.model_id}': max_tokens must be in [1, 16384], "
            f"got {entry.max_tokens}"
        )

    if not (1 <= entry.default_timeout <= 300):
        raise RegistryError(
            f"Model '{entry.model_id}': default_timeout must be in [1, 300], "
            f"got {entry.default_timeout}"
        )


def _validate_profile(profile: TaskProfile, models: dict[str, ModelEntry]) -> None:
    """Validate a TaskProfile against registered models.

    Raises RegistryError for:
    - Empty fallback_chain or len > 10
    - Model_Identifier not in models dict
    - Duplicate model_ids in chain
    - Override referencing model not in chain
    - Override values out of range (timeout: 1-600, max_tokens: 1-16384)
    """
    chain = profile.fallback_chain

    # Chain length validation
    if len(chain) == 0:
        raise RegistryError(
            f"Profile '{profile.name}': fallback_chain must contain at least "
            f"1 model, got 0"
        )

    if len(chain) > 10:
        raise RegistryError(
            f"Profile '{profile.name}': fallback_chain must contain at most "
            f"10 models, got {len(chain)}"
        )

    # Unknown model references
    for model_id in chain:
        if model_id not in models:
            raise RegistryError(
                f"Profile '{profile.name}': model '{model_id}' is not a "
                f"registered model. Available models: "
                f"{sorted(models.keys())}"
            )

    # Duplicate model_ids in chain
    seen = set()
    for model_id in chain:
        if model_id in seen:
            raise RegistryError(
                f"Profile '{profile.name}': duplicate model '{model_id}' "
                f"in fallback_chain"
            )
        seen.add(model_id)

    # Orphaned overrides (override key not in chain)
    chain_set = set(chain)
    for model_id in profile.overrides:
        if model_id not in chain_set:
            raise RegistryError(
                f"Profile '{profile.name}': override for model '{model_id}' "
                f"is not referenced in the profile's fallback_chain"
            )

    # Override value range validation
    for model_id, override in profile.overrides.items():
        if override.timeout is not None and not (1 <= override.timeout <= 600):
            raise RegistryError(
                f"Profile '{profile.name}': override timeout for model "
                f"'{model_id}' must be in [1, 600], got {override.timeout}"
            )

        if override.max_tokens is not None and not (1 <= override.max_tokens <= 16384):
            raise RegistryError(
                f"Profile '{profile.name}': override max_tokens for model "
                f"'{model_id}' must be in [1, 16384], got {override.max_tokens}"
            )


def _validate_model_policy(entry: ModelEntry, free_routers: frozenset) -> None:
    """Manifest-only catalogue rules (spec R4.1/R4.6).

    - a retired entry carries no price (None or 0)
    - a live entry has a numeric price >= 0
    - ``cost_tier == "free"`` needs evidence: a ``:free`` id or membership of
      ``free_routers`` (retired entries are exempt)
    """
    if entry.retired:
        if entry.price_per_mtok not in (None, 0, 0.0):
            raise RegistryError(
                f"Model '{entry.model_id}': a retired entry carries no price, "
                f"got price_per_mtok={entry.price_per_mtok!r}"
            )
        return

    if entry.price_per_mtok is None or entry.price_per_mtok < 0:
        raise RegistryError(
            f"Model '{entry.model_id}': a live entry needs price_per_mtok >= 0, "
            f"got {entry.price_per_mtok!r}"
        )

    if entry.cost_tier == "free" and not (
        entry.model_id.endswith(":free") or entry.model_id in free_routers
    ):
        raise RegistryError(
            f"Model '{entry.model_id}': cost_tier 'free' requires a ':free' id or "
            f"membership of free_routers {sorted(free_routers)}"
        )


def _validate_profile_policy(
    profile: TaskProfile, models: dict[str, ModelEntry]
) -> None:
    """Manifest-only profile rules: allowed_models, max_cost_tier, policy, chain ⊆ allowed."""
    if not profile.allowed_models:
        raise RegistryError(
            f"Profile '{profile.name}': allowed_models must not be empty"
        )

    if profile.max_cost_tier not in _VALID_COST_TIERS:
        raise RegistryError(
            f"Profile '{profile.name}': max_cost_tier must be one of "
            f"{_VALID_COST_TIERS}, got '{profile.max_cost_tier}'"
        )

    if profile.policy not in _VALID_POLICIES:
        raise RegistryError(
            f"Profile '{profile.name}': policy must be one of "
            f"{_VALID_POLICIES}, got '{profile.policy}'"
        )

    for model_id in profile.allowed_models:
        if model_id not in models:
            raise RegistryError(
                f"Profile '{profile.name}': allowed model '{model_id}' is not a "
                f"registered model. Available models: {sorted(models.keys())}"
            )
        entry = models[model_id]
        if _TIER_RANK[entry.cost_tier] > _TIER_RANK[profile.max_cost_tier]:
            raise RegistryError(
                f"Profile '{profile.name}': model '{model_id}' has cost_tier "
                f"'{entry.cost_tier}' which exceeds max_cost_tier "
                f"'{profile.max_cost_tier}'"
            )

    for model_id in profile.fallback_chain:
        if model_id not in profile.allowed_models:
            raise RegistryError(
                f"Profile '{profile.name}': chain model '{model_id}' is not in "
                f"allowed_models"
            )


# ---------------------------------------------------------------------------
# ProfileResolver
# ---------------------------------------------------------------------------


class ProfileResolver:
    """Resolves task profiles into ordered lists of fully-configured models."""

    def __init__(self, models: dict[str, ModelEntry], profiles: dict[str, TaskProfile]):
        self._models = models
        self._profiles = profiles

    def _profile(self, profile_name: str) -> TaskProfile:
        if profile_name not in self._profiles:
            available = sorted(self._profiles.keys())
            raise RegistryError(
                f"Unknown profile '{profile_name}'. Available profiles: {available}"
            )
        return self._profiles[profile_name]

    @staticmethod
    def _merge(
        entry: ModelEntry, override: ModelOverride | None
    ) -> tuple[int, int, bool, bool]:
        """Return (timeout, max_tokens, timeout_overridden, max_tokens_overridden)."""
        timeout = entry.default_timeout
        max_tokens = entry.max_tokens
        timeout_overridden = False
        max_tokens_overridden = False
        if override is not None:
            if override.timeout is not None:
                timeout = override.timeout
                timeout_overridden = True
            if override.max_tokens is not None:
                max_tokens = override.max_tokens
                max_tokens_overridden = True
        return timeout, max_tokens, timeout_overridden, max_tokens_overridden

    def resolve_profile(self, profile_name: str) -> list:
        """Resolve a profile name to its ordered fallback chain of ResolvedModel."""
        profile = self._profile(profile_name)
        resolved = []
        for model_id in profile.fallback_chain:
            entry = self._models[model_id]
            timeout, max_tokens, _, _ = self._merge(
                entry, profile.overrides.get(model_id)
            )
            resolved.append(
                ResolvedModel(
                    model_id=model_id,
                    timeout=timeout,
                    max_tokens=max_tokens,
                    cost_tier=entry.cost_tier,
                    supports_vision=entry.supports_vision,
                )
            )
        return resolved

    def list_models(self) -> list:
        """Return all registered ModelEntry instances."""
        return list(self._models.values())

    def list_profiles(self) -> list:
        """Return all registered profile names."""
        return list(self._profiles.keys())

    def get_profile_detail(self, profile_name: str) -> list:
        """Return detailed profile info including override indicators."""
        profile = self._profile(profile_name)
        details = []
        for model_id in profile.fallback_chain:
            entry = self._models[model_id]
            timeout, max_tokens, t_ovr, m_ovr = self._merge(
                entry, profile.overrides.get(model_id)
            )
            details.append(
                {
                    "model_id": model_id,
                    "timeout": timeout,
                    "max_tokens": max_tokens,
                    "cost_tier": entry.cost_tier,
                    "supports_vision": entry.supports_vision,
                    "timeout_overridden": t_ovr,
                    "max_tokens_overridden": m_ovr,
                }
            )
        return details


# ---------------------------------------------------------------------------
# Manifest loader
# ---------------------------------------------------------------------------


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json object_pairs_hook: reject duplicate keys (e.g. a model listed twice)."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RegistryError(f"Duplicate key in manifest: '{key}'")
        result[key] = value
    return result


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RegistryError(
            f"{where}: expected a JSON object, got {type(value).__name__}"
        )
    return value


def _require_str_list(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise RegistryError(f"{where}: expected a list of strings")
    return value


def _require_int(raw: dict[str, Any], key: str, where: str, lo: int, hi: int) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise RegistryError(f"{where}.{key}: expected an integer, got {value!r}")
    if not (lo <= value <= hi):
        raise RegistryError(f"{where}.{key}: must be in [{lo}, {hi}], got {value}")
    return value


def _require_bool(raw: dict[str, Any], key: str, where: str) -> bool:
    value = raw.get(key)
    if not isinstance(value, bool):
        raise RegistryError(f"{where}.{key}: expected true/false, got {value!r}")
    return value


def _optional_int(raw: dict[str, Any], key: str, where: str) -> int | None:
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RegistryError(
            f"{where}.{key}: expected an integer or null, got {value!r}"
        )
    return value


def _parse_models(
    raw_models: Any, free_routers: frozenset, default_verified: str | None
) -> dict[str, ModelEntry]:
    models: dict[str, ModelEntry] = {}
    for model_id, raw_entry in _require_mapping(raw_models, "manifest.models").items():
        where = f"models['{model_id}']"
        raw = _require_mapping(raw_entry, where)

        price = raw.get("price_per_mtok")
        if price is not None and (
            isinstance(price, bool) or not isinstance(price, (int, float))
        ):
            raise RegistryError(
                f"{where}.price_per_mtok: expected a number or null, got {price!r}"
            )

        verified = raw.get("catalogue_verified_at", default_verified)
        if verified is not None and not isinstance(verified, str):
            raise RegistryError(
                f"{where}.catalogue_verified_at: expected a string or null"
            )

        entry = ModelEntry(
            model_id=model_id,
            cost_tier=raw.get("cost_tier"),
            max_tokens=_require_int(raw, "max_tokens", where, 1, 16384),
            default_timeout=_require_int(raw, "default_timeout", where, 1, 300),
            supports_vision=_require_bool(raw, "supports_vision", where),
            price_per_mtok=price,
            retired=_require_bool(raw, "retired", where) if "retired" in raw else False,
            catalogue_verified_at=verified,
        )
        _validate_model_entry(entry)
        _validate_model_policy(entry, free_routers)
        models[model_id] = entry

    if not models:
        raise RegistryError("manifest.models: at least one model is required")
    return models


def _parse_profiles(
    raw_profiles: Any, models: dict[str, ModelEntry]
) -> dict[str, TaskProfile]:
    profiles: dict[str, TaskProfile] = {}
    for name, raw_profile in _require_mapping(
        raw_profiles, "manifest.profiles"
    ).items():
        where = f"profiles['{name}']"
        raw = _require_mapping(raw_profile, where)

        chain = tuple(_require_str_list(raw.get("chain"), f"{where}.chain"))
        allowed = frozenset(
            _require_str_list(raw.get("allowed_models"), f"{where}.allowed_models")
        )

        overrides: dict[str, ModelOverride] = {}
        raw_overrides = _require_mapping(
            raw.get("overrides") or {}, f"{where}.overrides"
        )
        for model_id, raw_override in raw_overrides.items():
            o_where = f"{where}.overrides['{model_id}']"
            override_raw = _require_mapping(raw_override, o_where)
            overrides[model_id] = ModelOverride(
                timeout=_optional_int(override_raw, "timeout", o_where),
                max_tokens=_optional_int(override_raw, "max_tokens", o_where),
            )

        profile = TaskProfile(
            name=name,
            fallback_chain=chain,
            overrides=overrides,
            allowed_models=allowed,
            max_cost_tier=raw.get("max_cost_tier", "paid"),
            policy=raw.get("policy", "quality"),
        )
        _validate_profile(profile, models)
        _validate_profile_policy(profile, models)
        profiles[name] = profile

    if not profiles:
        raise RegistryError("manifest.profiles: at least one profile is required")
    return profiles


def load_manifest(
    path: str | Path | None = None,
) -> tuple[dict[str, ModelEntry], dict[str, TaskProfile], ManifestMeta]:
    """Load + validate the manifest. Raises RegistryError (fail-fast) on any problem."""
    manifest_path = Path(path) if path is not None else MANIFEST_PATH

    try:
        with open(manifest_path, encoding="utf-8") as fh:
            data = json.load(fh, object_pairs_hook=_no_duplicate_keys)
    except FileNotFoundError as exc:
        raise RegistryError(f"AI model manifest not found: {manifest_path}") from exc
    except json.JSONDecodeError as exc:
        raise RegistryError(
            f"AI model manifest is not valid JSON ({manifest_path}): {exc}"
        ) from exc

    data = _require_mapping(data, "manifest")

    version = data.get("version")
    if version != SUPPORTED_MANIFEST_VERSION:
        raise RegistryError(
            f"manifest.version: unsupported version {version!r} "
            f"(expected {SUPPORTED_MANIFEST_VERSION})"
        )

    verified_at = data.get("catalogue_verified_at")
    if verified_at is not None and not isinstance(verified_at, str):
        raise RegistryError("manifest.catalogue_verified_at: expected a string or null")
    source = data.get("catalogue_source")
    if source is not None and not isinstance(source, str):
        raise RegistryError("manifest.catalogue_source: expected a string or null")

    free_routers = frozenset(
        _require_str_list(data.get("free_routers", []), "manifest.free_routers")
    )

    models = _parse_models(data.get("models"), free_routers, verified_at)
    profiles = _parse_profiles(data.get("profiles"), models)
    meta = ManifestMeta(
        version=version,
        catalogue_verified_at=verified_at,
        catalogue_source=source,
        free_routers=free_routers,
    )
    return models, profiles, meta


# ---------------------------------------------------------------------------
# Import-time load (fail-fast): the module-level singletons the consumers use
# ---------------------------------------------------------------------------

MODELS, PROFILES, MANIFEST_META = load_manifest()

MANIFEST_VERSION: int = MANIFEST_META.version
CATALOGUE_VERIFIED_AT: str | None = MANIFEST_META.catalogue_verified_at
CATALOGUE_SOURCE: str | None = MANIFEST_META.catalogue_source
FREE_ROUTERS: frozenset = MANIFEST_META.free_routers

resolver = ProfileResolver(MODELS, PROFILES)
