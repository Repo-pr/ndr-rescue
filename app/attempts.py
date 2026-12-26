"""Attempt check: flag a failed delivery attempt for a person to look at.

One thing raises a flag: "disputed", when the customer says nobody came, or
that they never refused.

A night stamp (10 PM to 7 AM IST) is NOT a flag. In the pilot data 733 of 2,000
attempts (36.6%) are stamped at night, about the 37.5% (9 of 24 hours) that
evenly spread times would give: the attempt times are spread evenly over the
day, which real delivery rounds never are, so they can't be trusted yet. A
night stamp only adds a quiet line to the timeline. (Old rows with why="night"
are ignored everywhere.)

A flag means "needs checking", never "fake": the customer may remember wrongly.
A flag never blocks or changes the rescue. It only adds a row here, a line in
the timeline and a badge in the console."""
from datetime import datetime, timedelta, timezone

from app import timeline

IST = timezone(timedelta(hours=5, minutes=30))
NIGHT_FROM, NIGHT_TO = 22, 7          # 10 PM to 7 AM, India time

WHY_WORDS = {
    "disputed": "Customer says nobody came, or that they never refused",
    "money_asked": "Customer reports the rider asked for extra money, an OTP or a personal UPI",
}
COUNTED = tuple(WHY_WORDS)            # only these raise "needs checking"


def night_stamp(attempted_at):
    """True when the attempt time is between 10 PM and 7 AM IST."""
    try:
        when = datetime.fromisoformat(str(attempted_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    if when.tzinfo is None:
        return False                  # we can't tell the time zone, so we don't guess
    hour = when.astimezone(IST).hour
    return hour >= NIGHT_FROM or hour < NIGHT_TO


def flag(store, tenant, awb, why):
    """Add a flag once. Returns True the first time."""
    new = store.change("INSERT OR IGNORE INTO attempt_flags(tenant, awb, why, at) VALUES(?,?,?,?)",
                       (tenant, awb, why, datetime.now(timezone.utc).isoformat()))
    if new:
        timeline.add(store, tenant, awb, "attempt_flagged", why=WHY_WORDS[why])
    return bool(new)


def check_new_ndr(store, tenant, ndr):
    """A night stamp is a quiet timeline line, once per shipment, never a flag."""
    if night_stamp(ndr.get("attempted_at")) and not store.rows(
            "SELECT 1 FROM events WHERE tenant=? AND awb=? AND kind='attempt_stamped_at_night' LIMIT 1",
            (tenant, ndr["awb"])):
        timeline.add(store, tenant, ndr["awb"], "attempt_stamped_at_night",
                     note="courier's stamp is between 10 PM and 7 AM India time (not a flag: pilot times look evenly spread)")


def for_shipment(store, tenant, awb):
    return [r["why"] for r in store.rows("SELECT why FROM attempt_flags WHERE tenant=? AND awb=? AND why IN ('disputed', 'money_asked')"
                                         " ORDER BY why", (tenant, awb))]


def summary(store, sources=None):
    """Counts for the console panel. A shipment with two flags counts once by city and reason.
    sources limits it to NDRs from those places (poll/webhook = live, demo, eval = tester)."""
    only = " WHERE f.why IN ('disputed', 'money_asked')" + (f" AND n.source IN ({','.join('?' * len(sources))})" if sources else "")
    args = tuple(sources or ())
    flags = ("SELECT f.* FROM attempt_flags f LEFT JOIN ndrs n ON n.tenant = f.tenant AND n.awb = f.awb" + only)
    one_row_each = ("SELECT DISTINCT f.tenant, f.awb, n.city, n.reason FROM attempt_flags f"
                    " LEFT JOIN ndrs n ON n.tenant = f.tenant AND n.awb = f.awb" + only)

    def count(column):
        return store.rows(f"SELECT COALESCE({column}, 'Unknown') AS name, COUNT(*) n FROM ({one_row_each})"
                          f" GROUP BY name ORDER BY n DESC, name", args)

    by_why = store.rows(f"SELECT why, COUNT(*) n FROM ({flags}) GROUP BY why ORDER BY why", args)
    for r in by_why:
        r["words"] = WHY_WORDS.get(r["why"], r["why"])
    return {"shipments": store.rows(f"SELECT COUNT(*) n FROM ({one_row_each})", args)[0]["n"],
            "by_why": by_why, "by_city": count("city"), "by_reason": count("reason")}
