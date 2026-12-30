"""Members AI-improve adapter — thin wrapper over the shared SAM AI adapter (T3.2).

The AI call itself lives in ``sam.shared.ai.adapter`` (profile ``template_improve``,
free-only allow-list derived from the shared manifest). This module keeps the
Members-facing contract: ``ImproveRequest`` / ``ImproveResult`` / ``build_prompt``
(branding-safe, no member PII) and ``OpenRouterAdapter.improve(request)``.

Guarantees kept unchanged (R2):
1. free-models-only, fail-closed — the model (``MEMBERS_AI_MODEL``, default = the
   ``template_improve`` chain head) must be in the profile's allow-list;
2. no member PII in the prompt — ``ImproveRequest`` has no parameter for member data;
3. secret read fail-fast — ``OPENROUTER_API_KEY`` has no default (AIConfigError).

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` T3.2.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Protocol

from sam.shared.ai.adapter import (
    API_KEY_ENV_VAR,
    OPENROUTER_TIMEOUT,
    OPENROUTER_URL,
    AIConfigError,
    AIRequest,
    AIServiceError,
    DisallowedModelError,
    RequestsOpenRouterTransport,
    require_env,
)
from sam.shared.ai.adapter import AIAdapter as _SharedAIAdapter
from sam.shared.ai.registry import ResolvedModel
from sam.shared.ai.registry import registry as _registry

__all__ = [
    "API_KEY_ENV_VAR",
    "DEFAULT_FREE_MODEL",
    "FREE_MODEL_ALLOW_LIST",
    "MODEL_ENV_VAR",
    "OPENROUTER_TIMEOUT",
    "OPENROUTER_URL",
    "AIConfigError",
    "AIServiceError",
    "DisallowedModelError",
    "ImproveRequest",
    "ImproveResult",
    "OpenRouterAdapter",
    "OpenRouterTransport",
    "RequestsOpenRouterTransport",
    "build_prompt",
    "require_env",
    "resolve_model",
]

# ── Config derived from the shared manifest (the template_improve profile) ──────

_TEMPLATE_IMPROVE_PROFILE = "template_improve"

#: The free-only allow-list = the profile's ``allowed_models`` (fail-closed cost guard).
FREE_MODEL_ALLOW_LIST: frozenset[str] = frozenset(
    _registry.allowed_models(_TEMPLATE_IMPROVE_PROFILE)
)

#: The default model when ``MEMBERS_AI_MODEL`` is unset — the profile chain head.
DEFAULT_FREE_MODEL: str = _registry.profile(_TEMPLATE_IMPROVE_PROFILE).chain[0]

#: The config env var naming the model (config-selects-strategy, steering 36).
MODEL_ENV_VAR = "MEMBERS_AI_MODEL"


# ── The improve contract (branding-safe only — no PII can be passed) ────────────────


@dataclass(frozen=True)
class ImproveRequest:
    """The *only* input to :meth:`OpenRouterAdapter.improve`.

    Carries a template's BRANDING-SAFE content plus the instruction — and nothing
    else. There is deliberately NO field for member rows, recipients, or merged
    values: "no member PII in the prompt" (R2) is enforced by the TYPE.
    """

    subject: str
    body: str
    instruction: str
    language: str = "nl"
    branding_note: str | None = None
    merge_fields: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ImproveResult:
    """The improved template plus the model that produced it (for audit/telemetry)."""

    subject: str
    body: str
    model_used: str


# ── The transport seam (SAM-native: post_completion(*, api_key, payload) -> dict) ──


class OpenRouterTransport(Protocol):
    """The injectable HTTP seam (one method: POST the payload, return parsed JSON)."""

    def post_completion(
        self, *, api_key: str, payload: dict
    ) -> dict:  # pragma: no cover - interface
        ...


# ── Config helpers (fail-fast, no dangerous fallback) ───────────────────────────────


def resolve_model(environ: dict | None = None) -> str:
    """Resolve the configured model and enforce the free-model allow-list (fail-closed).

    The model is read from ``MEMBERS_AI_MODEL`` (config, steering 36), defaulting to
    the ``template_improve`` profile chain head. If the resolved id is not in
    :data:`FREE_MODEL_ALLOW_LIST`, this raises :class:`DisallowedModelError`.
    """
    env = os.environ if environ is None else environ
    model = (env.get(MODEL_ENV_VAR) or DEFAULT_FREE_MODEL).strip()
    if model not in FREE_MODEL_ALLOW_LIST:
        raise DisallowedModelError(
            f"Model '{model}' is not on the free-model allow-list and is REFUSED "
            f"(fail-closed cost guard, R2). Allowed: {sorted(FREE_MODEL_ALLOW_LIST)}. "
            f"Set {MODEL_ENV_VAR} to a free-tier id to enable AI-improve."
        )
    return model


# ── Prompt builder (pure, branding-safe — the PII-free structural guarantee) ────────


def build_prompt(req: ImproveRequest) -> list[dict]:
    """Build the OpenRouter ``messages`` array from BRANDING-SAFE fields only.

    A pure function of :class:`ImproveRequest` (which cannot carry member PII). The
    prompt instructs the model to improve the template while PRESERVING its
    ``{{merge_field}}`` placeholders — so merge happens on-plane at send time, never in
    the prompt (R2).
    """
    system = (
        "You improve HTML/text email TEMPLATES for a membership organisation. "
        "Keep every {{merge_field}} placeholder exactly as written — never fill one "
        "in, never invent recipient data. Return only the improved template."
    )
    merge_hint = (
        f"Preserve these placeholders verbatim: "
        f"{', '.join('{{' + m + '}}' for m in req.merge_fields)}."
        if req.merge_fields
        else "Preserve any {{placeholder}} tokens verbatim."
    )
    branding = (
        f"\nBranding / tone guidance: {req.branding_note}" if req.branding_note else ""
    )
    user = (
        f"Language: {req.language}\n"
        f"Instruction: {req.instruction}\n"
        f"{merge_hint}{branding}\n\n"
        f"Current subject:\n{req.subject}\n\n"
        f"Current body:\n{req.body}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


# ── The adapter (Members-facing wrapper over the shared SAM AI adapter) ────────────


class OpenRouterAdapter:
    """Members-facing adapter: ``improve(template, instruction)`` over the shared seam.

    Delegates the call to ``sam.shared.ai.adapter.AIAdapter.complete`` with the
    ``template_improve`` profile (whose ``allowed_models`` are the free-only allow-list).
    """

    def __init__(
        self,
        transport: OpenRouterTransport | None = None,
        *,
        environ: dict | None = None,
        tenant: str | None = None,
    ) -> None:
        self._transport = transport
        self._environ = os.environ if environ is None else environ
        self._tenant = tenant

    def improve(self, request: ImproveRequest) -> ImproveResult:
        """Improve a template with a free, allow-listed model. Fail-closed throughout.

        Order matters for the cost guard: the model is validated (fail-closed) and the
        prompt is built from branding-safe fields BEFORE the key is read and the
        request is sent.

        Raises:
            DisallowedModelError: the configured model is not free/allow-listed.
            AIConfigError: ``OPENROUTER_API_KEY`` is missing/blank.
            AIServiceError: OpenRouter errored or returned an unusable response.
        """
        # 1. Fail-closed model check FIRST — no spend possible past this line if bad.
        model = resolve_model(self._environ)

        # 2. Build the PII-free prompt (pure function of branding-safe fields).
        messages = build_prompt(request)

        # 3. Resolve the transport and call the shared adapter (validates the chain
        #    against the template_improve allow-list; reads the key fail-fast).
        entry = _registry.models[model]
        chain = (
            ResolvedModel(
                model_id=model,
                timeout=entry.default_timeout,
                max_tokens=entry.max_tokens,
                cost_tier=entry.cost_tier,
                supports_vision=entry.supports_vision,
            ),
        )
        transport = self._transport or RequestsOpenRouterTransport()
        result = _SharedAIAdapter(transport=transport, environ=self._environ).complete(
            _TEMPLATE_IMPROVE_PROFILE,
            AIRequest(
                messages=messages,
                temperature=0.4,
                tenant=self._tenant,
                module="MEMBERS",
            ),
            chain=chain,
        )
        if not result.ok:
            raise AIServiceError(result.error or "OpenRouter request failed")

        # The model returns the improved template body; the subject is kept.
        return ImproveResult(
            subject=request.subject,
            body=result.content,
            model_used=result.model_used,
        )
