"""Re-attempt date rules. 'Now' is Wed 23 Dec 2026, 10:00 AM IST (see conftest)."""
from datetime import datetime

from app.dates import IST, check_reattempt

EVENING = datetime(2026, 12, 23, 17, 30, tzinfo=IST)


def test_tomorrow_morning_is_fine():
    assert check_reattempt("2026-12-24", "morning") is None


def test_last_day_of_window_is_fine():
    assert check_reattempt("2026-12-26", "evening") is None      # Saturday, today + 3


def test_sunday_is_refused():
    assert check_reattempt("2026-12-27", "morning") in ("SUNDAY", "OUT_OF_WINDOW")


def test_four_days_ahead_is_refused():
    assert check_reattempt("2026-12-27", "morning", now=datetime(2026, 12, 24, 9, tzinfo=IST)) == "SUNDAY"
    assert check_reattempt("2026-12-28", "morning") == "OUT_OF_WINDOW"


def test_yesterday_is_refused():
    assert check_reattempt("2026-12-22", "morning") == "OUT_OF_WINDOW"


def test_a_slot_that_has_started_today_is_refused():
    # The real TMS accepted this. We must not.
    assert check_reattempt("2026-12-23", "morning", now=EVENING) == "SLOT_PASSED"
    assert check_reattempt("2026-12-23", "afternoon", now=EVENING) == "SLOT_PASSED"
    assert check_reattempt("2026-12-23", "evening", now=EVENING) == "SLOT_PASSED"


def test_a_later_slot_today_is_fine():
    assert check_reattempt("2026-12-23", "afternoon") is None   # 10 AM, afternoon starts at 1 PM


def test_bad_inputs():
    assert check_reattempt("2026-12-24", "night") == "BAD_SLOT"
    assert check_reattempt("24-12-2026", "morning") == "BAD_DATE"
    assert check_reattempt(None, "morning") == "BAD_DATE"
