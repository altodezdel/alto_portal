import threading
import time
from collections import deque
from functools import wraps
from urllib.parse import urlparse

from flask import abort, redirect, request, url_for
from flask_login import current_user

# In-memory sliding-window limiter for failed sign-in attempts.
# Keys are salted hashes of IP + email so no raw addresses are retained.
_LOGIN_ATTEMPTS = {}
_LOGIN_LOCK = threading.Lock()
MAX_FAILED_ATTEMPTS = 8
ATTEMPT_WINDOW_SECONDS = 600
_MAX_TRACKED_KEYS = 5000


def login_attempt_key(ip: str, email: str) -> str:
    import hashlib

    return hashlib.sha256(f"{ip}|{email.lower().strip()}".encode("utf-8")).hexdigest()


def login_rate_limited(key: str) -> bool:
    now = time.monotonic()
    with _LOGIN_LOCK:
        entries = deque(t for t in _LOGIN_ATTEMPTS.get(key, ()) if now - t < ATTEMPT_WINDOW_SECONDS)
        _LOGIN_ATTEMPTS[key] = entries
        if len(entries) >= MAX_FAILED_ATTEMPTS:
            return True
        return False


def record_failed_login(key: str) -> None:
    now = time.monotonic()
    with _LOGIN_LOCK:
        entries = deque(t for t in _LOGIN_ATTEMPTS.get(key, ()) if now - t < ATTEMPT_WINDOW_SECONDS)
        entries.append(now)
        _LOGIN_ATTEMPTS[key] = entries
        if len(_LOGIN_ATTEMPTS) > _MAX_TRACKED_KEYS:
            for old_key in list(_LOGIN_ATTEMPTS):
                if not _LOGIN_ATTEMPTS[old_key] or now - _LOGIN_ATTEMPTS[old_key][-1] >= ATTEMPT_WINDOW_SECONDS:
                    _LOGIN_ATTEMPTS.pop(old_key, None)
            while len(_LOGIN_ATTEMPTS) > _MAX_TRACKED_KEYS:
                _LOGIN_ATTEMPTS.pop(next(iter(_LOGIN_ATTEMPTS)))


def clear_login_attempts(key: str) -> None:
    with _LOGIN_LOCK:
        _LOGIN_ATTEMPTS.pop(key, None)


def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login", next=request.full_path))
            if not current_user.is_active:
                abort(403)
            if current_user.role not in roles:
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def safe_next_url(target: str | None) -> str | None:
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.netloc == "" and parsed.scheme == "" and target.startswith("/"):
        return target
    return None
