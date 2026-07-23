"""Compatibility shim: the AES-GCM helpers moved to harmony_core.secrets in
PS-A so the worker can decrypt integration values. Import from there."""

from harmony_core.secrets import NONCE_LEN, decrypt_secret, encrypt_secret

__all__ = ["NONCE_LEN", "decrypt_secret", "encrypt_secret"]
