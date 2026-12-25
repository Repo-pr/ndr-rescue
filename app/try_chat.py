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

import json

from app import agent, intake, outbox, sample_desk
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


# What a visitor sees beside the chat: the plan, then what the (made-up) courier system got.
# Read only from rows that already exist. Never a key, tenant or address: the key's last 4 characters
# show that every retry uses the same one.
ACTIONS = {"reattempt": "Book a new delivery", "address": "Fix the address", "prepaid": "Switch to online payment",
           "rto": "Return the parcel", "opt-out": "Stop messages"}
STEPS = {"confirm": "waiting_yes", "processing": "saving", "done": "saved", "opted_out": "opted_out", "human": "person"}


def _understood(plan, rows=()):
    if (not plan or not plan.get("action")) and rows:
        last = rows[-1]                                     # after the write the plan is gone: describe the write
        plan = {"action": "opt-out" if last["action"] == "opt_out" else last["action"], **json.loads(last["payload"])}
        plan["wishes"] = []
    if not plan or not plan.get("action"):
        return ""
    words = [ACTIONS.get(plan["action"], plan["action"])]
    if plan.get("date"):
        words.append(plan["date"])
    if plan.get("slot"):
        words.append(plan["slot"])
    if plan.get("wishes"):
        words.append("rider: " + ", ".join(w.replace("_", " ") for w in plan["wishes"]))
    return " · ".join(words)


def panel(store, conv):
    rows = store.rows("SELECT action, payload, idem_key, status FROM outbox WHERE tenant=? AND awb=? ORDER BY id",
                      (TENANT, conv["awb"]))
    ship = _made_up.ships.get(conv["awb"], {})
    step = STEPS.get(conv["state"], "asked")
    if step == "person" and rows and rows[-1]["status"] == "done":
        step = "saved"
    return {
        "step": step,
        "understood": _understood(conv["plan"], rows),
        "writes": [{"action": "opt-out" if r["action"] == "opt_out" else r["action"],
                    "status": r["status"], "key_end": r["idem_key"][-4:],
                    "applied": _made_up.applied.get(r["idem_key"], 0)} for r in rows],
        "courier": {"status": ship.get("status", "NDR"), "next_attempt": ship.get("next_attempt"),
                    "payment_mode": ship.get("payment_mode", "COD"), "opted_out": bool(ship.get("opted_out")),
                    "address_changed": bool((ship.get("address") or {}).get("pincode")),
                    "rider_note": ship.get("rider_note") or ""},
    }


def yes_again(store, conv):
    """Send the last saved write again, the way a lost reply or a double tap would. It must not book twice."""
    rows = store.rows("SELECT action, payload FROM outbox WHERE tenant=? AND awb=? AND status='done' ORDER BY id DESC"
                      " LIMIT 1", (TENANT, conv["awb"]))
    if not rows:
        return "nothing_yet"
    result = outbox.write(store, client(), conv["awb"], rows[0]["action"], json.loads(rows[0]["payload"]))
    return "already_saved" if result.result in ("duplicate", "done") else result.result
