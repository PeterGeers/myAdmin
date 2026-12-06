"""
S5 Task 1.3 — tests for the scope-dimension model (multi-valued-capable; h-dcn = region).

Unit tests pin the model's shape (a LIST of dimensions, each with field / enabled /
values / required_for — s5d clean break removed the ``Regio_*`` ``all_wildcard`` role
encoding, R2.2/R8.1), its config validation (fail fast on a
misconfiguration), the tenant-wide collapse when a dimension is disabled, the provider seam
(empty config for unknown tenants), and the h-dcn wiring (single, single-valued region). A
property test asserts that any list of enabled dimensions with distinct keys and non-empty,
unique values always constructs, and that the tenant-wide collapse holds iff no dimension is
enabled.

Validates: Requirements R3.2, R3.3, R3.4
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sam.members.domain.scope_dimensions import (
    WILDCARD,
    ScopeConfig,
    ScopeConfigError,
    ScopeConfigProvider,
    ScopeDimension,
    StaticScopeConfigProvider,
    enabled_dimensions,
)
from sam.tests._scope_fixtures import SAMPLE_SCOPE_CONFIG

# ── Model shape ───────────────────────────────────────────────────────────────────────


def test_scope_dimensions_is_a_list_supporting_multiple_dimensions():
    # R3.2/R3.4: multi-dimension capable from day one (region + season).
    region = ScopeDimension(key="region", values=("Noord",))
    season = ScopeDimension(key="season", values=("2024-2025",))
    cfg = ScopeConfig(tenant_id="soccer", dimensions=(region, season))
    assert cfg.dimensions == (region, season)
    assert cfg.dimension("region") is region
    assert cfg.dimension("season") is season
    assert cfg.dimension("nope") is None


def test_dimension_carries_all_configured_facets():
    d = ScopeDimension(
        key="region",
        field="region",
        label={"nl": "Regio", "en": "Region"},
        enabled=True,
        values=("Noord", "Zuid"),
        required_for=("Members_CRUD",),
    )
    assert d.key == "region"
    assert d.field == "region"
    assert d.enabled is True
    assert d.values == ("Noord", "Zuid")
    assert d.required_for == ("Members_CRUD",)


def test_dimension_is_immutable():
    d = ScopeDimension(key="region", values=("Noord",))
    with pytest.raises((AttributeError, TypeError)):
        d.key = "mutated"  # type: ignore[misc]


def test_dimension_defaults_are_conservative():
    # A bare dimension binds to its own key, has no required_for, empty values/label.
    d = ScopeDimension(key="region", values=("Noord",))
    assert d.field == "region"  # field defaults to key
    assert d.required_for == ()
    assert dict(d.label) == {}


def test_field_defaults_to_key_but_can_differ():
    # field defaults to key (back-compat) but a tenant may bind a dimension to another field.
    assert ScopeDimension(key="region", values=("Noord",)).field == "region"
    d = ScopeDimension(key="area", field="region", values=("Noord",))
    assert d.key == "area"
    assert d.field == "region"


def test_allows_value_and_normalized_values():
    d = ScopeDimension(key="region", values=("Noord", "Zuid", "Noord"))
    assert d.allows_value("Noord") is True
    assert d.allows_value("Onbekend") is False
    # normalized_values de-duplicates while preserving first-seen order.
    assert d.normalized_values() == ("Noord", "Zuid")


# ── The tenant-wide collapse (enabled:false → ["*"]) ─────────────────────────────────


def test_empty_config_is_tenant_wide():
    cfg = ScopeConfig(tenant_id="plain-club", dimensions=())
    assert cfg.is_tenant_wide() is True
    assert cfg.enabled() == ()


def test_disabled_dimension_collapses_to_tenant_wide():
    # enabled:false must be a no-op — no enabled dimensions => tenant-wide (R3.2).
    disabled = ScopeDimension(key="region", enabled=False, values=("Noord",))
    cfg = ScopeConfig(tenant_id="club", dimensions=(disabled,))
    assert cfg.is_tenant_wide() is True
    assert cfg.enabled() == ()


def test_enabled_dimensions_filters_out_disabled_ones():
    on = ScopeDimension(key="region", enabled=True, values=("Noord",))
    off = ScopeDimension(key="season", enabled=False, values=("2024",))
    assert enabled_dimensions((on, off)) == (on,)


def test_at_least_one_enabled_dimension_is_not_tenant_wide():
    on = ScopeDimension(key="region", enabled=True, values=("Noord",))
    cfg = ScopeConfig(tenant_id="club", dimensions=(on,))
    assert cfg.is_tenant_wide() is False
    assert cfg.enabled() == (on,)


def test_wildcard_token_is_stable():
    assert WILDCARD == "*"


# ── Config validation (fail fast) ─────────────────────────────────────────────────────


def test_empty_tenant_id_rejected():
    with pytest.raises(ScopeConfigError):
        ScopeConfig(tenant_id="   ", dimensions=())


def test_blank_dimension_key_rejected():
    with pytest.raises(ScopeConfigError):
        ScopeConfig(
            tenant_id="club", dimensions=(ScopeDimension(key="  ", values=("A",)),)
        )


def test_duplicate_dimension_keys_rejected():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(
                ScopeDimension(key="region", values=("Noord",)),
                ScopeDimension(key="region", values=("Zuid",)),
            ),
        )
    assert "region" in exc.value.reasons


def test_enabled_dimension_without_values_rejected():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club", dimensions=(ScopeDimension(key="region", values=()),)
        )
    assert "region" in exc.value.reasons


def test_disabled_dimension_without_values_is_allowed():
    # A disabled dimension is a no-op; it need not declare values.
    cfg = ScopeConfig(
        tenant_id="club",
        dimensions=(ScopeDimension(key="region", enabled=False, values=()),),
    )
    assert cfg.is_tenant_wide() is True


def test_blank_scope_value_rejected():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(ScopeDimension(key="region", values=("Noord", "  ")),),
        )
    assert "region" in exc.value.reasons


def test_duplicate_scope_values_rejected():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(ScopeDimension(key="region", values=("Noord", "Noord")),),
        )
    assert "region" in exc.value.reasons


def test_all_config_errors_collected_at_once():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(
                ScopeDimension(key="region", values=()),  # no values
                ScopeDimension(key="season", values=("A", "A")),  # duplicate values
            ),
        )
    assert set(exc.value.reasons) == {"region", "season"}


# ── The provider seam ─────────────────────────────────────────────────────────────────


def test_static_provider_returns_configured_tenant():
    provider = StaticScopeConfigProvider({"h-dcn": SAMPLE_SCOPE_CONFIG})
    cfg = provider.get_scope_config("h-dcn")
    assert cfg.tenant_id == "h-dcn"
    assert cfg.dimension("region") is not None


def test_static_provider_unknown_tenant_is_empty_tenant_wide():
    provider = StaticScopeConfigProvider({"h-dcn": SAMPLE_SCOPE_CONFIG})
    cfg = provider.get_scope_config("someone-else")
    assert cfg.dimensions == ()
    assert cfg.is_tenant_wide() is True


def test_static_provider_empty_by_default():
    provider = StaticScopeConfigProvider()
    assert provider.get_scope_config("anyone").is_tenant_wide() is True


def test_static_provider_validates_eagerly():
    # A malformed tenant config fails at provider construction, not lazily on read.
    with pytest.raises(ScopeConfigError):
        StaticScopeConfigProvider({"bad": (ScopeDimension(key="region", values=()),)})


def test_static_provider_satisfies_protocol():
    assert isinstance(StaticScopeConfigProvider(), ScopeConfigProvider)


# ── h-dcn wiring (single region dimension binding to the region field — R3.4) ────────


def test_sample_config_is_a_single_single_valued_region_dimension():
    cfg = ScopeConfig(tenant_id="sample", dimensions=SAMPLE_SCOPE_CONFIG)
    enabled = cfg.enabled()
    assert len(enabled) == 1
    region = enabled[0]
    assert region.key == "region"
    assert region.field == "region"  # defaults to key — binds to the region field
    assert region.enabled is True
    # SAMPLE_SCOPE_CONFIG is a SYNTHETIC test fixture (D17) — abstract North/South/East/West,
    # NOT any tenant's real regions (those live in the tenant `members.scope_dimensions` param).
    assert set(region.values) == {"North", "South", "East", "West"}
    assert "Members_CRUD" in region.required_for


def test_sample_disabled_collapses_to_tenant_wide():
    # Flipping the dimension off must be a pure no-op (R3.2) — no code path differs.
    region = SAMPLE_SCOPE_CONFIG[0]
    disabled = ScopeDimension(
        key=region.key,
        field=region.field,
        label=region.label,
        enabled=False,
        values=region.values,
        required_for=region.required_for,
    )
    cfg = ScopeConfig(tenant_id="h-dcn", dimensions=(disabled,))
    assert cfg.is_tenant_wide() is True


# ── Property-based test ───────────────────────────────────────────────────────────────

_KEY = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=12)
# Spec 21: an ENABLED dimension's values must derive a valid email address part, and two values
# must not share one canon or one slug. A lowercase token is addressable, and distinct tokens are
# distinct by canon and by slug -- so this generator produces exactly the WELL-FORMED space the
# property below claims (the arbitrary-text space is covered by the total-or-raise property).
_VALUE = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8)


@st.composite
def _enabled_dimensions(draw) -> tuple[ScopeDimension, ...]:
    """A list of enabled dimensions with distinct keys and non-empty, unique values."""
    keys = draw(st.lists(_KEY, min_size=0, max_size=4, unique=True))
    dims: list[ScopeDimension] = []
    for k in keys:
        values = draw(st.lists(_VALUE, min_size=1, max_size=5, unique=True))
        dims.append(
            ScopeDimension(
                key=k,
                enabled=True,
                values=tuple(values),
            )
        )
    return tuple(dims)


@given(_enabled_dimensions())
def test_property_well_formed_enabled_config_always_constructs(dims):
    # Any well-formed list of enabled dimensions must construct without error, and
    # tenant-wide holds iff there are no enabled dimensions (R3.2).
    cfg = ScopeConfig(tenant_id="t", dimensions=dims)
    assert cfg.enabled() == dims
    assert cfg.is_tenant_wide() is (len(dims) == 0)


@given(_enabled_dimensions())
def test_property_disabling_all_dimensions_is_tenant_wide(dims):
    disabled = tuple(
        ScopeDimension(
            key=d.key,
            enabled=False,
            values=d.values,
        )
        for d in dims
    )
    cfg = ScopeConfig(tenant_id="t", dimensions=disabled)
    assert cfg.is_tenant_wide() is True
    assert cfg.enabled() == ()

# ── Spec 21 (R2.1–R2.3, R2.5, R2.6): an enabled vocabulary must be an ADDRESSABLE, unambiguous
#    mail set, because the slot is the {{scope_slug}} local-part of a real mailbox ──────────────

#: The REAL production vocabulary (spec 21 Phase 0 audit of `config#scope` on TEST and PROD), so a
#: future tightening of the checks cannot silently break the tenant that actually uses them.
HDCN_VOCABULARY = (
    "Brabant/Zeeland",
    "Duitsland",
    "Friesland",
    "Geen",
    "Groningen/Drenthe",
    "Limburg",
    "Noord Holland",
    "Oost",
    "Utrecht",
    "Zuid Holland",
)


def _region_reasons(*values):
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(ScopeDimension(key="region", values=values),),
        )
    return exc.value.reasons


def test_spec21_lossy_value_rejected_with_the_shared_wording():
    reasons = _region_reasons("Noord Holland", "\u00d8st")
    assert reasons["region"] == (
        "scope value '\u00d8st' cannot be used as an email address part: contains a letter that is not a-z"
    )


def test_spec21_value_that_folds_to_blank_is_rejected():
    # " - " is non-blank as authored, but canonicalizes to "" -- it can never address anything.
    assert _region_reasons("Noord", " - ")["region"].endswith(": is blank")


def test_spec21_one_scope_under_two_spellings_is_rejected():
    reasons = _region_reasons("Noord Holland", "Noord-Holland")
    assert reasons["region"] == (
        "scope values must not repeat one value under two spellings "
        "(e.g. 'Noord Holland' / 'Noord-Holland')"
    )


def test_spec21_two_distinct_values_on_one_slug_are_rejected():
    # DD-9: the rule is deliberately non-injective, so only the VOCABULARY can catch this.
    reasons = _region_reasons("Nord & Zuid", "Nord Zuid")
    assert reasons["region"] == (
        "scope values 'Nord & Zuid' and 'Nord Zuid' both become the address part 'nord-zuid'"
    )


def test_spec21_underscore_versus_space_collision_is_caught():
    # Different canons, same slug: `_` is not a canon separator but both slug to noord-holland.
    assert "both become the address part 'noord-holland'" in _region_reasons(
        "Noord_Holland", "Noord Holland"
    )["region"]


def test_spec21_a_disabled_dimension_vocabulary_is_exempt():
    # R2.5: a disabled dimension is a no-op -- its body is never consulted, so it cannot block.
    cfg = ScopeConfig(
        tenant_id="club",
        dimensions=(ScopeDimension(key="retired", enabled=False, values=("\u00d8st", "!!!")),),
    )
    assert cfg.is_tenant_wide() is True


def test_spec21_the_real_hdcn_vocabulary_still_loads():
    cfg = ScopeConfig(
        tenant_id="h-dcn",
        dimensions=(ScopeDimension(key="region", values=HDCN_VOCABULARY),),
    )
    assert cfg.dimension("region").values == HDCN_VOCABULARY


def test_spec21_every_offending_dimension_reports_its_own_reason_at_once():
    with pytest.raises(ScopeConfigError) as exc:
        ScopeConfig(
            tenant_id="club",
            dimensions=(
                ScopeDimension(key="region", values=("Nord & Zuid", "Nord Zuid")),
                ScopeDimension(key="season", values=("\u00d8st",)),
            ),
        )
    assert set(exc.value.reasons) == {"region", "season"}
    assert "both become the address part" in exc.value.reasons["region"]
    assert "cannot be used as an email address part" in exc.value.reasons["season"]


@settings(max_examples=200)
@given(st.lists(st.text(max_size=10), min_size=1, max_size=6, unique=True))
def test_property_spec21_a_vocabulary_is_rejected_or_unambiguous(values):
    """P: the validator is TOTAL on arbitrary vocabularies and SOUND when it accepts one.

    Either the config is rejected as a ``ScopeConfigError`` (any of the documented reasons), or it
    constructs -- and then no two values share a canon and no two values share a slug. That is the
    whole guarantee spec 21 buys at the vocabulary level (R2.3a/R2.3b).
    """
    from sam.members.domain.scope_canon import scope_canon
    from sam.members.domain.scope_slug import scope_slug

    try:
        ScopeConfig(
            tenant_id="t",
            dimensions=(ScopeDimension(key="region", values=tuple(values)),),
        )
    except ScopeConfigError:
        return
    canons = [scope_canon(v) for v in values]
    assert len(set(canons)) == len(canons)
    slugs = [scope_slug(v) for v in values]
    assert len(set(slugs)) == len(slugs)
