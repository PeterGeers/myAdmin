"""Phase-A T1 tests — AI manifest parity + loader validation (ai-service spec).

Covers:
- R1.5  the two manifest copies are byte-identical (no cross-plane import)
- R1.2  the manifest loads + validates eagerly (fail-fast, one test per rule)
- R4.1  a ``free`` model needs evidence (``:free`` id or ``free_routers``); retired exempt
- R4.6  retired entries carry no price; every entry carries ``catalogue_verified_at``
- R1.9  the manifest is the artifact copy read at import (not per request)
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "src"))

from services.ai import manifest as ai_manifest  # noqa: E402
from services.ai.manifest import (  # noqa: E402
    MANIFEST_PATH,
    MODELS,
    PROFILES,
    RegistryError,
    load_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_MANIFEST = (
    REPO_ROOT / "backend" / "src" / "services" / "ai_models.json"
).resolve()
SAM_MANIFEST = (REPO_ROOT / "sam" / "shared" / "ai" / "ai_models.json").resolve()


# ---------------------------------------------------------------------------
# Parity + the manifest itself
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_manifest_copies_are_byte_identical():
    assert BACKEND_MANIFEST.exists(), f"missing backend manifest: {BACKEND_MANIFEST}"
    assert SAM_MANIFEST.exists(), f"missing SAM manifest: {SAM_MANIFEST}"
    assert BACKEND_MANIFEST.read_bytes() == SAM_MANIFEST.read_bytes()


@pytest.mark.unit
def test_manifest_is_the_artifact_copy_read_at_import():
    assert Path(MANIFEST_PATH).resolve() == BACKEND_MANIFEST


@pytest.mark.unit
def test_manifest_exposes_the_profiles_and_the_sam_template_improve():
    for name in (
        "structured_extraction",
        "vision",
        "text_generation",
        "template_assistance",
        "recommendation",
        "template_improve",
    ):
        assert name in PROFILES, f"missing profile: {name}"

    improve = PROFILES["template_improve"]
    assert improve.allowed_models == frozenset({"openrouter/free"})
    assert improve.max_cost_tier == "free"
    assert improve.policy == "cost"
    assert improve.fallback_chain == ("openrouter/free",)


@pytest.mark.unit
def test_free_tier_requires_evidence():
    for entry in MODELS.values():
        if entry.retired or entry.cost_tier != "free":
            continue
        assert (
            entry.model_id.endswith(":free")
            or entry.model_id in ai_manifest.FREE_ROUTERS
        ), (
            f"{entry.model_id} is marked 'free' without :free suffix / free_routers evidence"
        )


@pytest.mark.unit
def test_retired_entries_carry_no_price():
    for entry in MODELS.values():
        if entry.retired:
            assert entry.price_per_mtok in (None, 0, 0.0), (
                f"retired {entry.model_id} must not carry a price"
            )


@pytest.mark.unit
def test_every_entry_carries_catalogue_verified_at():
    assert ai_manifest.CATALOGUE_VERIFIED_AT, (
        "manifest header needs catalogue_verified_at"
    )
    for entry in MODELS.values():
        assert entry.catalogue_verified_at, (
            f"{entry.model_id} has no catalogue_verified_at"
        )


# ---------------------------------------------------------------------------
# Loader validation (fail-fast) — one rule per case
# ---------------------------------------------------------------------------


def _valid_manifest() -> dict:
    return {
        "version": 1,
        "catalogue_verified_at": "2026-12-30",
        "catalogue_source": "test",
        "free_routers": ["openrouter/free"],
        "models": {
            "deepseek/deepseek-chat": {
                "cost_tier": "cheap",
                "max_tokens": 4096,
                "default_timeout": 10,
                "supports_vision": False,
                "price_per_mtok": 0.5,
                "retired": False,
            },
            "openrouter/free": {
                "cost_tier": "free",
                "max_tokens": 4096,
                "default_timeout": 15,
                "supports_vision": True,
                "price_per_mtok": 0.0,
                "retired": False,
            },
        },
        "profiles": {
            "p1": {
                "chain": ["deepseek/deepseek-chat"],
                "overrides": {},
                "allowed_models": ["deepseek/deepseek-chat"],
                "max_cost_tier": "cheap",
                "policy": "quality",
            }
        },
    }


def _write(tmp_path: Path, data: dict | None = None, raw: str | None = None) -> Path:
    path = tmp_path / "ai_models.json"
    path.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.unit
def test_valid_minimal_manifest_loads(tmp_path):
    models, profiles, meta = load_manifest(_write(tmp_path, _valid_manifest()))
    assert set(models) == {"deepseek/deepseek-chat", "openrouter/free"}
    assert set(profiles) == {"p1"}
    assert meta.catalogue_verified_at == "2026-12-30"
    assert meta.free_routers == frozenset({"openrouter/free"})


@pytest.mark.unit
def test_unknown_model_in_chain_raises(tmp_path):
    data = _valid_manifest()
    data["profiles"]["p1"]["chain"] = ["no/such-model"]
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, data))


@pytest.mark.unit
def test_duplicate_model_key_raises(tmp_path):
    raw = (
        '{"version": 1, "free_routers": [], "models": {'
        '"a/b": {"cost_tier": "cheap", "max_tokens": 10, "default_timeout": 10, '
        '"supports_vision": false, "price_per_mtok": 0, "retired": false}, '
        '"a/b": {"cost_tier": "cheap", "max_tokens": 10, "default_timeout": 10, '
        '"supports_vision": false, "price_per_mtok": 0, "retired": false}}, '
        '"profiles": {"p": {"chain": ["a/b"], "allowed_models": ["a/b"], '
        '"max_cost_tier": "cheap", "policy": "quality"}}}'
    )
    with pytest.raises(RegistryError) as exc:
        load_manifest(_write(tmp_path, raw=raw))
    assert "Duplicate key" in str(exc.value)


@pytest.mark.unit
def test_override_outside_chain_raises(tmp_path):
    data = _valid_manifest()
    data["profiles"]["p1"]["overrides"] = {"openrouter/free": {"max_tokens": 10}}
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, data))


@pytest.mark.unit
def test_chain_not_subset_of_allowed_models_raises(tmp_path):
    data = _valid_manifest()
    data["profiles"]["p1"]["chain"] = ["deepseek/deepseek-chat", "openrouter/free"]
    data["profiles"]["p1"]["allowed_models"] = ["deepseek/deepseek-chat"]
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, data))


@pytest.mark.unit
def test_cost_tier_exceeding_max_cost_tier_raises(tmp_path):
    data = _valid_manifest()
    data["profiles"]["p1"]["max_cost_tier"] = "free"
    with pytest.raises(RegistryError) as exc:
        load_manifest(_write(tmp_path, data))
    assert "exceeds max_cost_tier" in str(exc.value)


@pytest.mark.unit
def test_free_tier_without_evidence_raises(tmp_path):
    data = _valid_manifest()
    data["models"]["acme/not-really-free"] = {
        "cost_tier": "free",
        "max_tokens": 4096,
        "default_timeout": 10,
        "supports_vision": False,
        "price_per_mtok": 0.0,
        "retired": False,
    }
    with pytest.raises(RegistryError) as exc:
        load_manifest(_write(tmp_path, data))
    assert ":free" in str(exc.value)


@pytest.mark.unit
def test_retired_entry_with_a_price_raises(tmp_path):
    data = _valid_manifest()
    data["models"]["acme/retired-with-price"] = {
        "cost_tier": "cheap",
        "max_tokens": 4096,
        "default_timeout": 10,
        "supports_vision": False,
        "price_per_mtok": 1.25,
        "retired": True,
    }
    with pytest.raises(RegistryError) as exc:
        load_manifest(_write(tmp_path, data))
    assert "retired" in str(exc.value)


@pytest.mark.unit
def test_unknown_policy_raises(tmp_path):
    data = _valid_manifest()
    data["profiles"]["p1"]["policy"] = "speed"
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, data))


@pytest.mark.unit
def test_unsupported_version_raises(tmp_path):
    data = _valid_manifest()
    data["version"] = 2
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, data))


@pytest.mark.unit
def test_missing_manifest_raises(tmp_path):
    with pytest.raises(RegistryError):
        load_manifest(tmp_path / "does-not-exist.json")


@pytest.mark.unit
def test_invalid_json_raises(tmp_path):
    with pytest.raises(RegistryError):
        load_manifest(_write(tmp_path, raw="{not json"))


# ---------------------------------------------------------------------------
# T2.5 — no model id outside the manifest (single catalogue)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_no_model_id_outside_the_manifest_in_backend_src():
    backend_src = REPO_ROOT / "backend" / "src"
    offenders = []
    for path in backend_src.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for model_id in MODELS:
            if model_id in text:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: {model_id}")
    assert offenders == [], (
        "Model ids must live only in the manifest (ai-service T2.5): "
        + "; ".join(offenders)
    )
