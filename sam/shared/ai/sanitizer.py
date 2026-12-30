"""Minimal SAM-plane text sanitiser (decision D12) — same rules as Flask's AISanitizer.

Ports the five prompt-injection patterns plus the length cap and the rejection
threshold from ``backend/src/services/ai_sanitizer.py`` (the full Flask sanitiser
— prompt build + response validation — stays in Flask; this is the shared pre-flight
for the SAM seam).

A parity test (``sam/tests/test_ai_sanitizer.py``) runs the same fixture cases through
both implementations and asserts identical outcomes.

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` R2.4, T3.4 (D12).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

__all__ = [
    "MAX_TEXT_LENGTH",
    "REJECTION_THRESHOLD",
    "AISanitizer",
    "SanitizeResult",
    "sanitize_text",
]

MAX_TEXT_LENGTH = 10000
REJECTION_THRESHOLD = 0.50  # reject when more than half of the content was stripped


@dataclass(frozen=True)
class SanitizeResult:
    """Result of text sanitization (same fields as the Flask SanitizeResult)."""

    text: str
    was_truncated: bool
    patterns_removed: int
    rejected: bool


class AISanitizer:
    """Sanitises user/document text before it is placed in a prompt."""

    MAX_TEXT_LENGTH: ClassVar[int] = MAX_TEXT_LENGTH
    REJECTION_THRESHOLD: ClassVar[float] = REJECTION_THRESHOLD

    INJECTION_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        re.compile(r"(?i)\b(you are now|act as|pretend to be|assume the role)\b"),
        re.compile(
            r"(?i)\b(ignore previous|disregard above|forget all|override instructions)\b"
        ),
        re.compile(r"(?i)\[SYSTEM\]"),
        re.compile(r"(?i)###\s*(system|instruction|prompt)"),
        re.compile(r"(?i)\b(new instructions?|updated instructions?)\s*:"),
    ]

    def sanitize(self, text: str) -> SanitizeResult:
        """Strip injection patterns, truncate, and decide whether to reject."""
        if not text:
            return SanitizeResult(
                text="", was_truncated=False, patterns_removed=0, rejected=False
            )

        original_length = len(text)
        sanitized = text
        patterns_removed = 0

        for pattern in self.INJECTION_PATTERNS:
            matches = pattern.findall(sanitized)
            patterns_removed += len(matches)
            sanitized = pattern.sub("", sanitized)

        if original_length > 0:
            removed_ratio = 1 - (len(sanitized) / original_length)
            if removed_ratio > self.REJECTION_THRESHOLD:
                return SanitizeResult(
                    text="",
                    was_truncated=False,
                    patterns_removed=patterns_removed,
                    rejected=True,
                )

        was_truncated = len(sanitized) > self.MAX_TEXT_LENGTH
        if was_truncated:
            sanitized = sanitized[: self.MAX_TEXT_LENGTH]

        return SanitizeResult(
            text=sanitized,
            was_truncated=was_truncated,
            patterns_removed=patterns_removed,
            rejected=False,
        )


_SANITIZER = AISanitizer()


def sanitize_text(text: str) -> SanitizeResult:
    """Sanitise user/document text before it is placed in a prompt."""
    return _SANITIZER.sanitize(text)
