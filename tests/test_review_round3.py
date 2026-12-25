"""Re-review of 0c0d67b (85/86, 59/60): the two last misses, in English,
Hinglish, Hindi script and Tamil (script and Roman)."""
import pytest

from app.understand import read_address
from tests.test_agent import begin, conv, say


def plan(store, c):
    return conv(store, c)["plan"] or {}


# ---------------------------------------------------------------- a) "yes cancel" answers our return question
@pytest.mark.parametrize("answer", ["yes cancel", "yes, cancel it", "yes return it", "ok cancel",
                                    "haan cancel kar do", "haan return kar do", "हाँ कैंसल करो", "हाँ वापस भेज दो",
                                    "ஆம் ரத்து செய்யுங்கள்", "aama cancel pannunga"])
# A bare "cancel" after the return question now gets the question once more (hard chats A5: the same
# request sent twice must not be the yes). See tests/test_hard_round1.py.
def test_yes_cancel_confirms_the_return(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, "I don't want it")
    assert plan(store, c) == {"action": "rto"} and conv(store, c)["state"] == "confirm"
    say(store, tms, c, answer)
    assert fake.ships["AWB0001"]["status"] == "RTO_CONFIRMED"
    assert fake.writes_sent() == 1


@pytest.mark.parametrize("answer", ["no, don't cancel", "cancel mat karo", "रद्द मत करो", "ரத்து செய்ய வேண்டாம்"])
def test_dont_cancel_does_not_confirm_the_return(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, "I don't want it")
    say(store, tms, c, answer)
    assert fake.writes_sent() == 0


def test_yes_cancel_with_no_return_question_still_asks_first(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, "yes cancel")
    assert plan(store, c) == {"action": "rto"} and fake.writes_sent() == 0


# ---------------------------------------------------------------- b) lead-in words are not the address
@pytest.mark.parametrize("text,line1", [
    ("My house is Flat 4, Rose Apts, near park, pincode 560038", "Flat 4, Rose Apts"),
    ("My home address is 22 Lake Road, near temple, 560041", "22 Lake Road"),
    ("I live at House 9, Hill View, pin 110016", "House 9, Hill View"),
    ("The delivery address is B-17, Green Park, pin 411021", "B-17, Green Park"),
    ("Mera ghar hai House 12, MG Road, pin 110016", "House 12, MG Road"),
    ("mera ghar ka address hai Plot 5, Civil Lines, pin 400013", "Plot 5, Civil Lines"),
    ("मेरा घर है House 3, Sector 5, पिन 400012", "House 3, Sector 5"),
    ("घर का पता है Flat 8, Nehru Nagar, पिन 110016", "Flat 8, Nehru Nagar"),
    ("என் வீடு Door 11, Anna Street, பின்கோடு 560038", "Door 11, Anna Street"),
    ("என் வீட்டு முகவரி 14, Gandhi Road, பின்கோடு 641012", "14, Gandhi Road"),
    ("en veedu Door 7, Temple Street, pin 600017", "Door 7, Temple Street"),
])
def test_lead_in_words_are_not_saved(text, line1):
    assert read_address(text)["line1"] == line1


def test_lead_in_never_reaches_the_tms(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    say(store, tms, c, "My house is Flat 4, Rose Apts, near park, pincode 560038")
    say(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["address"]["line1"] == "Flat 4, Rose Apts"
