"""Focused unit tests for the Invoice Test AI re-run service.

Target: ``backend/src/services/invoice_test_ai_rerun.py``. Covers the
custom-prompt re-run branch behaviour (registry failure → sanitizer rejection →
AI validation failure → happy path → unexpected exception) and
``get_vendor_history``'s graceful degradation. Closes the Low-risk coverage gap
recorded in ``code-quality-fixes-2026-12-03`` task 25.
"""

import os
import sys
from unittest.mock import MagicMock, patch

# Add src to path (mirrors the sibling backend unit tests)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from services import invoice_test_ai_rerun as mod


def _sanitizer(rejected=False, text="clean text"):
    """A fake AISanitizer whose ``sanitize`` returns a controllable result."""
    sanitizer = MagicMock()
    result = MagicMock()
    result.rejected = rejected
    result.text = text
    sanitizer.sanitize.return_value = result
    return sanitizer


def _ok_profile():
    """A non-empty resolution so the registry guard passes."""
    return [MagicMock()]


def _ai_ok(model="m1", vendor="Acme"):
    return {
        "date": "2024-01-02",
        "total_amount": 10.0,
        "vat_amount": 2.1,
        "description": "inv 1",
        "vendor": vendor,
        "_usage": {
            "model": model,
            "prompt_tokens": 5,
            "completion_tokens": 6,
            "total_tokens": 11,
        },
    }


class TestRerunWithCustomPrompt:
    """``rerun_with_custom_prompt`` branch coverage."""

    def test_registry_error_short_circuits(self):
        """A RegistryError on profile resolution is reported and nothing else runs."""
        with patch.object(
            mod.resolver, "resolve_profile", side_effect=mod.RegistryError("boom")
        ):
            out = mod.rerun_with_custom_prompt("text", "prompt")
        assert out["success"] is False
        assert out["errors"][0]["stage"] == "registry_resolution"
        assert out["errors"][0]["error_type"] == "RegistryError"

    def test_sanitizer_rejection_returns_422_style_error(self):
        """A rejected sanitize result yields the caller-safe 422-shaped body."""
        with (
            patch.object(mod.resolver, "resolve_profile", return_value=_ok_profile()),
            patch(
                "services.ai_sanitizer.AISanitizer",
                return_value=_sanitizer(rejected=True),
            ),
        ):
            out = mod.rerun_with_custom_prompt("text", "prompt")
        assert out["success"] is False
        assert out["errors"][0]["stage"] == "sanitization"
        assert out["errors"][0]["error_type"] == "RejectedContent"
        assert out["error"] == "Document content could not be safely processed"

    def test_happy_path_populates_extraction_and_usage(self):
        """A successful AI call populates extraction, performance and the usage preview."""
        with (
            patch.object(mod.resolver, "resolve_profile", return_value=_ok_profile()),
            patch("services.ai_sanitizer.AISanitizer", return_value=_sanitizer()),
            patch("ai_extractor.AIExtractor", return_value=MagicMock()),
        ):
            out = mod.rerun_with_custom_prompt(
                "text", "prompt", call_ai_fn=lambda *a, **k: _ai_ok()
            )
        assert out["success"] is True
        assert out["errors"] == []
        assert out["extraction_result"]["vendor"] == "Acme"
        assert out["extraction_result"]["total_amount"] == 10.0
        assert out["performance"]["ai_model"] == "m1"
        assert out["performance"]["ai_tokens"]["total_tokens"] == 11
        assert out["ai_usage_preview"]["feature"] == "invoice_extraction_rerun"

    def test_vendor_falls_back_to_hint_when_ai_omits_it(self):
        """An empty AI vendor falls back to the caller's vendor_hint."""
        with (
            patch.object(mod.resolver, "resolve_profile", return_value=_ok_profile()),
            patch("services.ai_sanitizer.AISanitizer", return_value=_sanitizer()),
            patch("ai_extractor.AIExtractor", return_value=MagicMock()),
        ):
            out = mod.rerun_with_custom_prompt(
                "text",
                "prompt",
                vendor_hint="Hinted",
                call_ai_fn=lambda *a, **k: _ai_ok(vendor=""),
            )
        assert out["extraction_result"]["vendor"] == "Hinted"

    def test_ai_validation_failure_surfaces_error(self):
        """A bare {'error': ...} AI result (no _usage) is reported as a validation failure."""
        with (
            patch.object(mod.resolver, "resolve_profile", return_value=_ok_profile()),
            patch("services.ai_sanitizer.AISanitizer", return_value=_sanitizer()),
            patch("ai_extractor.AIExtractor", return_value=MagicMock()),
        ):
            out = mod.rerun_with_custom_prompt(
                "text", "prompt", call_ai_fn=lambda *a, **k: {"error": "bad format"}
            )
        assert out["success"] is False
        assert out["errors"][0]["stage"] == "ai_extraction"
        assert out["errors"][0]["error_type"] == "ValidationFailure"
        assert out["error"] == "bad format"

    def test_unexpected_exception_is_captured_with_stack_trace(self):
        """An unexpected exception is captured (type name + stack trace), never raised."""

        def boom(*_a, **_k):
            raise ValueError("kaboom")

        with (
            patch.object(mod.resolver, "resolve_profile", return_value=_ok_profile()),
            patch("services.ai_sanitizer.AISanitizer", return_value=_sanitizer()),
            patch("ai_extractor.AIExtractor", return_value=MagicMock()),
        ):
            out = mod.rerun_with_custom_prompt("text", "prompt", call_ai_fn=boom)
        assert out["success"] is False
        assert out["errors"][0]["error_type"] == "ValueError"
        assert "Traceback" in out["errors"][0]["stack_trace"]


class TestGetVendorHistory:
    """``get_vendor_history`` branch coverage."""

    def test_blank_folder_name_defaults_to_testvendor(self):
        """A blank folder name resolves to the 'TestVendor' default."""
        tl = MagicMock()
        tl.get_last_transactions.return_value = []
        with patch("transaction_logic.TransactionLogic", return_value=tl):
            mod.get_vendor_history("", None)
        tl.get_last_transactions.assert_called_once_with("TestVendor", None)

    def test_maps_and_skips_non_dict_rows(self):
        """Rows are mapped to date/amount/description; non-dict rows are skipped."""
        tl = MagicMock()
        tl.get_last_transactions.return_value = [
            {
                "TransactionDate": "2024-01-01",
                "TransactionAmount": 5,
                "TransactionDescription": "d",
            },
            "not-a-dict",
        ]
        with patch("transaction_logic.TransactionLogic", return_value=tl):
            out = mod.get_vendor_history("Vendor A", "t1")
        assert out == [{"date": "2024-01-01", "amount": 5, "description": "d"}]

    def test_error_result_returns_empty_list(self):
        """A dict {'error': ...} result degrades to an empty list."""
        tl = MagicMock()
        tl.get_last_transactions.return_value = {"error": "nope"}
        with patch("transaction_logic.TransactionLogic", return_value=tl):
            assert mod.get_vendor_history("V", "t1") == []

    def test_exception_returns_empty_list(self):
        """Any lookup exception degrades to an empty list (never raises)."""
        with patch(
            "transaction_logic.TransactionLogic", side_effect=RuntimeError("db down")
        ):
            assert mod.get_vendor_history("V", "t1") == []
