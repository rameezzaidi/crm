import base64
import hashlib
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def random_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def _key(purpose: str) -> bytes:
    return hashlib.sha256(f"{purpose}:{settings.SECRET_KEY}".encode()).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def encrypt_secret(plain: str, purpose: str = "mfa") -> str:
    """AES-256-GCM. Output: v1.<iv>.<ciphertext+tag> (base64url). Used for MFA secrets at rest."""
    iv = os.urandom(12)
    return "v1." + _b64(iv) + "." + _b64(AESGCM(_key(purpose)).encrypt(iv, plain.encode(), None))


def decrypt_secret(blob: str, purpose: str = "mfa") -> str:
    v, iv, ct = blob.split(".")
    if v != "v1":
        raise ValueError("Unsupported secret format")
    return AESGCM(_key(purpose)).decrypt(_unb64(iv), _unb64(ct), None).decode()
