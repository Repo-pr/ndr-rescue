"""Safe write-back: every TMS write is saved BEFORE it is sent.

The rule that stops double bookings is "one Idempotency-Key per decision":
- make the key once and save it with the write, marked pending;
- send it, and reuse the SAME key on every retry and after a crash;
- never reuse a key for a DIFFERENT decision. The probe showed the TMS would
  silently replay the old answer and ignore the new one.

The AI never calls this. The agent calls it only after the customer says yes
(STOP is the one exception: opt out at once).
"""
import json
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from app import timeline
from app.dates import check_reattempt
from app.tms import RETRYABLE, clean_pincode

ACTIONS = {"reattempt", "address", "prepaid", "rto", "opt_out"}
WRITE_BUDGET = 25.0     # seconds for one whole write: tries, waits and the final check

# A re-attempt and a return cancel each other out, so once one is booked or
# on its way, the other needs a person.
CLASHES = {"reattempt": {"rto"}, "rto": {"reattempt"}}

# After a return, the parcel is going back: nothing else may change it. The
# probe showed the TMS would accept a re-attempt after a return and reopen the
# shipment. Opt-out is still allowed: STOP is about messages, and legal says
# it must always work.
ALLOWED_AFTER_RTO = {"opt_out"}

# Only one decision at a time in this process. WHY: two messages arriving
# together for one shipment must not both pass the checks and book twice.
# RULE: no network call while holding it, or one slow TMS call would make
# every other customer wait.
_decide = threading.Lock()


@dataclass
class Outcome:
    result: str    # done | duplicate | pending | rejected | conflict | invalid | opted_out | needs_human
    code: str | None = None
    response: dict | None = None


def _now():
    return datetime.now(timezone.utc).isoformat()


def _body(payload):
    """The same decision always gives the same text, whatever the key order."""
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def _check(tms, action, payload, deadline):
    """Our own checks, BEFORE the lock (the pincode check calls the TMS).

    Returns (reason, payload): reason is None if the write may go, and the
    payload comes back cleaned (an address pincode in plain 0-9 digits).
    """
    if action == "reattempt":
        return check_reattempt(payload.get("date"), payload.get("slot")), payload
    if action == "address":
        pin = clean_pincode(payload.get("pincode"))
        if pin is None:
            return "BAD_PINCODE", payload
        payload = {**payload, "pincode": pin}
        info = tms.pincode(pin, deadline=deadline)
        if info is None:
            return "PINCODE_UNCHECKED", payload     # never write an address we could not check
        if not info.get("serviceable"):
            return "NOT_SERVICEABLE", payload
    if action == "prepaid" and payload != {"mode": "prepaid"}:
        return "BAD_MODE", payload
    return None, payload


def _choose(rows, action, body):
    """Decide from the saved rows alone (no network). Returns an Outcome to
    give back at once, the saved row to send again, or None for a new row."""
    if any(r["action"] == "opt_out" for r in rows) and action != "opt_out":
        return Outcome("opted_out")                     # STOP means never again
    if any(r["action"] == "rto" for r in rows) and action not in ALLOWED_AFTER_RTO | {"rto"}:
        return Outcome("conflict", "return already saved: the parcel is going back")
    for r in rows:
        if r["action"] in CLASHES.get(action, ()):
            return Outcome("conflict", f"{r['action']} already {r['status']}")
    same = [r for r in rows if r["action"] == action]
    if not same:
        return None
    latest = same[-1]                                   # rows come oldest first
    if action == "reattempt":
        # The same day and slot is the same decision, whatever the rider's note says. Never send
        # a changed body under the old key (the TMS would replay the old reply).
        old = json.loads(latest["payload"])
        if (old.get("date"), old.get("slot")) == (json.loads(body).get("date"), json.loads(body).get("slot")):
            body = latest["payload"]
    if latest["payload"] == body:
        if latest["status"] == "pending":
            return latest                               # same decision: same key again
        if latest["status"] == "needs_human":
            return Outcome("needs_human", latest["error"])
        return Outcome("duplicate", response=json.loads(latest["response"] or "null"))
    if action == "address" and latest["status"] == "done":
        return None                                     # a corrected address: new row, new key
    if action == "address":
        return Outcome("conflict", "the previous address is still being sent")
    return Outcome("conflict", "a different decision is already saved")


def write(store, tms, awb, action, payload):
    """Check, decide, save, then send. Gives up within WRITE_BUDGET seconds."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action}")
    deadline = tms.clock() + WRITE_BUDGET

    # 1. Checks that may call the TMS happen BEFORE the lock.
    reason, payload = _check(tms, action, payload, deadline)
    # The pincode could not be checked because the TMS is not answering: save the
    # write but DON'T send it. flush() checks the pincode first and sends it then.
    hold = reason == "PINCODE_UNCHECKED"
    if reason and not hold:
        return Outcome("invalid", reason)
    body = _body(payload)

    # 2. Under the lock: read the saved rows AGAIN (they may have changed
    #    while we checked), decide, and save. No network call in here.
    with _decide:
        rows = store.rows("SELECT * FROM outbox WHERE tenant=? AND awb=? AND status NOT IN"
                          " ('rejected','superseded') ORDER BY id", (tms.tenant, awb))
        choice = _choose(rows, action, body)
        if isinstance(choice, Outcome):
            return choice
        if choice is None:
            # Save FIRST, then send. If we crash between the two, flush()
            # finds this pending row on restart and sends it with the same key.
            row = {"tenant": tms.tenant, "awb": awb, "action": action, "payload": body,
                   "idem_key": f"ndr-{uuid.uuid4().hex}", "status": "pending", "attempts": 0}
            row["id"] = store.run(
                "INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, attempts, error,"
                " created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (tms.tenant, awb, action, body, row["idem_key"], "pending", 0,
                 "PINCODE_UNCHECKED" if hold else None, _now(), _now()))
            timeline.add(store, tms.tenant, awb, "write_saved", action=action, key=row["idem_key"],
                         why="saved with its key before sending")
        else:
            row = choice

    if hold:
        timeline.add(store, tms.tenant, awb, "write_result", action=action, code="PINCODE_UNCHECKED",
                     why="TMS not answering: pincode not checked yet, so the address waits")
        return Outcome("pending", "PINCODE_UNCHECKED")
    # 3. Send outside the lock.
    return _send(store, tms, row, deadline)


def _send(store, tms, row, deadline=None):
    """Send a saved row with its saved key, and record what the TMS said."""
    if deadline is None:
        deadline = tms.clock() + WRITE_BUDGET
    reply = tms.write(row["awb"], row["action"], json.loads(row["payload"]), row["idem_key"],
                      deadline=deadline)
    if reply.ok and _shows(reply.body, row["action"], json.loads(row["payload"])) is False:
        # The TMS said OK but its reply does not show our change (for example an
        # old slot). Never tell the customer it is booked: a person must look.
        status, code = "needs_human", "REPLY_DID_NOT_SHOW_CHANGE"
    elif reply.ok:
        status, code = "done", None
    elif reply.status is None or reply.status in RETRYABLE or reply.status == 429:
        # Every retry failed. Only now do we spend a call reading the shipment:
        # the write may have gone through with its reply lost every time.
        if _applied(tms, row, deadline) is True:
            status, code = "done", "CONFIRMED_FROM_SHIPMENT"
        else:
            status, code = "pending", "TMS_UNAVAILABLE"      # flush() tries again later
    else:
        status, code = "rejected", reply.error_code or str(reply.status)
    outcome = _finish(store, row, status, code, _keep(reply.body))
    timeline.add(store, row["tenant"], row["awb"], "write_sent", action=row["action"], key=row["idem_key"],
                 tries=reply.tries, result=outcome.result, code=outcome.code)
    return outcome


def _finish(store, row, status, code, kept=None):
    """Save the result, but ONLY if the row is still pending.

    WHY: two senders can hold the same row (a retry and flush()). If one has
    already marked it done, a slower one failing later must not undo that.
    """
    changed = store.change(
        "UPDATE outbox SET status=?, attempts=attempts+1, error=?, response=?, updated_at=?"
        " WHERE id=? AND status='pending'",
        (status, code, json.dumps(kept), _now(), row["id"]))
    if not changed:                                      # someone else finished it first
        saved = store.rows("SELECT status, error, response FROM outbox WHERE id=?", (row["id"],))[0]
        status, code, kept = saved["status"], saved["error"], json.loads(saved["response"] or "null")
    return Outcome(status, code, kept)


def _keep(body):
    """The parts of a TMS reply we need, to show status and the payment link.

    The address is left out here because we already keep it once, in
    outbox.payload: that is the address we sent, and we need it to send again
    after a crash. It is never written to a log or sent to an AI.
    """
    if not isinstance(body, dict):
        return None
    fields = ("status", "next_attempt", "payment_mode", "payment_link", "opted_out", "error")
    return {k: body[k] for k in fields if k in body}


def _applied(tms, row, deadline=None):
    """Does the shipment already show this write?
    True or False, or None if we cannot tell (TMS down, or out of time)."""
    reply = tms.shipment(row["awb"], deadline=deadline)
    if not reply.ok or not isinstance(reply.body, dict):
        return None
    return _shows(reply.body, row["action"], json.loads(row["payload"]))


def _shows(ship, action, payload):
    """Does this TMS reply (or shipment) show our change? True, False, or None
    when the reply has nothing to check it against."""
    if not isinstance(ship, dict):
        return None
    if action == "reattempt":
        if "next_attempt" not in ship:
            return None
        return ship.get("next_attempt") == {"date": payload["date"], "slot": payload["slot"]}
    if action == "address":
        addr = ship.get("address")
        if not isinstance(addr, dict):
            return None
        # The real TMS hides line1 as "***" in replies, so the pincode is what we check.
        line1_ok = addr.get("line1") in ("***", payload["line1"])
        return addr.get("pincode") == payload["pincode"] and line1_ok
    if action == "prepaid":
        return str(ship.get("payment_mode", "")).startswith("PREPAID") if "payment_mode" in ship else None
    if action == "rto":
        return ship.get("status") == "RTO_CONFIRMED" if "status" in ship else None
    if action == "opt_out":
        return ship.get("opted_out") is True if "opted_out" in ship else None
    return None


def flush(store, tms):
    """Finish every pending write for this key, each with its own saved key.

    Run at startup and every minute. Safe to run any number of times: the
    TMS replays a write it has already seen with that key.
    """
    results = []
    pending = store.rows("SELECT * FROM outbox WHERE tenant=? AND status='pending' ORDER BY id",
                         (tms.tenant,))
    for row in pending:
        payload = json.loads(row["payload"])
        if row["action"] == "reattempt" and check_reattempt(payload["date"], payload["slot"]):
            results.append(_settle_late(store, tms, row))
        elif row["action"] == "address" and row["error"] == "PINCODE_UNCHECKED":
            results.append(_check_then_send(store, tms, row, payload))
        else:
            results.append(_send(store, tms, row))
    return results


def _check_then_send(store, tms, row, payload):
    """An address saved while the TMS was down. Check its pincode now; send it
    only if the pincode is served. Never send an address we could not check."""
    reason, _ = _check(tms, "address", payload, tms.clock() + WRITE_BUDGET)
    if reason == "PINCODE_UNCHECKED":
        return Outcome("pending", reason)                # still down: try again next minute
    if reason:                                           # bad or not served: a person tells the customer
        timeline.add(store, row["tenant"], row["awb"], "write_result", action="address", code=reason,
                     why="pincode checked later and refused: not sent")
        return _finish(store, row, "rejected", reason)
    store.change("UPDATE outbox SET error=NULL WHERE id=? AND status='pending'", (row["id"],))
    return _send(store, tms, row)


def _settle_late(store, tms, row):
    """A re-attempt whose slot passed while it waited. Never send it now.

    Look at the shipment instead: if it was booked (reply lost), it is done.
    If not, a person must agree a new slot with the customer.
    """
    applied = _applied(tms, row, tms.clock() + WRITE_BUDGET)
    if applied is True:
        timeline.add(store, row["tenant"], row["awb"], "write_result", action=row["action"], code="CONFIRMED_FROM_SHIPMENT",
                     why="slot passed before sending, but the shipment shows it booked")
        return _finish(store, row, "done", "CONFIRMED_FROM_SHIPMENT")
    if applied is False:
        timeline.add(store, row["tenant"], row["awb"], "write_result", action=row["action"], code="SLOT_PASSED_BEFORE_SEND",
                     why="slot passed before sending and nothing was booked: a person must pick a new one")
        return _finish(store, row, "needs_human", "SLOT_PASSED_BEFORE_SEND")
    return Outcome("pending", "TMS_UNAVAILABLE")        # cannot tell yet: try next minute


def correct(store, tms, awb, date, slot, reason, by):
    """A person fixes a wrong reschedule. The old booking row is marked
    'superseded' and the new slot goes out with a NEW key (a new decision),
    saved before sending like every other write.

    WHY only a person: the agent never changes a booked slot by itself.
    """
    problem = check_reattempt(date, slot)
    if problem:
        return Outcome("invalid", problem)
    payload = {"date": date, "slot": slot, "note": f"corrected by ops: {reason}"[:200]}
    with _decide:
        rows = store.rows("SELECT * FROM outbox WHERE tenant=? AND awb=? AND status NOT IN"
                          " ('rejected','superseded') ORDER BY id", (tms.tenant, awb))
        if any(r["status"] == "pending" for r in rows):
            return Outcome("conflict", "WRITE_ON_ITS_WAY")         # let it finish first
        if any(r["action"] == "rto" and r["status"] == "done" for r in rows):
            return Outcome("conflict", "RETURN_CONFIRMED")
        old = [r for r in rows if r["action"] == "reattempt"]
        if old and old[-1]["status"] == "done":
            last = json.loads(old[-1]["payload"])
            if last.get("date") == date and last.get("slot") == slot:
                return Outcome("unchanged", "ALREADY_BOOKED")    # same day and slot: send nothing, tell nobody sorry
        if old:                                             # keep the rider's fixed lines from the booking
            prior = json.loads(old[-1]["payload"]).get("note") or ""
            lines = prior.split("NDR Rescue: customer confirmed.", 1)[1].strip() if "customer confirmed." in prior else ""
            if lines:
                payload["note"] = (payload["note"] + ". " + lines)[:300]
        for r in old:
            store.change("UPDATE outbox SET status='superseded', updated_at=? WHERE id=?", (_now(), r["id"]))
        body = _body(payload)
        row = {"tenant": tms.tenant, "awb": awb, "action": "reattempt", "payload": body,
               "idem_key": f"ndr-{uuid.uuid4().hex}", "status": "pending", "attempts": 0}
        row["id"] = store.run(
            "INSERT INTO outbox(tenant, awb, action, payload, idem_key, status, attempts, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (tms.tenant, awb, "reattempt", body, row["idem_key"], "pending", 0, _now(), _now()))
        timeline.add(store, tms.tenant, awb, "correction", by=by, reason=reason, new_date=date, new_slot=slot,
                     replaced=[json.loads(r["payload"]) for r in old], key=row["idem_key"])
    return _send(store, tms, row)
