"""Tester rounds 13 and 14: menu after a booking, menu number forms, one line while saving,
and the rider-note findings N1 to N5."""
import pytest

from app import agent, understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


@pytest.mark.parametrize("text,n", [("3", "3"), ("option 3", "3"), ("number 4 please", "4"), ("3️⃣", "3"),
                                    ("३", "3"), ("௨", "2"), ("Option 2.", "2")])
def test_menu_number_forms(text, n):
    assert agent.menu_number(text) == n


@pytest.mark.parametrize("text", ["3 baje kal", "I have 3 parcels", "2 din baad", "34", "5"])
def test_not_a_menu_number(text):
    assert agent.menu_number(text) is None


def test_no_full_menu_after_a_booking(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    reply = send(store, tms, c, "asdf qwer zxcv")
    assert "return" not in reply[-1].lower() and "4" in reply[-1]
    send(store, tms, c, "4")
    assert conv(store, c)["state"] == "human" and fake.writes_sent() == 1


def test_a_wish_alone_never_shows_none(store, tms, fake):
    for lang_text in ["call before coming", "aane se pehle call karna", "आने से पहले फोन करना"]:
        c, _ = begin(store, tms, fake)
        reply = send(store, tms, c, lang_text)
        assert "None" not in " ".join(reply), reply


@pytest.mark.parametrize("text", ["he didn't call me before coming", "did he call before coming? no!",
                                  "after 6 gate is locked"])
def test_complaints_are_not_wishes(text):
    w = understand.read(text, FIXED_NOW).get("wishes", [])
    assert "call_before" not in w and not [x for x in w if x.startswith("gate")], (text, w)


def test_sixth_gate_is_a_gate():
    assert "gate:6" in understand.read("come to the 6th gate", FIXED_NOW).get("wishes", [])


def test_neighbour_replaces_guard(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening, leave with guard")
    send(store, tms, c, "give it to my neighbour instead")
    send(store, tms, c, "yes")
    note = fake.ships["AWB0001"]["last_note"]
    assert "neighbour" in note and "guard" not in note


def test_dont_leave_with_guard_removes_the_wish_and_keeps_the_plan(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening, leave with guard")
    send(store, tms, c, "no don't leave it with the guard")
    assert conv(store, c)["plan"]["action"] == "reattempt" and conv(store, c)["state"] == "confirm"
    send(store, tms, c, "yes")
    assert "guard" not in fake.ships["AWB0001"]["last_note"]


def test_cod_guard_mentions_the_cash(store, tms, fake):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "tomorrow evening, leave with guard")
    print(reply[-1])
    assert "cash" in reply[-1].lower()
    assert reply[-1].lower().index("cash") < reply[-1].upper().rindex("YES")


def test_read_back_ends_on_the_question(store, tms, fake):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "tomorrow evening, call before coming")
    assert "rider" in reply[-1].lower()
    assert reply[-1].lower().index("rider") < reply[-1].upper().rindex("YES")


def test_ghanti_mat_bajana_hindi():
    assert "no_bell" in understand.read("घंटी मत बजाना", FIXED_NOW).get("wishes", [])


def test_return_with_a_wish_reads_back_the_return(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "return it, don't ring the bell")
    assert conv(store, c)["plan"]["action"] == "rto"


def test_address_line_does_not_keep_the_wish():
    a = understand.read_address("Flat 7, Palm Court, near SBI, 560038, call before coming")
    assert "call" not in (a.get("line1") or "").lower()


def test_desk_correction_keeps_the_rider_lines(store, tms, fake):
    from app import outbox
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening, call before coming")
    send(store, tms, c, "yes")
    r = outbox.correct(store, tms, "AWB0001", "2026-12-26", "morning", "customer asked", "ritu")
    assert r.result == "done", r
    assert "call the customer before coming" in fake.ships["AWB0001"]["last_note"]


def test_repeated_yes_while_saving_gets_one_line(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    cv = conv(store, c)
    cv["state"] = "processing"
    agent.save(store, cv)
    reply = send(store, tms, c, "yes")
    assert conv(store, c)["state"] == "processing" and len(reply) == 1


@pytest.mark.parametrize("lang_text", ["yes", "ok", "haan", "ஆமா"])
def test_after_a_return_never_says_booked(store, tms, fake, lang_text):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "return it")
    send(store, tms, c, "yes")
    reply = send(store, tms, c, lang_text) + send(store, tms, c, "asdf zxcv")
    joined = " ".join(reply).lower()
    assert "booked" not in joined and "book hai" not in joined, reply
    assert fake.writes_sent() == 1


def test_after_a_booking_the_line_names_the_day(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    reply = send(store, tms, c, "asdf zxcv")
    assert "Thu 24 Dec" in reply[-1] and "4" in reply[-1]


@pytest.mark.parametrize("text", ["he didn't call me before coming", "your boy did not call me",
                                  "call bhi nahi kiya", "फोन भी नहीं किया"])
def test_didnt_call_me_is_a_dispute_then_a_day_books(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, text)
    assert conv(store, c)["state"] != "human"
    reply = send(store, tms, c, "tomorrow evening")
    assert reply and fake.writes_sent() == 0
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1
    assert store.rows("SELECT 1 FROM attempt_flags WHERE why='disputed'")


def test_actually_no_while_saving_goes_to_a_person_and_says_so(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    cv = conv(store, c); cv["state"] = "processing"; agent.save(store, cv)
    reply = send(store, tms, c, "actually no")
    assert conv(store, c)["state"] == "human" and "already being sent" in reply[-1]


def test_after_a_return_a_new_day_never_mentions_a_booked_delivery(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "return it")
    send(store, tms, c, "yes")
    reply = send(store, tms, c, "Sunday")
    assert "back to the seller" in reply[-1] and "booked" not in reply[-1].lower()


@pytest.mark.parametrize("text", ["Kisi person se baat", "किसी व्यक्ति से बात", "ஒருவரிடம் பேச வேண்டும்",
                                  "kisi insaan se baat karni hai"])
def test_key_9_in_every_language_asks_for_a_person(text):
    assert understand.read(text, FIXED_NOW).get("handoff")


@pytest.mark.parametrize("text,slot", [
    ("delivery wale aadmi se baat ho gayi, kal subah bhejo", "morning"),
    ("mere aadmi se baat hui thi courier ki, kal shaam ko aana", "evening"),
    ("मेरी डिलीवरी वाले आदमी से बात हुई, कल सुबह भेजो", "morning"),
    ("डिलीवरी वाले व्यक्ति से बात नहीं हुई, कल शाम आइए", "evening"),
    ("kisi aadmi se baat nahi karni, bas kal dopahar bhej do", "afternoon"),
])
def test_talking_about_a_talk_is_not_asking_for_a_person(text, slot):
    found = understand.read(text, FIXED_NOW)
    assert not found.get("handoff") and found.get("slot") == slot, found


@pytest.mark.parametrize("text", ["kisi insaan se baat karni hai", "kisi vyakti se baat karwao", "किसी व्यक्ति से बात करनी है",
                                  "ஒருவரிடம் பேச வேண்டும்", "Talk to a person"])
def test_asking_for_a_person_still_works(text):
    assert understand.read(text, FIXED_NOW).get("handoff"), text


@pytest.mark.parametrize("text", [
    "I want to speak to someone", "customer care se baat karni hai", "bot nahi, human chahiye",
    "nobody answers! do not ignore me, I need a human", "mujhe samajh nahi aa raha, kisi insaan se baat karwao",
    "मुझे समझ नहीं आ रहा, किसी व्यक्ति से बात कराइए", "ye sab nahi chahiye, mujhe agent se baat karni hai"])
def test_asking_for_a_person_in_ordinary_words(text):
    found = understand.read(text, FIXED_NOW)
    assert found.get("handoff") and not found.get("return"), (text, found)


@pytest.mark.parametrize("text,slot", [("don't call me, deliver tomorrow evening", "evening"),
                                       ("call mat karna, kal subah bhej do", "morning"),
                                       ("kisi se baat nahi karni, kal shaam bhejo", "evening")])
def test_not_wanting_a_call_or_a_person_keeps_the_slot(text, slot):
    found = understand.read(text, FIXED_NOW)
    assert not found.get("handoff") and found.get("slot") == slot, (text, found)


def test_stop_then_a_day_and_time_asks_first():
    found = understand.read("Stop. Wrong day. Friday evening", FIXED_NOW)
    assert found.get("stop_unsure") and not found.get("stop")
    assert understand.read("STOP", FIXED_NOW).get("stop") and understand.read("Stop messaging me from today", FIXED_NOW).get("stop")


def test_address_drops_a_day_in_front_and_not_the_old_one_at_the_end():
    a = understand.read_address("Tomorrow evening at Flat 7, Lake Road, near Metro Mall 560038 not the old one")
    assert a["line1"] == "Flat 7, Lake Road" and a["landmark"] == "Metro Mall"


def test_address_keeps_no_stray_marks():
    assert understand.read_address("Flat 7; Lake Road;, near Metro Mall; 560038")["line1"] == "Flat 7, Lake Road"
    assert not understand.read_address("Flat 7, Lake Road, Bengaluru -, near Metro Mall, 560038")["line1"].endswith("-")


def test_correcting_the_street_before_yes_never_saves_the_old_line(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "Flat 7, Lake Road, near Metro Mall, 560038")
    reply = send(store, tms, c, "the road is Hill Road, not Lake Road")
    send(store, tms, c, "yes")
    assert fake.writes_sent() == 0 and "full" in reply[-1].lower()


@pytest.mark.parametrize("text", ["get me your manager", "connect to executive", "आपके मैनेजर से बात करनी है",
                                  "customer support ka number do, baat karni hai", "customer care kitta pesanum"])
def test_more_ways_to_ask_for_a_person(text):
    assert understand.read(text, FIXED_NOW).get("handoff"), text


def test_talking_already_happened_still_books():
    found = understand.read("customer care se baat ho gayi thi, parso shaam", FIXED_NOW)
    assert not found.get("handoff") and found.get("slot") == "evening"


def _brand(store, actions):
    from app import brands
    brands.save(store, "Plum", "friendly", actions, ["en", "hinglish", "hi", "ta"])


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_openings_never_offer_what_the_brand_switched_off(store, tms, fake, lang):
    _brand(store, ["reattempt", "address"])
    for reason, word in (("CUSTOMER_REFUSED", "return"), ("COD_NOT_READY", "online")):
        c, first = begin(store, tms, fake, reason=reason, lang=lang)
        en = first[0].en if hasattr(first[0], "en") else first[0]
        assert word not in en.lower(), (reason, lang, en)


def test_menu_leaves_out_a_switched_off_choice_without_renumbering(store, tms, fake):
    _brand(store, ["reattempt", "address", "prepaid"])
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "zzzz qqqq")
    assert "3 return" not in reply[-1] and "1 another day" in reply[-1] and "4 talk to a person" in reply[-1]
