"""Unit tests for the SAM-plane AI registry loader (ai-service spec, T1.4/T1.6).

The SAM plane loads its **own** copy of the manifest (``sam/shared/ai/ai_models.json``)
and validates it at import (Lambda cold start). This file pins:

- the manifest copy ships next to the module (so the layer carries it) — R1.9
- the registry is loaded once at import and exposes the shared vocabulary — R1.4
- the SAM-only profile ``template_improve`` is free-only + fail-closed data — R4.5
- the fail-fast validation (unknown model, free without evidence, bad policy) — R1.2/R4.1
"""

import json
from pathlib import Path

import pytest

from sam.shared.ai import registry as ai_registry
from sam.shared.ai.registry import MANIFEST_PATH, RegistryError, load_registry


@pytest.mark.unit
def test_manifest_copy_ships_next_to_the_module():
    """The manifest is inside the package dir, so the Members layer rsync carries it."""
    module_dir = Path(ai_registry.__file__).resolve().parent
    shipped = module_dir / "ai_models.json"
    assert shipped.exists(), f"manifest must ship beside registry.py: {shipped}"
    assert shipped == Path(MANIFEST_PATH).resolve()


@pytest.mark.unit
def test_registry_is_loaded_at_import_and_exposes_the_vocabulary():
    reg = ai_registry.registry
    profiles = reg.list_profiles()
    for name in (
        "structured_extraction",
        "vision",
        "text_generation",
        "template_assistance",
        "recommendation",
        "template_improve",
    ):
        assert name in profiles, f"missing profile: {name}"
    assert reg.catalogue_verified_at, "manifest header needs catalogue_verified_at"


@pytest.mark.unit
def test_template_improve_is_free_only_and_fail_closed():
    reg = ai_registry.registry
    profile = reg.profile("template_improve")
    assert profile.allowed_models == frozenset({"openrouter/free"})
    assert profile.max_cost_tier == "free"
    assert profile.policy == "cost"
    assert tuple(profile.chain) == ("openrouter/free",)


@pytest.mark.unit
def test_resolve_profile_preserves_manifest_order_and_overrides():
    reg = ai_registry.registry
    chain = reg.resolve_profile("template_improve")
    assert [m.model_id for m in chain] == ["openrouter/free"]
    assert chain[0].timeout == 15
    assert chain[0].max_tokens == 4096
    assert chain[0].supports_vision is True

    extraction = reg.resolve_profile("structured_extraction")
    assert extraction[0].model_id == "deepseek/deepseek-chat"
    assert extraction[0].max_tokens == 500  # profile override


@pytest.mark.unit
def test_unknown_profile_raises():
    with pytest.raises(RegistryError):
        ai_registry.registry.profile("no_such_profile")


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "ai_models.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _base_manifest() -> dict:
    return {
        "version": 1,
        "catalogue_verified_at": "2026-12-30",
        "free_routers": ["openrouter/free"],
        "models": {
            "openrouter/free": {
                "cost_tier": "free",
                "max_tokens": 4096,
                "default_timeout": 15,
                "supports_vision": True,
                "price_per_mtok": 0.0,
                "retired": False,
            }
        },
        "profiles": {
            "p1": {
                "chain": ["openrouter/free"],
                "overrides": {},
                "allowed_models": ["openrouter/free"],
                "max_cost_tier": "free",
                "policy": "cost",
            }
        },
    }


@pytest.mark.unit
def test_loader_accepts_a_valid_manifest(tmp_path):
    reg = load_registry(_write(tmp_path, _base_manifest()))
    assert reg.list_profiles() == ["p1"]
    assert reg.allowed_models("p1") == frozenset({"openrouter/free"})


@pytest.mark.unit
def test_loader_rejects_unknown_model_in_chain(tmp_path):
    data = _base_manifest()
    data["profiles"]["p1"]["chain"] = ["no/such-model"]
    with pytest.raises(RegistryError):
        load_registry(_write(tmp_path, data))


@pytest.mark.unit
def test_loader_rejects_free_without_evidence(tmp_path):
    data = _base_manifest()
    data["models"]["acme/not-really-free"] = {
        "cost_tier": "free",
        "max_tokens": 4096,
        "default_timeout": 10,
        "supports_vision": False,
        "price_per_mtok": 0.0,
        "retired": False,
    }
    with pytest.raises(RegistryError):
        load_registry(_write(tmp_path, data))


@pytest.mark.unit
def test_loader_rejects_unknown_policy(tmp_path):
    data = _base_manifest()
    data["profiles"]["p1"]["policy"] = "speed"
    with pytest.raises(RegistryError):
        load_registry(_write(tmp_path, data))


@pytest.mark.unit
def test_loader_rejects_missing_manifest(tmp_path):
    with pytest.raises(RegistryError):
        load_registry(tmp_path / "nope.json")


@pytest.mark.unit
def test_members_layer_ships_the_shared_ai_package():
    """MembersLayer rsyncs sam/shared/ wholesale → sam/shared/ai/ ships (T3.1)."""
    repo_root = Path(__file__).resolve().parents[2]
    makefile = (repo_root / "sam" / "members" / "layer" / "Makefile").read_text(
        encoding="utf-8"
    )
    assert '"$(SAM_SRC)/shared/"' in makefile
    assert (repo_root / "sam" / "shared" / "ai" / "ai_models.json").exists()
    assert (repo_root / "sam" / "shared" / "ai" / "adapter.py").exists()
    assert (repo_root / "sam" / "shared" / "ai" / "sanitizer.py").exists()
