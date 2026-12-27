"""Sample desk: made-up customers, so the console is never an empty screen.

Every sample chat is played through the REAL agent and outbox, but against a
made-up TMS that lives in memory here. Nothing reaches the real TMS, no
customer exists, and nobody is messaged. The rows are marked source "sample"
(a tab of their own, never counted as live), have no customer link, and the
console refuses to act on them.
"""
import re
import threading
from datetime import datetime

from app import agent, dates, intake
from app.tms import TMS, RateLimiter

KEY = "sample-desk"            # not a TMS key; only names the sample rows
SOURCE = "sample"

# (awb, reason, language, brand, cod, first name, city, what the customer types)
SAMPLES = [
    ("SAMPLE001", "CUSTOMER_NOT_REACHABLE", "hi", "Wakefit", 1499, "Asha", "Lucknow", ["कल शाम को आइए", "हाँ"]),
    ("SAMPLE002", "COD_NOT_READY", "hinglish", "Plum", 849, "Imran", "Mumbai", ["Online pay karunga", "haan"]),
    ("SAMPLE003", "ADDRESS_ISSUE", "ta", "Mamaearth", 599, "Kavitha", "Chennai",
     ["கதவு எண் 12, அண்ணா தெரு, கோவில் அருகில், பின்கோடு 600017", "ஆம்"]),
    ("SAMPLE004", "CUSTOMER_REFUSED", "en", "boAt", 1999, "Rohan", "Bengaluru",
     ["I never refused it, nobody came to my door", "tomorrow evening please", "yes"]),
    ("SAMPLE005", "CUSTOMER_NOT_REACHABLE", "en", "Snitch", 1299, "Neha", "Jaipur",
     ["The last parcel came damaged, I want to talk to someone first"]),
    ("SAMPLE006", "CUSTOMER_REFUSED", "hinglish", "Bewakoof", 549, "Arjun", "Delhi", ["mujhe nahi chahiye, return kar do", "haan"]),
    ("SAMPLE007", "FUTURE_DELIVERY_REQUESTED", "en", "The Souled Store", 999, "Meera", "Pune", ["STOP"]),
    ("SAMPLE008", "CUSTOMER_NOT_REACHABLE", "hi", "Sugar Cosmetics", 699, "Vikram", "Patna", ["परसों दोपहर"]),
    # Second failures: contacted first, marked "Failed twice". One asks for the rider to call first; one is
    # not understood, picks 2 from the numbered menu, and fixes the address.
    ("SAMPLE009", "CUSTOMER_NOT_REACHABLE", "ta", "Nykaa", 1799, "Lakshmi", "Coimbatore",
     ["நாளை மாலை, வருவதற்கு முன் கால் பண்ணுங்க", "ஆம்"], 2),
    ("SAMPLE010", "ADDRESS_ISSUE", "hinglish", "Lenskart", 2499, "Faizan", "Hyderabad",
     ["bhai kya scene hai samjha nahi", "2", "Flat 4B, Lotus Residency, Banjara Hills", "near Apollo hospital",
      "500034", "haan"], 2),
]


class MadeUpTMS:
    """Just enough of the TMS for the agent: pincodes, shipments and writes."""

    def __init__(self):
        self.ships, self.keys = {}, {}
        self.applied = {}            # key -> how many times a write with that key changed the shipment
        self._lock = threading.RLock()

    def __call__(self, method, url, headers, body, timeout):
        if m := re.search(r"/v1/pincodes/(\d+)$", url):
            ok = len(m.group(1)) == 6
            return 200, {}, {"pincode": m.group(1), "valid": ok, "serviceable": ok}
        m = re.search(r"/v1/shipments/(\w+)(?:/([\w-]+))?$", url)
        if not m:
            return 404, {}, {"error": {"code": "NOT_FOUND"}}
        ship = self.ships.setdefault(m.group(1), {"awb": m.group(1), "status": "NDR", "next_attempt": None,
                                                  "payment_mode": "COD", "payment_link": None, "opted_out": False,
                                                  "address": {"line1": "***", "pincode": None}})
        if method == "GET":
            return 200, {}, dict(ship)
        with self._lock:                 # one key at a time, like a real server: two at once book once
            return self._write(m, method, headers, body, ship)

    def _write(self, m, method, headers, body, ship):
        key = headers.get("Idempotency-Key")
        if key in self.keys:
            return 200, {"idempotent-replay": "true"}, self.keys[key]      # same key: the first answer again
        action = m.group(2)
        self.applied[key] = self.applied.get(key, 0) + 1
        if action == "reattempt":
            ship.update(status="REATTEMPT_SCHEDULED", next_attempt={"date": body["date"], "slot": body["slot"]},
                        rider_note=body.get("note"))
        elif action == "address":
            ship["address"] = {"line1": "***", "landmark": "***", "city": body.get("city"), "pincode": body["pincode"]}
        elif action == "payment-mode":
            ship.update(payment_mode="PREPAID_PENDING", payment_link=f"https://pay.sample.invalid/{ship['awb']}")
        elif action == "rto":
            ship["status"] = "RTO_CONFIRMED"
        elif action == "opt-out":
            ship["opted_out"] = True
        self.keys[key] = dict(ship)
        return 200, {}, dict(ship)


def _clear(store, tenant):
    for table in ("messages",):
        store.change(f"DELETE FROM {table} WHERE conversation_id IN (SELECT id FROM conversations WHERE tenant=?)", (tenant,))
    for table in ("outbox", "events", "attempt_flags", "opt_outs", "conversations", "ndrs"):
        store.change(f"DELETE FROM {table} WHERE tenant=?", (tenant,))


def refresh(store):
    """Play the samples again each day (IST), so their dates are never old. Called every minute; only sample rows."""
    first = store.rows("SELECT MIN(first_seen) t FROM ndrs WHERE source=?", (SOURCE,))[0]["t"]
    if first and datetime.fromisoformat(first).astimezone(dates.IST).date() >= dates.now_ist().date():
        return False
    _clear(store, _tms().tenant)
    return ensure(store)


def _tms():
    return TMS("https://sample.invalid", KEY, transport=MadeUpTMS(), sleep=lambda s: None,
               limiter=RateLimiter(limit=10_000, sleep=lambda s: None))


def ensure(store):
    """Make the sample desk once, and add any sample a newer version brings. Safe to call at every start."""
    have = {r["awb"] for r in store.rows("SELECT awb FROM ndrs WHERE source=?", (SOURCE,))}
    missing = [s for s in SAMPLES if s[0] not in have]
    if not missing:
        return False
    tms = _tms()
    for awb, reason, lang, brand, cod, name, city, said, *more in missing:
        attempt = more[0] if more else 1
        ndr = {"ndr_id": "N" + awb, "awb": awb, "brand": brand, "reason_code": reason, "attempt_no": attempt,
               "attempted_at": "2026-12-24T07:30:00Z", "payment_mode": "COD", "cod_amount": cod,
               "customer": {"name": f"{name} (sample)", "preferred_language": lang}, "address": {"city": city}}
        intake.record(store, tms.tenant, ndr, SOURCE)
        conv_id, _ = agent.start(store, tms, ndr, channel=SOURCE)
        store.change("UPDATE conversations SET chat_token=NULL, first_name=? WHERE id=?", (name, conv_id))
        store.change("UPDATE ndrs SET conversation_id=? WHERE tenant=? AND ndr_id=?", (conv_id, tms.tenant, ndr["ndr_id"]))
        for text in said:
            agent.handle(store, tms, conv_id, text)
    return True
