"""Home page "try it" chat: anyone can play the customer, with no login.

It runs on the same made-up TMS as the sample desk (app/sample_desk.py), in
memory, so no real parcel changes, and not even a sandbox one. Limits: 3 new
chats an hour per visitor and 100 a day in all; messages are limited per chat
like any chat (20 a minute). Try chats are never counted in the console, and
are deleted after a day.
"""
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from app import agent, intake, sample_desk
from app.tms import TMS, RateLimiter, tenant_of

KEY, SOURCE = "try-desk", "try"
TENANT = tenant_of(KEY)
PER_VISITOR_HOUR, PER_DAY = 3, 100
REASONS = ["CUSTOMER_NOT_REACHABLE", "COD_NOT_READY", "ADDRESS_ISSUE", "CUSTOMER_REFUSED", "FUTURE_DELIVERY_REQUESTED"]
LANGS = ["en", "hinglish", "hi", "ta"]

_made_up = sample_desk.MadeUpTMS()
_lock, _by_visitor, _all = threading.Lock(), {}, []


def client():
    return TMS("https://try.invalid", KEY, transport=_made_up, sleep=lambda s: None,
               limiter=RateLimiter(limit=10_000, sleep=lambda s: None))


def allowed(visitor, now=None):
    """True and counted, or False when this visitor or the whole site has had enough today."""
    now = now or time.time()
    with _lock:
        _all[:] = [t for t in _all if now - t < 86400]
        mine = [t for t in _by_visitor.get(visitor, []) if now - t < 3600]
        if len(mine) >= PER_VISITOR_HOUR or len(_all) >= PER_DAY:
            return False
        _by_visitor[visitor] = mine + [now]
        _all.append(now)
        return True


def create(store, reason, lang):
    clean_old(store)
    tms = client()
    awb = "TRY" + secrets.token_hex(4).upper()
    ndr = {"ndr_id": "N" + awb, "awb": awb, "brand": "Demo Store", "reason_code": reason, "attempt_no": 1,
           "attempted_at": datetime.now(timezone.utc).isoformat(), "payment_mode": "COD", "cod_amount": 799,
           "customer": {"name": "Guest", "preferred_language": lang}, "address": {"city": "Mumbai"}}
    intake.record(store, tms.tenant, ndr, SOURCE)
    conv_id, _ = agent.start(store, tms, ndr, channel=SOURCE)
    store.change("UPDATE ndrs SET conversation_id=? WHERE tenant=? AND ndr_id=?", (conv_id, tms.tenant, ndr["ndr_id"]))
    return agent.load(store, conv_id)["chat_token"]


def clean_old(store, now=None):
    """Delete try chats older than a day, with everything that belongs to them."""
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=1)).isoformat()
    old = store.rows("SELECT id, awb FROM conversations WHERE tenant=? AND created_at < ?", (TENANT, cutoff))
    for c in old:
        store.change("DELETE FROM messages WHERE conversation_id=?", (c["id"],))
        for table in ("outbox", "events", "attempt_flags", "ndrs"):
            store.change(f"DELETE FROM {table} WHERE tenant=? AND awb=?", (TENANT, c["awb"]))
        store.change("DELETE FROM conversations WHERE id=?", (c["id"],))
    return len(old)
