"""D1: put the live TMS record beside what we wrote, and mark any difference.

"Ours" is the latest change the TMS accepted from us for each kind of write.
Where we never changed something (say, the address), we show the TMS value
and count it as the same. Line 1 of the address is never shown, and the
pincode is masked unless the person used "Show full details"."""
import json

from app import privacy

SLOT = {"morning": "morning", "afternoon": "afternoon", "evening": "evening"}


def _latest_done(store, tenant, awb):
    done = {}
    for r in store.rows("SELECT action, payload FROM outbox WHERE tenant=? AND awb=? AND status='done' ORDER BY id",
                        (tenant, awb)):
        done[r["action"]] = json.loads(r["payload"])
    return done


def _slot(v):
    return f"{v['date']}, {v['slot']}" if isinstance(v, dict) and v.get("date") else "None"


def compare(store, tms, tenant, awb, masked=True):
    reply = tms.shipment(awb, deadline=tms.clock() + 15)
    if not reply.ok or not isinstance(reply.body, dict):
        return {"ok": False, "error": "Couldn't read the TMS just now. Please try again in a minute."}
    ship, done = reply.body, _latest_done(store, tenant, awb)
    pin = (lambda p: privacy.mask_pin(p) if masked else p)
    rows = []

    def row(what, ours, theirs, same):
        rows.append({"what": what, "ours": ours, "tms": theirs, "same": bool(same)})

    if "reattempt" in done:
        want = {"date": done["reattempt"]["date"], "slot": done["reattempt"]["slot"]}
        row("Next delivery", _slot(want), _slot(ship.get("next_attempt")), ship.get("next_attempt") == want)
    else:
        row("Next delivery", "Not booked by us", _slot(ship.get("next_attempt")), True)

    tms_pin = (ship.get("address") or {}).get("pincode")
    if "address" in done:
        row("Pincode", pin(done["address"]["pincode"]), pin(tms_pin), tms_pin == done["address"]["pincode"])
    else:
        row("Pincode", "Not changed by us", pin(tms_pin), True)

    mode = str(ship.get("payment_mode") or "")
    prepaid = "prepaid" in done
    row("Payment", "Pay online" if prepaid else "Cash on delivery (not changed by us)",
        "Pay online" if mode.startswith("PREPAID") else "Cash on delivery" if mode == "COD" else mode or "Unknown",
        mode.startswith("PREPAID") == prepaid)

    status = ship.get("status") or "Unknown"
    if "rto" in done:
        row("Status", "Return to brand", status, status == "RTO_CONFIRMED")
    else:
        row("Status", "Not returned", status, status != "RTO_CONFIRMED")

    opted = ship.get("opted_out") is True
    row("Messages", "Stopped" if "opt_out" in done else "Allowed", "Stopped" if opted else "Allowed",
        opted == ("opt_out" in done))
    return {"ok": True, "rows": rows, "differences": sum(1 for r in rows if not r["same"])}
