"""AES-GCM encryption for tenant provider keys (docs/12 §12.2).

SECRET_ENCRYPTION_KEY is the app-level KMS stand-in: 32 urlsafe-base64 bytes.
Rotation = decrypt-all/re-encrypt migration (runbook item, Phase 13).
"""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_LEN = 12


def _key() -> bytes:
    raw = os.environ.get("SECRET_ENCRYPTION_KEY", "")
    if not raw:
        raise RuntimeError("SECRET_ENCRYPTION_KEY is required for provider-key storage")
    key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    if len(key) != 32:
        raise RuntimeError("SECRET_ENCRYPTION_KEY must decode to 32 bytes")
    return key


def encrypt_secret(plaintext: str) -> bytes:
    nonce = os.urandom(NONCE_LEN)
    return nonce + AESGCM(_key()).encrypt(nonce, plaintext.encode(), None)


def decrypt_secret(blob: bytes) -> str:
    nonce, ciphertext = blob[:NONCE_LEN], blob[NONCE_LEN:]
    return AESGCM(_key()).decrypt(nonce, ciphertext, None).decode()
