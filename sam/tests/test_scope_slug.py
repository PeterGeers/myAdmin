"""
Spec 21 Task 3.2 -- unit + property tests for the FROZEN scope-value -> email-safe slug rule
(``sam/members/domain/scope_slug.py``).

The rule is normative in ``scope-slug-rule.md``; this suite proves the shipped module implements it:
the worked table, both rejection classes, the grammar/length bounds, idempotence, the documented
NON-injectivity, and the reserved merge-key namespace.

**Validates: Requirements 1.1, 1.2, 1.4, 1.5, 1.6, 9.1**
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sam.members.domain.scope_canon import scope_canon
from sam.members.domain.scope_slug import (
    MAX_SCOPE_SLUG_LENGTH,
    REASON_BLANK,
    REASON_LOST_LETTER,
    REASON_NO_SLUG,
    REASON_TOO_LONG,
    RESERVED_SCOPE_SLUG,
    SCOPE_SLUG_PATTERN,
    ScopeSlugError,
    has_lost_letters,
    is_reserved_scope_slug_key,
    scope_slug,
    scope_slug_collision_message,
    scope_slug_message,
    scope_slug_ok,
    scope_slug_problem,
)

#: The rule doc §Worked examples / design §4 acceptance table -- validated against the SHIPPED canon.
WORKED_TABLE = [
    ("Noord Holland", "noord holland", "noord-holland"),
    ("Groningen/Drenthe", "groningen drenthe", "groningen-drenthe"),
    ("  Zuid-Holland  ", "zuid holland", "zuid-holland"),
    ("Caf\u00e9", "cafe", "cafe"),
    ("jan/katrel piet", "jan katrel piet", "jan-katrel-piet"),
    # ``_`` is not a CANON separator (canon folds space/-/// only): it survives canon and is
    # substituted at the slug step -- which is why ``Noord_Holland`` collides with
    # ``Noord Holland`` on the slug while their canons differ (DD-9, audit task 1.1).
    ("Noord_Holland", "noord_holland", "noord-holland"),
    ("Noord  &  Zuid", "noord & zuid", "noord-zuid"),
]


@pytest.mark.unit
@pytest.mark.parametrize("raw,canonical,expected", WORKED_TABLE)
def test_scope_slug_worked_table_matches_the_frozen_rule(raw, canonical, expected):
    assert scope_canon(raw) == canonical
    assert scope_slug(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,reason_fragment",
    [
        ("", "must not be blank"),
        ("   ", "must not be blank"),
        (None, "must not be blank"),
        (42, "must not be blank"),
        ("\u00d8st", "cannot be represented"),          # DD-2: a letter that NFKD cannot fold
        ("\u0416\u0443\u043a", "cannot be represented"),  # a non-Latin alphabet
        ("!!!", "yields no valid slug"),               # punctuation only -> empty slug
        ("---", "must not be blank"),   # a separator run canonicalizes to ""
    ],
)
def test_scope_slug_rejects_unaddressable_values(raw, reason_fragment):
    with pytest.raises(ScopeSlugError) as excinfo:
        scope_slug(raw)
    assert reason_fragment in str(excinfo.value)
    assert scope_slug_ok(raw) is False


@pytest.mark.unit
def test_scope_slug_length_budget_is_53_and_enforced():
    at_limit = "a" * MAX_SCOPE_SLUG_LENGTH
    assert scope_slug(at_limit) == at_limit
    over = "a" * (MAX_SCOPE_SLUG_LENGTH + 1)
    with pytest.raises(ScopeSlugError) as excinfo:
        scope_slug(over)
    assert "max 53" in str(excinfo.value)


@pytest.mark.unit
def test_scope_slug_grammar_matches_the_frozen_grammar():
    assert SCOPE_SLUG_PATTERN.fullmatch(scope_slug("Noord & Zuid"))
    assert scope_slug("Noord & Zuid") == "noord-zuid"   # every substituted run -> ONE dash
    assert scope_slug("a - - b") == "a-b"
    assert scope_slug("Nord & Zuid") == "nord-zuid"
    assert scope_slug("Nord Zuid") == "nord-zuid"       # the DD-9 collision, from the function side
    assert not SCOPE_SLUG_PATTERN.fullmatch("")
    assert not SCOPE_SLUG_PATTERN.fullmatch("-a")
    assert not SCOPE_SLUG_PATTERN.fullmatch("a--b")


@pytest.mark.unit
def test_has_lost_letters_flags_only_letters_outside_a_to_z():
    assert has_lost_letters("\u00f8st")            # a letter that cannot become a-z
    assert has_lost_letters("\u0436\u0443\u043a")
    # Punctuation the rule legitimately substitutes is NOT a lost letter (design §4 note (a)).
    assert not has_lost_letters("nord & zuid")
    assert not has_lost_letters("noord_holland")
    assert not has_lost_letters("a.b,c")
    assert not has_lost_letters("")


@pytest.mark.unit
def test_scope_slug_is_deliberately_not_injective_the_collision_is_the_vocabulary_s_problem():
    # DD-9: two distinct canon forms can share a slug -- so the uniqueness guarantee lives at the
    # vocabulary (the load-time / authoring-time collision check), never in this function.
    assert scope_canon("Nord & Zuid") != scope_canon("Nord Zuid")
    assert scope_slug("Nord & Zuid") == scope_slug("Nord Zuid") == "nord-zuid"
    # ... and the same scope in two spellings is ONE canon, hence ONE slug.
    assert scope_canon("Noord Holland") == scope_canon("Noord-Holland")
    assert scope_slug("Noord Holland") == scope_slug("Noord-Holland")


@pytest.mark.unit
@pytest.mark.parametrize(
    "key,reserved",
    [
        ("scope_slug", True),
        ("scope_slug.region", True),
        ("scope_slug.", True),
        ("scope_slugs", False),      # a prefix match on the WORD is not a namespace match
        ("myscope_slug", False),
        ("region", False),
        ("", False),
    ],
)
def test_is_reserved_scope_slug_key_covers_the_namespace(key, reserved):
    assert is_reserved_scope_slug_key(key) is reserved
    assert RESERVED_SCOPE_SLUG == "scope_slug"


# -- Properties (design §11: P1 totality-on-vocabulary, P2 grammar, P3 idempotence, P5 non-injectivity)


_ANY_TEXT = st.text(max_size=60)
_VOCABULARY_TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60)


@settings(max_examples=200)
@given(value=_ANY_TEXT)
def test_property_p1_the_rule_is_total_always_return_or_raise(value):
    """P1: for ANY input the rule returns a string or raises ScopeSlugError -- nothing else."""
    try:
        result = scope_slug(value)
    except ScopeSlugError:
        assert scope_slug_ok(value) is False
    else:
        assert isinstance(result, str) and result
        assert scope_slug_ok(value) is True


@settings(max_examples=200)
@given(value=_VOCABULARY_TEXT)
def test_property_p2_every_accepted_slug_obeys_the_grammar_and_budget(value):
    """P2: an accepted slug always matches the frozen grammar and fits the local-part budget."""
    try:
        slug = scope_slug(value)
    except ScopeSlugError:
        return
    assert SCOPE_SLUG_PATTERN.fullmatch(slug)
    assert len(slug) <= MAX_SCOPE_SLUG_LENGTH
    assert slug == slug.strip("-") and "--" not in slug


@settings(max_examples=200)
@given(value=_VOCABULARY_TEXT)
def test_property_p3_the_rule_is_idempotent(value):
    """P3: scope_slug(scope_slug(v)) == scope_slug(v) for every accepted v (R1.4)."""
    try:
        once = scope_slug(value)
    except ScopeSlugError:
        return
    assert scope_slug(once) == once

# ── The §6.4 wording helpers -- one sentence, quoted by both SAM seams and the audit ────────────


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,fragment",
    [
        ("", REASON_BLANK),
        ("   ", REASON_BLANK),
        (" - ", REASON_BLANK),          # a separator run canonicalizes away
        (None, REASON_BLANK),
        (7, REASON_BLANK),
        ("\u00d8st", REASON_LOST_LETTER),
        ("\u0436\u0443\u043a", REASON_LOST_LETTER),
        ("!!!", REASON_NO_SLUG),
        ("a" * (MAX_SCOPE_SLUG_LENGTH + 1), REASON_TOO_LONG),
    ],
)
def test_scope_slug_problem_names_the_frozen_reason(raw, fragment):
    assert scope_slug_problem(raw) == fragment


@pytest.mark.unit
def test_scope_slug_problem_is_none_for_an_addressable_value():
    assert scope_slug_problem("Noord Holland") is None
    assert scope_slug_problem("a" * MAX_SCOPE_SLUG_LENGTH) is None


@pytest.mark.unit
def test_scope_slug_message_is_the_one_sentence_the_seams_raise():
    assert scope_slug_message("\u00d8st") == (
        "scope value '\u00d8st' cannot be used as an email address part: "
        "contains a letter that is not a-z"
    )
    assert scope_slug_message("!!!") == (
        "scope value '!!!' cannot be used as an email address part: "
        "yields no valid slug (only punctuation or symbols)"
    )


@pytest.mark.unit
def test_scope_slug_collision_message_is_the_one_sentence_the_seams_raise():
    assert scope_slug_collision_message("Nord & Zuid", "Nord Zuid", "nord-zuid") == (
        "scope values 'Nord & Zuid' and 'Nord Zuid' both become the address part 'nord-zuid'"
    )


@settings(max_examples=200)
@given(value=_VOCABULARY_TEXT)
def test_property_p6_the_problem_helper_agrees_with_the_rule(value):
    """P6: ``scope_slug_problem`` describes exactly the rule's own verdict (no wording drift)."""
    assert (scope_slug_problem(value) is None) is scope_slug_ok(value)
