"""Date rules for a re-attempt, in India time (IST).

The TMS checks the 3-day window and the slot name. The probe showed it does
NOT check two things, so we do: a slot that has already started today, and
(in outbox.py) a re-attempt after a confirmed return.
"""
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

# When each slot starts, in IST hours. ASSUMPTION: the brief gives no times,
# so this is a question for Ritu. Today's slot is allowed only before it starts.
SLOT_START = {"morning": 9, "afternoon": 13, "evening": 17}


def now_ist():
    return datetime.now(IST)


def check_reattempt(day_text, slot, now=None):
    """Return None if the re-attempt is allowed, else a short reason code."""
    now = now or now_ist()
    if slot not in SLOT_START:
        return "BAD_SLOT"
    try:
        day = date.fromisoformat(day_text)
    except (TypeError, ValueError):
        return "BAD_DATE"
    today = now.date()
    if not today <= day <= today + timedelta(days=3):
        return "OUT_OF_WINDOW"
    if day.weekday() == 6:                     # Monday is 0, Sunday is 6
        return "SUNDAY"
    if day == today and now.hour >= SLOT_START[slot]:
        return "SLOT_PASSED"
    return None
