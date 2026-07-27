"""FIN-A integration: the Fincept stream is reachable ONLY through Harmony's
authenticated proxy — no published ports, admin-only session, cookie-gated
assets."""

import json
import os
import subprocess
import urllib.error
import urllib.request

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("term")

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _req(method, path, token=None, body=None, cookie=None):
    req = urllib.request.Request(
        f"{API}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
            **({"Cookie": cookie} if cookie else {}),
        },
        method=method,
    )
    try:
        with _opener.open(req) as res:
            return res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _register() -> str:
    return TENANT.token()


def test_fincept_publishes_no_ports():
    ports = subprocess.run(
        ["docker", "compose", "port", "fincept", "3000"],
        capture_output=True, text=True,
    )
    out = ports.stdout.strip()
    assert out == "" or out.endswith(":0"), f"fincept must not publish ports: {out}"


def test_stream_requires_session_cookie():
    code, _, _ = _req("GET", "/v1/terminal/")
    assert code == 401
    code, _, _ = _req("GET", "/v1/terminal/", cookie="fincept_session=forged")
    assert code == 401


def test_member_cannot_open_operator_session():
    member = _register()
    code, _, _ = _req("GET", f"/v1/terminal/session?access_token={member}")
    assert code == 403


def test_admin_session_reaches_the_stream():
    admin = TENANT.admin_token
    code, headers, _ = _req("GET", f"/v1/terminal/session?access_token={admin}")
    assert code == 302, "session exchange should redirect into the stream"
    # header names arrive lowercase from uvicorn — match case-insensitively
    set_cookie = next((v for k, v in headers.items()
                       if k.lower() == "set-cookie"), "")
    assert "fincept_session=" in set_cookie and "HttpOnly" in set_cookie
    # Path=/ (not /v1/terminal): the VNC socket path must carry it; cross-site
    # iframe embedding requires SameSite=None; Secure
    assert "Path=/" in set_cookie
    assert "SameSite=none" in set_cookie and "Secure" in set_cookie
    cookie = set_cookie.split(";", 1)[0]

    code, headers, body = _req("GET", "/v1/terminal/", cookie=cookie)
    assert code == 200, f"stream root not proxied: {code}"
    assert b"html" in body[:400].lower(), "expected the KasmVNC web client"
