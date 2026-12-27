"""Failure lab: prove "never books twice" live, on demo parcels only.

It makes a few fresh parcels in the TMS sandbox (our own key, labelled demo),
then books each one while we break the connection on purpose:
- some write replies are LOST after the TMS has already saved the booking,
- some calls fail with a 500 before they reach the TMS,
- the same customer "yes" arrives three times at once.
At the end it reads every parcel's history back from the real TMS and counts
the bookings. The answer should be exactly one per parcel.
"""
import random
import threading
from datetime import datetime, timedelta, timezone

from app import dates, outbox
from app.tms import TMS, urllib_transport

_running = threading.Lock()
LAST = {"state": "never run"}


def chaos(lose=0.3, fail=0.1, seed=None):
    """A transport that breaks on purpose. Only writes (POST to a shipment) are touched."""
    rng = random.Random(seed)
    counts = {"lost_after_saved": 0, "failed_before_sending": 0}

    def transport(method, url, headers, body, timeout):
        is_write = method == "POST" and "/v1/shipments/" in url
        if is_write and rng.random() < fail:
            counts["failed_before_sending"] += 1
            return 500, {}, {"error": {"code": "LAB_500"}}
        reply = urllib_transport(method, url, headers, body, timeout)
        if is_write and reply[0] and 200 <= reply[0] < 300 and rng.random() < lose:
            counts["lost_after_saved"] += 1
            return None, {}, None                    # the TMS saved it, but we never hear back
        return reply
    return transport, counts


def next_valid_day():
    day = dates.now_ist().date() + timedelta(days=1)
    return day + timedelta(days=1) if day.weekday() == 6 else day


def run(store, base_url, key, parcels=6, copies=3):
    """Run once (one at a time). Results go in LAST, which the console reads."""
    if not _running.acquire(blocking=False):
        return False
    try:
        LAST.clear()
        LAST.update(state="running", started=datetime.now(timezone.utc).isoformat(), parcels=parcels, copies=copies)
        transport, counts = chaos()
        _run(store, TMS(base_url, key), TMS(base_url, key, transport=transport), counts, parcels, copies)
        return True
    except Exception as e:                          # show it in the console, never crash the app
        LAST.update(state="failed", error=f"{type(e).__name__}: {e}")
        return True
    finally:
        _running.release()


def _run(store, plain, broken, counts, parcels, copies):
    """plain talks to the TMS normally; broken loses and fails on purpose."""
    awbs = []
    for _ in range(parcels):
        made = plain._call("POST", "/v1/sandbox/ndr", {"reason_code": "CUSTOMER_NOT_REACHABLE",
                                                      "language": "en", "customer_name": "Lab Demo"})
        if made.ok:
            awbs.append(made.body["awb"])
    if not awbs:
        # Never show a pass for a test that didn't happen.
        LAST.update(state="failed", finished=datetime.now(timezone.utc).isoformat(), tested=0, **counts,
                    error="The TMS sandbox gave us no test parcels, so nothing was tested. The side-by-side run "
                          "below works without it.")
        return
    day = next_valid_day().isoformat()

    def confirm(awb):
        outbox.write(store, broken, awb, "reattempt", {"date": day, "slot": "evening", "note": "failure lab"})

    threads = [threading.Thread(target=confirm, args=(a,)) for a in awbs for _ in range(copies)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for _ in range(3):                         # what the every-minute job does, a few minutes in a row
        outbox.flush(store, plain)
        if not store.rows("SELECT 1 FROM outbox WHERE status='pending' AND awb IN (%s)" % ",".join("?" * len(awbs)), tuple(awbs)):
            break
    per_parcel, unread = {}, []
    for awb in awbs:
        reply = plain.shipment(awb)
        if not reply.ok or not isinstance(reply.body, dict):
            unread.append(awb)                  # couldn't read its history: counted neither way, never as "0"
            continue
        per_parcel[awb] = sum(1 for e in reply.body.get("timeline", []) if e["event"] == "REATTEMPT_SCHEDULED")
    writes = store.rows("SELECT COUNT(*) n FROM outbox WHERE awb IN (%s)" % ",".join("?" * len(awbs)),
                        tuple(awbs))[0]["n"] if awbs else 0
    LAST.update(state="done" if per_parcel else "failed", finished=datetime.now(timezone.utc).isoformat(),
                bookings=per_parcel, unread=unread, tested=len(per_parcel), asked_for=parcels,
                error=None if per_parcel else "Couldn't read any parcel's history back from the TMS, so nothing "
                                              "can be counted. Try again in a minute.",
                double_bookings=sum(1 for n in per_parcel.values() if n > 1),
                not_booked=sum(1 for n in per_parcel.values() if n == 0),
                customer_yes_messages=len(awbs) * copies, saved_writes=writes, **counts)
