"""Four follow-up questions for the real sandbox, from the step 2 review.

a) After a 422, does the same key replay the error, even with a corrected body?
b) Prepaid, then re-attempt: is the order still prepaid?
c) Re-attempt, then address change: does the booking survive?
d) Re-attempt, then opt-out: does the booking survive?

Makes its own sandbox key, so it only touches its own copy of the data.
    python scripts/probe_followups.py
"""
import json
import os
import sys
import uuid
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config                       # noqa: E402
from app.dates import now_ist                # noqa: E402
from app.tms import TMS, create_tenant       # noqa: E402


def key():
    return f"probe-{uuid.uuid4().hex}"


def short(reply):
    """Only the fields that answer the questions: no names, phones or addresses."""
    b = reply.body if isinstance(reply.body, dict) else {}
    addr = b.get("address") or {}
    return {"status": reply.status, "replay": reply.headers.get("idempotent-replay"),
            "error": reply.error_code, "ship_status": b.get("status"),
            "next_attempt": b.get("next_attempt"), "payment_mode": b.get("payment_mode"),
            "opted_out": b.get("opted_out"), "pincode": addr.get("pincode"),
            "events": [e["event"] for e in b.get("timeline", [])] or None}


def main():
    tms = TMS(config.TMS_BASE_URL, create_tenant(config.TMS_BASE_URL, "ndr-followups"))
    awbs = [n["awb"] for _, n in zip(range(6), tms.iter_ndrs())]
    a, b, c, d = awbs[:4]
    day = now_ist().date() + timedelta(days=1)
    day = (day + timedelta(days=1) if day.weekday() == 6 else day).isoformat()
    good = {"date": day, "slot": "morning"}
    out = {"run_at": now_ist().isoformat()}

    # a) 422, then the same key with a corrected body
    k = key()
    out["a_bad_body"] = short(tms.write(a, "reattempt", {"date": day, "slot": "night"}, k))
    out["a_same_key_fixed_body"] = short(tms.write(a, "reattempt", good, k))
    out["a_new_key_fixed_body"] = short(tms.write(a, "reattempt", good, key()))
    out["a_shipment"] = short(tms.shipment(a))

    # b) prepaid, then re-attempt
    out["b_prepaid"] = short(tms.write(b, "prepaid", {"mode": "prepaid"}, key()))
    out["b_reattempt"] = short(tms.write(b, "reattempt", good, key()))
    out["b_shipment"] = short(tms.shipment(b))

    # c) re-attempt, then address change
    out["c_reattempt"] = short(tms.write(c, "reattempt", good, key()))
    out["c_address"] = short(tms.write(c, "address", {"line1": "Flat 2, Probe Road", "landmark": "Probe Park",
                                                      "city": "Delhi", "pincode": "110016"}, key()))
    out["c_shipment"] = short(tms.shipment(c))

    # d) re-attempt, then opt-out
    out["d_reattempt"] = short(tms.write(d, "reattempt", good, key()))
    out["d_opt_out"] = short(tms.write(d, "opt_out", {}, key()))
    out["d_shipment"] = short(tms.shipment(d))

    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
