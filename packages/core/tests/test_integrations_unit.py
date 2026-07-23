"""PS-A: catalog completeness (the audit DoD, executable) + resolver.

The completeness test greps shipped python for credential env reads and
asserts every one appears in the catalog or the bootstrap list — so the
registry cannot silently rot as code evolves.
"""

import asyncio
import base64
import pathlib
import re

from harmony_core.integrations import (
    BOOTSTRAP_SECRETS,
    CATALOG,
    REDIS_PREFIX,
    catalog_by_slug,
    publish,
    resolve,
)

REPO = pathlib.Path(__file__).resolve().parents[3]

_CRED_RE = re.compile(
    r'os\.environ(?:\.get)?\(\s*["\']([A-Z_]+(?:_KEY|_SECRET|_TOKEN|_DSN))["\']'
)


def _shipped_credential_env_reads() -> set[str]:
    found = set()
    for base in ("apps", "packages"):
        for path in (REPO / base).rglob("*.py"):
            if "tests" in path.parts or "node_modules" in path.parts:
                continue
            found |= set(_CRED_RE.findall(path.read_text(errors="ignore")))
    return found


def test_every_credential_read_is_catalogued():
    catalogued = {e["env_var"] for e in CATALOG if e.get("env_var")}
    # VAPID private key rides the vapid card (env_var lists the public half)
    catalogued |= {"VAPID_PRIVATE_KEY"}
    missing = _shipped_credential_env_reads() - catalogued - set(BOOTSTRAP_SECRETS)
    assert not missing, (
        f"credential env reads not in the integrations catalog: {missing} — "
        "add them to harmony_core.integrations.CATALOG (the audit must not rot)"
    )


def test_catalog_entries_are_well_formed():
    slugs = [e["slug"] for e in CATALOG]
    assert len(slugs) == len(set(slugs)), "duplicate slugs"
    for e in CATALOG:
        assert e["required_level"] in ("required", "conditional", "optional"), e["slug"]
        assert e["purpose"] and e["consumers"], f"{e['slug']} lacks purpose/consumers"
        # every entry is either self-serve (signup/generate/pointer) or internal
        assert e.get("signup_url") or e.get("generate") or e.get("pointer") \
            or e["category"] == "Internal auth", f"{e['slug']} has no acquisition path"
        if e["required_level"] == "conditional":
            assert e.get("condition"), f"{e['slug']} conditional without condition"


def test_required_set_is_the_keyless_minimum():
    # exactly what the stub-mode platform needs beyond bootstrap: market data
    # for real charts/evaluation + the internal sidecar token
    required = {e["slug"] for e in CATALOG if e["required_level"] == "required"}
    assert required == {"alpha_vantage", "twelvedata", "vt_api_auth"}


class _FakeRedis:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value):
        self.store[key] = value

    async def delete(self, key):
        self.store.pop(key, None)


def test_resolver_env_fallback_and_registry_precedence(monkeypatch):
    monkeypatch.setenv("SECRET_ENCRYPTION_KEY",
                       base64.urlsafe_b64encode(b"0" * 32).decode())
    monkeypatch.setenv("TWELVEDATA_API_KEY", "env-value")
    from harmony_core.secrets import encrypt_secret

    redis = _FakeRedis()

    async def go():
        # nothing in redis → env fallback
        assert await resolve(redis, "twelvedata") == "env-value"
        # published registry value wins
        await publish(redis, "twelvedata", encrypt_secret("registry-value"))
        assert await resolve(redis, "twelvedata") == "registry-value"
        # ciphertext only in redis — never plaintext
        assert "registry-value" not in str(redis.store[REDIS_PREFIX + "twelvedata"])
        # clear → env fallback resumes
        await publish(redis, "twelvedata", None)
        assert await resolve(redis, "twelvedata") == "env-value"
        # corrupt blob → env fallback, never a crash
        await redis.set(REDIS_PREFIX + "twelvedata", "!!not-b64!!")
        assert await resolve(redis, "twelvedata") == "env-value"

    asyncio.run(go())


def test_data_requirement_matrix():
    from harmony_core.integrations import data_requirement

    # intraday FX/metal → Twelve Data, with an actionable message
    slug, msg = data_requirement("fx", "15m")
    assert slug == "twelvedata" and "Twelve Data" in msg and "Admin" in msg
    assert data_requirement("metal", "4h")[0] == "twelvedata"
    # daily FX still needs Twelve Data (our only FX vendor)
    assert data_requirement("fx", "1d")[0] == "twelvedata"
    # equity/index → Alpha Vantage
    assert data_requirement("equity", "1d")[0] == "alpha_vantage"
    assert data_requirement("index", "1h")[0] == "alpha_vantage"
    # crypto has no keyed vendor → never blocks
    assert data_requirement("crypto", "1h") is None


def test_pointer_entries_have_no_env_var():
    for e in CATALOG:
        if e.get("pointer"):
            assert catalog_by_slug()[e["slug"]].get("env_var") in (None,), \
                f"{e['slug']}: pointer entries are managed elsewhere"
