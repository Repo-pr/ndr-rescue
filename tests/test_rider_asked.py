"""Plan item B / round 40 DD2: the rider asked for extra money, an OTP or a personal UPI. A report, never a switch
to paying online: the customer is told what not to do, the attempt is flagged, and a person takes it."""
import pytest
from datetime import datetime
from app import agent, understand
from app.dates import IST
from tests.test_after_booking import begin, send

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
REPORTS = [("en", "he said pay on his personal gpay number"), ("en", "your rider asked for my OTP"),
           ("en", "courier wants tip"), ("en", "boy said scan his QR"), ("en", "delivery boy asked for 100 extra"),
           ("hinglish", "rider ne extra paise maange"), ("hinglish", "delivery wala OTP maang raha tha"),
           ("hi", "डिलीवरी वाला ज़्यादा पैसे मांग रहा है"), ("ta", "கூரியர் OTP கேட்டார்")]


@pytest.mark.parametrize("lang, text", REPORTS)
def test_a_report_is_passed_to_a_person_with_a_warning(store, tms, fake, lang, text):
    fake.ndrs["AWB0001"]["cod_amount"] = 499
    c, _ = begin(store, tms, fake, lang=lang, reason="COD_NOT_READY")
    reply = send(store, tms, c, text)
    send(store, tms, c, {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}[lang])
    conv = agent.load(store, c)
    assert conv["state"] == "human", (text, reply)
    assert "499" in getattr(reply[0], "en", str(reply[0])) and "OTP" in getattr(reply[0], "en", str(reply[0]))
    assert len(fake.ships["AWB0001"]["timeline"]) == 1                   # nothing written, no prepaid switch
    assert store.rows("SELECT why FROM attempt_flags WHERE awb='AWB0001'")[0]["why"] == "money_asked"


@pytest.mark.parametrize("text, key", [("I'll pay by gpay", "prepaid"), ("ok send payment link, i will pay by upi", "prepaid"),
                                       ("can I pay the rider by UPI?", "question")])
def test_paying_online_and_questions_still_work(text, key):
    f = understand.read(text, NOW)
    assert f.get(key) and f.get("handoff") != "courier_extra_money", (text, f)


@pytest.mark.parametrize("text", ["delivery boy said he will come tomorrow evening", "my husband said he will pay by gpay",
                                  "bhaiya ne bola kal aayenge"])
def test_other_things_a_rider_said_are_not_reports(text):
    assert understand.read(text, NOW).get("handoff") != "courier_extra_money", text


KK = [("hinglish", "kisi ne call karke otp maanga"), ("hi", "कोई ओटीपी माँग रहा है"), ("ta", "ஓடிபி கேட்கிறாங்க"),
      ("en", "I already gave him the OTP but no parcel came"), ("en", "someone from your company sent a qr code to pay, is it real?"),
      ("hinglish", "ek link aaya hai pay karne ka, aapne bheja?"), ("en", "agent demanding fifty rupees more"),
      ("hinglish", "pehle 50 de phir parcel"), ("hinglish", "100 rupay alag se"), ("en", "he wanted a tip"),
      ("hi", "उसने अपने नंबर पर पैसे भेजने को कहा"), ("ta", "தன் நம்பருக்கு பணம் அனுப்ப சொன்னார்"), ("en", "what is the code on my sms")]


@pytest.mark.parametrize("lang, text", KK)
def test_more_ways_to_report_an_otp_or_money_ask(lang, text):
    assert understand.read(text, NOW).get("handoff") == "courier_extra_money", text


@pytest.mark.parametrize("text", ["Flat 100 more road, near SBI, 560038", "2 more days please", "send the payment link",
                                  "my agent will collect it tomorrow", "pehle call karna"])
def test_look_alikes_are_not_reports(text):
    assert understand.read(text, NOW).get("handoff") != "courier_extra_money", text


def test_the_otp_advice_allows_a_real_otp_at_the_door(store, tms, fake):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "your rider asked for my OTP")
    assert "only with the rider at your door, after you have the parcel" in reply[0].en
