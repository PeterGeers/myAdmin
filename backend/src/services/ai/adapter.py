"""AI adapter seam (Flask plane) — the one entry point for every OpenRouter call.

A consumer calls :meth:`AIAdapter.complete` with a **profile name** and an
:class:`AIRequest`; the adapter resolves the manifest chain, validates every
candidate against the profile's ``allowed_models`` / ``max_cost_tier`` **before**
reading the key or making a network call (fail-closed), then iterates the chain
until one model returns a usable answer.

Tests inject a fake transport (a module-like object with ``.post``) and/or a fake
resolver, so no test needs a network or a live key.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R2, design §5).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from services.ai import manifest
from services.ai.sanitizer import sanitize_text

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
API_KEY_ENV = "OPENROUTER_API_KEY"
DEFAULT_TEMPERATURE = 0.1

_TIER_RANK = {"free": 0, "cheap": 1, "paid": 2}


# ---------------------------------------------------------------------------
# Errors (same vocabulary as the SAM adapter)
# ---------------------------------------------------------------------------


class AIConfigError(Exception):
    """Raised when the AI seam is misconfigured (e.g. missing OPENROUTER_API_KEY)."""


class AIServiceError(Exception):
    """Raised when every model in the profile chain failed."""


class DisallowedModelError(ValueError):
    """Raised (fail-closed) when a resolved model is not allowed for its profile."""


# ---------------------------------------------------------------------------
# Request / result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AIRequest:
    """A single AI call: prebuilt messages + the knobs a consumer may set.

    ``text`` is an optional guard: when given it is sanitised via ``AISanitizer``
    and a rejected document short-circuits the call (no network) with
    ``AIResult(ok=False, rejected=True)``.
    """

    messages: list
    temperature: float | None = DEFAULT_TEMPERATURE
    max_tokens: int | None = (
        None  # caller override/cap; default = the model's max_tokens
    )
    timeout_override: int | None = (
        None  # caps the model timeout: min(model.timeout, override)
    )
    json_out: bool = (
        False  # parse the content as JSON (code fence tolerated); invalid → next model
    )
    response_validator: Callable[[Any], bool] | None = None
    extra_headers: Mapping[str, str] = field(default_factory=dict)
    text: str | None = None


@dataclass
class AIResult:
    """Outcome of :meth:`AIAdapter.complete` — content + usage envelope."""

    ok: bool
    content: Any = None
    model_used: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_estimate: float = 0.0
    error: str | None = None
    rejected: bool = False
    attempts: int = 0


def _strip_code_fence(text: str) -> str:
    stripped = (text or "").strip()
    if stripped.startswith("```json"):
        return stripped.replace("```json", "").replace("```", "").strip()
    if stripped.startswith("```"):
        return stripped.replace("```", "").strip()
    return stripped


def _estimate_cost(total_tokens: int, price_per_mtok: float | None) -> float:
    if not price_per_mtok or not total_tokens:
        return 0.0
    return round(total_tokens * price_per_mtok / 1_000_000, 6)


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------


class AIAdapter:
    """Resolve a profile → validate (fail-closed) → call → fall through the chain."""

    def __init__(
        self,
        *,
        resolver: Any = None,
        transport: Any = None,
        api_key: str | None = None,
        base_url: str = OPENROUTER_URL,
    ):
        self._resolver = resolver
        self._transport = transport
        self._api_key = api_key
        self._base_url = base_url

    # -- injected seams ----------------------------------------------------
    def _get_resolver(self):
        return self._resolver if self._resolver is not None else manifest.resolver

    def _get_transport(self):
        if self._transport is None:
            import requests

            return requests
        return self._transport

    def _get_api_key(self) -> str | None:
        if self._api_key is not None:
            return self._api_key
        return os.getenv(API_KEY_ENV)

    # -- fail-closed model validation -------------------------------------
    @staticmethod
    def validate_chain(profile: str, chain: Any) -> None:
        """Validate every chain model against the manifest profile (fail-closed)."""
        profile_def = manifest.PROFILES.get(profile)
        if profile_def is None:
            return  # injected/custom profile — nothing in the manifest to check against
        allowed = profile_def.allowed_models
        max_rank = _TIER_RANK.get(profile_def.max_cost_tier, 2)
        for model in chain:
            model_id = getattr(model, "model_id", None)
            if model_id not in allowed:
                raise DisallowedModelError(
                    f"Model '{model_id}' is not allowed for profile '{profile}'. "
                    f"Allowed: {sorted(allowed)}"
                )
            cost_tier = getattr(model, "cost_tier", None)
            if cost_tier in _TIER_RANK and _TIER_RANK[cost_tier] > max_rank:
                raise DisallowedModelError(
                    f"Model '{model_id}' has cost_tier '{cost_tier}' which exceeds "
                    f"profile '{profile}' max_cost_tier '{profile_def.max_cost_tier}'"
                )

    # -- the seam ----------------------------------------------------------
    def complete(self, profile: str, request: AIRequest, chain: Any = None) -> AIResult:
        """Call the profile chain. RegistryError propagates (consumer decides).

        ``chain`` is an optional pre-resolved chain (a consumer that exposes its
        own resolution seam can pass it); it is still validated fail-closed.
        """
        if chain is None:
            chain = self._get_resolver().resolve_profile(profile)

        # fail-closed: validate BEFORE reading the key or touching the network
        self.validate_chain(profile, chain)

        if request.text is not None and sanitize_text(request.text).rejected:
            return AIResult(
                ok=False,
                rejected=True,
                error="Document content could not be safely processed",
            )

        api_key = self._get_api_key()
        if not api_key:
            raise AIConfigError(f"{API_KEY_ENV} is not configured")

        transport = self._get_transport()
        last_error: str | None = None
        attempts = 0

        for model in chain:
            attempts += 1
            timeout = getattr(model, "timeout", 10)
            if request.timeout_override is not None:
                timeout = min(timeout, request.timeout_override)
            max_tokens = (
                request.max_tokens
                if request.max_tokens is not None
                else getattr(model, "max_tokens", None)
            )

            payload: dict[str, Any] = {
                "model": model.model_id,
                "messages": request.messages,
            }
            if request.temperature is not None:
                payload["temperature"] = request.temperature
            if max_tokens is not None:
                payload["max_tokens"] = max_tokens

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            if request.extra_headers:
                headers.update(dict(request.extra_headers))

            try:
                response = transport.post(
                    self._base_url, headers=headers, json=payload, timeout=timeout
                )
            except Exception as exc:  # timeout / connection error → next model
                last_error = f"{model.model_id} error: {exc}"
                continue

            if getattr(response, "status_code", None) != 200:
                last_error = f"{model.model_id} API error: {getattr(response, 'status_code', '?')}"
                continue

            try:
                data = response.json()
                raw_content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = f"{model.model_id} returned invalid response format: {exc}"
                continue

            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
            completion_tokens = int(usage.get("completion_tokens", 0) or 0)
            total_tokens = int(usage.get("total_tokens", 0) or 0)
            if total_tokens == 0:
                total_tokens = prompt_tokens + completion_tokens

            if request.json_out:
                try:
                    content = json.loads(_strip_code_fence(raw_content))
                except (TypeError, json.JSONDecodeError):
                    last_error = f"{model.model_id} returned invalid JSON"
                    continue
                if (
                    request.response_validator is not None
                    and not request.response_validator(content)
                ):
                    last_error = (
                        f"{model.model_id} returned invalid response format, discarding"
                    )
                    continue
            else:
                content = raw_content

            entry = manifest.MODELS.get(model.model_id)
            price = (
                getattr(entry, "price_per_mtok", None) if entry is not None else None
            )
            return AIResult(
                ok=True,
                content=content,
                model_used=model.model_id,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_estimate=_estimate_cost(total_tokens, price),
                attempts=attempts,
            )

        return AIResult(
            ok=False,
            error=last_error or "AI service unavailable: all models failed",
            attempts=attempts,
        )

    def list_models(self) -> list:
        """Models in the manifest (used by diagnostics / the sysadmin health probe)."""
        return list(manifest.MODELS.values())
