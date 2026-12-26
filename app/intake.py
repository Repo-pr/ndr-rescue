"""Find new NDRs and start one conversation for each, never two.

Two ways in, because the webhook drops events (Karan, kick-off call):
- poll(): walk the open-NDR list every few minutes.
- from_webhook(): the TMS tells us about a new NDR at once.
Both go through record(), and the ndrs table keeps one row per NDR, so an
NDR seen twice is still one conversation.

Pages shift while we walk: new NDRs are added at the END, and closed ones
drop out. So we walk from the LAST page back to the first. A closed NDR then
only pulls an item we already saw onto the page we read next (a repeat, which
record() ignores), and never makes us skip one.
"""
import logging
import math
from datetime import datetime, timezone

from app import agent, attempts, timeline
from app.tms import RateLimiter, TMSUnavailable

log = logging.getLogger("ndr.intake")

# Polling may use at most half of the 30 calls a minute, so a customer's
# write never waits behind a page of the NDR list.
POLL_LIMITER = RateLimiter(limit=15)


def _now():
    return datetime.now(timezone.utc).isoformat()


def record(store, tenant, ndr, source):
    """Save one NDR. Returns True the first time we see it."""
    now = _now()
    cust = ndr.get("customer") or {}
    new = store.change(
        "INSERT OR IGNORE INTO ndrs(tenant, ndr_id, awb, brand, reason, cod_amount, payment_mode, city,"
        " lang, attempt_no, attempted_at, status, source, first_seen, last_seen)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (tenant, ndr["ndr_id"], ndr["awb"], ndr.get("brand"), ndr.get("reason_code"), ndr.get("cod_amount"),
         ndr.get("payment_mode"), (ndr.get("address") or {}).get("city"), cust.get("preferred_language"),
         ndr.get("attempt_no"), ndr.get("attempted_at"), ndr.get("status", "open"), source, now, now))
    if new:
        attempts.check_new_ndr(store, tenant, ndr)
        timeline.add(store, tenant, ndr["awb"], "ndr_found", source=source, reason=ndr.get("reason_code"),
                     attempt=ndr.get("attempt_no"))
    else:
        store.change("UPDATE ndrs SET last_seen=? WHERE tenant=? AND ndr_id=?", (now, tenant, ndr["ndr_id"]))
    return bool(new)


def poll(store, tms, limiter=POLL_LIMITER):
    """Walk every open NDR, last page first. Returns how many were new."""
    started = _now()
    first = _page(tms, 1, limiter)              # only to learn how many pages there are
    pages = max(1, math.ceil((first.get("total") or 0) / (first.get("per_page") or 50)))
    seen, new = set(), 0
    for page in range(pages, 0, -1):
        # Page 1 is read again at the end: items from page 2 may have shifted
        # onto it since the first read, and we must not miss them.
        body = _page(tms, page, limiter)
        for ndr in body.get("data") or []:
            # One bad record (no ndr_id or awb, a null customer) must never stop the rest of the walk.
            if not isinstance(ndr, dict) or not ndr.get("ndr_id") or not ndr.get("awb"):
                log.warning("poll: skipped a record with no ndr_id or awb")
                continue
            seen.add(ndr["ndr_id"])
            try:
                new += record(store, tms.tenant, ndr, "poll")
            except Exception:                                # noqa: BLE001
                log.exception("poll: could not save NDR %s, skipped", ndr["ndr_id"])
    # NDRs no longer in the open list were closed (re-attempt booked or returned).
    # Only rows seen before this walk began: one the webhook added mid-walk is new, not closed.
    for row in store.rows("SELECT ndr_id, awb FROM ndrs WHERE tenant=? AND status='open' AND first_seen < ?",
                          (tms.tenant, started)):
        if row["ndr_id"] not in seen:
            store.change("UPDATE ndrs SET status='closed' WHERE tenant=? AND ndr_id=?", (tms.tenant, row["ndr_id"]))
            timeline.add(store, tms.tenant, row["awb"], "ndr_closed", why="no longer in the open NDR list")
    log.info("poll: %d open NDRs, %d new", len(seen), new)
    return new


def _page(tms, page, limiter):
    limiter.wait()                               # our half of the rate limit
    reply = tms.ndr_page("open", page)
    if not reply.ok:
        raise TMSUnavailable(f"NDR page {page}: status {reply.status}")
    return reply.body


def from_webhook(store, tms, payload):
    """A webhook only says "look at this parcel". We read the NDR from the TMS
    ourselves, so a fake or repeated webhook can't start a wrong chat."""
    awb = _awb_in(payload)
    if not awb:
        return None
    ndr = tms.ndr(awb)
    if ndr is None:
        return None
    return record(store, tms.tenant, ndr, "webhook")


def _awb_in(payload):
    """The webhook body shape is not documented, so look in the likely places."""
    if not isinstance(payload, dict):
        return None
    for place in (payload, payload.get("data"), payload.get("ndr"), payload.get("payload")):
        if isinstance(place, dict) and isinstance(place.get("awb"), str):
            return place["awb"][:40]
    return None


# Parcels that already failed twice first, then the most rupees at risk, then the oldest.
CONTACT_ORDER = "COALESCE(attempt_no, 1) DESC, COALESCE(cod_amount, 0) DESC, first_seen"


def contact_next(store, tms, limit=20):
    """Start conversations for NDRs we have not contacted: parcels that already failed twice first, then
    the most rupees at risk. We assume a second failure is closer to a return (to ask Karan: how many
    tries does a parcel get before it goes back?)."""
    from app import pause
    if pause.applies(store, "chat"):
        return 0                                         # the desk paused the agent: no new chats
    started = 0
    rows = store.rows("SELECT * FROM ndrs WHERE tenant=? AND status='open' AND conversation_id IS NULL"
                      f" ORDER BY {CONTACT_ORDER} LIMIT ?", (tms.tenant, limit))
    for row in rows:
        # Claim the row first, so two runs at once can never both start a chat.
        if not store.change("UPDATE ndrs SET conversation_id='starting' WHERE tenant=? AND ndr_id=?"
                            " AND conversation_id IS NULL", (tms.tenant, row["ndr_id"])):
            continue
        try:
            ndr = tms.ndr(row["awb"])          # fresh copy: name and language for the opening
        except TMSUnavailable:
            ndr = None
        if ndr is None or ndr.get("status", "open") != "open":
            store.change("UPDATE ndrs SET conversation_id=NULL WHERE tenant=? AND ndr_id=?",
                         (tms.tenant, row["ndr_id"]))     # try again next time
            continue
        try:
            conv_id, _ = agent.start(store, tms, ndr, channel="chat")
        except Exception:                                    # noqa: BLE001 - one bad record never stops the run
            log.exception("contact: could not start a chat for %s, left for next time", row["awb"])
            store.change("UPDATE ndrs SET conversation_id=NULL WHERE tenant=? AND ndr_id=?",
                         (tms.tenant, row["ndr_id"]))
            continue
        store.change("UPDATE ndrs SET conversation_id=? WHERE tenant=? AND ndr_id=?",
                     (conv_id, tms.tenant, row["ndr_id"]))
        timeline.add(store, tms.tenant, row["awb"], "contacted", conversation=conv_id,
                     why=("already failed twice, then the most rupees at risk" if (row["attempt_no"] or 1) >= 2
                          else "the most rupees at risk among first failures not yet contacted"))
        started += 1
    return started
