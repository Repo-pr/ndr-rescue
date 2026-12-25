"""Pilot scorecard: what the brief asks to see, worked out from rows we already keep.

Ritu: "honestly I want to know what it costs per rescued shipment" and "I see how
many we rescued". The four goals in the brief: reached within 30 minutes, returns
under 24%, re-attempt success over 70%, median time to resolve under 2 hours.

Cost per rescue = (agent messages x Rs 0.115 + AI calls x Rs 0.0075
                   + desk minutes x Rs 250 an hour) / rescued shipments.
Each part is shown with its count, so a person can check it line by line.
Prices are the same as docs/cost.md. Nothing here is a guess: what we can't
measure yet says so."""
import statistics
from datetime import datetime, timedelta, timezone

MSG_RS = 0.115                  # WhatsApp utility message in India, 1 Oct 2026 (docs/cost.md)
LIMIT_RS = 10                   # Ritu: above ten rupees she needs a story for finance
AI_RS = 0.0075                  # one AI call if paid (docs/cost.md)
DESK_RS_PER_HOUR = 250          # assumption in docs/cost.md
RESCUE_ACTIONS = ("reattempt", "address", "prepaid")


def _t(text):
    when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _minutes(m):
    return "under 1 min" if m < 1 else f"{round(m)} min" if m < 90 else f"{m / 60:.1f} h"


WORK_TAIL = 5                   # minutes a person is counted after their last message or action


def _desk_minutes(events, person_times, now):
    """Time a person worked on the chat, not how long it sat open: from each takeover to the
    person's last message or action in that stretch, plus WORK_TAIL minutes (never past the
    handback or now). A takeover still open is named."""
    total, open_now, since = 0.0, 0, None
    stretches = []
    for e in events:
        if e["kind"] == "takeover" and since is None:
            since = _t(e["at"])
        elif e["kind"] == "handback" and since is not None:
            stretches.append((since, _t(e["at"])))
            since = None
    if since is not None:
        stretches.append((since, now))
        open_now = 1
    for start, end in stretches:
        acts = [t for t in person_times if start <= t <= end]
        last = max(acts) if acts else start
        total += max(0.0, (min(end, last + timedelta(minutes=WORK_TAIL)) - start).total_seconds() / 60)
    return total, open_now


def build(store, sources, now=None):
    now = now or datetime.now(timezone.utc)
    marks = ",".join("?" * len(sources)) or "''"
    convs = store.rows(
        "SELECT c.id, c.tenant, c.awb, c.state, c.created_at, c.updated_at, n.first_seen"
        " FROM conversations c JOIN ndrs n ON n.conversation_id = c.id"
        f" WHERE n.source IN ({marks})", tuple(sources))
    ids = [c["id"] for c in convs]
    keys = {(c["tenant"], c["awb"]) for c in convs}
    done = {(r["tenant"], r["awb"]): r["at"] for r in store.rows(
        "SELECT tenant, awb, MIN(updated_at) at FROM outbox WHERE status='done'"
        f" AND action IN ({','.join('?' * len(RESCUE_ACTIONS))}) GROUP BY tenant, awb", RESCUE_ACTIONS)}
    returned = {(r["tenant"], r["awb"]) for r in store.rows(
        "SELECT DISTINCT tenant, awb FROM outbox WHERE status='done' AND action='rto'")}
    rescued = [c for c in convs if (c["tenant"], c["awb"]) in done]

    def count(sql):
        if not ids:
            return 0
        return store.rows(sql.format(marks=",".join("?" * len(ids))), tuple(ids))[0]["n"]

    # Our messages and the desk's cost the same: count both.
    messages = count("SELECT COUNT(*) n FROM messages WHERE sender IN ('agent','person') AND conversation_id IN ({marks})")
    ai_calls = count("SELECT COUNT(*) n FROM ai_calls WHERE conversation_id IN ({marks})")
    desk, still_open, handed = 0.0, 0, 0
    for tenant, awb in keys:
        events = store.rows("SELECT kind, at FROM events WHERE tenant=? AND awb=? AND kind IN ('takeover','handback')"
                            " ORDER BY id", (tenant, awb))
        person = [_t(r["at"]) for r in store.rows(
            "SELECT m.created_at at FROM messages m JOIN conversations c ON c.id = m.conversation_id"
            " WHERE c.tenant=? AND c.awb=? AND m.sender='person'", (tenant, awb))]
        person += [_t(r["at"]) for r in store.rows(
            "SELECT at FROM events WHERE tenant=? AND awb=? AND kind IN ('slot_corrected','details_shown','handback')",
            (tenant, awb))]
        minutes, open_now = _desk_minutes(events, person, now)
        desk, still_open, handed = desk + minutes, still_open + open_now, handed + bool(events)
    handed += sum(1 for c in convs if c["state"] == "human"
                  and not store.rows("SELECT 1 FROM events WHERE tenant=? AND awb=? AND kind='takeover' LIMIT 1",
                                     (c["tenant"], c["awb"])))
    parts = [
        {"name": "Messages we sent", "count": messages, "unit": f"₹{MSG_RS} each", "rupees": round(messages * MSG_RS, 2)},
        {"name": "AI model calls", "count": ai_calls, "unit": f"₹{AI_RS} each", "rupees": round(ai_calls * AI_RS, 2)},
        {"name": "Desk minutes", "count": round(desk, 1), "unit": f"₹{DESK_RS_PER_HOUR} an hour",
         "rupees": round(desk * DESK_RS_PER_HOUR / 60, 2)},
    ]
    total = round(sum(p["rupees"] for p in parts), 2)
    per = round(total / len(rescued), 2) if rescued else None
    story = None
    if per is not None and per > LIMIT_RS:
        big = max(parts, key=lambda p: p["rupees"])
        story = f"Over the ₹{LIMIT_RS} limit. Most of it is {big['name'].lower()}: {big['count']} ({big['unit']})."

    # Reached: from when WE first saw the failure (the courier's own time can't be trusted).
    first_msg = {}
    if ids:
        for r in store.rows("SELECT conversation_id, MIN(created_at) at FROM messages WHERE sender='agent'"
                            f" AND conversation_id IN ({','.join('?' * len(ids))}) GROUP BY conversation_id", tuple(ids)):
            first_msg[r["conversation_id"]] = r["at"]
    reach = [max(0.0, (_t(first_msg[c["id"]]) - _t(c["first_seen"])).total_seconds() / 60)
             for c in convs if c["id"] in first_msg and c["first_seen"]]
    # Out of EVERY failure we saw, not only the ones we messaged; one younger than 30 minutes
    # with no message yet still has time, so it is left out.
    seen = store.rows(f"SELECT n.first_seen, n.conversation_id FROM ndrs n WHERE n.source IN ({marks})", tuple(sources))
    due = [r for r in seen if r["conversation_id"] in first_msg
           or (now - _t(r["first_seen"])).total_seconds() / 60 >= 30]
    on_time = sum(1 for m in reach if m <= 30)
    resolve = []
    for c in convs:
        key = (c["tenant"], c["awb"])
        if c["state"] in ("done", "closed", "opted_out") or key in done or key in returned:
            end = done.get(key) or c["updated_at"]
            resolve.append(max(0.0, (_t(end) - _t(c["created_at"])).total_seconds() / 60))
    return {
        "contacted": len(convs),
        "rescued": len(rescued),
        "cost": {"parts": parts, "total_rupees": total, "per_rescue_rupees": per, "limit_rupees": LIMIT_RS,
                 "over_limit": story, "desk_still_open": still_open},
        "goals": [
            {"name": "Messaged within 30 minutes", "target": "every customer", "value":
                (f"{on_time} of {len(due)}" if due else None),
             "median_minutes": round(statistics.median(reach), 1) if reach else None,
             "note": "Out of every failure we saw, from when we saw it to our first message. "
                     "A sent message is not a reached person."},
            {"name": "Median time to resolve", "target": "under 2 hours", "value":
                (_minutes(statistics.median(resolve)) if resolve else None),
             "met": (statistics.median(resolve) < 120) if resolve else None,
             "note": "From our first message to a saved outcome or a closed chat."},
            {"name": "Handed to a person", "target": "as few as needed", "value":
                (f"{handed} of {len(convs)}" if convs else None), "note": "Chats a person took over or that wait for one."},
            {"name": "Returns", "target": "under 24%", "value": None,
             "note": "Not measurable until the courier delivers or returns the parcels."},
            {"name": "Re-attempt success", "target": "over 70%", "value": None,
             "note": "Not measurable until the courier tries again."},
        ],
    }
