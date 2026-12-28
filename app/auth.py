"""Passwords, login sessions and login throttling."""

import hashlib
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import LoginSession, User

SESSION_LIFETIME = timedelta(days=30)
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 1024

_hasher = PasswordHasher()
# Checked for unknown usernames, so they take as long as wrong passwords.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def normalize_username(username: str) -> str:
    return username.strip().lower()


def set_password(db: Session, username: str, password: str) -> bool:
    """Create the user or change their password. Returns True if created."""
    username = normalize_username(username)
    if not username:
        raise ValueError("The username must not be empty.")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"The password must have {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )
    user = db.scalar(select(User).where(User.username == username))
    created = user is None
    if user is None:
        db.add(User(username=username, password_hash=_hasher.hash(password)))
    else:
        user.password_hash = _hasher.hash(password)
        # A new password logs out every device.
        db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.commit()
    return created


def authenticate(db: Session, username: str, password: str) -> User | None:
    if len(password) > MAX_PASSWORD_LENGTH or "\0" in username:
        return None
    user = db.scalar(select(User).where(User.username == normalize_username(username)))
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return None
    return user


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    now = datetime.now(UTC)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=_hash_token(token),
            user_id=user.id,
            expires_at=now + SESSION_LIFETIME,
        )
    )
    db.commit()
    return token


def get_session_user(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(
            LoginSession.token_hash == _hash_token(token),
            LoginSession.expires_at > datetime.now(UTC),
        )
    )


def delete_session(db: Session, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == _hash_token(token)))
    db.commit()


class LoginThrottle:
    """Limits login attempts per client address. Kept in memory."""

    def __init__(self, limit: int = 10, window: float = 300) -> None:
        self.limit = limit
        self.window = window
        self._attempts: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client: str) -> bool:
        """Record an attempt; False if the client has used up its attempts."""
        cutoff = time.monotonic() - self.window
        with self._lock:
            self._attempts = {
                key: recent
                for key, times in self._attempts.items()
                if (recent := [t for t in times if t > cutoff])
            }
            attempts = self._attempts.setdefault(client, [])
            if len(attempts) >= self.limit:
                return False
            attempts.append(time.monotonic())
            return True

    def reset(self, client: str) -> None:
        with self._lock:
            self._attempts.pop(client, None)
