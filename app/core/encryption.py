"""Symmetric encryption utilities for storing sensitive tokens at rest.

Uses Fernet (AES-128-CBC with HMAC-SHA256) keyed from the application
SECRET_KEY.  The encryption key is derived deterministically so that all
workers sharing the same SECRET_KEY can encrypt/decrypt without an extra
config value.
"""

import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)


def _derive_fernet_key(secret: str) -> bytes:
    """Derive a URL-safe base64-encoded 32-byte Fernet key from the app secret."""
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    from app.core.config import settings

    return Fernet(_derive_fernet_key(settings.SECRET_KEY))


def encrypt_token(plaintext: str) -> str:
    """Encrypt a plaintext token and return a URL-safe string."""
    return get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str) -> str:
    """Decrypt a token encrypted with encrypt_token.

    Returns empty string if decryption fails (e.g. key rotation).
    """
    try:
        return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, Exception) as exc:
        logger.warning("Failed to decrypt token: %s", type(exc).__name__)
        return ""
