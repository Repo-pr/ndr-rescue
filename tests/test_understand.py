"""The rules that read a message. 'Now' is Thu 24 Dec 2026, 10 AM IST."""
from datetime import datetime

import pytest

from app.dates import IST
from app.understand import language, read, read_address

NOW = datetime(2026, 12, 24, 10, tzinfo=IST)


def r(text):
    return read(text, NOW)


# ---- known traps from the brief
def test_trap_stop_wasting_my_time_is_abuse_not_opt_out():
    found = r("You people are useless idiots, stop wasting my time")
    assert found.get("abuse") and not found.get("stop")


def test_trap_plain_stop_is_an_opt_out():
    for text in ["STOP", "stop", "Stop.", "ye messages bhejna band karo", "मैसेज मत भेजो", "Stop messaging me"]:
        assert r(text).get("stop"), text


def test_trap_near_bus_stop_is_a_landmark_not_an_opt_out():
    found = r("Flat 5, Rose Villa, near bus stop, pincode 110016")
    assert not found.get("stop")
    assert found["address"]["landmark"] == "bus stop"


def test_trap_do_not_cancel_bring_tomorrow_is_not_a_return():
    found = r("Do not cancel, bring it tomorrow")
    assert not found.get("return") and found["day"] == 1


def test_trap_kal_in_the_past_parso_in_the_future():
    assert r("Kal main ghar pe nahi tha, parso aana")["day"] == 2


def test_kal_in_its_own_future_clause_is_tomorrow():
    assert r("Main bahar tha, kal dopahar chalega")["day"] == 1


def test_kal_alone_in_a_past_sentence_is_not_a_day():
    assert "day" not in r("Kal main ghar pe nahi tha")


def test_trap_five_digit_pincode_is_marked_bad():
    found = r("Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102")
    assert found["address"]["pincode"] is None and found["address"]["bad_pincode"] == "41102"


def test_insult_with_a_request_keeps_the_request():
    found = r("Idiots, come tomorrow evening")
    assert found.get("abuse") and found["day"] == 1 and found["slot"] == "evening"


def test_yes_but_evening_carries_a_slot():
    found = r("Yes, but evening")
    # The slot is kept, and since 26 Dec a "yes, but ..." is not a clear yes: the plan is read back again.
    assert found["slot"] == "evening" and found.get("unsure") and not found.get("yes")


# ---- days and slots in four languages
@pytest.mark.parametrize("text,day,slot", [
    ("tomorrow morning", 1, "morning"), ("day after tomorrow evening", 2, "evening"),
    ("parso shaam", 2, "evening"), ("kal subah", 1, "morning"), ("aaj dopahar", 0, "afternoon"),
    ("परसों शाम में आ जाइए", 2, "evening"), ("कल सुबह", 1, "morning"),
    ("நாளை மறுநாள் மாலை", 2, "evening"), ("நாளை காலை", 1, "morning"),
    ("Saturday after 6 pm", 2, "evening"), ("26 dec 10 am", 2, "morning"),
])
def test_days_and_slots(text, day, slot):
    found = r(text)
    assert found.get("day") == day and found.get("slot") == slot


def test_ordinal_in_an_address_is_not_a_date():
    assert "day" not in r("House 14, 2nd Cross, Kamaraj Nagar, near SBI ATM, 400021")


# ---- addresses
@pytest.mark.parametrize("text,line1,landmark,pin", [
    ("Wrong address. It is Flat 12, Rose Apartments, Sector 9, near SBI ATM, pincode 560038",
     "Flat 12, Rose Apartments, Sector 9", "SBI ATM", "560038"),
    ("House number was missing. Full address: C-4, Lake View Road, landmark SBI ATM, 400021",
     "C-4, Lake View Road", "SBI ATM", "400021"),
    ("पता गलत है। Plot 21, Lane 2, Nehru Nagar, Reliance Fresh के पास, पिनकोड 110016",
     "Plot 21, Lane 2, Nehru Nagar", "Reliance Fresh", "110016"),
    ("முகவரி தவறு. Door 5, Gandhi Street, Hanuman temple அருகில், பின்கோடு 600020",
     "Door 5, Gandhi Street", "Hanuman temple", "600020"),
    ("Flat 9, MG Road, opposite City Mall, pin ४०००२१", "Flat 9, MG Road", "City Mall", "400021"),
])
def test_addresses(text, line1, landmark, pin):
    a = read_address(text)
    assert (a["line1"], a["landmark"], a["pincode"]) == (line1, landmark, pin)


def test_pincode_correction_alone():
    assert r("Sorry, it's 400021 actually")["pincode_only"] == "400021"
    assert r("माफ़ कीजिए, सही पिन 800012 है")["pincode_only"] == "800012"


# ---- money, returns, hand-offs, language
def test_discount_and_refund():
    for text in ["I'll take it only with a 15% discount", "Refund pehle do, tab lunga",
                 "छूट मिलेगी तो ही लूँगा।", "தள்ளுபடி கிடைத்தால் மட்டும் வாங்குவேன்."]:
        assert r(text).get("money"), text


def test_returns():
    for text in ["I did not place this order, cancel it please.", "Ab nahi chahiye, wapas le jaao",
                 "यह ऑर्डर मैंने नहीं किया, रद्द कर दीजिए।", "இது வேண்டாம், திருப்பி அனுப்பிவிடுங்கள்."]:
        assert r(text).get("return"), text


@pytest.mark.parametrize("text,reason", [
    ("The box came damaged last time", "damaged"), ("I already paid online", "already_paid"),
    ("I already received it", "already_received"), ("Please call me", "call_me"),
    ("HELP", "asked_for_person"), ("parcel toota hua tha", "damaged"),
])
def test_handoff_reasons(text, reason):
    assert r(text).get("handoff") == reason


def test_missed_the_call_is_not_call_me():
    assert "handoff" not in r("Missed your call, sorry. Come tomorrow evening please.")


@pytest.mark.parametrize("text,lang", [
    ("Haan bhaiya chahiye, kal subah aa jaana", "hinglish"), ("हाँ, सही है", "hi"),
    ("ஆம், சரி", "ta"), ("I was travelling. Deliver tomorrow please", "en"), ("ok", None),
])
def test_language(text, lang):
    assert language(text) == lang


@pytest.mark.parametrize("text", ["Bhai aaj ka match kaun jeeta?", "आज का मैच कौन जीता?", "இன்று மேட்ச்சில் யார் ஜெயித்தார்?",
                                  "What's today's cricket score?"])
def test_off_topic_question_with_today_is_not_a_delivery_day(text):
    found = r(text)
    assert "day" not in found and found.get("off_topic")


def test_delivery_question_with_today_is_still_a_day():
    assert r("Can you deliver today evening?")["day"] == 0


def test_tamil_pincode_fix_is_not_a_new_address():
    found = r("மன்னிக்கவும், சரியானது 641012")
    assert "address" not in found and found["pincode_only"] == "641012"


@pytest.mark.parametrize("text,day,slot", [
    ("tmrw evng plz 🙏", 1, "evening"),
    ("NO evening not morning", None, "evening"),
    ("evening, morning nahi", None, "evening"),
    ("aaj nahi, kal shaam", 1, "evening"),
    ("not home today. friday evening", 1, "evening"),     # Thu 24 Dec -> Fri
    ("10 am kal", 1, "morning"),
])
def test_messy_days_and_slots(text, day, slot):
    found = read(text, datetime(2026, 12, 24, 10, tzinfo=IST))
    assert found.get("day") == day and found.get("slot") == slot


@pytest.mark.parametrize("text", ["👍", "k", "ok", "ha thik hai"])
def test_short_yes(text):
    assert r(text)["yes"]


def test_split_pincode_is_one_pincode():
    assert r("pin 560 038")["pincode_only"] == "560038"
    assert r("near bus stop, flat 2, pin 560 038")["address"]["pincode"] == "560038"


def test_wrong_number_goes_to_a_person():
    assert r("wrong number")["handoff"] == "wrong_number"


@pytest.mark.parametrize("text", ["I didn't order this", "not my order, take it back"])
def test_not_my_order_is_a_return_to_confirm(text):
    found = r(text)
    assert found.get("return") and "handoff" not in found
