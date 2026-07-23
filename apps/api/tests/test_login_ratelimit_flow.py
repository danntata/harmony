"""PS-F — login brute-force protection: rapid bad logins lock out with a
429 + Retry-After; a correct login after the lock clears succeeds; the lock is
scoped per (email, ip) so an innocent account is unaffected.
"""

import json
import os
import subprocess
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs API + Redis", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


def _post(path, body):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.headers, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, json.loads(e.read() or b"{}")


def _register(email, pw="correct-horse-1"):
    return _post("/v1/auth/register", {"email": email, "password": pw})


def _flush_login_keys():
    # recovery without a 30s wait: clear the lockout from Redis directly
    subprocess.run(
        ["docker", "compose", "exec", "-T", "redis", "sh", "-c",
         "redis-cli --scan --pattern 'login:*' | xargs -r redis-cli DEL"],
        check=False, capture_output=True,
    )


def test_rapid_bad_logins_lock_out_then_recover():
    email = f"bf-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _register(email, "correct-horse-1")
    _flush_login_keys()  # isolate from any prior test's counters

    saw_429 = False
    retry_after = None
    for _ in range(8):
        code, headers, _ = _post("/v1/auth/login", {"email": email, "password": "wrong-pw-000"})
        if code == 429:
            saw_429 = True
            retry_after = headers.get("Retry-After")
            break
        assert code == 401
    assert saw_429, "rapid bad logins never triggered a 429 lockout"
    assert retry_after and int(retry_after) > 0, "429 lockout missing a Retry-After"

    # locked out: even the CORRECT password is refused (guard runs pre-credential)
    code, _, _ = _post("/v1/auth/login", {"email": email, "password": "correct-horse-1"})
    assert code == 429

    # after the lock clears, the correct password works again
    _flush_login_keys()
    code, _, body = _post("/v1/auth/login", {"email": email, "password": "correct-horse-1"})
    assert code == 200, body
    assert body.get("access_token")


def test_lockout_is_scoped_and_does_not_punish_other_accounts():
    victim = f"bf-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    bystander = f"bf-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _register(victim, "correct-horse-1")
    _register(bystander, "correct-horse-2")
    _flush_login_keys()

    for _ in range(8):
        _post("/v1/auth/login", {"email": victim, "password": "nope-000000"})
    # the bystander (same ip, different email) logs in fine
    code, _, body = _post("/v1/auth/login", {"email": bystander, "password": "correct-horse-2"})
    assert code == 200, body
    _flush_login_keys()
