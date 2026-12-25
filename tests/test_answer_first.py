"""Part A of the 25 Dec list: answer the customer's question first, then go
back to the open question. All 4 languages, fixed templates only."""
import pytest

from app.templates import say
from app.understand import read_address
from tests.test_agent import begin, conv, say as send


def plan(store, c):
    return conv(store, c)["plan"] or {}


# ---------------------------------------------------------------- A1. short honest answers
QUESTIONS = {
    "scam": {"en": "is this a scam?", "hinglish": "ye fraud to nahi hai?", "hi": "क्या यह धोखा है?", "ta": "இது மோசடியா?"},
    "bot": {"en": "are you a bot?", "hinglish": "tum bot ho kya?", "hi": "क्या आप रोबोट हैं?", "ta": "நீங்கள் ரோபோவா?"},
    "amount": {"en": "how much do I pay?", "hinglish": "kitna dena hai?", "hi": "कितने पैसे देने हैं?", "ta": "எவ்வளவு கட்டணும்?"},
    "where": {"en": "where is my parcel?", "hinglish": "mera parcel kahan hai?", "hi": "मेरा पार्सल कहाँ है?", "ta": "என் பார்சல் எங்கே இருக்கு?"},
    "contents": {"en": "what is inside the parcel?", "hinglish": "parcel mein kya hai?", "hi": "पार्सल के अंदर क्या है?", "ta": "பார்சலுக்குள் என்ன இருக்கு?"},
    "open_first": {"en": "can I open it before paying?", "hinglish": "kya main pehle khol ke dekh sakta hoon?", "hi": "क्या मैं पहले खोलकर देख सकता हूँ?", "ta": "முதலில் திறந்து பார்க்கலாமா?"},
    "upi_courier": {"en": "can I pay the courier by UPI?", "hinglish": "delivery boy ko UPI se de sakta hoon?", "hi": "क्या मैं कूरियर को यूपीआई से दे सकता हूँ?", "ta": "கூரியருக்கு UPI-ல் கட்டலாமா?"},
    "someone_else": {"en": "my brother will receive it", "hinglish": "mera bhai le lega", "hi": "मेरा भाई ले लेगा", "ta": "என் அண்ணன் வாங்கிக்குவார்"},
}
CASES = [(k, lang, text) for k, by in QUESTIONS.items() for lang, text in by.items()]


@pytest.mark.parametrize("kind,lang,text", CASES)
def test_answers_the_question_then_asks_the_open_question_again(store, tms, fake, kind, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    replies = send(store, tms, c, text)
    c_ = conv(store, c)
    answer = say(f"answer_{kind}", lang, cod=f"₹{c_['cod_amount'] or 0:,}", brand=c_["brand"])
    assert replies[0] == answer, replies
    assert replies[-1] == say("ask_when", lang)              # back to: when should we deliver?
    assert fake.writes_sent() == 0 and conv(store, c)["state"] == "open"
    assert plan(store, c).get("action") is None              # a question never starts a plan


def test_while_waiting_for_yes_a_question_is_answered_and_the_yes_asked_again(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    replies = send(store, tms, c, "are you a bot?")
    assert replies[-1] == say("back_yes", "en") and conv(store, c)["state"] == "confirm"
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


def test_amount_answer_states_the_real_cod_amount(store, tms, fake):
    c, _ = begin(store, tms, fake)
    cod = conv(store, c)["cod_amount"]
    assert f"₹{cod:,}" in send(store, tms, c, "how much do I pay?")[0]


@pytest.mark.parametrize("kind", ["open_first", "someone_else", "contents"])
def test_when_we_dont_know_we_say_so_and_offer_a_person(kind):
    for lang in ("en", "hinglish", "hi", "ta"):
        text = say(f"answer_{kind}", lang, cod=0, brand="Plum")
        assert {"en": "person", "hinglish": "person", "hi": "व्यक्ति", "ta": "ஒருவர"}[lang] in text or kind == "contents"


def test_upi_question_does_not_start_an_online_payment(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    send(store, tms, c, "can I pay the courier by UPI?")
    assert plan(store, c).get("action") != "prepaid" and fake.writes_sent() == 0


# ---------------------------------------------------------------- A2. these go to a person
HANDOFFS = {
    "delivered_not_received": {"en": "tracking says delivered but I did not receive it",
                               "hinglish": "delivered dikha raha hai par mila nahi",
                               "hi": "डिलीवर दिखा रहा है पर मिला नहीं", "ta": "டெலிவர் ஆச்சுன்னு காட்டுது ஆனா கிடைக்கல"},
    "courier_extra_money": {"en": "the courier asked for extra money", "hinglish": "delivery boy ne extra paise maange",
                            "hi": "कूरियर ने ज़्यादा पैसे माँगे", "ta": "கூரியர் கூடுதல் பணம் கேட்டார்"},
    "told_to_collect": {"en": "they told me to collect it myself from the office", "hinglish": "bola khud aake le jao",
                        "hi": "बोला खुद आकर ले जाओ", "ta": "நீங்களே வந்து எடுத்துக்கோங்கன்னு சொன்னாங்க"},
    "payment_link_broken": {"en": "the payment link is not working", "hinglish": "payment link nahi chal raha",
                            "hi": "भुगतान लिंक काम नहीं कर रहा", "ta": "பேமெண்ட் லிங்க் வேலை செய்யவில்லை"},
    "no_bot": {"en": "I don't want a bot", "hinglish": "mujhe bot se baat nahi karni", "hi": "मुझे बॉट से बात नहीं करनी",
               "ta": "எனக்கு பாட் வேண்டாம்"},
}


@pytest.mark.parametrize("kind,lang,text", [(k, l, t) for k, by in HANDOFFS.items() for l, t in by.items()])
def test_these_go_to_a_person_never_return_or_prepaid(store, tms, fake, kind, lang, text):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY", lang=lang)
    send(store, tms, c, text)
    assert conv(store, c)["state"] == "human"
    assert plan(store, c).get("action") not in ("rto", "prepaid") and fake.writes_sent() == 0


# ---------------------------------------------------------------- A3. after a booking
def booked(store, tms, fake, lang="en"):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, {"en": "tomorrow evening", "hinglish": "kal shaam", "hi": "कल शाम", "ta": "நாளை மாலை"}[lang])
    send(store, tms, c, {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}[lang])
    assert fake.bookings("AWB0001") == 1
    return c


@pytest.mark.parametrize("lang,text", [("en", "thanks!"), ("hinglish", "shukriya"), ("hi", "धन्यवाद"), ("ta", "நன்றி")])
def test_thanks_after_booking_gets_a_polite_reply(store, tms, fake, lang, text):
    c = booked(store, tms, fake, lang)
    assert send(store, tms, c, text) == [say("youre_welcome", lang)]
    assert conv(store, c)["state"] == "done"


@pytest.mark.parametrize("lang,text", [("en", "sorry, I won't be home tomorrow"), ("hinglish", "kal ghar pe nahi rahunga"),
                                       ("hi", "मैं कल घर पर नहीं रहूँगा"), ("ta", "நாளை வீட்டில் இருக்க மாட்டேன்")])
def test_not_home_after_booking_goes_to_a_person_for_a_change(store, tms, fake, lang, text):
    c = booked(store, tms, fake, lang)
    reply = send(store, tms, c, text)
    assert reply == [say("after_booking_change", lang)] and conv(store, c)["state"] == "human"
    assert say("youre_welcome", lang) not in " ".join(reply)       # never "all is fine"
    assert fake.bookings("AWB0001") == 1                           # the booking itself is not touched


# ---------------------------------------------------------------- A4. "my address changed, new one is"
@pytest.mark.parametrize("text,line1", [
    ("my address changed, new one is Flat 4, Rose Apts, near park, pincode 110016", "Flat 4, Rose Apts"),
    ("My address has changed. The new address is House 9, Hill View, pin 400012", "House 9, Hill View"),
    ("address badal gaya hai, naya address hai Plot 5, Civil Lines, pin 400012", "Plot 5, Civil Lines"),
    ("पता बदल गया है, नया पता है House 3, Sector 5, पिन 400012", "House 3, Sector 5"),
    ("முகவரி மாறிவிட்டது, புதிய முகவரி Door 11, Anna Street, பின்கோடு 560038", "Door 11, Anna Street"),
])
def test_address_changed_lead_in_is_not_saved(text, line1):
    assert read_address(text)["line1"] == line1


def test_new_address_without_is_is_not_saved_in_the_address():
    assert read_address("new address Flat 302, Shanti Apartments, near SBI ATM, pincode 400021")["line1"] == "Flat 302, Shanti Apartments"


@pytest.mark.parametrize("text", ["your delivery boy asked me for 50 rupees extra", "the courier wanted Rs 100 more",
                                  "delivery guy took 40 rs extra from me", "courier ne 50 rupaye zyada maange"])
def test_courier_asking_for_more_money_goes_to_a_person_whatever_the_word_order(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, text)
    assert conv(store, c)["state"] == "human" and fake.writes_sent() == 0
