"""Logout-hygiene endpoint — spec `Common/cognito-token-hardening` task 4.2 (R6.2).

`POST /api/auth/clear-site-data` emits the OWASP `Clear-Site-Data` header on logout
so the browser purges client-side storage for the origin. It is public by necessity
(it runs as the session ends, so no JWT is present) and guarded by a required custom
header so a cross-site form POST cannot trigger a drive-by logout.
"""


def test_requires_custom_header(client):
    """Without the guard header the endpoint refuses (400)."""
    resp = client.post("/api/auth/clear-site-data")
    assert resp.status_code == 400


def test_emits_clear_site_data_header(client):
    """With the guard header it answers 204 + the `Clear-Site-Data` header."""
    resp = client.post("/api/auth/clear-site-data", headers={"X-Clear-Site-Data": "1"})
    assert resp.status_code == 204
    assert resp.headers.get("Clear-Site-Data") == '"cache", "cookies", "storage"'


def test_options_preflight_is_allowed(client):
    """The CORS preflight is answered without auth."""
    resp = client.options("/api/auth/clear-site-data")
    assert resp.status_code == 204
