import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id. OWASP minimum: m=19 MiB, t=2, p=1.
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_COMMON = {"password1234", "123456789012", "qwertyuiop12", "letmein12345", "administrator1"}
_dummy = None


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(hashed: str, pw: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def dummy_verify(pw: str) -> None:
    """Constant-work stand-in so unknown users cost the same time as known ones."""
    global _dummy
    if _dummy is None:
        _dummy = hash_password("dummy-password-for-timing")
    verify_password(_dummy, pw)


def password_problems(pw: str, email: str | None = None, policy: dict | None = None) -> list[str]:
    policy = policy or {}
    min_len = policy.get("password_min_length", 12)
    out = []
    if len(pw) < min_len:
        out.append(f"Use at least {min_len} characters.")
    if len(pw) > 200:
        out.append("Use at most 200 characters.")
    if policy.get("password_require_mixed", True) and not (any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)):
        out.append("Mix upper-case, lower-case letters and digits.")
    if pw.lower() in _COMMON:
        out.append("This password is too common.")
    if email:
        local = email.split("@")[0].lower()
        if len(local) >= 4 and local in pw.lower():
            out.append("Do not include your email name in the password.")
    return out


def strong_password() -> str:
    """Random strong password for generated admin accounts (shown once, never stored in plain text)."""
    return "Aa1-" + secrets.token_urlsafe(12)
