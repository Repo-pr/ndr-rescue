"""Rules that read one customer message and pull out what it says.

No AI here. Every rule is a plain pattern you can read and test. Step 7 adds
an AI model, but only for messages these rules cannot read.

read(text, now) returns a dict such as:
    {"day": 2, "slot": "evening"}                       a new delivery time
    {"address": {...}}                                  a corrected address
    {"stop": True}                                      opt out of messages
    {"yes": True} / {"no": True}                        an answer to "is this right?"
"""
import re
import unicodedata
from datetime import timedelta

from app.tms import NATIVE_DIGITS

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")

# Roman-script Hindi words. Only words that are NOT also English words,
# so "do", "to" or "hi" never turn an English message into Hinglish.
HINGLISH_WORDS = {
    "hai", "hain", "nahi", "nahin", "nai", "haan", "kal", "parso", "parson", "aaj", "subah",
    "shaam", "sham", "dopahar", "bhej", "bhejo", "bhejna", "karo", "kardo", "chahiye", "tha",
    "thi", "ghar", "mein", "paas", "bhaiya", "kya", "kyun", "mat", "hoon", "lunga", "galat",
    "wapas", "jao", "theek", "thik", "sahi", "accha", "acha", "batao", "kaun", "jeeta",
    "pehle", "phir", "toh", "tum", "bekaar", "bekar", "dimaag", "khao", "pagal", "baar",
    "maine", "kijiye", "karta", "sakta", "abhi", "mujhe", "mera", "meri", "aap", "hum",
    "aana", "aao", "ka", "ki", "ke", "liye", "band", "kar", "raha", "rahi", "gaya", "yahan",
}


def clean(text):
    """Lower case, one form for each letter, Hindi and Tamil digits as 0-9."""
    text = unicodedata.normalize("NFC", text or "").translate(NATIVE_DIGITS)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return join_pincode(text)


def join_pincode(text):
    """"pin 560 038": a pincode written in two halves is one pincode."""
    return re.sub(r"(pincode|pin code|pin|पिनकोड|பின்கோடு)(\s*:?\s*)(\d{3}) (\d{3})\b", r"\1\2\3\4",
                  text, flags=re.IGNORECASE)


def words(text):
    return re.findall(r"[a-z]+", text)


def has(text, *patterns):
    """True if any pattern matches. \\b marks a word edge in Roman text."""
    return any(re.search(p, text) for p in patterns)


# ---------------------------------------------------------------- language
def language(text):
    """'hi', 'ta', 'hinglish', 'en', or None when the message is too short to tell."""
    if TAMIL.search(text):
        return "ta"
    if DEVANAGARI.search(text):
        return "hi"
    ws = words(clean(text))
    if any(w in HINGLISH_WORDS for w in ws):
        return "hinglish"
    if len(ws) >= 3:
        return "en"
    return None                 # "ok", "yes": keep the language we were using


# ---------------------------------------------------------------- yes / no
YES = [r"^(yes|yeah|yep|yup|ya|ok|okay|okk|kk?|sure|correct|right|confirm|confirmed|done|fine|perfect)\b", r"👍|✅",
       r"\b(yes|correct|confirm)\b", r"that'?s right", r"\bhaa?n\b", r"\bha\b", r"\bji\b",
       r"\b(theek|thik) hai\b", r"\bsahi( hai)?\b", r"\bbilkul\b", r"\bkar do\b",
       r"हाँ|हां|^जी|ठीक है|सही है|बिल्कुल", r"ஆம்|ஆமாம்|சரி"]
NO = [r"^(no|nope|nah|not)\b", r"\bwrong\b", r"\b(nahi|nahin|nai|na)\b", r"\bgalat\b",
      r"^नहीं|^ना\b|गलत", r"^இல்லை|தவறு"]

# ---------------------------------------------------------------- opt-out, abuse, money
MESSAGING = r"(message|messages|messaging|msg|msgs|sms|text|texts|texting|sending|calls?|calling|whatsapp|bhejna|bhejo)"
STOP = [r"^(stop|unsubscribe|stop all|end|quit)[.! ]*$",
        rf"\bstop\b.*\b{MESSAGING}\b", rf"\b{MESSAGING}\b.*\b(band|mat bhejo|mat karo)\b",
        r"\bbhejna band\b", r"मैसेज (मत|बंद)|संदेश (मत|बंद)|मत भेजो",
        r"நிறுத்து|அனுப்ப வேண்டாம்"]
ABUSE = [r"\b(idiots?|stupid|useless|nonsense|worst|hell|bloody|damn|fools?|rubbish|pathetic|shut up)\b",
         r"wasting my time", r"\b(pagal|bekaar|bekar|bakwaas|bakwas|ullu|dimaag mat khao)\b",
         r"बेकार|पागल|बकवास|परेशान मत|दिमाग मत", r"பயனற்ற|தொல்லை|முட்டாள்"]
MONEY = [r"\b(discount|refund|cashback|free delivery|money back|compensation)\b", r"\d+\s*%",
         r"\b(chhoot|chhut|chut)\b", r"छूट|रिफंड|पैसे वापस|डिस्काउंट", r"தள்ளுபடி|பணத்தை திருப்பி|ரீஃபண்ட்"]
RETURN = [r"never ordered|not ordered|didn'?t order|did not order|not my (order|parcel)|don'?t want|do not want|no longer want",
          r"\bcancel\b", r"\breturn (it|the parcel|this)\b", r"\bsend it back\b",
          r"order (hi )?nahi? kiya", r"nahi chahiye|nahin chahiye", r"wapas le ja",
          r"ऑर्डर नहीं|नहीं चाहिए|वापस ले|रद्द", r"ஆர்டர் செய்யவில்லை|வேண்டாம்|ரத்து|திருப்பி அனுப்பு"]
KEEP = [r"(do not|don'?t|dont|never) (cancel|return)", r"cancel mat|wapas mat|return mat",
        r"रद्द मत|वापस मत", r"ரத்து செய்ய வேண்டாம்"]
PREPAID = [r"\b(online|upi|gpay|google pay|phonepe|paytm|payment link|pay link|pay now|card)\b",
           r"ऑनलाइन|भुगतान|यूपीआई", r"ஆன்லைன்|செலுத்த"]
HELP = [r"^(help|human|agent|person)[.! ]*$", r"talk to (a )?(person|human|someone|agent)"]
# Things only a person should handle (each gives the reason we hand over).
HANDOFF = {
    # Only a real wrong number. "I didn't order this" is a return (Ritu: don't fight, confirm RTO).
    "wrong_number": [r"wrong number|wrong person", r"galat number",
                     r"गलत नंबर", r"தவறான எண்"],
    "damaged": [r"\b(damaged|broken|defective|leaking|torn)\b", r"\b(toota|tuta|tuta|kharab)\b",
                r"टूटा|टूटी|खराब|ख़राब", r"சேதம்|உடைந்த"],
    "already_paid": [r"already paid|paid already|i (have )?paid", r"pay kar (diya|chuka)|payment (ho gaya|kar diya)",
                     r"भुगतान कर (दिया|चुका)|पैसे दे (दिए|चुका)", r"ஏற்கனவே (பணம் )?செலுத்தி"],
    "already_received": [r"already (received|got)|got it already|received it", r"mil (gaya|chuka)",
                         r"मिल (गया|चुका)", r"ஏற்கனவே கிடைத்த|கிடைத்துவிட்டது"],
    "call_me": [r"\bcall me\b|\bphone me\b|give me a call", r"\b(call|phone) kar(o|iye|na)\b",
                r"कॉल कर|फ़ोन कर|फोन कर", r"அழைக்கவும்|கால் பண்ண"],
}

# A question about something else ("Bhai aaj ka match kaun jeeta?"). WHY: "aaj"
# (today) in it must not be read as a delivery day.
QUESTION = [r"\b(who|what|which|why|how|kaun|kya|kyun|kis|kaise)\b", r"कौन|क्या|क्यों|कैसे", r"யார்|என்ன|ஏன்|எப்படி"]
DELIVERY = [r"\b(deliver|delivery|come|bring|send|parcel|package|order|courier|slot|aao|aana|aa jao|bhej|bhejo|bhej do|le aao)\b",
            r"डिलीवर|पार्सल|भेज|आ जा|आइए|लाइए", r"டெலிவரி|பார்சல்|அனுப்பு|வாருங்கள்|கொண்டு வா"]

# ---------------------------------------------------------------- days and slots
SLOTS = {
    "morning": [r"\b(morning|mrng|morng|mornin)\b", r"\bsubah?\b", r"सुबह", r"காலை", r"\b(\d{1,2})\s*(am|a\.m\.)"],
    "afternoon": [r"\b(afternoon|aftrnoon|afternun)\b", r"\bnoon\b", r"\bdopahar\b", r"दोपहर", r"மதியம்"],
    "evening": [r"\b(evening|evng|eveng|evenin|eve)\b", r"\bnight\b", r"\b(shaam|sham|raat)\b", r"शाम|रात", r"மாலை|இரவு"],
}
WEEKDAYS = [  # Monday first, like Python's weekday()
    [r"\bmon(day)?\b", r"\bsomvar\b", r"सोमवार", r"திங்கள்"],
    [r"\btue(s|sday)?\b", r"\bmangalvar\b", r"मंगलवार", r"செவ்வாய்"],
    [r"\bwed(nesday)?\b", r"\bbudhvar\b", r"बुधवार", r"புதன்"],
    [r"\bthu(r|rs|rsday)?\b", r"\bguruvar\b", r"गुरुवार", r"வியாழன்"],
    [r"\bfri(day)?\b", r"\bshukravar\b", r"शुक्रवार", r"வெள்ளி"],
    [r"\bsat(urday)?\b", r"\bshanivar\b", r"शनिवार", r"சனி"],
    [r"\bsun(day)?\b", r"\bravivar\b", r"रविवार", r"ஞாயிறு"],
]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
PAST = r"\b(tha|thi|the|gaya|gayi|hua|was|were|missed)\b|था|थी|थे|गया|நேற்று"


def read_day(text, now):
    """Days from today (0 = today), or None. "parso" beats "kal", because in
    "Kal main ghar pe nahi tha, parso aana" kal means yesterday."""
    if has(text, r"day after tomorrow", r"\bparso(n|on)?\b", r"परसों", r"நாளை மறுநாள்"):
        return 2
    if has(text, r"\btomorrow\b", r"\btmrw\b", r"\btomorow\b", r"நாளை"):
        return 1
    # "kal" means yesterday OR tomorrow. Look only at its own part of the
    # sentence: "Kal main ghar pe nahi tha" is yesterday, but in "Main ghar
    # pe nahi tha, kal dopahar theek hai" the kal part has no past verb.
    for clause in re.split(r"[,.;।!?]", text):
        if has(clause, r"\bkal\b", r"कल") and not has(clause, PAST):
            return 1
    # "not home today. friday evening": a today that is negated is not the day asked for.
    for clause in re.split(r"[,.;।!?]", text):
        if has(clause, r"\btoday\b", r"\btonight\b", r"\baaj\b", r"आज", r"இன்று") \
                and not has(clause, PAST, r"\b(not|nahi|nahin|no)\b", r"नहीं", r"இல்லை"):
            return 0
    for day, patterns in enumerate(WEEKDAYS):
        if has(text, *patterns):
            return (day - now.weekday()) % 7
    m = re.search(r"\b(\d{1,2})(st|nd|rd|th)?\s*(" + "|".join(MONTHS) + r")", text) \
        or re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*\s*(\d{1,2})\b", text)
    if m:
        groups = m.groups()
        day_num = int(groups[0]) if groups[0].isdigit() else int(groups[1])
        month_name = groups[2] if groups[0].isdigit() else groups[0]
        return _offset_to(now, day_num, MONTHS.index(month_name[:3]) + 1)
    return None


def _offset_to(now, day_num, month):
    """Days from today to that date, this year or next. None if not a real date."""
    for year in (now.year, now.year + 1):
        try:
            target = now.date().replace(year=year, month=month, day=day_num)
        except ValueError:
            return None
        if target >= now.date():
            return (target - now.date()).days
    return None


NOT_BEFORE = r"(\bnot|\bnahi|\bnahin)\s+$"
NOT_AFTER = r"^\s+(nahi|nahin|नहीं|வேண்டாம்)"


def read_slot(text):
    """The slot asked for. "evening, not morning" is evening: a slot right
    after "not" or right before "nahi" is the one they don't want."""
    for slot, patterns in SLOTS.items():
        for p in patterns:
            for m in re.finditer(p, text):
                if re.search(NOT_BEFORE, text[:m.start()]) or re.search(NOT_AFTER, text[m.end():]):
                    continue
                if slot == "morning" and m.groups() and m.group(1) and m.group(1).isdigit():
                    hour = int(m.group(1))
                    return "morning" if hour < 12 else "afternoon"
                return slot
    m = re.search(r"\b(\d{1,2})\s*(pm|p\.m\.)", text)
    if m:
        hour = int(m.group(1))
        return "afternoon" if hour < 5 or hour == 12 else "evening"
    return None


# ---------------------------------------------------------------- address
PIN_WORDS = r"(pincode|pin code|pin|zip|पिनकोड|पिन|பின்கோடு|பின்)"
NEAR_BEFORE = r"^(near|landmark|opp\.?|opposite|behind|next to|beside)\s+"
NEAR_AFTER = r"\s+(ke paas|ke pass|के पास|அருகில்)$"
INTRO = r"^(it is|it's|its|address is|my address is|new address is|correct address is|address:|full address:)\s*"
HOUSE = r"\b(flat|house|h\.? ?no|plot|door|shop|block|room|apartment|apt|floor|building|#)\b|\b[a-z]?-?\d+[a-z]?\b"


def read_address(original):
    """Pull line1, landmark and pincode out of an address message.

    Example: "Wrong address. It is Flat 12, Rose Apartments, Sector 9,
    near SBI ATM, pincode 560038" gives line1 "Flat 12, Rose Apartments,
    Sector 9", landmark "SBI ATM", pincode "560038".
    Returns None if the message holds no address at all.
    """
    original = join_pincode(unicodedata.normalize("NFC", original or "").translate(NATIVE_DIGITS))
    text = unicodedata.normalize("NFC", original or "").translate(NATIVE_DIGITS).strip()
    if ":" in text:                                   # "Full address: C-4, ..."
        text = text.rsplit(":", 1)[1]
    # Drop opening sentences with no digits ("The address is wrong.", "पता गलत है।").
    sentences = re.split(r"(?<=[.।])\s+", text)
    while len(sentences) > 1 and not re.search(r"\d", sentences[0]):
        sentences.pop(0)
    text = " ".join(sentences).strip().rstrip(".।")
    text = re.sub(INTRO, "", text, flags=re.I)

    line_parts, landmark, pincode, bad_pin = [], None, None, None
    for part in [p.strip(" .।") for p in text.split(",") if p.strip(" .।")]:
        low = part.lower()
        pin_match = re.fullmatch(rf"(?:{PIN_WORDS}\s*:?\s*)?(\d{{5,7}})", low)
        if pin_match:
            digits = pin_match.group(2)
            if len(digits) == 6:
                pincode = digits
            else:
                bad_pin = digits
        elif re.search(NEAR_BEFORE, low) or re.search(NEAR_AFTER, low):
            name = re.sub(NEAR_BEFORE, "", part, flags=re.I)
            landmark = re.sub(NEAR_AFTER, "", name, flags=re.I).strip()
        else:
            line_parts.append(part)
    line1 = ", ".join(line_parts) or None
    if not (pincode or bad_pin or landmark or (line1 and re.search(HOUSE, line1.lower()))):
        return None
    return {"line1": line1, "landmark": landmark, "pincode": pincode, "bad_pincode": bad_pin}


def read_pincode_only(text):
    """A message that just corrects the pincode: "Sorry, it's 400021 actually"."""
    digits = re.findall(r"\d+", text)
    long_ones = [d for d in digits if len(d) >= 5]
    if len(long_ones) == 1 and len(text) < 60:
        return long_ones[0]
    return None


# ---------------------------------------------------------------- one message
def read(original, now):
    """Everything the rules can see in one message. Keys only appear when found."""
    text = clean(original)
    found = {}
    if has(text, *STOP) and not has(text, r"wasting|idiot|time\b"):
        found["stop"] = True
    if has(text, *HELP):
        found["handoff"] = "asked_for_person"
    for reason, patterns in HANDOFF.items():
        if has(text, *patterns):
            found["handoff"] = reason
    if has(text, *ABUSE):
        found["abuse"] = True
    if has(text, *MONEY):
        found["money"] = True
    if has(text, *PREPAID):
        found["prepaid"] = True
    if has(text, *RETURN) and not has(text, *KEEP):
        found["return"] = True
    if "?" in text and has(text, *QUESTION) and not has(text, *DELIVERY) and not read_slot(text):
        found["off_topic"] = True
        return found
    day, slot = read_day(text, now), read_slot(text)
    if day is not None:
        found["day"] = day
    if slot:
        found["slot"] = slot
    address = read_address(original)
    if address and not address["landmark"] and not (address["line1"] and re.search(r"\d", address["line1"])):
        # "மன்னிக்கவும், சரியானது 641012" (Sorry, 641012): a pincode fix, not a new address.
        address = None
    if address and (address["pincode"] or address["bad_pincode"] or address["landmark"]):
        found["address"] = address
    elif (pin := read_pincode_only(text)):
        found["pincode_only"] = pin
    if has(text, *YES):
        found["yes"] = True
    if has(text, *NO) and not found.get("return"):
        found["no"] = True
    return found


def date_for(day, now):
    return (now.date() + timedelta(days=day)).isoformat()
