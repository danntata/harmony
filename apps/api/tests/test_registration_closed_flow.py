"""Single-operator: registration is a first-run door, not a signup form.

It stays open while nobody has claimed the deployment — a fresh stack must
still be able to onboard its first operator from the browser, which is what
bug #20 exists for — and closes once an account exists. A system that can place
trades should not present an unauthenticated way to create accounts.

A dev stack sets HARMONY_OPEN_REGISTRATION=1 because the suite and
`make skeleton-check` register real users. That is exactly the state in which
the closure cannot be observed, so this skips loudly rather than passing
without testing anything.
"""

import json
import os
import subprocess
import urllib.error
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


def _post(path: str, body: dict):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _registration_is_open() -> bool:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "api",
         "printenv", "HARMONY_OPEN_REGISTRATION"],
        capture_output=True, text=True,
    )
    return out.stdout.strip() == "1"


def test_registration_is_closed_once_an_account_exists():
    if _registration_is_open():
        pytest.skip(
            "HARMONY_OPEN_REGISTRATION=1 on this stack — the dev default, because "
            "the suite registers real users. Unset it to exercise the closure "
            "(`make healthcheck` warns whenever it is set)."
        )
    code, body = _post("/v1/auth/register", {
        "email": f"intruder-{uuid.uuid4().hex[:8]}@harmonycapital.dev",
        "password": "pw12345678",
    })
    assert code == 403, f"registration should be closed, got {code}: {body}"
    assert "registration is closed" in str(body).lower()


def test_login_still_works_when_registration_is_closed():
    """Closing the door must not lock out the operator who already has a key."""
    code, body = _post("/v1/auth/login", {
        "email": "admin@harmonycapital.dev", "password": "harmony-admin-1",
    })
    assert code == 200, f"the seeded operator must still be able to log in: {body}"
    assert body["access_token"]
