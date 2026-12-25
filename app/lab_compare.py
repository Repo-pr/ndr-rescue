"""Failure lab, side by side: a simple retry against our outbox, with the same failures.

Both run on a PRETEND TMS that lives only in memory here, never the real one:
the simple retry double-books on purpose, and we must not do that to a real
parcel, even a test one. The pretend TMS follows the real one's rules that
matter here: a write with a key it has seen is not saved again, and a reply
can be lost after the write was saved.

"The same failures": for each parcel, the 1st, 2nd, 3rd... write that reaches
the pretend TMS gets the same fate on both sides (saved, saved but the reply
is lost, or a 500 before saving), from one fixed list.
"""
import random
import re
from datetime import timedelta

from app import dates, outbox
from app.db import Store
from app.tms import TMS, RateLimiter

SAVED, LOST, FAIL = "saved", "lost", "fail"


class PretendTMS:
    def __init__(self, awbs, fates):
        self.fates = fates                                   # awb -> list of fates, used in order
        self.seen = {a: 0 for a in awbs}                     # writes that reached us, per parcel
        self.ships = {a: {"awb": a, "status": "NDR", "next_attempt": None, "timeline": []} for a in awbs}
        self.keys = {}                                       # Idempotency-Key -> saved reply
        self.lost = self.failed = 0

    def transport(self, method, url, headers, body, timeout):
        m = re.search(r"/v1/shipments/(\w+)(/reattempt)?$", url)
        if not m or m.group(1) not in self.ships:
            return 404, {}, {"error": {"code": "NOT_FOUND"}}
        ship = self.ships[m.group(1)]
        if method == "GET":
            return 200, {}, dict(ship)
        n = self.seen[ship["awb"]]
        self.seen[ship["awb"]] += 1
        fates = self.fates[ship["awb"]]
        fate = fates[n] if n < len(fates) else SAVED
        if fate == FAIL:
            self.failed += 1
            return 500, {}, {"error": {"code": "LAB_500"}}
        key = headers.get("Idempotency-Key")
        if key and key in self.keys:                          # seen this key: not saved again
            reply = self.keys[key]
        else:
            ship.update(status="REATTEMPT_SCHEDULED", next_attempt={"date": body["date"], "slot": body["slot"]})
            ship["timeline"] = ship["timeline"] + [{"event": "REATTEMPT_SCHEDULED"}]
            reply = {k: v for k, v in ship.items() if k != "timeline"}
            if key:
                self.keys[key] = reply
        if fate == LOST:
            self.lost += 1
            return None, {}, None                            # saved, but the reply never arrives
        return 200, {}, reply

    def bookings(self):
        return {a: sum(1 for e in s["timeline"] if e["event"] == "REATTEMPT_SCHEDULED") for a, s in self.ships.items()}


def make_fates(awbs, seed, lose=0.3, fail=0.1, length=12):
    rng = random.Random(seed)
    return {a: [FAIL if (r := rng.random()) < fail else LOST if r < fail + lose else SAVED for _ in range(length)]
            for a in awbs}


def simple_retry(pretend, awb, body, tries=3):
    """What a quick integration does: send, and on no answer or an error, send again.
    No Idempotency-Key, no record of what was sent, no check of the shipment."""
    for _ in range(tries):
        status, _, _ = pretend.transport("POST", f"https://pretend.tms/v1/shipments/{awb}/reattempt",
                                         {"Content-Type": "application/json"}, body, 10)
        if status == 200:
            return


class _Clock:
    """Time that moves only when someone waits, so the lab runs in a blink."""
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)


def run(parcels=6, copies=3, seed=7):
    day = (dates.now_ist().date() + timedelta(days=1))
    day = (day + timedelta(days=1) if day.weekday() == 6 else day).isoformat()     # tomorrow, never a Sunday
    awbs = [f"PRETEND{i:02}" for i in range(1, parcels + 1)]
    fates = make_fates(awbs, seed)
    body = {"date": day, "slot": "evening", "note": "failure lab"}

    naive = PretendTMS(awbs, fates)
    for awb in awbs:
        for _ in range(copies):                              # the same "yes" arrives three times
            simple_retry(naive, awb, body)

    mine = PretendTMS(awbs, fates)
    clock = _Clock()
    tms = TMS("https://pretend.tms", "pretend-lab-key", transport=mine.transport, sleep=clock.sleep,
              limiter=RateLimiter(limit=10_000, clock=clock.now, sleep=clock.sleep), clock=clock.now)
    store = Store(":memory:")                                # nothing here touches the real database
    for awb in awbs:
        for _ in range(copies):
            outbox.write(store, tms, awb, "reattempt", body)
    outbox.flush(store, tms)                                 # what the every-minute job does

    def side(p):
        b = p.bookings()
        return {"bookings": b, "double_bookings": sum(1 for n in b.values() if n > 1),
                "not_booked": sum(1 for n in b.values() if n == 0), "lost_after_saved": p.lost,
                "failed_before_saving": p.failed}
    return {"parcels": parcels, "copies": copies, "simple_retry": side(naive), "ours": side(mine)}
