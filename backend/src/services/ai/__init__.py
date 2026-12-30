"""AI Service — the Flask-plane half of the shared AI building block (Phase A).

``services.ai.manifest`` is the manifest-backed model registry (the single source
of AI model configuration, loaded once at import). The adapter seam and the
sanitiser re-export land in the later Phase-A tasks (T2).

Spec: ``.kiro/specs/Common/Frameworks/ai-service/`` (R1, design §4).
"""
