"""Round 54 QQ1: the same yes sent again and again after a booking never sends the chat to a person."""
import pytest
from app import agent
from tests.test_round13_14 import begin, send


@pytest.mark.parametrize("lang, yes", [("en", "yes"), ("hinglish", "haan"), ("hi", "हाँ"), ("ta", "ஆம்")])
def test_repeated_yes_after_done(store, tms, fake, lang, yes):
    c, _ = begin(store, tms, fake, lang=lang, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    for _ in range(6):
        send(store, tms, c, yes)
    assert agent.load(store, c)["state"] == "done"
    assert fake.bookings("AWB0001") == 1
