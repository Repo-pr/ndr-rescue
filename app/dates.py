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


SLOTS = ["morning", "afternoon", "evening"]


def nearest_valid(day_text, slot, now=None):
    """The closest allowed (date, slot) to what the customer asked for.

    - Slot already started today: a later slot today, else tomorrow, same slot.
    - Sunday or outside the window: the closest allowed day, same slot.
    - No slot given: the earliest allowed slot on that day.
    Returns (date_text, slot), or None if nothing is allowed at all.
    """
    now = now or now_ist()
    today = now.date()
    try:
        wanted = date.fromisoformat(day_text) if day_text else today
    except ValueError:
        wanted = today
    slot = slot if slot in SLOTS else None
    days = [today + timedelta(days=i) for i in range(4)]
    # Closest day first; on a tie (one day before or after), the later day.
    days.sort(key=lambda d: (abs((d - wanted).days), -(d - wanted).days))
    for day in days:
        order = [slot] + [s for s in SLOTS if s != slot] if slot else SLOTS
        if day == wanted and slot:
            # Same day: only the asked slot or a later one, never an earlier one.
            order = SLOTS[SLOTS.index(slot):]
        for s in order:
            if check_reattempt(day.isoformat(), s, now) is None:
                return day.isoformat(), s
    return None


def allowed_days(now=None):
    """Days we can still deliver on: today to 3 days ahead, not Sunday, with at
    least one slot that has not started. Used for the day buttons and offers."""
    now = now or now_ist()
    days = [now.date() + timedelta(days=i) for i in range(4)]
    return [d.isoformat() for d in days if any(check_reattempt(d.isoformat(), s, now) is None for s in SLOTS)]


def day_problem(day_text, now=None):
    """Why no slot at all can be booked on this day (SUNDAY, OUT_OF_WINDOW,
    SLOT_PASSED, BAD_DATE), or None if some slot is still allowed."""
    if day_text in allowed_days(now):
        return None
    reasons = [check_reattempt(day_text, s, now) for s in SLOTS]
    for r in ("BAD_DATE", "SUNDAY", "OUT_OF_WINDOW", "SLOT_PASSED"):
        if r in reasons:
            return r
    return reasons[0]


def nearest_days(day_text, now=None, n=2):
    """The n allowed days closest to the one asked for, in date order."""
    try:
        wanted = date.fromisoformat(day_text)
    except (TypeError, ValueError):
        wanted = (now or now_ist()).date()
    days = allowed_days(now)
    days.sort(key=lambda d: (abs((date.fromisoformat(d) - wanted).days), -(date.fromisoformat(d) - wanted).days))
    return sorted(days[:n])
