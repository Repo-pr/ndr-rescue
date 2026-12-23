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
