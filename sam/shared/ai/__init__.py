"""SAM-plane half of the shared AI building block (Phase A).

- ``registry``  — loads the byte-identical manifest copy (``ai_models.json``) and
  validates it at import time;
- ``adapter``   — the one entry point for SAM OpenRouter calls (``AIAdapter.complete``);
- ``sanitizer`` — the minimal text sanitiser port (same rules as Flask's).

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R1, R2, design §5/§6).
"""
