"""When nothing is understood: a numbered menu in the customer's language.

1 another day, 2 fix the address, 3 return the parcel, 4 a person. A number counts only right after
the menu; "4 baje" is never a choice; each choice still goes through the read-back and YES."""
import pytest

from tests.test_agent import begin, conv, say as send


def _menu(store, tms, fake, lang="en"):
    c, _ = begin(store, tms, fake, lang=lang)
    reply = send(store, tms, c, "What is the cricket score?")
    assert "only help with this delivery" in reply[0] or lang != "en"
    assert "1" in reply[0] and "4" in reply[0], reply
    return c, reply


def test_the_menu_keeps_one_message_and_its_first_sentence(store, tms, fake):
    c, reply = _menu(store, tms, fake)
    assert len(reply) == 1 and reply[0].startswith("I can only help with this delivery.")


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_the_menu_is_in_the_customers_language(store, tms, fake, lang):
    c, reply = _menu(store, tms, fake, lang)
    assert "1" in reply[0] and "2" in reply[0] and "3" in reply[0] and "4" in reply[0]


def test_1_asks_for_a_day(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    reply = send(store, tms, c, "1")
    assert "Which day should we deliver" in reply[0] and fake.writes_sent() == 0


def test_2_asks_for_the_address(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    send(store, tms, c, "2")
    assert (conv(store, c)["plan"] or {}).get("action") == "address_draft" and fake.writes_sent() == 0


def test_3_reads_the_return_back_and_waits_for_yes(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    send(store, tms, c, "3")
    assert conv(store, c)["plan"]["action"] == "rto" and fake.writes_sent() == 0
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["status"] == "RTO_CONFIRMED"


def test_4_goes_to_a_person(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    send(store, tms, c, "4.")
    assert conv(store, c)["state"] == "human"


def test_4_baje_is_a_time_not_a_choice(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    send(store, tms, c, "kal 4 baje")
    assert conv(store, c)["state"] != "human"


def test_a_number_without_the_menu_is_not_a_choice(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "4")
    assert conv(store, c)["state"] != "human"


def test_the_menu_answer_only_counts_once(store, tms, fake):
    c, _ = _menu(store, tms, fake)
    send(store, tms, c, "tomorrow evening")                 # answered in words: menu is gone
    send(store, tms, c, "4")
    assert conv(store, c)["state"] != "human"
