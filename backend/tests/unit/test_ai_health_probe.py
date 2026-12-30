"""T2.6 — the sysadmin OpenRouter health probe is NOT a completion consumer.

It probes ``GET /api/v1/models`` (key liveness) and must never select or read a
manifest model id. Spec: ai-service R2.6, design §6 (T2.6).
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "src"))

from routes import sysadmin_health as health  # noqa: E402
from services.ai import manifest  # noqa: E402


@pytest.mark.unit
def test_health_probe_calls_models_endpoint_and_selects_no_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    response = MagicMock()
    response.status_code = 200

    with patch("requests.get", return_value=response) as mock_get:
        result = health.check_openrouter_health()

    assert result["service"] == "openrouter"
    assert result["status"] in ("healthy", "degraded")

    url = mock_get.call_args[0][0]
    assert url.endswith("/api/v1/models")
    assert mock_get.call_args[1].get("json") is None  # no completion payload

    for model_id in manifest.MODELS:
        assert model_id not in url


@pytest.mark.unit
def test_health_probe_without_key_makes_no_call(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with patch("requests.get") as mock_get:
        result = health.check_openrouter_health()

    assert result["status"] == "healthy"
    assert "not configured" in result["message"]
    mock_get.assert_not_called()
