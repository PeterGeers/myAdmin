"""Sanitiser re-export for the AI service seam (Flask plane, T2.2).

The AI building block exposes ``AISanitizer`` (and a ready-made ``sanitize_text``
helper) from ``services.ai`` so consumers import the seam, not the legacy module.
The implementation stays in ``services.ai_sanitizer`` (no behaviour change).

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R2.4, T2.2).
"""

from services.ai_sanitizer import AISanitizer, SanitizeResult

__all__ = ["AISanitizer", "SanitizeResult", "sanitize_text"]

_SANITIZER = AISanitizer()


def sanitize_text(text: str) -> SanitizeResult:
    """Sanitise user/document text before it is placed in a prompt."""
    return _SANITIZER.sanitize(text)
