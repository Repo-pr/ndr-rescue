"""Plan item 4: "What happened?" for a disputed booking.

A customer says "you booked the wrong day". This puts the whole story on one card in plain English:
what they wrote, how it was read, what we read back, their exact YES, what we sent, what the TMS holds
now, and who changed anything after. The last line is picked by a rule, never by an AI.
"""
import json
from datetime import datetime, timedelta, timezone

from app import privacy
from app.templates import date_words

SLOT_EN = {"morning": "morning", "afternoon": "afternoon", "evening": "evening"}


def _when(at):
    """A saved UTC time, shown in India time like everything the desk reads."""
    if not at:
        return ""
    t = datetime.fromisoformat(at).astimezone(timezone(timedelta(hours=5, minutes=30)))
    return t.strftime("%d %b, %I:%M %p IST").lstrip("0")


def _slot(v):
    return f"{date_words(v['date'], 'en')}, {SLOT_EN.get(v['slot'], v['slot'])}" if v and v.get("date") else "nothing booked"


def card(store, tms, conv, masked=True):
    rows = store.rows("SELECT action, payload, status, idem_key, created_at, updated_at FROM outbox"
                      " WHERE tenant=? AND awb=? ORDER BY id", (conv["tenant"], conv["awb"]))
    re_rows = [r for r in rows if r["action"] == "reattempt" and r["status"] != "rejected"]
    if not re_rows:
        return {"booked": False, "steps": [], "verdict": "No booking yet: no re-attempt has been saved or sent."}
    first = re_rows[0]
    msgs = store.rows("SELECT id, sender, text, text_en, understood, created_at FROM messages WHERE conversation_id=?"
                      " AND created_at <= ? ORDER BY id", (conv["id"], first["created_at"]))
    customer = [m for m in msgs if m["sender"] == "customer"]
    yes = customer[-1] if customer else None
    asked = customer[:-1][-6:]                      # every message that set the plan, up to 6 (H2)
    read_back = next((m for m in reversed(msgs) if m["sender"] == "agent" and yes and m["id"] < yes["id"]), None)
    sent = json.loads(first["payload"])

    parts = (privacy.address_parts(conv["plan"], sent)
             + privacy.parts_from_messages(m["text"] for m in msgs if m["sender"] == "customer")) if masked else []
    hide = (lambda t: privacy.mask_text(t, parts)) if masked else (lambda t: t)
    steps = []

    def step(what, text, at=None):
        steps.append({"what": what, "text": hide(text or ""), "at": _when(at)})

    said = (lambda t: privacy.mask_customer(t, parts)) if masked else (lambda t: t)
    for m in asked:
        steps.append({"what": "Customer wrote", "at": _when(m["created_at"]),
                      "text": f"{said(m['text'])}  (understood: {hide(m['understood'] or 'not recorded')})"})
    if read_back:
        step("What we read back", read_back["text_en"] or read_back["text"], read_back["created_at"])
    if yes:
        step("Customer's YES", yes["text"], yes["created_at"])
    if first["status"] == "pending":                # H3: saved and being sent, not confirmed
        step("What we sent to the TMS", f"Re-attempt on {_slot(sent)}: saved, still being sent. The TMS hasn't "
             f"confirmed it yet. One key (…{first['idem_key'][-4:]}), so it can only count once.", first["created_at"])
    else:                                           # H4: we know the key, not how many tries it took
        step("What we sent to the TMS", f"Re-attempt on {_slot(sent)}, sent with one key (…{first['idem_key'][-4:]}), "
             "so it can only count once. The timeline below shows every try.", first["created_at"])

    corrections = [r for r in re_rows if r is not first and r["status"] in ("done", "pending", "needs_human")]
    if corrections:
        events = store.rows("SELECT detail FROM events WHERE tenant=? AND awb=? AND kind='correction' ORDER BY id",
                            (conv["tenant"], conv["awb"]))
        reasons = [json.loads(e["detail"] or "{}").get("reason") for e in events]
        last = json.loads(corrections[-1]["payload"])
        step("Changed after", f"Corrected by a person to {_slot(last)}"
             + (f". Reason given: {reasons[-1]}" if reasons and reasons[-1] else ""), corrections[-1]["created_at"])
    else:
        step("Changed after", "Nobody on our side changed it after the customer's YES.")
    for r in rows:                                  # H6: a later STOP or address change
        if r["created_at"] > first["created_at"] and r["action"] in ("opt_out", "address") and r["status"] != "rejected":
            step("Later", "The customer asked us to stop messaging them." if r["action"] == "opt_out"
                 else "The address was changed after the booking.", r["created_at"])

    reply = tms.shipment(conv["awb"], deadline=tms.clock() + 15)
    if not reply.ok or not isinstance(reply.body, dict):
        step("What the TMS holds now", "Couldn't read the TMS just now. Try again in a minute.")
        return {"booked": True, "steps": steps, "verdict": "Can't tell yet: the TMS did not answer."}
    holds, status = reply.body.get("next_attempt"), str(reply.body.get("status") or "unknown")
    want = json.loads(corrections[-1]["payload"]) if corrections else sent
    want = {"date": want["date"], "slot": want["slot"]}
    by = "what a person corrected it to" if corrections else "what the customer confirmed"
    if holds:
        step("What the TMS holds now", f"{_slot(holds)} (status {status})")
        same = ("The TMS holds what a person corrected it to." if corrections
                else "The booking matches what the customer confirmed.")
        verdict = same if holds == want else f"The TMS holds a different slot from {by}. It was changed outside NDR Rescue."
    elif status.upper() == "DELIVERED":             # H1: after delivery there is no next attempt
        step("What the TMS holds now", "Delivered.")
        verdict = f"Delivered. The booking we sent was {_slot(want)}, {by}."
    else:
        step("What the TMS holds now", f"No booking now (status {status}).")
        verdict = (f"The TMS shows no booking now (status {status}). We can't tell from here whether the attempt "
                   f"on {_slot(want)} happened.")
    if first["status"] == "pending" and not holds:
        verdict = "Saved and still being sent: the TMS hasn't confirmed the booking yet."
    return {"booked": True, "steps": steps, "verdict": verdict}
