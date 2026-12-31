"""Password hashing, session tokens and sign-in throttling."""

import hashlib
import secrets
import time
from collections import defaultdict
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
# Verified against when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Only this digest is stored, so a database leak doesn't expose live sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


class LoginThrottle:
    """Blocks a key after repeated failures. In-process: use a shared store with >1 worker."""

    def __init__(self, limit: int = 5, window_seconds: int = 900):
        self.limit, self.window = limit, window_seconds
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def blocked(self, key: str) -> bool:
        with self._lock:
            cutoff = time.monotonic() - self.window
            recent = [t for t in self._failures.get(key, []) if t > cutoff]
            if recent:
                self._failures[key] = recent
            else:
                self._failures.pop(key, None)
            return len(recent) >= self.limit

    def fail(self, key: str) -> None:
        with self._lock:
            self._failures[key].append(time.monotonic())

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            self._failures.clear() if key is None else self._failures.pop(key, None)


login_throttle = LoginThrottle()
