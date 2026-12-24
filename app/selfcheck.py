"""Checks you run on the server, inside the app container (demo parcels only).

    python -m app.selfcheck restart-prepare   # leave two writes unfinished, then the app is restarted
    python -m app.selfcheck restart-verify    # after the restart: exactly one booking each?
    python -m app.selfcheck gemini            # send one masked message to Gemini

deploy/restart-test.sh and deploy/check-gemini.sh run these for you.
They print no key, password, phone number or address.
"""
import json
import sys
import time
import uuid
from pathlib import Path

from app import ai, config, lab, outbox
from app.db import Store
from app.tms import TMS

STATE = Path(config.DB_PATH).parent / "restart-check.json"


def _parcel(tms):
    made = tms._call("POST", "/v1/sandbox/ndr", {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en",
                                                 "customer_name": "Restart Check"})
    if not made.ok:
        sys.exit(f"could not make a sandbox parcel (status {made.status})")
    return made.body["awb"]


def restart_prepare():
    """Two ways a restart can cut a write in half:
    A. saved, but the process dies before sending it;
    B. sent and saved by the TMS, but the reply is lost and the process dies.
    Both rows stay 'pending' in the database, with their keys."""
    store, tms = Store(config.DB_PATH), TMS(config.TMS_BASE_URL, config.TMS_API_KEY)
    day = lab.next_valid_day().isoformat()
    a, b = _parcel(tms), _parcel(tms)
    body = {"date": day, "slot": "evening", "note": "restart check"}

    # A: save exactly as outbox.write does, then stop before sending.
    key_a = f"ndr-{uuid.uuid4().hex}"
    store.run("INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, attempts, created_at, updated_at)"
              " VALUES(?,?,?,?,?,'pending',0,?,?)",
              (tms.tenant, a, "reattempt", outbox._body(body), key_a, outbox._now(), outbox._now()))

    # B: send for real, but throw the reply away, as if the process died mid-call.
    transport, _ = lab.chaos(lose=1.0, fail=0.0)
    lossy = TMS(config.TMS_BASE_URL, config.TMS_API_KEY, transport=transport, max_tries=1)
    lossy_applied = outbox._applied
    outbox._applied = lambda *args: None          # don't read the shipment: leave the row pending
    try:
        result = outbox.write(store, lossy, b, "reattempt", body)
    finally:
        outbox._applied = lossy_applied
    STATE.write_text(json.dumps({"a": a, "b": b}))
    print(f"A {a}: saved, not sent. B {b}: sent, reply lost ({result.result}). Now restart the app.")


def restart_verify():
    store, tms = Store(config.DB_PATH), TMS(config.TMS_BASE_URL, config.TMS_API_KEY)
    parcels = json.loads(STATE.read_text())
    ok = True
    for name, awb in parcels.items():
        for _ in range(12):                       # the start-up job may still be finishing
            row = store.rows("SELECT status, attempts FROM outbox WHERE awb=? ORDER BY id DESC LIMIT 1", (awb,))[0]
            if row["status"] != "pending":
                break
            time.sleep(5)
        ship = tms.shipment(awb).body or {}
        bookings = sum(1 for e in ship.get("timeline", []) if e["event"] == "REATTEMPT_SCHEDULED")
        good = bookings == 1 and row["status"] == "done"
        ok &= good
        print(f"{'OK  ' if good else 'FAIL'} {name} {awb}: {bookings} booking(s) in the TMS, our row is {row['status']}")
    print("PASS: one booking each after the restart" if ok else "FAIL: see above")
    sys.exit(0 if ok else 1)


def gemini():
    if not config.GEMINI_API_KEY:
        sys.exit("No GEMINI_API_KEY in .env, so the AI fallback is off (the rules still work).")
    text = "Ravi here, my number is 0123456789, bhai yeh parcel ka kya scene hai"
    masked = ai.mask(text, "Ravi")
    print(f"model:          {config.GEMINI_MODEL}")
    print(f"customer wrote: (a test line with a name and a phone number)")
    print(f"sent to Gemini: {masked}")
    started = time.monotonic()
    raw, tokens = ai._gemini(ai.PROMPT + masked)
    word = raw.strip().lower().strip(".`'\" \n")
    print(f"Gemini said:    {word!r} in {time.monotonic() - started:.1f} s, tokens in/out {tokens}")
    print("PASS: a label from the fixed list" if word in ai.LABELS else "Answered, but not with a label from the list")


if __name__ == "__main__":
    {"restart-prepare": restart_prepare, "restart-verify": restart_verify, "gemini": gemini}[sys.argv[1]]()
