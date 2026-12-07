"""Scope/mail body validation and embed-origin/consent shaping.
Part of ConfigWriteService (task 9).
"""

from __future__ import annotations

import datetime as _dt
import itertools
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ._config_write_shared import (
    _EMBED_ORIGIN_MAX_LEN,
    _EMBED_ORIGIN_RE,
    _EMBED_ORIGINS_MAX_COUNT,
    ConfigWriteValidationError,
)
from .scope_dimensions import scope_vocabulary_problem

#: Accepted ``rounding`` tokens for the fee catalog (design §2 — ``HALF_UP`` default).
_FEE_ROUNDING_TOKENS = frozenset({"HALF_UP", "HALF_DOWN", "HALF_EVEN"})
#: Money precision for the fee catalog (2 decimal places, HALF_UP quantize).
_FEE_MONEY_QUANTUM = Decimal("0.01")


def _scope_dimension_vocabulary_problems(entry: Mapping) -> list[str]:
    """Spec-21 mail-address problems of ONE authored dimension spec (empty list = acceptable).

    Enabled dimensions only (a disabled dimension is a no-op, R2.5). A missing/empty ``values``
    list is NOT judged here — this seam is shape-only and the load-time validator owns the
    "an enabled dimension must declare at least one value" rule, so an authoring round-trip that
    omits values stays as permissive as it was before spec 21.

    One message per dimension, prefixed with its key so a multi-dimension body names every
    offender at once (R2.6).
    """
    if not isinstance(entry, Mapping) or not bool(entry.get("enabled", True)):
        return []
    values = entry.get("values")
    if not isinstance(values, (list, tuple)) or not values:
        return []
    problem = scope_vocabulary_problem(tuple(values))
    if problem is None:
        return []
    key = entry.get("key")
    return [f"{key}: {problem}"] if isinstance(key, str) and key.strip() else [problem]


class ConfigWriteShapingMixin:
    """Scope/mail body validation and embed-origin/consent shaping."""

    def _validate_scope_body(self, body: Mapping) -> dict:
        """Validate + shape a ``config#scope`` body into the reader's ``get_scope_config`` shape.

        The SAM-owned ``config#scope`` row is ``{"dimensions": [ <ScopeDimension dict>, … ]}`` —
        the exact shape ``MembersProjectionReader.get_scope_config`` reads back (R8.1). The frontend
        scope-save mirror (task 3.1a) writes the already-derived dimension set here as the
        AUTHORITATIVE source; this service shape-checks it and authors the ``dimensions`` attribute
        ONLY. Validation is SHAPE-ONLY, mirroring ``_validate_fields_body`` (the reader degrades an
        individual malformed dimension gracefully, so the service checks the container shape, not
        every leaf):

        - ``dimensions`` — ``None`` / absent → ``[]`` (EMPTY is valid: a tenant-wide scope config,
          R8.5 / R1.6 — the reader resolves an empty list to tenant-wide, never an error);
        - otherwise a list whose every entry is a mapping (one dimension spec), carried through
          verbatim so the reader maps each onto a ``ScopeDimension`` 1:1.

        It never authors ``all_wildcard`` / ``multi_valued`` (s5d clean break, R8.1) — it does not
        add keys, it only passes the authored dimension specs through.
        """
        if not isinstance(body, Mapping):
            raise ConfigWriteValidationError(
                "config#scope body must be an object with a 'dimensions' list"
            )
        dimensions = self._validate_scope_dimensions(body.get("dimensions"))
        return {"dimensions": dimensions}

    @staticmethod
    def _validate_scope_dimensions(raw) -> list:
        """Validate the ``dimensions`` list; preserve each dimension spec verbatim.

        ``None`` / absent → ``[]`` (empty is valid = tenant-wide). Must be a list; each entry must
        be a mapping (a dimension spec: ``key`` / ``field`` / ``enabled`` / ``values`` / ``label`` /
        ``required_for``). Each spec is carried through unchanged — the reader normalizes defaults
        and ignores unknown keys, so the service does not reshape a dimension.

        Spec 21 (R2.4) adds ONE content check to this otherwise shape-only seam: an **enabled**
        dimension's declared vocabulary must be addressable and unambiguous as mail-address parts
        (``{{scope_slug}}``), using the same three checks and the same wording as the load-time
        validator (:func:`sam.members.domain.scope_dimensions.scope_vocabulary_problem`). Rejecting
        here means a vocabulary that could never address a mailbox never reaches the row — the door
        is closed before ``put_config``, so nothing is written. A **disabled** dimension stays
        exempt (R2.5), and "no values" is left to the load-time check (this seam is shape-only).
        """
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ConfigWriteValidationError("config#scope 'dimensions' must be a list")
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise ConfigWriteValidationError(
                    "config#scope 'dimensions' entries must be objects"
                )

        problems = [
            problem
            for entry in raw
            for problem in _scope_dimension_vocabulary_problems(entry)
        ]
        if problems:
            raise ConfigWriteValidationError(
                "config#scope 'dimensions' carries an unusable scope vocabulary: "
                + "; ".join(problems)
            )
        return [dict(entry) for entry in raw]

    # ── config#membership_fees (spec 50 - memberships, R2/R4) ──────────────────────────

    def _validate_membership_fees_body(self, body: Mapping) -> dict:
        """Validate + shape a ``config#membership_fees`` body into the reader's shape (R2).

        Authors the reader-equivalent ``{"currency", "rounding", "fees"}`` attributes ONLY — the
        exact shape ``MembersProjectionReader.get_membership_fees`` reads back. ONE record keyed by
        type code (design §2): ``currency`` (default ``"EUR"``), ``rounding`` (default
        ``"HALF_UP"``), and ``fees{type_code: {registration_fee, periods[]}}`` with money parsed to
        ``Decimal`` and periods validated non-overlapping + gap-free (R2.7). A per-type
        ``counts_as_member`` flag is DROPPED — deferred / Out of Scope (R2.6). Fails loud
        (:class:`ConfigWriteValidationError` → 4xx at the edge) on a malformed body, BEFORE the row
        is written.
        """
        if not isinstance(body, Mapping):
            raise ConfigWriteValidationError(
                "config#membership_fees body must be an object with a 'fees' map"
            )
        return {
            "currency": self._shape_fee_currency(body.get("currency")),
            "rounding": self._shape_fee_rounding(body.get("rounding")),
            "fees": self._validate_fee_catalog(body.get("fees")),
        }

    @staticmethod
    def _shape_fee_currency(raw) -> str:
        if raw is None:
            return "EUR"
        if not isinstance(raw, str) or not raw.strip():
            raise ConfigWriteValidationError(
                "config#membership_fees 'currency' must be a non-blank string (e.g. 'EUR')"
            )
        return raw.strip().upper()

    @staticmethod
    def _shape_fee_rounding(raw) -> str:
        if raw is None:
            return "HALF_UP"
        token = raw.strip() if isinstance(raw, str) else raw
        if token not in _FEE_ROUNDING_TOKENS:
            raise ConfigWriteValidationError(
                "config#membership_fees 'rounding' must be one of "
                f"{sorted(_FEE_ROUNDING_TOKENS)}"
            )
        return token

    def _validate_fee_catalog(self, raw) -> dict:
        if raw is None:
            return {}
        if not isinstance(raw, Mapping):
            raise ConfigWriteValidationError(
                "config#membership_fees 'fees' must be an object keyed by type code"
            )
        fees: dict = {}
        for type_code, entry in raw.items():
            if not isinstance(type_code, str) or not type_code.strip():
                raise ConfigWriteValidationError(
                    "config#membership_fees 'fees' keys must be non-blank type codes"
                )
            if not isinstance(entry, Mapping):
                raise ConfigWriteValidationError(
                    f"config#membership_fees fees[{type_code!r}] must be an object"
                )
            fees[type_code] = {
                "registration_fee": self._shape_fee_money(
                    entry.get("registration_fee"),
                    f"fees[{type_code!r}].registration_fee",
                    default=Decimal("0.00"),
                ),
                "periods": self._validate_fee_periods(entry.get("periods"), type_code),
            }
            # `counts_as_member` (and any other per-type flag) is NOT copied — deferred / Out of
            # Scope (R2.6); the catalog must not carry it.
        return fees

    @staticmethod
    def _shape_fee_money(raw, where: str, default=None) -> Decimal:
        if raw is None:
            if default is not None:
                return default
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} is required"
            )
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str, Decimal)):
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} must be a number"
            )
        try:
            value = Decimal(str(raw))
        except (InvalidOperation, ValueError):
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} is not a valid number"
            )
        if value < 0:
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} must be >= 0"
            )
        return value.quantize(_FEE_MONEY_QUANTUM, rounding=ROUND_HALF_UP)

    @staticmethod
    def _parse_fee_date(raw, where: str) -> _dt.date:
        if not isinstance(raw, str) or not raw.strip():
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} must be an ISO-8601 date (YYYY-MM-DD)"
            )
        try:
            return _dt.date.fromisoformat(raw.strip())
        except ValueError:
            raise ConfigWriteValidationError(
                f"config#membership_fees {where} is not a valid calendar date"
            )

    def _validate_fee_periods(self, raw, type_code: str) -> list:
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ConfigWriteValidationError(
                f"config#membership_fees fees[{type_code!r}].periods must be a list"
            )
        periods: list = []
        spans: list[tuple[_dt.date, _dt.date]] = []
        for entry in raw:
            if not isinstance(entry, Mapping):
                raise ConfigWriteValidationError(
                    f"config#membership_fees fees[{type_code!r}].periods entries must be objects"
                )
            label = entry.get("period")
            if not isinstance(label, str) or not label.strip():
                raise ConfigWriteValidationError(
                    f"config#membership_fees fees[{type_code!r}].periods[].period must be a non-blank string"
                )
            where = f"fees[{type_code!r}].periods[period={label!r}]"
            fee = self._shape_fee_money(
                entry.get("fee_per_period"), f"{where}.fee_per_period"
            )
            start = self._parse_fee_date(entry.get("start_date"), f"{where}.start_date")
            end = self._parse_fee_date(entry.get("end_date"), f"{where}.end_date")
            if start > end:
                raise ConfigWriteValidationError(
                    f"config#membership_fees {where} start_date must be <= end_date"
                )
            split_type = entry.get("split_type")
            if split_type not in ("monthly", "none"):
                raise ConfigWriteValidationError(
                    f"config#membership_fees {where}.split_type must be 'monthly' or 'none'"
                )
            periods.append(
                {
                    "period": label.strip(),
                    "fee_per_period": fee,
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "split_type": split_type,
                }
            )
            spans.append((start, end))

        # Non-overlapping + gap-free (R2.7): sorted by start, each start MUST be the day AFTER the
        # previous end (contiguous). Overlap or a gap is a caller-safe validation error.
        spans_sorted = sorted(spans, key=lambda s: s[0])
        for (_prev_start, prev_end), (cur_start, _cur_end) in itertools.pairwise(
            spans_sorted
        ):
            if cur_start <= prev_end:
                raise ConfigWriteValidationError(
                    f"config#membership_fees fees[{type_code!r}] periods overlap "
                    f"({prev_end.isoformat()} vs {cur_start.isoformat()})"
                )
            expected = prev_end + _dt.timedelta(days=1)
            if cur_start != expected:
                raise ConfigWriteValidationError(
                    f"config#membership_fees fees[{type_code!r}] periods must be gap-free "
                    f"(expected next start {expected.isoformat()}, got {cur_start.isoformat()})"
                )
        return periods

    def _validate_mail_body(self, body: Mapping) -> dict:
        """Validate + shape a ``config#mail`` body into the reader's accessor shape (R9/R15).

        Authors ONLY the attributes the ``MembersProjectionReader`` mail accessors read back:
        ``mail_enabled`` / ``mail_certified`` / ``application_scope_copy`` (fail-closed bools —
        only an explicit ``True`` opens a gate), ``mail_local_part`` (default ``"noreply"``),
        ``mail_domain`` (NO safe default — omitted when blank so the pre-send resolver fails
        closed, R4.2), ``mail_reply_to_default`` (NEW, Task 5.1 — optional; omitted when blank;
        the scheduled/unattended-send Reply-To, falling back to the From when absent),
        ``application_embed_origins`` (NEW, Task 5.1 — the ONE tenant-authored embed-origin list
        that later feeds BOTH the CloudFront ``frame-ancestors`` and the SAM public API CORS;
        absent/empty writes nothing, a malformed list is rejected fail-loud, R5.2/R8), and
        ``consent_notice`` (the versioned bilingual notice — a truly absent notice writes nothing,
        back-compatible, but an INTENDED-but-malformed notice is REJECTED fail-loud, R8.2/R12.1).

        SHAPE-ONLY, fail-closed, mirroring the Flask ``build_config_mail_row`` so the SAM-written
        row is byte-for-byte what the reader expects — writer and builder cannot drift (R9). The
        boolean gates collapse any non-``True`` value to ``False`` (an absent/malformed gate can
        never silently permit sending).
        """
        if not isinstance(body, Mapping):
            raise ConfigWriteValidationError("config#mail body must be an object")

        attributes: dict = {
            # Fail-closed gates: only an explicit boolean True opens them (R0/R5.2).
            "mail_enabled": body.get("mail_enabled") is True,
            "mail_certified": body.get("mail_certified") is True,
            "application_scope_copy": body.get("application_scope_copy") is True,
            "mail_local_part": self._shape_mail_local_part(body.get("mail_local_part")),
        }

        # Domain: NO safe default — omit unless a non-blank string (a guessed host = a
        # foreign-sender leak, R4.2). The reader resolves a missing domain to None (fail-closed).
        domain = body.get("mail_domain")
        if isinstance(domain, str) and domain.strip():
            attributes["mail_domain"] = domain

        # Reply-To default (Task 5.1, R9): optional tenant-authored string for the
        # scheduled/unattended-send Reply-To. Omit unless a non-blank string so the send path
        # falls back to the From address when it is absent.
        reply_to = body.get("mail_reply_to_default")
        if isinstance(reply_to, str) and reply_to.strip():
            attributes["mail_reply_to_default"] = reply_to

        # CC default (R6): optional tenant-authored address(es) for a per-message CC when the
        # compose / template supplies none. Mirrors mail_reply_to_default — omit when blank so the
        # send path falls back to NO cc. Accepts a string OR a list (joined for storage); the
        # resolver splits the stored string back into addresses.
        cc_default = body.get("mail_cc_default")
        if isinstance(cc_default, (list, tuple)):
            cc_default = ", ".join(
                e.strip() for e in cc_default if isinstance(e, str) and e.strip()
            )
        if isinstance(cc_default, str) and cc_default.strip():
            attributes["mail_cc_default"] = cc_default.strip()

        # Embed origins (Task 5.1, R5.2): ONE tenant-authored list `application_embed_origins`
        # that later feeds TWO distinct enforcement points — the CloudFront form's CSP
        # `frame-ancestors` (task 5.2) AND the SAM public API CORS `Access-Control-Allow-Origin`
        # (task 5.3). Absent / empty is back-compatible (write nothing = standalone, no origins);
        # an INTENDED-but-malformed list (non-list, or a non-string / blank-only entry) is REJECTED
        # fail-loud (R8 posture) rather than silently dropped, so a broken embed config surfaces.
        origins = self._shape_embed_origins(body.get("application_embed_origins"))
        if origins:
            attributes["application_embed_origins"] = origins

        # Consent notice (R8.2): a truly ABSENT notice (key omitted, or an empty/falsey value —
        # no authoring intent) writes nothing, back-compatible. But when the body INTENDS a notice
        # (the ``consent_notice`` key is present and non-empty) yet it is malformed (blank version,
        # or no non-blank locale text), REJECT with a clear error rather than silently omitting —
        # so an admin's broken notice surfaces instead of vanishing. When well-formed it projects
        # the SAME shape the reader's get_consent_notice reads.
        raw_consent_notice = body.get("consent_notice")
        if raw_consent_notice:  # key present AND non-empty → authoring intent
            consent_notice = self._shape_consent_notice(raw_consent_notice)
            if consent_notice is None:
                raise ConfigWriteValidationError(
                    "config#mail 'consent_notice' is malformed: it must carry a non-blank "
                    "'version' and at least one non-blank locale text under 'text'"
                )
            attributes["consent_notice"] = consent_notice

        return attributes

    @staticmethod
    def _shape_mail_local_part(raw) -> str:
        """``mail_local_part`` → a non-blank string, else the default ``"noreply"`` (R4)."""
        if isinstance(raw, str) and raw.strip():
            return raw
        return "noreply"

    @staticmethod
    def _shape_embed_origins(raw) -> list[str]:
        """Shape + VALIDATE ``application_embed_origins`` → trimmed, de-duplicated origins (R5.2, SEC-7).

        ONE tenant-authored list that later feeds TWO enforcement points (CloudFront
        ``frame-ancestors`` — task 5.2 — and the SAM public API CORS ``Access-Control-Allow-Origin``
        — task 5.3). This shaper is the single authoring guard for both; the consumers read the
        already-shaped attribute back, so writer and both enforcers cannot drift.

        **SEC-7 — framing defaults closed, so the author guard must be strict.** Each entry becomes
        a token in the edge CSP directive ``'frame-ancestors ' + list.join(' ')``
        (``infrastructure/application-form.tf``). A host with no list is NOT embeddable (no header);
        the only way framing opens is a stored origin here. So an entry is INPUT-VALIDATED to a bare
        ``https://host[:port]`` serialized origin (:data:`_EMBED_ORIGIN_RE`) — **no ``*``
        wildcard-all** (which would let anyone frame the form), **no ``http://``**, and **no path /
        query / fragment / whitespace / CSP-delimiter characters** (`` ``, ``;``, ``'``, ``"``) that
        could inject an extra ``frame-ancestors`` token or a second CSP directive at the edge. The
        list is bounded (:data:`_EMBED_ORIGINS_MAX_COUNT`, :data:`_EMBED_ORIGIN_MAX_LEN`).

        - ``None`` / absent / empty list → ``[]`` (back-compatible = standalone, no embed origins —
          mirrors how ``mail_domain`` / ``mail_reply_to_default`` omit rather than default). The
          caller writes nothing when the result is empty.
        - a list whose every entry is a well-formed ``https://`` origin → each entry is
          ``strip()``-ed and de-duplicated **preserving first-seen order**.
        - anything else — not a list, a non-string / blank-only entry, a ``*`` / ``http`` / malformed
          or injection-bearing origin, an over-long entry, or too many entries — is REJECTED
          fail-loud with a clear :class:`ConfigWriteValidationError` (R8 / SEC-7), so a malformed or
          dangerous embed config surfaces as a 400 instead of silently weakening ``frame-ancestors``.
        """
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raise ConfigWriteValidationError(
                "config#mail 'application_embed_origins' must be a list of non-blank origin strings"
            )
        if len(raw) > _EMBED_ORIGINS_MAX_COUNT:
            raise ConfigWriteValidationError(
                "config#mail 'application_embed_origins' has too many entries "
                f"(max {_EMBED_ORIGINS_MAX_COUNT})"
            )
        origins: list[str] = []
        seen: set[str] = set()
        for entry in raw:
            if not isinstance(entry, str) or not entry.strip():
                raise ConfigWriteValidationError(
                    "config#mail 'application_embed_origins' entries must be non-blank strings"
                )
            origin = entry.strip()
            if len(origin) > _EMBED_ORIGIN_MAX_LEN:
                raise ConfigWriteValidationError(
                    "config#mail 'application_embed_origins' entry is too long "
                    f"(max {_EMBED_ORIGIN_MAX_LEN} characters)"
                )
            if not _EMBED_ORIGIN_RE.match(origin):
                # SEC-7: reject `*`, http://, paths, and whitespace/CSP-delimiter injection — only a
                # bare https://host[:port] origin may reach the edge frame-ancestors directive.
                raise ConfigWriteValidationError(
                    "config#mail 'application_embed_origins' entries must each be a well-formed "
                    "'https://host[:port]' origin — no '*' wildcard, no 'http://', no path, and no "
                    f"injection characters (got {origin!r})"
                )
            if origin not in seen:
                seen.add(origin)
                origins.append(origin)
        return origins

    @staticmethod
    def _shape_consent_notice(raw) -> dict | None:
        """Shape a consent notice to ``{"version": str, "text": {locale: str}}`` or ``None``.

        Mirrors the Flask builder's ``_resolve_application_consent_notice`` read-side shaping so
        the written row matches ``get_consent_notice`` exactly (R12.1): requires a non-blank
        ``version`` (string, or an int coerced to str) AND >=1 non-blank string locale under
        ``text``; anything malformed collapses to ``None`` (the attribute is then omitted).
        """
        if not isinstance(raw, Mapping):
            return None
        raw_version = raw.get("version")
        if isinstance(raw_version, bool):
            return None
        if isinstance(raw_version, str):
            version = raw_version.strip()
        elif isinstance(raw_version, int):
            version = str(raw_version)
        else:
            version = ""
        if not version:
            return None
        raw_text = raw.get("text")
        if not isinstance(raw_text, Mapping):
            return None
        text: dict[str, str] = {}
        for locale, text_body in raw_text.items():
            if (
                isinstance(locale, str)
                and locale.strip()
                and isinstance(text_body, str)
                and text_body.strip()
            ):
                text[locale] = text_body
        if not text:
            return None
        return {"version": version, "text": text}
