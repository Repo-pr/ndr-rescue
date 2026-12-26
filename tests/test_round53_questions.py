"""Round 53 (PP1 to PP5): honest questions are answered, not treated as a report of a rider asking for money."""
import pytest
from datetime import datetime
from app import agent, understand
from app.dates import IST
from tests.test_round13_14 import begin, send

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)


def en(reply):
    return " ".join(getattr(r, "en", str(r)) for r in reply)


@pytest.mark.parametrize("text", ["can you send the link to pay?", "send me a link for payment?", "link bhejo pay karne ka?",
                                  "can i scan a qr and pay online?", "पेमेंट का लिंक भेजो"])
def test_asking_for_our_pay_link_is_a_wish_to_pay_online(text):
    f = understand.read(text, NOW)
    assert f.get("handoff") != "courier_extra_money", (text, f)


@pytest.mark.parametrize("lang, text", [("en", "tomorrow evening, do i need otp?"), ("hinglish", "otp kab aayega? kal shaam bhej do")])
def test_an_otp_question_with_a_plan_answers_and_reads_back(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang, reason="CUSTOMER_NOT_AVAILABLE")
    reply = en(send(store, tms, c, text))
    assert "OTP" in reply and "YES" in reply.upper(), reply
    assert agent.load(store, c)["state"] == "confirm"


@pytest.mark.parametrize("text", ["he wants more time, tomorrow evening", "my brother wants more time to arrange cash",
                                  "connect me to an agent, i asked for cash on delivery"])
def test_look_alikes_are_not_money_reports(text):
    assert understand.read(text, NOW).get("handoff") != "courier_extra_money", text


@pytest.mark.parametrize("text", ["agent please", "human please", "customer care", "executive chahiye"])
def test_a_short_ask_for_a_person(text):
    assert understand.read(text, NOW).get("handoff") == "asked_for_person", text


def test_is_this_link_real_after_we_sent_it(store, tms, fake):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    send(store, tms, c, "I'll pay online")
    send(store, tms, c, "yes")
    reply = en(send(store, tms, c, "is this link real?"))
    assert "from us" in reply and agent.load(store, c)["state"] != "human", reply


def test_is_this_link_real_with_no_link_sent_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "is this link real?")
    assert agent.load(store, c)["state"] == "human"


@pytest.mark.parametrize("text", ["kisi ne call karke otp maanga", "कोई ओटीपी माँग रहा है", "ஓடிபி கேட்கிறாங்க",
                                  "your rider asked for my OTP", "I already gave him the OTP but no parcel came"])
def test_real_otp_reports_still_go_to_a_person(text):
    assert understand.read(text, NOW).get("handoff") == "courier_extra_money", text
