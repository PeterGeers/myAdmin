"""Edge test: an AI-provider failure on POST /members/templates/{id}/ai-improve is a 502.

Found in TEST: OpenRouter answered HTTP 401 -> ``AIServiceError`` escaped the dispatch and
surfaced as a bare 500. An upstream AI failure (``AIServiceError``) or a missing key
(``AIConfigError``) must be a caller-safe 502 with a GENERIC body (no upstream detail, no
``str(e)`` — CodeQL py/stack-trace-exposure); the full exception is logged server-side.
"""

from __future__ import annotations

import json
import logging
import os
import sys

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain import ai_improve
from sam.members.domain.ai_improve import AIServiceError
from sam.members.handler import app

_TENANT = "h-dcn"
_UPSTREAM_DETAIL = "OpenRouter returned HTTP 401 secret-upstream-detail"


def _event():
    return {
        "httpMethod": "POST",
        "path": "/members/templates/t1/ai-improve",
        "headers": {},
        "queryStringParameters": None,
        "body": json.dumps(
            {"subject": "Hi {{first_name}}", "body": "<p>x</p>", "instruction": "warm"}
        ),
        "requestContext": {
            "authorizer": {
                "claims": {
                    "sub": "admin-sub",
                    "custom:entitlements": json.dumps(
                        {"v": 1, "t": {_TENANT: ["members:admin"]}}
                    ),
                }
            }
        },
    }


class _FailingTransport:
    def post_completion(self, *, api_key: str, payload: dict) -> dict:
        raise AIServiceError(_UPSTREAM_DETAIL)


def test_ai_improve_upstream_failure_returns_502_generic_body(monkeypatch, caplog):
    monkeypatch.setenv(ai_improve.API_KEY_ENV_VAR, "fake-key")
    monkeypatch.setenv(ai_improve.MODEL_ENV_VAR, ai_improve.DEFAULT_FREE_MODEL)
    monkeypatch.setattr(ai_improve, "RequestsOpenRouterTransport", _FailingTransport)

    with caplog.at_level(logging.ERROR):
        resp = app.handler(_event())

    assert resp["statusCode"] == 502
    env = json.loads(resp["body"])
    assert env["success"] is False
    assert env["code"] == "errors.api.aiUnavailable"
    assert "secret-upstream-detail" not in resp["body"]
    assert "401" not in resp["body"]
    # Full exception is still logged server-side.
    assert any(
        r.exc_info and _UPSTREAM_DETAIL in str(r.exc_info[1]) for r in caplog.records
    )


def test_ai_improve_missing_api_key_returns_502(monkeypatch):
    monkeypatch.delenv(ai_improve.API_KEY_ENV_VAR, raising=False)
    monkeypatch.setenv(ai_improve.MODEL_ENV_VAR, ai_improve.DEFAULT_FREE_MODEL)
    monkeypatch.setattr(ai_improve, "RequestsOpenRouterTransport", _FailingTransport)

    resp = app.handler(_event())

    assert resp["statusCode"] == 502
    assert json.loads(resp["body"])["code"] == "errors.api.aiUnavailable"
