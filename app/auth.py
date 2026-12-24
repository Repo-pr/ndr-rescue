"""Console login: a password, then a signed cookie that holds the role.

Two roles: ops (ADMIN_PASSWORD) can do everything; judge (JUDGE_PASSWORD) can
look at everything and try demo chats, but can't change brand settings or
touch a live customer's chat.

The cookie holds only an expiry time, the role and a signature, so it can't be faked
without SESSION_SECRET, and there is no session table to look after.
"""
import hashlib
import hmac
import secrets
import threading
import time

from fastapi import HTTPException, Request

from app import config

COOKIE = "ndr_session"
HOURS = 12
_secret = (config.SESSION_SECRET or secrets.token_hex(32)).encode()
_failures, _failures_lock = {}, threading.Lock()


ROLES = ("ops", "judge")


def _sign(expiry, role):
    return hmac.new(_secret, f"{expiry}.{role}".encode(), hashlib.sha256).hexdigest()


def make_token(role="ops", now=None):
    expiry = int((now or time.time()) + HOURS * 3600)
    return f"{expiry}.{role}.{_sign(expiry, role)}"


def role_of(token, now=None):
    """'ops' or 'judge' for a good, unexpired cookie; None otherwise.
    The role is inside the signature, so it can't be changed by hand."""
    try:
        expiry, role, sig = token.split(".")
        good = role in ROLES and hmac.compare_digest(sig, _sign(int(expiry), role))
        return role if good and int(expiry) > (now or time.time()) else None
    except (AttributeError, ValueError):
        return None


def valid(token, now=None):
    return role_of(token, now) is not None


def _same(password, expected):
    return bool(expected) and hmac.compare_digest((password or "").encode(), expected.encode())


def login_role(password, ip):
    """'ops' (ADMIN_PASSWORD) or 'judge' (JUDGE_PASSWORD), or None if wrong.
    Five wrong tries from one address in 10 minutes locks that address out
    for the rest of those 10 minutes, so a password can't be guessed fast."""
    now = time.time()
    with _failures_lock:
        recent = [t for t in _failures.get(ip, []) if now - t < 600]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many wrong passwords. Try again in 10 minutes.")
        role = "ops" if _same(password, config.ADMIN_PASSWORD) else \
            "judge" if _same(password, config.JUDGE_PASSWORD) else None
        if role is None:
            _failures[ip] = recent + [now]
        return role


def password_ok(password, ip):
    return login_role(password, ip) is not None


def require_login(request: Request):
    """Use as a dependency on every console route. Puts the role on request.state."""
    role = role_of(request.cookies.get(COOKIE))
    if role is None:
        raise HTTPException(401, "Please log in")
    request.state.role = role


def require_ops(request: Request):
    """For changes only the desk may make, like brand settings."""
    require_login(request)
    if request.state.role != "ops":
        raise HTTPException(403, "The judge login can look and try demo chats, but not change settings")
