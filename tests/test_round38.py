"""Round 38: one rule for YES (CC2), and names that sound like a time (CC1)."""
from datetime import datetime
import pytest
from app import understand
from app.dates import IST

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)


def r(text):
    return understand.read(text, NOW)


@pytest.mark.parametrize("text", ["haa", "hmm haan", "haan g", "ha krdo", "hn krdo", "हांजी", "ஆமாங்க", "aamaam",
                                  "ye", "y", "haaaa", "hnji"])
def test_every_word_a_yes_word_is_a_yes(text):
    f = r(text)
    assert f.get("yes") and not f.get("no") and understand.clear_yes(text), (text, f)


@pytest.mark.parametrize("text", ["haa lekin subah", "haa nahi", "hn ruko", "haa?", "thanks", "please", "yes?"])
def test_anything_else_is_not_a_clear_yes(text):
    f = r(text)
    assert not (f.get("yes") and not f.get("no") and understand.clear_yes(text)), (text, f)


def test_a_plain_haa_after_a_hinglish_read_back_books(store, tms, fake):
    from tests.test_round13_14 import begin, send
    c, _ = begin(store, tms, fake, lang="hinglish")
    send(store, tms, c, "kal shaam")
    reply = send(store, tms, c, "haa")
    assert fake.bookings("AWB0001") == 1, reply


@pytest.mark.parametrize("text, slot", [
    ("Shyam bhaiya ko de dena kal subah", "morning"),
    ("mera naam Shyam hai, kal dopahar aana", "afternoon"),
    ("श्याम को दे देना, कल सुबह", "morning"),
    ("my mom Sandhya is at home tomorrow morning", "morning"),
    ("Subha didi ghar pe hai, kal shaam", "evening"),
])
def test_names_that_sound_like_a_time_are_names(text, slot):
    f = r(text)
    assert f.get("day") == 1 and f.get("slot") == slot, (text, f)


@pytest.mark.parametrize("text", ["Shyam here. When will it come?", "Shyam ko de dena kal", "Sandhya ghar pe hai"])
def test_a_name_alone_gives_no_time(text):
    assert "slot" not in r(text), text


@pytest.mark.parametrize("text, slot", [("kal shyam ko", "evening"), ("aaj sham 7 baje", "evening"),
                                        ("कल श्याम को", "evening"), ("sham", "evening"), ("sham 6 baje", "evening"),
                                        ("kal sandhya", "evening"), ("kal suba", "morning"), ("prso subha", "morning")])
def test_the_same_words_after_a_day_or_alone_are_a_time(text, slot):
    assert r(text).get("slot") == slot, text
