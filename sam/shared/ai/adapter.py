"""SAM-plane AI adapter (Phase A, T3.1) — the one entry point for SAM OpenRouter calls.

Same contract shape as the Flask-plane adapter (``backend/src/services/ai/adapter.py``):
``AIAdapter.complete(profile, request) -> AIResult`` with a prebuilt ``messages`` list,
a fail-closed chain validation against the manifest profile's ``allowed_models``, an
optional text guard, and a usage envelope. NO cross-plane import: this file imports only
``sam.shared.ai.*`` + stdlib (+ ``requests`` lazily inside the real transport).

The transport protocol is SAM-native (``post_completion(*, api_key, payload) -> dict``),
matching the existing Members adapter so its tests inject the same fakes.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` R2, design §5, T3.1.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sam.shared.ai import registry as ai_registry
from sam.shared.ai.sanitizer import sanitize_text

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
API_KEY_ENV_VAR = "OPENROUTER_API_KEY"

# HTTP timeout for the OpenRouter call as a ``requests`` (connect, read) tuple. API Gateway
# REST has a hard 29 s integration limit and the Lambda timeout is 30 s, so the upstream
# call must fail BEFORE the gateway gives up (otherwise the caller gets an opaque 504).
OPENROUTER_TIMEOUT: tuple[float, float] = (3.05, 22.0)

_TIER_RANK = {"free": 0, "cheap": 1, "paid": 2}

logger = logging.getLogger(__name__)


class AIConfigError(RuntimeError):
    """Required AI config (the API key) is missing/blank — fail loud, never a default."""


class AIServiceError(RuntimeError):
    """OpenRouter returned an error / an unusable response."""


class DisallowedModelError(ValueError):
    """A model is not in the profile's allow-list (fail-closed, before any call)."""


@dataclass(frozen=True)
class AIRequest:
    """A single AI call: prebuilt messages + the knobs a consumer may set."""

    messages: list
    temperature: float | None = None
    max_tokens: int | None = None  # override; default = the resolved model's max_tokens
    json_out: bool = False
    response_validator: Callable[[Any], bool] | None = None
    extra_headers: Mapping[str, str] = field(default_factory=dict)
    text: str | None = None  # optional guard: sanitised; a rejected doc makes no call
    tenant: str | None = None  # usage-envelope attribution (never part of the prompt)
    module: str | None = None  # usage-envelope attribution (e.g. "MEMBERS")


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


def require_env(name: str, environ: Mapping[str, str] | None = None) -> str:
    """Return a required env var's value or raise ``AIConfigError`` (no default)."""
    env = os.environ if environ is None else environ
    value = env.get(name)
    if value is None or value.strip() == "":
        raise AIConfigError(
            f"Required AI config env var '{name}' is missing or blank. There is no "
            f"default fallback (steering 23): a missing OpenRouter key must fail loudly "
            f"rather than silently degrade or guess."
        )
    return value.strip()


class RequestsOpenRouterTransport:
    """The real transport: POSTs the completion payload with ``requests``."""

    def __init__(
        self,
        *,
        timeout: float | tuple[float, float] = OPENROUTER_TIMEOUT,
        referer: str | None = None,
    ) -> None:
        self._timeout = timeout
        self._referer = referer or os.environ.get("APP_URL", "https://myadmin.app")

    def post_completion(self, *, api_key: str, payload: dict) -> dict:
        # Imported lazily so importing the adapter (e.g. for the fail-closed model check
        # or a test with a fake transport) does not require `requests`.
        import requests

        try:
            response = requests.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": self._referer,
                    "X-Title": "myAdmin AI",
                },
                json=payload,
                timeout=self._timeout,
            )
        except requests.exceptions.RequestException as exc:  # network / timeout
            raise AIServiceError(f"OpenRouter request failed: {exc}") from exc

        if response.status_code != 200:
            raise AIServiceError(f"OpenRouter returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:  # non-JSON body
            raise AIServiceError("OpenRouter returned a non-JSON response") from exc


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


def usage_envelope(profile: str, request: AIRequest, result: AIResult) -> dict:
    """The one usage envelope every SAM AI call emits (same fields as the ledger)."""
    return {
        "tenant": request.tenant,
        "module": request.module,
        "profile": profile,
        "model_used": result.model_used,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "total_tokens": result.total_tokens,
        "cost_estimate": result.cost_estimate,
        "ok": result.ok,
        "attempts": result.attempts,
        "rejected": result.rejected,
    }


def emit_usage_record(profile: str, request: AIRequest, result: AIResult) -> dict:
    """Emit ONE structured ``ai_usage`` log record (no MySQL write — decision D10).

    The message is ``ai_usage <json>`` so CloudWatch Logs Insights can filter on it,
    and the same dict is attached as ``extra={"ai_usage": ...}`` for a JSON formatter.
    Persisting the envelope is a Phase-B decision (D10).
    """
    envelope = usage_envelope(profile, request, result)
    logger.info(
        "ai_usage %s",
        json.dumps(envelope, sort_keys=True),
        extra={"ai_usage": envelope},
    )
    return envelope


class AIAdapter:
    """Resolve a profile chain → validate (fail-closed) → call → fall through the chain."""

    def __init__(
        self,
        *,
        registry: Any = None,
        transport: Any = None,
        api_key: str | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._registry = registry if registry is not None else ai_registry.registry
        self._transport = transport
        self._api_key = api_key
        self._environ = os.environ if environ is None else environ

    # -- injected seams ----------------------------------------------------
    def _get_transport(self):
        return (
            self._transport
            if self._transport is not None
            else RequestsOpenRouterTransport()
        )

    def _get_api_key(self) -> str:
        if self._api_key is not None:
            return self._api_key
        return require_env(API_KEY_ENV_VAR, self._environ)

    # -- fail-closed validation -------------------------------------------
    def validate_chain(self, profile: str, chain: Any) -> None:
        """Validate every chain model against the manifest profile (fail-closed)."""
        profile_def = self._registry.profile(
            profile
        )  # RegistryError for an unknown profile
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
        """Call the profile chain. RegistryError propagates (consumer decides)."""
        if chain is None:
            chain = self._registry.resolve_profile(profile)
        chain = list(chain)

        # fail-closed: validate BEFORE reading the key or touching the network
        self.validate_chain(profile, chain)

        if request.text is not None and sanitize_text(request.text).rejected:
            rejected_result = AIResult(
                ok=False,
                rejected=True,
                error="Document content could not be safely processed",
            )
            emit_usage_record(profile, request, rejected_result)
            return rejected_result

        api_key = self._get_api_key()
        transport = self._get_transport()
        last_error: str | None = None
        attempts = 0

        for model in chain:
            attempts += 1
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

            try:
                data = transport.post_completion(api_key=api_key, payload=payload)
            except AIServiceError as exc:
                last_error = str(exc)
                continue
            except Exception as exc:  # noqa: BLE001 — unexpected transport error → next model
                last_error = f"{model.model_id} error: {exc}"
                continue

            try:
                raw_content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                last_error = "OpenRouter response had no usable content"
                continue
            if not isinstance(raw_content, str) or not raw_content.strip():
                last_error = "OpenRouter returned empty content"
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

            entry = self._registry.models.get(model.model_id)
            price = (
                getattr(entry, "price_per_mtok", None) if entry is not None else None
            )
            result = AIResult(
                ok=True,
                content=content,
                model_used=model.model_id,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_estimate=_estimate_cost(total_tokens, price),
                attempts=attempts,
            )
            emit_usage_record(profile, request, result)
            return result

        result = AIResult(
            ok=False,
            error=last_error or "AI service unavailable: all models failed",
            attempts=attempts,
        )
        emit_usage_record(profile, request, result)
        return result

    def list_models(self) -> list:
        """Models in the registry (diagnostics)."""
        return list(self._registry.models.values())
