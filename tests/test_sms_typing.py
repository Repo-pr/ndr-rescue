"""Round 36: replies typed the way phones send them. The reader folds spellings for READING only;
an address that will be saved keeps the customer's own letters."""
from datetime import datetime
import pytest
from app import understand
from app.dates import IST

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)          # a Wednesday


def r(text):
    return understand.read(text, NOW)


@pytest.mark.parametrize("text, day, slot", [
    ("day aftr tmrw noon", 2, "afternoon"),               # BB1: never tomorrow
    ("aftr tmrw evng", 2, "evening"),
    ("day after tmrw mrng", 2, "morning"),
    ("tmrw evng", 1, "evening"),
    ("tomorow morng", 1, "morning"),
    ("tommorow aftrnoon", 1, "afternoon"),
    ("2moro mornin", 1, "morning"),
    ("tmr eve", 1, "evening"),
    ("kl sham", 1, "evening"),
    ("kl shm 6 bje", 1, "evening"),
    ("prso subha", 2, "morning"),
    ("parsu dopeher", 2, "afternoon"),
    ("kallll shaam", 1, "evening"),
    ("tomorrw evning", 1, "evening"),                    # BB6: one or two letters off
    ("tommorrow afternon", 1, "afternoon"),
    ("thrusday morning", 1, "morning"),
    ("kal savere", 1, "morning"),
    ("kal sandhya", 1, "evening"),
    ("कल श्याम को", 1, "evening"),
])
def test_phone_spellings_read_the_right_day_and_time(text, day, slot):
    f = r(text)
    assert f.get("day") == day and f.get("slot") == slot, (text, f)


def test_two_days_each_with_its_own_verb():                    # BB3
    f = r("i am not at home today i will be home tomorrow after 5 pm")
    assert f.get("day") == 1, f


@pytest.mark.parametrize("text, day", [("not today or tomorrow, come friday", 2), ("aaj nahi, kal", 1),
                                       ("kal nahi parso", 2)])
def test_refused_days_still_carry_over(text, day):
    assert r(text).get("day") == day, text


@pytest.mark.parametrize("text", ["msg mt kro", "msg mat kro", "msgs mt bhejo"])
def test_short_opt_outs(text):
    assert r(text).get("stop"), text


def test_short_return():
    assert r("nhi chahiye wapis krdo").get("return")


@pytest.mark.parametrize("text", ["haa", "ha bhai", "hn", "hnji", "jee", "हा", "हां", "aam", "aama", "haaaa"])
def test_typed_yes_forms_are_a_clear_yes(text):
    assert understand.clear_yes(text), text


@pytest.mark.parametrize("text", ["nr metro mall", "metro mall k pass", "metro mall k paas"])
def test_short_landmarks(text):
    a = understand.read_address("Flat 4, Lake Road, " + text + ", 560038")
    assert a and "metro mall" in (a["landmark"] or "").lower(), a


def test_a_yes_word_is_never_a_landmark():
    a = understand.read_address("hn ke paas")
    assert not a or not (a.get("landmark") or "").lower().startswith("hn"), a


@pytest.mark.parametrize("text, kept", [
    ("Flat 2, Sham Nagar, near SBI, 302012", "sham nagar"),
    ("B-4, Eve Homes, near City Mall, 560038", "eve homes"),
    ("House 9, Aj Colony, near post office, 221001", "aj colony"),
    ("12 Kl Road, near Ram Mandir, 400012", "kl road"),
    ("Flat 3, Tmr Towers, near Metro, 560038", "tmr towers"),
])
def test_spellings_are_never_folded_inside_an_address(text, kept):
    a = understand.read_address(text)
    assert kept in (a["line1"] or "").lower(), a


@pytest.mark.parametrize("text", ["we are moving house", "I am in mourning", "the evenings are busy", "Eve Homes"])
def test_ordinary_words_are_not_turned_into_times(text):
    f = r(text)
    assert "slot" not in f, (text, f)
