"""Smoke test of tms.py and outbox.py against the REAL sandbox.

It makes a fresh sandbox key, so it only touches its own copy of the data.
    python scripts/smoke_tms.py
Takes about 3 minutes: reading all 40 pages at 29 calls a minute is slow on purpose.
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config, outbox                       # noqa: E402
from app.dates import IST, now_ist                   # noqa: E402
from app.db import Store                             # noqa: E402
from app.tms import TMS, create_tenant               # noqa: E402
from datetime import timedelta                       # noqa: E402


def next_open_day():
    """Tomorrow, or the day after if tomorrow is Sunday."""
    day = now_ist().date() + timedelta(days=1)
    return (day + timedelta(days=1) if day.weekday() == 6 else day).isoformat()


def bookings(tms, awb):
    timeline = tms.shipment(awb).body["timeline"]
    return sum(1 for e in timeline if e["event"] == "REATTEMPT_SCHEDULED")


def main():
    results = {"started": now_ist().isoformat()}
    key = create_tenant(config.TMS_BASE_URL, "ndr-smoke")
    tms = TMS(config.TMS_BASE_URL, key)
    store = Store(os.path.join(tempfile.mkdtemp(), "smoke.db"))

    t0 = time.time()
    ndrs = list(tms.iter_ndrs("open"))
    results["feed"] = {"ndrs": len(ndrs), "unique": len({n["ndr_id"] for n in ndrs}),
                       "seconds": round(time.time() - t0)}
    print("feed:", results["feed"])

    a, b, c, d, e = [n["awb"] for n in ndrs[:5]]
    day = next_open_day()

    first = outbox.write(store, tms, a, "reattempt", {"date": day, "slot": "morning"})
    again = outbox.write(store, tms, a, "reattempt", {"date": day, "slot": "morning"})
    change = outbox.write(store, tms, a, "reattempt", {"date": day, "slot": "evening"})
    flushed = outbox.flush(store, tms)
    results["reattempt"] = {"first": first.result, "same_again": again.result,
                            "other_slot": change.result, "flush": [o.result for o in flushed],
                            "bookings_in_tms": bookings(tms, a)}

    today_morning = outbox.write(store, tms, b, "reattempt",
                                 {"date": now_ist().date().isoformat(), "slot": "morning"})
    results["today_morning"] = {"result": today_morning.result, "code": today_morning.code}

    addr = {"line1": "Flat 1, Smoke Street", "landmark": "Smoke Park", "city": "Delhi"}
    results["address"] = {
        "five_digits": outbox.write(store, tms, c, "address", {**addr, "pincode": "11001"}).code,
        "not_served": outbox.write(store, tms, c, "address", {**addr, "pincode": "999999"}).code,
        "served": outbox.write(store, tms, c, "address", {**addr, "pincode": "110016"}).result,
        # A corrected address, typed in Hindi digits: allowed, new key, sent as 400012.
        "corrected_hindi_digits": outbox.write(store, tms, c, "address",
                                               {**addr, "pincode": "४०००१२"}).result,
        "pincode_now_in_tms": (tms.shipment(c).body.get("address") or {}).get("pincode"),
    }
    rto = outbox.write(store, tms, d, "rto", {"reason": "smoke test: not ordered"})
    after = outbox.write(store, tms, d, "reattempt", {"date": day, "slot": "morning"})
    results["rto_then_reattempt"] = {"rto": rto.result, "reattempt": after.result, "code": after.code,
                                     "bookings_in_tms": bookings(tms, d)}
    stop = outbox.write(store, tms, e, "opt_out", {})
    pay = outbox.write(store, tms, e, "prepaid", {"mode": "prepaid"})
    results["opt_out_then_prepaid"] = {"opt_out": stop.result, "prepaid": pay.result}

    rows = store.rows("SELECT action, status, error, attempts FROM outbox ORDER BY id")
    results["outbox_rows"] = rows
    results["finished"] = now_ist().isoformat()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
