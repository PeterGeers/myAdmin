"""SAM-plane AI model registry loader (the manifest copy in ``sam/shared/ai``).

Independent implementation of the same vocabulary + validation as the Flask
plane — NO cross-plane import (steering 36 rule 5); a parity test asserts the two
``ai_models.json`` copies are byte-identical.

Load timing: read once at import (Lambda cold start) and cached in module globals
for warm invocations; never re-read per request. A manifest change is a deploy.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R1, design §4/§6).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MANIFEST_PATH: Path = Path(__file__).resolve().parent / "ai_models.json"
SUPPORTED_MANIFEST_VERSION = 1

_VALID_COST_TIERS = ("free", "cheap", "paid")
_TIER_RANK = {"free": 0, "cheap": 1, "paid": 2}
_VALID_POLICIES = ("quality", "cost")


class RegistryError(Exception):
    """Raised for registry validation or resolution errors."""


@dataclass(frozen=True)
class ModelEntry:
    model_id: str
    cost_tier: str
    max_tokens: int
    default_timeout: int
    supports_vision: bool
    price_per_mtok: float | None = None
    retired: bool = False
    catalogue_verified_at: str | None = None


@dataclass(frozen=True)
class ModelOverride:
    timeout: int | None = None
    max_tokens: int | None = None


@dataclass(frozen=True)
class TaskProfile:
    name: str
    chain: tuple
    overrides: dict[str, ModelOverride] = field(default_factory=dict)
    allowed_models: frozenset = frozenset()
    max_cost_tier: str = "paid"
    policy: str = "quality"


@dataclass(frozen=True)
class ResolvedModel:
    model_id: str
    timeout: int
    max_tokens: int
    cost_tier: str
    supports_vision: bool


# ---------------------------------------------------------------------------
# Validation (same rules as the Flask plane's services.ai.manifest)
# ---------------------------------------------------------------------------


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json object_pairs_hook: reject duplicate keys (e.g. a model listed twice)."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RegistryError(f"Duplicate key in manifest: '{key}'")
        result[key] = value
    return result


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RegistryError(message)


def _validate_model_entry(entry: ModelEntry, free_routers: frozenset) -> None:
    _require(
        entry.cost_tier in _VALID_COST_TIERS,
        f"Model '{entry.model_id}': cost_tier must be one of {_VALID_COST_TIERS}, "
        f"got '{entry.cost_tier}'",
    )
    _require(
        1 <= entry.max_tokens <= 16384,
        f"Model '{entry.model_id}': max_tokens must be in [1, 16384], got {entry.max_tokens}",
    )
    _require(
        1 <= entry.default_timeout <= 300,
        f"Model '{entry.model_id}': default_timeout must be in [1, 300], "
        f"got {entry.default_timeout}",
    )

    if entry.retired:
        _require(
            entry.price_per_mtok in (None, 0, 0.0),
            f"Model '{entry.model_id}': a retired entry carries no price, "
            f"got price_per_mtok={entry.price_per_mtok!r}",
        )
        return

    _require(
        entry.price_per_mtok is not None and entry.price_per_mtok >= 0,
        f"Model '{entry.model_id}': a live entry needs price_per_mtok >= 0, "
        f"got {entry.price_per_mtok!r}",
    )
    if entry.cost_tier == "free":
        _require(
            entry.model_id.endswith(":free") or entry.model_id in free_routers,
            f"Model '{entry.model_id}': cost_tier 'free' requires a ':free' id or "
            f"membership of free_routers {sorted(free_routers)}",
        )


def _validate_profile(profile: TaskProfile, models: dict[str, ModelEntry]) -> None:
    chain = profile.chain
    _require(
        1 <= len(chain) <= 10,
        f"Profile '{profile.name}': chain must contain 1–10 models, got {len(chain)}",
    )
    for model_id in chain:
        _require(
            model_id in models,
            f"Profile '{profile.name}': model '{model_id}' is not a registered model",
        )
    _require(
        len(set(chain)) == len(chain),
        f"Profile '{profile.name}': duplicate model in chain",
    )
    chain_set = set(chain)
    for model_id in profile.overrides:
        _require(
            model_id in chain_set,
            f"Profile '{profile.name}': override for model '{model_id}' is not "
            f"referenced in the profile's chain",
        )
    for model_id, override in profile.overrides.items():
        if override.timeout is not None:
            _require(
                1 <= override.timeout <= 600,
                f"Profile '{profile.name}': override timeout for model '{model_id}' "
                f"must be in [1, 600], got {override.timeout}",
            )
        if override.max_tokens is not None:
            _require(
                1 <= override.max_tokens <= 16384,
                f"Profile '{profile.name}': override max_tokens for model "
                f"'{model_id}' must be in [1, 16384], got {override.max_tokens}",
            )


def _validate_profile_policy(
    profile: TaskProfile, models: dict[str, ModelEntry]
) -> None:
    _require(
        bool(profile.allowed_models),
        f"Profile '{profile.name}': allowed_models must not be empty",
    )
    _require(
        profile.max_cost_tier in _VALID_COST_TIERS,
        f"Profile '{profile.name}': max_cost_tier must be one of "
        f"{_VALID_COST_TIERS}, got '{profile.max_cost_tier}'",
    )
    _require(
        profile.policy in _VALID_POLICIES,
        f"Profile '{profile.name}': policy must be one of {_VALID_POLICIES}, "
        f"got '{profile.policy}'",
    )
    for model_id in profile.allowed_models:
        _require(
            model_id in models,
            f"Profile '{profile.name}': allowed model '{model_id}' is not a "
            f"registered model",
        )
        entry = models[model_id]
        _require(
            _TIER_RANK[entry.cost_tier] <= _TIER_RANK[profile.max_cost_tier],
            f"Profile '{profile.name}': model '{model_id}' has cost_tier "
            f"'{entry.cost_tier}' which exceeds max_cost_tier '{profile.max_cost_tier}'",
        )
    for model_id in profile.chain:
        _require(
            model_id in profile.allowed_models,
            f"Profile '{profile.name}': chain model '{model_id}' is not in allowed_models",
        )


# ---------------------------------------------------------------------------
# Registry object + loader
# ---------------------------------------------------------------------------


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


def _optional_int(
    raw: dict[str, Any], key: str, where: str, lo: int, hi: int
) -> int | None:
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RegistryError(f"{where}.{key}: expected an integer, got {value!r}")
    if not (lo <= value <= hi):
        raise RegistryError(f"{where}.{key}: must be in [{lo}, {hi}], got {value}")
    return value


def _required_int(raw: dict[str, Any], key: str, where: str, lo: int, hi: int) -> int:
    if raw.get(key) is None:
        raise RegistryError(f"{where}.{key}: a value is required")
    return _optional_int(raw, key, where, lo, hi)  # type: ignore[return-value]


class AIRegistry:
    """Loaded, validated SAM-plane view of the AI manifest."""

    def __init__(self, models, profiles, free_routers, catalogue_verified_at):
        self.models: dict[str, ModelEntry] = models
        self.profiles: dict[str, TaskProfile] = profiles
        self.free_routers: frozenset = free_routers
        self.catalogue_verified_at: str | None = catalogue_verified_at

    def profile(self, name: str) -> TaskProfile:
        if name not in self.profiles:
            raise RegistryError(
                f"Unknown profile '{name}'. Available profiles: {sorted(self.profiles)}"
            )
        return self.profiles[name]

    def allowed_models(self, name: str) -> frozenset:
        """The profile's allow-list (fail-closed: a model outside it is refused)."""
        return self.profile(name).allowed_models

    def list_profiles(self) -> list[str]:
        return list(self.profiles)

    def list_models(self) -> list[ModelEntry]:
        return list(self.models.values())

    def resolve_profile(self, name: str) -> tuple[ResolvedModel, ...]:
        """Resolve a profile to its ordered chain (manifest order preserved)."""
        profile = self.profile(name)
        resolved: list[ResolvedModel] = []
        for model_id in profile.chain:
            entry = self.models[model_id]
            override = profile.overrides.get(model_id)
            timeout = entry.default_timeout
            max_tokens = entry.max_tokens
            if override is not None:
                if override.timeout is not None:
                    timeout = override.timeout
                if override.max_tokens is not None:
                    max_tokens = override.max_tokens
            resolved.append(
                ResolvedModel(
                    model_id=model_id,
                    timeout=timeout,
                    max_tokens=max_tokens,
                    cost_tier=entry.cost_tier,
                    supports_vision=entry.supports_vision,
                )
            )
        return tuple(resolved)


def load_registry(path: str | Path | None = None) -> AIRegistry:
    """Load + validate the SAM manifest copy. Raises RegistryError (fail-fast)."""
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

    if data.get("version") != SUPPORTED_MANIFEST_VERSION:
        raise RegistryError(
            f"manifest.version: unsupported version {data.get('version')!r} "
            f"(expected {SUPPORTED_MANIFEST_VERSION})"
        )

    free_routers = frozenset(
        _require_str_list(data.get("free_routers", []), "manifest.free_routers")
    )
    verified_at = data.get("catalogue_verified_at")
    if verified_at is not None and not isinstance(verified_at, str):
        raise RegistryError("manifest.catalogue_verified_at: expected a string or null")

    models: dict[str, ModelEntry] = {}
    for model_id, raw_entry in _require_mapping(
        data.get("models"), "manifest.models"
    ).items():
        where = f"models['{model_id}']"
        raw = _require_mapping(raw_entry, where)

        price = raw.get("price_per_mtok")
        if price is not None and (
            isinstance(price, bool) or not isinstance(price, (int, float))
        ):
            raise RegistryError(
                f"{where}.price_per_mtok: expected a number or null, got {price!r}"
            )
        supports_vision = raw.get("supports_vision")
        if not isinstance(supports_vision, bool):
            raise RegistryError(
                f"{where}.supports_vision: expected true/false, got {supports_vision!r}"
            )
        retired = raw.get("retired", False)
        if not isinstance(retired, bool):
            raise RegistryError(
                f"{where}.retired: expected true/false, got {retired!r}"
            )

        entry = ModelEntry(
            model_id=model_id,
            cost_tier=raw.get("cost_tier"),
            max_tokens=_required_int(raw, "max_tokens", where, 1, 16384),
            default_timeout=_required_int(raw, "default_timeout", where, 1, 300),
            supports_vision=supports_vision,
            price_per_mtok=price,
            retired=retired,
            catalogue_verified_at=raw.get("catalogue_verified_at", verified_at),
        )
        _validate_model_entry(entry, free_routers)
        models[model_id] = entry

    if not models:
        raise RegistryError("manifest.models: at least one model is required")

    profiles: dict[str, TaskProfile] = {}
    for name, raw_profile in _require_mapping(
        data.get("profiles"), "manifest.profiles"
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
            o_raw = _require_mapping(raw_override, o_where)
            overrides[model_id] = ModelOverride(
                timeout=_optional_int(o_raw, "timeout", o_where, 1, 600),
                max_tokens=_optional_int(o_raw, "max_tokens", o_where, 1, 16384),
            )

        profile = TaskProfile(
            name=name,
            chain=chain,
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

    return AIRegistry(
        models=models,
        profiles=profiles,
        free_routers=free_routers,
        catalogue_verified_at=verified_at,
    )


# Import-time load (fail-fast): the module-level singleton for warm invocations
registry = load_registry()
