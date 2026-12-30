"""AI Model Registry — compatibility facade over the shared manifest loader.

The registry data now lives in ``backend/src/services/ai_models.json`` (mirrored
byte-identically at ``sam/shared/ai/ai_models.json``) and is loaded + validated
eagerly by ``services.ai.manifest``. This module re-exports the same public
surface it always had (``MODELS``, ``PROFILES``, ``resolver``, the dataclasses,
``RegistryError`` and the two validation helpers), so existing imports keep
working unchanged.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (T1.3, design §6).
"""

from services.ai.manifest import (  # noqa: F401
    CATALOGUE_SOURCE,
    CATALOGUE_VERIFIED_AT,
    FREE_ROUTERS,
    MANIFEST_PATH,
    MANIFEST_VERSION,
    MODELS,
    PROFILES,
    SUPPORTED_MANIFEST_VERSION,
    CostTier,
    ManifestMeta,
    ModelEntry,
    ModelOverride,
    ProfileResolver,
    RegistryError,
    ResolvedModel,
    TaskProfile,
    _validate_model_entry,
    _validate_profile,
    load_manifest,
    resolver,
)

__all__ = [
    "CATALOGUE_SOURCE",
    "CATALOGUE_VERIFIED_AT",
    "FREE_ROUTERS",
    "MANIFEST_PATH",
    "MANIFEST_VERSION",
    "MODELS",
    "PROFILES",
    "SUPPORTED_MANIFEST_VERSION",
    "CostTier",
    "ManifestMeta",
    "ModelEntry",
    "ModelOverride",
    "ProfileResolver",
    "RegistryError",
    "ResolvedModel",
    "TaskProfile",
    "load_manifest",
    "resolver",
]
