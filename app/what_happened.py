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
                      " WHERE tenant=? AND awb=? AND action='reattempt' ORDER BY id", (conv["tenant"], conv["awb"]))
    booked = [r for r in rows if r["status"] in ("done", "superseded")]
    if not booked:
        return {"booked": False, "steps": [], "verdict": "No booking yet: nothing has been sent to the TMS."}
    first = booked[0]
    msgs = store.rows("SELECT id, sender, text, text_en, understood, created_at FROM messages WHERE conversation_id=?"
                      " AND created_at <= ? ORDER BY id", (conv["id"], first["created_at"]))
    customer = [m for m in msgs if m["sender"] == "customer"]
    yes = customer[-1] if customer else None
    asked = customer[-2] if len(customer) >= 2 else None
    read_back = next((m for m in reversed(msgs) if m["sender"] == "agent" and yes and m["id"] < yes["id"]), None)
    sent = json.loads(first["payload"])

    parts = privacy.address_parts(conv["plan"], sent) if masked else []
    hide = (lambda t: privacy.mask_text(t, parts)) if masked else (lambda t: t)
    steps = []

    def step(what, text, at=None):
        steps.append({"what": what, "text": hide(text or ""), "at": _when(at)})

    if asked:
        step("Customer asked", asked["text"], asked["created_at"])
        step("How it was read", asked["understood"] or "Not recorded (an older message)")
    if read_back:
        step("What we read back", read_back["text_en"] or read_back["text"], read_back["created_at"])
    if yes:
        step("Customer's YES", yes["text"], yes["created_at"])
    step("What we sent to the TMS", f"Re-attempt on {_slot(sent)}, sent once with key …{first['idem_key'][-4:]}",
         first["created_at"])

    corrections = [r for r in rows if r is not first and r["status"] in ("done", "pending", "needs_human")]
    if corrections:
        events = store.rows("SELECT detail FROM events WHERE tenant=? AND awb=? AND kind='correction' ORDER BY id",
                            (conv["tenant"], conv["awb"]))
        reasons = [json.loads(e["detail"] or "{}").get("reason") for e in events]
        last = json.loads(corrections[-1]["payload"])
        step("Changed after", f"Corrected by a person to {_slot(last)}"
             + (f". Reason given: {reasons[-1]}" if reasons and reasons[-1] else ""), corrections[-1]["created_at"])
    else:
        step("Changed after", "Nobody changed it after the customer's YES.")

    reply = tms.shipment(conv["awb"], deadline=tms.clock() + 15)
    if not reply.ok or not isinstance(reply.body, dict):
        step("What the TMS holds now", "Couldn't read the TMS just now. Try again in a minute.")
        return {"booked": True, "steps": steps, "verdict": "Can't tell yet: the TMS did not answer."}
    holds = reply.body.get("next_attempt")
    step("What the TMS holds now", _slot(holds))

    want = {"date": sent["date"], "slot": sent["slot"]}
    if corrections:
        last = json.loads(corrections[-1]["payload"])
        fixed = {"date": last["date"], "slot": last["slot"]}
        verdict = ("The TMS holds what a person corrected it to." if holds == fixed
                   else "The TMS holds a different slot from the person's correction.")
    else:
        verdict = ("The booking matches what the customer confirmed." if holds == want
                   else "The TMS holds a different slot from what the customer confirmed.")
    return {"booked": True, "steps": steps, "verdict": verdict}
