"""Console login: one password (ADMIN_PASSWORD), then a signed cookie.

The cookie holds only an expiry time and a signature, so it can't be faked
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


def _sign(expiry):
    return hmac.new(_secret, str(expiry).encode(), hashlib.sha256).hexdigest()


def make_token(now=None):
    expiry = int((now or time.time()) + HOURS * 3600)
    return f"{expiry}.{_sign(expiry)}"


def valid(token, now=None):
    try:
        expiry, sig = token.split(".")
        return hmac.compare_digest(sig, _sign(int(expiry))) and int(expiry) > (now or time.time())
    except (AttributeError, ValueError):
        return False


def password_ok(password, ip):
    """True if right. Five wrong tries from one address in 10 minutes locks it
    out for the rest of those 10 minutes, so the password can't be guessed fast."""
    now = time.time()
    with _failures_lock:
        recent = [t for t in _failures.get(ip, []) if now - t < 600]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many wrong passwords. Try again in 10 minutes.")
        ok = bool(config.ADMIN_PASSWORD) and hmac.compare_digest(
            (password or "").encode(), config.ADMIN_PASSWORD.encode())
        if not ok:
            _failures[ip] = recent + [now]
        return ok


def require_login(request: Request):
    """Use as a dependency on every console route."""
    if not valid(request.cookies.get(COOKIE)):
        raise HTTPException(401, "Please log in")
