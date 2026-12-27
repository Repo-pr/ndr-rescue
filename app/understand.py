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
from functools import lru_cache
from urllib.parse import urlsplit
import unicodedata
from datetime import timedelta

from app.tms import NATIVE_DIGITS

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")

# Roman-script Hindi words. Only words that are NOT also English words,
# so "do", "to" or "hi" never turn an English message into Hinglish.
HINGLISH_WORDS = {
    "karunga", "karungi", "karenge", "dunga", "dungi", "denge", "kar", "karna", "karwa", "dijiye",
    "hai", "hain", "nahi", "nahin", "nai", "haan", "kal", "parso", "parson", "aaj", "subah",
    "shaam", "sham", "dopahar", "bhej", "bhejo", "bhejna", "karo", "kardo", "chahiye", "tha",
    "thi", "ghar", "mein", "paas", "bhaiya", "kya", "kyun", "mat", "hoon", "lunga", "galat",
    "wapas", "jao", "theek", "thik", "sahi", "accha", "acha", "batao", "kaun", "jeeta",
    "pehle", "phir", "toh", "tum", "bekaar", "bekar", "dimaag", "khao", "pagal", "baar",
    "maine", "kijiye", "karta", "sakta", "abhi", "mujhe", "mera", "meri", "aap", "hum",
    "aana", "aao", "ka", "ki", "ke", "liye", "band", "kar", "raha", "rahi", "gaya", "yahan",
}


FULL_WIDTH = {cp: cp - 0xFEE0 for cp in range(0xFF01, 0xFF5F)} | {0x3000: 0x20}   # "ＳＴＯＰ" -> "STOP"


def clean(text):
    """Lower case, one form for each letter, Hindi and Tamil digits as 0-9."""
    text = unicodedata.normalize("NFC", text or "").translate(NATIVE_DIGITS).translate(FULL_WIDTH)
    # Invisible characters (zero-width spaces, direction marks, control codes) would hide "STOP" or "YES".
    # The joiners Hindi and Tamil need inside words are kept.
    text = "".join(ch if ch in "\u200c\u200d" else "" if unicodedata.category(ch) == "Cf"
                   else " " if unicodedata.category(ch) == "Cc" else ch for ch in text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return join_pincode(text)


# ---------------------------------------------------------------- phone spellings (round 36)
# Folded for READING only: read() folds its own copy; an address is read from the customer's own text,
# so "Sham Nagar" or "Aj Colony" is saved as typed.
SPELLINGS = {
    "tomorrow": "tomorow tommorow tommorrow tomoro tmrw tmr tmro 2moro 2mrw 2morrow 2morow tmw tomm",
    "morning": "mrng morng mornin mng", "afternoon": "aftrnoon aftenoon aftnoon afternon noon",
    "evening": "evng evning evenin eveing", "after": "aftr aft",
    "kal": "kl", "parso": "prso parsu parsoo parson", "aaj": "aj", "shaam": "shm", "subah": "sbh savere sawere",
    "dopahar": "dopeher dopehar dupahar dophar", "baje": "bje", "nahi": "nhi nhin", "mat": "mt", "wapas": "wapis vapas vapis",
    "kar do": "krdo|kr do", "bhej do": "bhjdo|bhj do", "bhejo": "bhjo", "karo": "kro", "bhejna": "bhjna",
    "ke paas": "k pass|k paas|kay paas", "message": "msg mesage messege", "messages": "msgs mesages",
    "शुक्रवार": "शुकरवार", "மாலை": "சாயந்தரம்",
}
_FOLD = {}
for right, wrongs in SPELLINGS.items():
    for w in wrongs.replace("|", " ").split() if "|" not in wrongs else wrongs.split("|"):
        _FOLD[w] = right
_FOLD_RE = re.compile(r"(?<![\w\u0900-\u0bff])(" + "|".join(sorted(map(re.escape, _FOLD), key=len, reverse=True))
                      + r")(?![\w\u0900-\u0bff])")
# "Shyam", "Sham", "Sandhya", "Subha" and "श्याम" are common names. They are a time only right after a day
# ("kal shyam ko", "कल श्याम को"), before a clock time ("sham 6 baje"), or as the whole reply.
_NAMES_AS_TIME = {"sham": "shaam", "shyam": "shaam", "sandhya": "shaam", "subha": "subah", "suba": "subah", "श्याम": "शाम"}
_DAY_BEFORE = (r"(?:tomorrow|today|day after tomorrow|kal|aaj|parso|monday|tuesday|wednesday|thursday|friday|saturday|"
               r"somvar|mangalvar|budhvar|guruvar|shukravar|shanivar|कल|आज|परसों|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार)")
_NAME_WORDS = "sham|shyam|sandhya|subha|suba|श्याम"
_EVE = re.compile(r"\b(tomorrow|today|kal|aaj|parso|monday|tuesday|wednesday|thursday|friday|saturday|mon|tue|wed|thu|fri|sat)\s+eve\b")
# Long day and time words: a word one letter off (two for 8 letters or more), same first letter, is that word.
_LONG = ["tomorrow", "morning", "afternoon", "evening", "monday", "tuesday", "wednesday", "thursday", "friday",
         "saturday", "shanivar", "shukravar", "dopahar", "mangalvar", "budhvar", "guruvar", "somvar"]
_NOT_TIMES = set("""moving mourning mooring mornings evenings evenly event events seven eleven every tomato tomatoes
monkey money mondays fridays thursdays saturdays morris morgan evangel eventual fryday sunday sundays
tuesdays wednesdays""".split())


def _edits(a, b):
    """Letters to change, add, drop or swap to turn a into b (small and plain)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


_KNOWN = None


def _known():
    """Every spelling the day and time rules already know ("shanivar", "guruvar", "maalai" ...): left as is."""
    global _KNOWN
    if _KNOWN is None:
        text = " ".join(p for _, ps in DAY_WORDS for p in ps) + " ".join(p for ps in WEEKDAYS for p in ps) \
            + " ".join(p for ps in SLOTS.values() for p in ps)
        _KNOWN = set(re.findall(r"[a-z]{5,}", text))
    return _KNOWN


def _near(word):
    if len(word) < 5 or word in _NOT_TIMES or word in _known() or not word.isascii() or not word.isalpha():
        return word
    for right in _LONG:
        if right[0] == word[0] and abs(len(right) - len(word)) <= 2 \
                and _edits(word, right) <= (2 if len(right) >= 8 else 1):
            return right
    return word


def fold(text):
    """One spelling for the words people shorten on a phone: "tmrw evng" -> "tomorrow evening".
    Only whole words; stretched letters squeezed first ("kallll", "haaaa")."""
    text = re.sub(r"([a-z])\1{2,}", r"\1", text)
    text = _FOLD_RE.sub(lambda m: _FOLD[m.group(1)], text)
    text = re.sub(rf"\b({_DAY_BEFORE})\s+({_NAME_WORDS})(?![\w\u0900-\u097f])", lambda m: m.group(1) + " " + _NAMES_AS_TIME[m.group(2)], text)

    text = re.sub(rf"(?<![\w\u0900-\u097f])({_NAME_WORDS})(?=\s*(?:ko\s+|को\s+)?\d{{1,2}}\s*(?:baje|बजे|pm|am)?\b)",
                  lambda m: _NAMES_AS_TIME[m.group(1)], text)
    text = re.sub(rf"^\s*({_NAME_WORDS})(?=\s*(?:ko|को|me|mein|में)?\s*[.!]*\s*$)", lambda m: _NAMES_AS_TIME[m.group(1)], text)
    text = _EVE.sub(lambda m: m.group(1) + " evening", text)
    text = re.sub(r"[a-z]+", lambda m: _near(m.group(0)), text)
    text = re.sub(r"\b(?:day\s+)?after\s+tomorrow\b", "day after tomorrow", text)   # "aftr tmrw": never tomorrow
    return text


def join_pincode(text):
    """"pin 560 038": a pincode written in two halves is one pincode."""
    text = re.sub(r"(pincode|pin code|pin|पिनकोड|பின்கோடு)(\s*:?\s*)(\d{3}) (\d{3})\b", r"\1\2\3\4",
                  text, flags=re.IGNORECASE)
    # A message that is only "400 012" is one pincode too.
    return re.sub(r"^\s*(\d{3}) (\d{3})\s*$", r"\1\2", text)


def words(text):
    return re.findall(r"[a-z]+", text)


# Python remembers only 512 compiled patterns; we have more, so without this it compiles them again and again.
_compiled = lru_cache(maxsize=None)(re.compile)


def has(text, *patterns):
    """True if any pattern matches. \\b marks a word edge in Roman text."""
    return any(_compiled(p).search(text) for p in patterns)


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
# A yes that comes with any of these is NOT a clear yes: "I didn't say yes", "I'll confirm later",
# "maybe yes", "yes?", "yes but...". Then we ask once more and write nothing. Asking twice costs one
# message; a wrong booking costs a delivery trip.
UNSURE = [r"\?",                                                            # "yes?", "haan? kaunsa parcel"
          r"\b(didn'?t|did not|never|not|haven'?t|don'?t|do not)\b.{0,15}\b(say|said|yes|agree|confirm|book)",
          r"\b(later|wait|think|let me|not sure|maybe|perhaps|tomorrow i|i will tell|i'?ll tell|i will let|i'?ll let)\b",
          r"\b(but|lekin|magar|shayad|soch\w*|baad (mein|me)|ruko|bata(unga|ungi|ta|ti) hoon|pata nahi|haa?n nahi)\b",
          r"नहीं कहा|लेकिन|मगर|शायद|सोच|बाद में|रुको|बताऊँगा|बताऊंगा|बताता|पता नहीं",
          r"ஆனால்|ஆனா|ஒருவேளை|யோசி|பிறகு|அப்புறம்|காத்திரு|சொல்லவில்லை|தெரியவில்லை|தெரியல"]
# While a plan waits for YES, a yes books only if the reply holds NOTHING but these words
# (yes words, harmless extras like "please" or "ji", and the plan's own day and slot read back).
# Anything else left over ("yes if my husband agrees", "haan dekhte hain") means: ask once more.
# This is safer than a list of doubtful words, which can never be complete.
CLEAR_YES_WORDS = set("""
yes yeah yea yep yup ya yah yas ys ok okay okk k kk sure correct right confirm confirmed done fine perfect
alright allright great good absolutely please pls plz thanks thank thanku thankyou thx thanx you u go ahead
that thats its it is s book
haan han haa ha haanji hanji hn hnji aam aama aamaa aamaam ye y hmm hm h g krdo kr ji jee theek thik hai sahi bilkul kar do karo dijiye kijiye bhai bhaiya dhanyavaad
dhanyawad shukriya acha accha achha
हाँ हां हा हांजी हाँजी जी ठीक है ஆமாங்க ஆம் ஆமா ஆமாம் सही बिल्कुल कर दो दीजिए करो कीजिए धन्यवाद शुक्रिया अच्छा भाई कृपया
ஆம் ஆமாம் ஆமா சரி சரிதான் சரிங்க ஓகே நன்றி aama aamaa aamam sari seri da saringa
tomorrow tmrw tmr kal parso parson evening morning afternoon shaam sham subah dopahar
कल परसों शाम सुबह दोपहर நாளை மாலை காலை மதியம் naalai nalai maalai kaalai madhiyam
mon tue wed thu fri sat monday tuesday wednesday thursday friday saturday dec december jan january
""".split())
NO_ISSUE = r"\bno (problem|issues?|worries)\b|\bkoi (baat|dikkat|problem|issue|tension) nahi\b|कोई (बात|दिक्कत|परेशानी) नहीं"
CLEAR_YES_PHRASES = [NO_ISSUE, r"\bof course\b", r"\bgo ahead\b"]


YES_WORDS = {"ஓகே", "சரிங்க", "yes", "yeah", "yea", "yep", "yup", "ya", "yah", "yas", "ys", "ok", "okay", "okk", "k", "kk", "sure",
             "correct", "confirm", "confirmed", "done", "fine", "haan", "han", "haa", "haanji", "ji", "jee", "theek",
             "thik", "sahi", "हाँ", "हां", "जी", "ठीक", "सही", "ஆம்", "ஆமாம்", "ஆமா", "சரி", "aama", "aamaa", "aamam",
             "sari", "seri", "ha", "hn", "hnji", "hanji", "हांजी", "हाँजी", "हा", "ஆமாங்க", "aamaam", "ye", "y", "aam"}


def has_yes_word(text):
    """At least one word that means yes, or a thumbs-up."""
    words = re.findall(r"[\w\u0900-\u0DFF]+", text.lower())
    return bool(re.search(r"👍|✅|👌", text)) or any(w in YES_WORDS or re.fullmatch(r"ye+s+|o+k+", w) for w in words)


def clear_yes(text, also=()):
    """True when the reply is only yes words and harmless extras (see CLEAR_YES_WORDS).
    A question mark makes it a question ("haa?"), not a yes."""
    if "?" in text:
        return False
    low = re.sub(r"([a-z])\1{2,}", r"\1", text.lower().replace("'", "").replace("’", ""))   # "haaaa", "yesss"
    for phrase in CLEAR_YES_PHRASES:
        low = re.sub(phrase, " ", low)
    # Drop punctuation and emoji, keep letters and the vowel signs of Hindi and Tamil.
    low = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in low)
    words = low.split()
    if not words:
        return bool(re.search(r"👍|✅|👌", text))      # a thumbs-up alone is a clear yes
    allowed = CLEAR_YES_WORDS | set(also)
    return all(w in allowed or re.fullmatch(r"ye+s+|o+k+|\d{1,2}(st|nd|rd|th)?", w) for w in words)


_RIDER = (r"(courier|delivery\s*(boy|guy|man|person|wala|wale|agent|executive|bhaiya)|rider|driver|delivery|agent|executive|"
          r"boy|ladka|bhaiya ne|wo|woh)")
_ASKED = r"(said|says|asked|asking|asks|ask|wants|wanted|told|tells|demand\w*|bola|boli|bol raha|keh raha|kaha|maang\w*|mang\w*|le raha)"
_WHAT = (r"\b(otp|extra|tip|paise|paisa|money|cash(?! on delivery)|gpay|g pay|google pay|phonepe|phone pe|paytm|upi|qr|scanner|"
         r"personal (number|gpay|upi|account)|his number|apne number)\b")
_OTP_REPORT = (r"(?:\b(asked|asking|asks|ask|wants|wanted|gave|given|give|share|shared|told|maang\w*|mang\w*|diya|de diya|bola|"
               r"kisi ne|someone|somebody|calling|called)\b|कहा|माँग|मांग|दिया|கேட்|சொன்ன|கொடுத்த)")
_PARCEL_WORD = r"(parcels?|orders?|packages?|ones?|items?|shipments?|पार्सल|ऑर्डर|பார்சல\S*|ஆர்டர\S*)"
OTHER_PARCEL = (rf"\b(other|second|another|dusra|doosra|dusri|doosri|ek aur)\s+(\w+\s+)?{_PARCEL_WORD}"
                rf"|(दूसरा|दूसरे|दूसरी)\s+(\S+\s+)?{_PARCEL_WORD}|இன்னொரு\s+(\S+\s+)?{_PARCEL_WORD}"
                rf"|\b(pehle|pichla|pichhla|purana)\s+wala\s+(order|parcel)\b|(पहले|पिछला|पुराना)\s+वाला\s+(ऑर्डर|पार्सल)")
# "his parcel" is someone else's only with "also / bhi" ("his parcel also return karo"); alone it is this one
# ("its my wife's, deliver her parcel tomorrow evening").
THEIR_PARCEL_TOO = (r"\b(his|her|their|my brother'?s|my sister'?s|bhai ka|behen ka)\s+(parcel|order|package)\b.*\b(also|too|bhi)\b"
                    r"|\b(also|too|bhi)\b.*\b(his|her|their|bhai ka|behen ka)\s+(parcel|order|package)\b")
# "I already bought another one, return this", "dusra order kar liya": a reason to return THIS parcel.
BOUGHT_ANOTHER = (r"\b(bought|buy|ordered|purchased|got|kharid liya|kharida|le liya|kar liya|kar diya|mangwa liya|mangaya)\b"
                  r"|ले लिया|कर लिया|मंगवा लिया|खरीद लिया|வாங்கிட்டேன்|வாங்கினேன்|ஆர்டர் பண்ணிட்டேன்")
# "no the other one, evening": the other slot. "send it with my other order": this parcel.
OTHER_IS_NOT_A_PARCEL = r"\b(with|along with|saath)\s+(my|the|mere|mera)?\s*(other|second|dusre|doosre)\s+(order|parcel)\b|\b(other|second) one\b"
BOTH_PARCELS = rf"\b(both|dono)\s+{_PARCEL_WORD}|दोनों\s+{_PARCEL_WORD}|ரெண்டு\s+{_PARCEL_WORD}"


def no_is_about_something_else(text):
    """"mujhe jhagda nahi chahiye", "kuch aur nahi chahiye": the "not wanted" names a thing that is not the
    parcel, so it can't be read as "don't bring it again"."""
    low = text.lower()
    return bool(re.search(r"nahi?n? chahiye|नहीं चाहिए", low)) and not re.search(NOT_WANTED_HL, low) \
        and not re.search(NOT_WANTED_HI, low)


YES = [r"^(yes|yeah|yep|yup|ya|ok|okay|okk|kk?|sure|correct|right|confirm|confirmed|done|fine|perfect)\b", r"👍|✅",
       r"^(ஓகே|சரிங்க|saringa)", 
       r"^(ye+s+|yea+h?|yah|yas+|ys)\b",                       # "yess", "yesss", "yea"
       r"\b(yes|correct|confirm)\b", r"that'?s right", r"\bhaa?n\b", r"\bha\b", r"\bji\b",
       r"\b(theek|thik) (hai|h)\b", r"\bsahi( hai)?\b", r"\bbilkul\b", r"\bkar do\b",
       r"हाँ|हां|^जी|ठीक है|सही है|बिल्कुल", r"ஆம்|ஆமாம்|ஆமா|சரி",
       r"\b(aamaa?|aama|sari|seri|okay da|ok da)\b",
       r"^\s*(hn|hnji|hanji|aam|jee|ha+ bhai|हा)\s*(ji|bhai|bhaiya)?\s*[.!]*$"]   # typed on a phone, only as the whole reply
NO = [r"^(no|nope|nah|not)\b", r"^(actually|wait|hold on|oh),? no\b", r"\bwrong\b", r"\b(nahi|nahin|nai|na)\b", r"\bgalat\b",
      r"^नहीं|^ना\b|गलत", r"^இல்லை|தவறு|^வேண்டாம்", r"\b(illa|illai|vena+m|venda+m)\b"]

# ---------------------------------------------------------------- opt-out, abuse, money
BAND_NOT_STOP = (r"\b(mat|na|don'?t|do\s+not|not|never)\s+(band|stop)\b|\b(band|stop)\s+(mat|na|nahi|nahin)\b|मत\s*बंद|बंद\s*मत"
                 r"|\b(bus|metro|full|next)[\s-]*stop\b|\bstop\s+(pe|par|ke\s+paas|ke\s+pass)\b")
UPDATES_WANTED = r"\b(updates?|messages?|msgs?)\s+(chahiye|chahie|chahiyen|bhejte\s+raho)\b"
MESSAGING = r"(message|messages|messaging|msg|msgs|sms|text|texts|texting|sending|calls?|calling|whatsapp|bhejna|bhejo|spam|spamming)"
STOP = [r"^((please|pls|plz|kindly|ok|okay|bro|bhai)\s+)?(stop|unsubscribe|stop all|end|quit)([\s.!,]+(stop|please|pls|plz|now|it|all|it now|bro|yaar|bhai))*[.! ]*$",
        r"^(band karo|band kar do|bas karo|बंद करो|बंद कर दो|बस करो)[.! ]*$", r"^\s*(please\s+|pls\s+)?opt(-| )?out( me)?[.! ]*$", r"\bopt me out\b", r"^remove me\b",
        r"\b(don'?t|dont|do not|never)\b[^.?!]{0,25}\b(message|text|msg|sms|contact|whatsapp)\s+(me|us)\b",
        # A STOP sentence at the start: "STOP - wrong person", "Stop. I will call you", "Stop this".
        r"^\s*stop\s*([.!,:;\-–—]|$)", r"^\s*stop (this|it|now|all this)\b",
        r"\bquit (messaging|texting|sending|spamming)\b", r"\bstop spamming\b", r"\bspam (mat|band|na) ?(karo|kar)",
        r"\b(message|msg|messages)\s+(mat|na)\s+bheja\s+karo\b", r"\b(message|msg)\s+(bhejna|karna)\s+(chhodo|chodo|band)\b",
        r"\b(message|msg|messages)\s+(venaam|vendam|venam|vendaam)\b", r"\btake my number off\b",
        r"\b(don'?t|do not)\s+want\s+(your|any|these|those|the)?\s*(messages|texts|msgs|sms|updates)\b",
        r"\b(message|messages|msg)\s+nahi?n?\s+chahiye\b", r"(உங்க|உங்கள்)?\s*மெசேஜ்\s*வேண்டாம்",
        rf"(?<!bus )(?<!metro )(?<!full )(?<!next )\bstop\b[^,.!?;।]{{0,30}}\b{MESSAGING}\b",
        rf"\b{MESSAGING}\b[^,.!?;।]{{0,25}}\b(band\s+(karo|kar\s*do|kardo|kar\s+dijiye|kijiye)|mat\s+bhejo)\b",
        r"\bbhejna band\b", r"(मैसेज|संदेश)\s*(मत\s*(भेज|कर)|भेजना\s*बंद|बंद\s*कर)",
        rf"\b(band|bandh)\s+(karo|kar\s+do|kijiye)\b.{{0,15}}\b{MESSAGING}\b",
        r"நிறுத்து", r"(^|[,.!?।]\s*)((भाई|प्लीज़|प्लीज|please|pls|अब|bhai|sir)\s*)*बंद\s*(करो|कर दो|कीजिए|करिए)\s*(ये|यह|अब|सारे|सब)?\s*(मैसेज|मेसेज|संदेश)(?!\s*(भेज|कर|करना|कीजिए))",
        # "remove my number", "take me off your list", "unsubscribe me"
        r"\b(remove|delete|erase)\b.*\b(my|this)\s+(number|no\.?|contact|mobile)\b",
        r"\btake me off\b|\bremove me from\b|^unsubscribe\b",
        r"\b(don'?t|do not)\s+want\s+(any\s+)?(more\s+)?(messages|texts|msgs|sms)\b",
        r"\bnumber\b.*\b(hata|hatao|hata do|delete kar|remove kar)", r"\b(hata|hatao)\b.*\bnumber\b",
        rf"\b{MESSAGING}\b[^,.!?;।]{{0,25}}\b(karna |bhejna )?band\b(?!\s*(hai|hain|hoga|hogi|tha|thi|rahega|rahegi|ho\s+gaya|ho\s+gayi|ho\s+jayega|hota|hoti))",
        r"(मैसेज|मेसेज|संदेश|एसएमएस)\s*(करना|भेजना)?\s*बंद", r"नंबर\s*(हटा|डिलीट)",
        # Tamil: "அனுப்பாதீங்க" (don't send), "பண்ணாதீங்க" (don't do), "நம்பரை நீக்குங்கள்" (remove my number)
        r"(மெசேஜ்|மெசேஜ|செய்தி)\s*(அனுப்பாதீ|அனுப்பாதே|அனுப்ப வேண்டாம்|அனுப்பவேண்டாம்|பண்ணாதீ|போடாதீ|வேண்டாம்)",
        r"(நம்பர|நம்பரை|எண்ணை)\s*(நீக்கு|ரிமூவ்|டெலீட்)",
        r"\b(message|msg|sms)\s+(anuppadh?ee?nga|anuppadhe|anuppa vendam|anupadheenga)\b",
        # "contact mat karo", "संपर्क मत करो", "என்னை தொடர்பு கொள்ள வேண்டாம்"
        r"\bcontact\s+(mat|na|nahi)\s+(karo|karna|kariye|kijiye|karein)\b", r"\bmat\s+contact\b",
        r"संपर्क\s*(मत|न|बंद)", r"(मैसेज|संदेश|एसएमएस)\s*(और\s*)?नहीं\s*चाहिए",
        r"தொடர்பு\s*(கொள்ள\s*வேண்டாம்|கொள்ளாதீ|கொள்ளவேண்டாம்)", r"\bthodar(bu|pu)\s+kolla\s+(vendam|venam)\b",
        r"\b(stop|no more)\s+(contacting|calling)\b",
        r"\bnumber\b.*\b(remove|delete|neekk?u)\w*\s*(pannunga|pannu|pannidunga)",
        # Everyday words, not only STOP: "don't message me again", "no more messages".
        r"\b(don'?t|dont|do not|never|pls don'?t)\s+(message|text|msg|sms|whatsapp|contact)\s+(me|us)\b",
        r"\bno more\s+(messages|texts|msgs|sms)\b",
        rf"\b{MESSAGING}\b.*\b(mat|na)\s+(karo|karna|kariye|kijiye|bhejo|bhejna|karein)\b",
        r"\b(message|msg)\s+(panna|anuppa|pannadheenga|panna vendam|anuppa vendam)\b.*\b(vendam|venam|pannadheenga)\b|\b(message|msg)\s+(pannadheenga|venam|vendam)\b"]
# "Don't send" with no word for messages. Alone ("அனுப்பாதீங்க", "मत भेजो") it is an opt-out,
# as the review asked. But with a word about the PARCEL ("वापस मत भेजो" = don't return it,
# "कल मत भेजो, परसों भेजो" = not tomorrow, the day after) it is about delivery, not messages.
DONT_SEND = [r"मत भेजो|मत भेजना|न भेजें|मत भेजिए", r"\b(mat|na)\s+bhej(o|na|iye|ein)\b",
             r"\b(don'?t|dont|do not)\s+send\b",
             r"அனுப்பாதீ|அனுப்பாதே|அனுப்ப வேண்டாம்|அனுப்பவேண்டாம்", r"\b(anuppadh?ee?nga|anuppadhe|anuppa vendam|anupadheenga)\b"]
# Words that show the "don't send" is about the parcel, not about messages.
ABOUT_PARCEL = [r"\b(back|return|returned|parcel|package|order|it)\b", r"\b(wapas|vapas|parcel|order)\b",
                r"वापस|पार्सल|ऑर्डर|लौटा", r"திருப்பி|பார்சல்|ஆர்டர்", r"\b(thirumbi|thiruppi|thirupi)\b"]
# "Stop sending the wrong boy", "वही लड़का मत भेजो": about the courier, not about messages.
COURIER = (r"\b(boy|guy|man|person|courier|rider|driver|agent|executive|delivery ?(wala|wale|boy|guy|person|man)|ladka|ladke|bhaiya)\b"
           r"|लड़का|लड़के|लड़के को|डिलीवरी|वाले को|டெலிவரி|பையன்|பையனை|ஆளை")
NOT_ABOUT_MESSAGES = r"\bstop sending (the |that |this |a )?(wrong |same )?(boy|guy|man|person|courier|rider|driver|agent|delivery)"


# An opt-out can't be undone in chat, so STOP acts at once only when the message asks for
# nothing else. "stop at the gate and call me", "call mat karo, message karo", "don't send to
# the old number", "non stop calling, just come tomorrow evening": these want the delivery.
THIRD_PERSON = r"\b(send|message|text)\s+(him|her|them|my (father|mother|husband|wife|son|daughter|brother|sister))\b"
STILL_WANTS = [r"\bstop at\b", r"\b(don'?t|do not|never|pls don'?t|please don'?t)\s+stop\b",
               r"\b(raat|night|subah|morning|shaam|evening|dopahar|afternoon)\s+(ko\s+|mein\s+|me\s+)?(message|msg|call)\s+(mat|na|nahi)\b",
               r"\bat night\b|\bmornings? (are|is) fine\b|\bafter \d{1,2}\s*(pm|am)?\b|\bbefore \d{1,2}\s*(pm|am)?\b",
               THIRD_PERSON, r"\bnon[- ]?stop\b", r"\b(old|previous|other) (address|number|no\.?)\b",
               r"\b(purane|purana|dusre) (number|address|pate|pata)\b", r"\bnew number\b",
               r"पुराने (नंबर|पते)|दूसरे नंबर", r"பழைய (நம்ப|முகவரி)"]
CONTACT_ME = [r"\b(call|message|msg|text|whatsapp|sms)\s+(me|us|karo|kar do|kariye|kijiye|karna|pannunga|pannu)\b",
              r"\bjust (text|message|call)\b",
              r"\b(shaam|sham|subah|evening|morning|baad mein|later|raat)\s+(ko\s+|mein\s+)?(karna|karo|kar dena|bhejna|bhejo)\b",
              r"(शाम|सुबह|बाद में)\s*(को\s*)?(करना|करो|भेजना|भेजो)", r"\b(is|iss|isi|yahan|idhar) (number )?pe (karo|kar do|bhejo|bhejna)\b",
              r"इस नंबर पर (करो|भेजो|करें)", r"இந்த நம்பருக்கு (அனுப்புங்க|பண்ணுங்க)",
              r"(मैसेज|कॉल|फोन)\s*(करो|कर दो|करें|कीजिए)", r"(மெசேஜ்|கால்|போன்)\s*(பண்ணுங்க|பண்ணுங்கள்|செய்யுங்கள்)"]
NEGATED_BEFORE = r"(don'?t|dont|do not|never|stop|no more)\b[^.?!,]{0,25}$"


MSG_WORD = (r"\b(message|messages|messaging|msg|msgs|sms|text|texts|texting|whatsapp|contact|contacting)\b|"
            r"मैसेज|मेसेज|संदेश|संपर्क|மெசேஜ்|செய்தி|தொடர்பு")


def still_wants(text, now):
    """True when a message with a stop word also asks for something: a day, a time, an
    address, another number, or to be called or messaged (not "don't message me").
    A day only shows a wish for the parcel when the stop is not about messages:
    "stop messaging me from today" and "aaj se message mat karo" are opt-outs."""
    if not has(text, MSG_WORD) and (_days_in(text, now) or read_slot(text)):
        return True
    if has(text, *STILL_WANTS):
        return True
    for p in CONTACT_ME:
        for m in _compiled(p).finditer(text):
            if not re.search(NEGATED_BEFORE, text[:m.start()]) and \
                    not re.match(r"\s*(band|mat|nahi|na\b|बंद|मत|नहीं|வேண்டாம்)", text[m.end():]):
                return True
    return False


NEGATIVE = (r"\b(don'?t|dont|do not|no|not|never|stop|quit|nahi|nahin|mat|band|venaam|vendam|venam|pareshan|spam|spamming)\b|"
            r"नहीं|मत|बंद|परेशान|நிறுத்து|வேண்டாம்")


# Wishes for the rider, from fixed patterns only. The rider gets a fixed English line per wish,
# never the customer's own words (they could hold a phone number, an address or an insult).
WISHES = {
    "call_before": [r"\bcall (me |us )?(before|prior to) (coming|you come|arriving|delivery|delivering|reaching)\b",
                    r"\b(aane|aane se) (se )?pehle (call|phone)\b", r"\bpehle (call|phone) (karna|kar lena|karo|kar dena|kijiye)\b",
                    r"आने से पहले (कॉल|फोन|फ़ोन)", r"வர(ும்|ுவதற்கு) முன் (கால்|போன்|அழை)"],
    "call_on_arrival": [r"\bcall (me |us )?(when you (reach|arrive|come|get here)|on arrival|after reaching|once you reach)\b",
                        r"\bpahunch ?(kar|ke|kar ke)? (call|phone)\b", r"पहुँच(कर| के| कर) (कॉल|फोन|फ़ोन)",
                        r"வந்த(தும்|வுடன்) (கால்|போன்|அழை)"],
    "guard": [r"\b(leave|give|hand) (it |the parcel )?(with|to) (the )?(security|guard|watchman|security guard)\b",
              r"\b(guard|watchman|security) (ko|ke paas) (de|dena|de dena|chhod)", r"(गार्ड|चौकीदार|सिक्योरिटी) (को|के पास) (दे|देना|दे देना)",
              r"(வாட்ச்மேன்|செக்யூரிட்டி)\S* (கிட்ட|இடம்) (கொடு|கொடுத்து)"],
    "neighbour": [r"\b(leave|give|hand) (it |the parcel )?(with|to) (my |the )?(neighbou?r|brother|sister|mother|father|wife|husband|son|daughter)\b",
                  r"\b(padosi|padosan|bhai|mummy|papa|wife|husband) (ko|ke paas) (de|dena|de dena)",
                  r"(पड़ोसी|पड़ोसन|भाई|माँ|मम्मी|पापा) (को|के पास) (दे|देना|दे देना)", r"(பக்கத்து வீட்டு|அம்மா|அப்பா)\S* (கிட்ட|இடம்) (கொடு|கொடுத்து)"],
    "no_bell": [r"\b(don'?t|do not|please don'?t|pls don'?t) ring (the )?(door ?bell|bell)\b", r"\b(bell|ghanti) (mat|na) (bajana|bajao|bajaiye)\b",
                r"(घंटी|बेल) (मत|न) बजा", r"பெல் (அடிக்காதீ|அடிக்க வேண்டாம்)"],
    "lift": [r"\b(lift|elevator) (is )?(not working|broken|band|kharab|out of order|isn'?t working)\b",
             r"\b(lift|elevator) (kharab|band|nahi chal)", r"लिफ्ट (खराब|बंद|नहीं चल)", r"லிஃப்ட் (வேலை செய்ய(ல|வில்லை)|இல்ல)"],
}
GATE = r"\bgate\s*(?:no\.?|number|num|#)?\s*(\d{1,2})(?!\d)|\b(\d{1,2})(?:st|nd|rd|th)\s*gate\b|गेट\s*(?:नंबर\s*)?(\d{1,2})(?!\d)|கேட்\s*(\d{1,2})(?!\d)"
WISH_NEGATED = r"(don'?t|dont|do not|never|not|no)\s+(\w+\s+){0,2}$"


def read_wishes(text, removed=None):
    """Wishes asked for. `removed` (a list) gets the ones taken back ("don't leave it with the guard")."""
    found = []
    complaint = "?" in text or re.search(r"\b(didn'?t|did not|never|nahi kiya|na kiya|not even)\b", text)
    for code, patterns in WISHES.items():
        for p in patterns:
            m = re.search(p, text)
            if not m:
                continue
            if code in ("call_before", "call_on_arrival") and complaint:
                break                                # "he didn't call me before coming": a complaint
            negated = code != "no_bell" and (re.search(WISH_NEGATED, text[:m.start()])
                                             or re.match(r"\s*(mat|na|nahi)\b|\s*(मत|न)\s", text[m.end():] + " "))
            if negated:
                if removed is not None and code in ("guard", "neighbour"):
                    removed.append(code)
                break
            found.append(code)
            break
    m = re.search(GATE, text)
    if m:
        found.append("gate:" + next(g for g in m.groups() if g))
    return found


ABUSE = [r"\b(idiots?|stupid|useless|nonsense|worst|hell|bloody|damn|fools?|rubbish|pathetic|shut up)\b",
         r"wasting my time", r"\b(pagal|bekaar|bekar|bakwaas|bakwas|ullu|dimaag mat khao)\b",
         r"बेकार|पागल|बकवास|परेशान मत|दिमाग मत", r"பயனற்ற|தொல்லை|முட்டாள்"]
# Swear words: whole words only. They only close a chat when the message asks for nothing else.
ABUSE += [r"\b(fuck\w*|bastards?|assholes?|bitch|bullshit|madarcho[dt]|mada?rchod|bhench?o[dt]|behe?nchod|chut[iy]+a|"
          r"harami|kamin[ae]|kutt[ae](?! (hai|h|ghar))|gaandu?|bhosdi\w*|punda|thevidiya|otha)\b",
          r"\b(abe|bhag|chup|oye) saal[ae]\b|^\s*saal[ae][\s.!]*$",            # alone "saala" is also a brother-in-law
          r"चूतिया|मादरचोद|बहनचोद|हरामी|कमीने|कुत्ते|अबे साले", r"தேவடியா|புண்ட|ஓத்தா|நாயே"]
MONEY = [r"\b(reduce|lower|less|cut)\b.{0,12}\b(price|amount|rate|cost|cod)\b|\bwaive\b|\bfor free\b",
         r"\b(price|rate|amount|paise|daam)\b.{0,12}\bkam\s+(kar\w*|do)\b|\bkuch kam (kar\w*|do)\b|\b(free|muft) (me|mein) (do|de)\b",
         r"(दाम|कीमत|पैसे)\s*(थोड़[ाे]\s*)?कम|थोड़ा कम कर|कम करो पैसे", r"விலை.{0,8}குறை", r"\b(discount|refund|cashback|free delivery|money back|compensation)\b", r"\d+\s*%",
         r"\b(chhoot|chhut|chut)\b", r"छूट|रिफंड|पैसे वापस|डिस्काउंट", r"தள்ளுபடி|பணத்தை திருப்பி|ரீஃபண்ட்"]
# "return kar do", "wapas bhej do", "रिटर्न कर दो", "return pannunga": asking for the return itself.
RETURN_KAR = (r"\breturn (kar|karo|kardo|karna|karwa|karva|kijiye|pannu|pannunga|pannidunga|panniduga|pannidu)\b"
              r"|\bwapas bhej|रिटर्न (कर|करो|करवा)|वापस (भेज|कर)|ரிட்டர்ன் (பண்ணு|செய்)")
# "X nahi chahiye" is a return only when X is the parcel, the order, "this", "me" or nothing at all.
_IT_HL = r"(?:parcel|order|saman|samaan|item|product|ye|yeh|yah|isko|ise|isse|mujhe|humein|hume|hamein|ab|bilkul|abhi)"
NOT_WANTED_HL = rf"(?:^|[.!?,;]\s*|\b{_IT_HL}\s+)(?:{_IT_HL}\s+)*nahi?n? chahiye"
_IT_HI = r"(?:पार्सल|ऑर्डर|सामान|ये|यह|इसे|इसको|मुझे|हमें|अब|बिल्कुल|अभी)"
NOT_WANTED_HI = rf"(?:^|[.!?,;।]\s*|{_IT_HI}\s+)(?:{_IT_HI}\s+)*नहीं चाहिए"
RETURN = [r"^\s*(please |pls )?(return|wapas|वापस|रिटर्न|ரிட்டர்ன்)( please| pls)?[.! ]*$",
          r"never ordered|not ordered|didn'?t order|did not order|not my (order|parcel)",
          # "I don't want it / this / the parcel" or "I don't want." But not "I don't want any more delays".
          r"\b(don'?t|do not|no longer) want (it|this|that|the (parcel|order|product|package|item)|this (parcel|order|item))\b",
          r"\b(don'?t|do not|no longer) want\s*(it\s*)?(anymore|any more)?\s*[.!]*\s*$",
          r"\b(don'?t|do not) need (it|this|the parcel|the order)\s*(anymore|any more|now)?\s*[.!]*\s*$",
          r"\bcancel\b", r"\breturn (it|the parcel|this)\b", r"\bsend it back\b",
          r"\btake (it|this|that|the parcel|the order|the package)? ?back\b", r"\bwapas le ja+o?\b",
          RETURN_KAR,
          r"திருப்பி (எடுத்து|எடுத்துட்டு|எடுத்துக்)", r"\bthirumbi (eduthu|eduthuttu|eduthukk)",
          r"order (hi )?nahi? kiya", NOT_WANTED_HL, r"wapas le ja",
          r"ऑर्डर नहीं|वापस ले|रद्द|कैंसल|कैन्सल", NOT_WANTED_HI, r"ஆர்டர் செய்யவில்லை|வேண்டாம்|ரத்து|திருப்பி அனுப்பு"]
# Words that ask for the return itself (not just "I didn't want it").
RETURN_ACT = [r"\breturn (it|the parcel|this)\b", r"\bsend it back\b", r"\bcancel\b",
              r"\btake (it|this|that|the parcel|the order|the package)? ?back\b", r"திருப்பி (எடுத்து|எடுத்துட்டு)",
              r"\bthirumbi (eduthu|eduthuttu)", RETURN_KAR,
              r"wapas (le ja|bhej)", r"वापस (ले|भेज)|रद्द|कैंसल|कैन्सल", r"திருப்பி அனுப்பு|ரத்து"]
KEEP = [r"(do not|don'?t|dont|never) (cancel|return)",
        r"\b(if|agar)\b.*\b(again|late|phir|fir|dobara)\b.*\b(return|cancel|wapas)",     # a warning, not a request
        # "मुझे देरी नहीं चाहिए" (I don't want delays): the thing not wanted comes first in Hindi and Tamil.
        r"\b(delay|delays|deri|der|late|tension|problem|call|calls|messages?|baar baar|pareshani)\s+(bilkul\s+)?(nahi|nahin)\s+chahiye",
        r"(देरी|देर|परेशानी|कॉल|लेट|मैसेज|टेंशन)\s*(बिल्कुल\s*)?नहीं चाहिए", r"(தாமதம்|லேட்|கால்|தொல்லை|மெசேஜ்)\S*\s*வேண்டாம்", r"\b(don'?t|do not)\s+want\s+to\s+(pay|use|do)\b",
        # "I didn't cancel anything", "why would I return it", "किसने कहा नहीं चाहिए? मुझे चाहिए"
        r"\b(didn'?t|did not|never|haven'?t|have not)\s+(cancel|return|refuse)\w*",
        r"\b(never|didn'?t|did not)\s+(say|said)\s+(that\s+)?(i\s+)?(don'?t|do not)\s+want",
        r"\bwhy would i (cancel|return)", r"\bno way\b", r"\bi (still )?(want|need) (it|this|the parcel|my parcel)\b",
        r"\bi need this\b", r"\b(cancel|return)\s+(nahi|nahin)\s+(kiya|kia|kara|kiya hai|kiya tha)\b",
        r"\bmujhe chahiye\b|\bchahiye mujhe\b", r"\bkisne (bola|kaha)\b", r"\bnot true\b",
        r"\b(vendam|venam|venaam) ?nu (sollala|sollave illa|sonnathu illa)\b", r"\b(cancel|return)\s+(pannadh?ee?nga|panna vendam|pannatheenga|pannaadheenga)\b", r"मुझे चाहिए|अब चाहिए|किसने कहा", r"(कैंसल|कैन्सल|रद्द|वापस)\s*नहीं\s*किया",
        r"ரத்து செய்யவில்லை|கேன்சல் பண்ணல|வேண்டாம்னு சொல்லல|சொல்லவே இல்லை", r"\b(never|didn'?t|did not|not) (said|say) (to )?(return|cancel)", r"(do not|don'?t|dont|never) (send|ship) (it |the parcel |the order )?back",
        r"திருப்பி அனுப்ப(ாதீ|ாதே| வேண்டாம்|வேண்டாம்)", r"\bthirumbi anuppa(dh?ee?nga| vendam)\b", r"(do not|don'?t|dont) want to (cancel|return)",
        r"cancel mat|wapas mat|return mat",
        r"\b(parcel|saman|samaan|order)\s+(de do|dedo|de dijiye|dijiye|do na|chahiye)\b", r"(पार्सल|सामान)\s*(दे दो|दे दीजिए|दीजिए|चाहिए)",
        r"रद्द मत|वापस मत", r"ரத்து செய்ய வேண்டாம்"]
PREPAID = [r"\bpay\b.{0,12}\b(on|by|through|from|via|using)\s+(my\s+)?(phone|mobile)\b", r"\b(phone|mobile)\s+(se|pe|par)\s+pay",
           r"\b(send|bhejo|bhej do|give|share|can you send)\b.{0,25}\b(link|qr)\b.{0,25}\b(pay|payment)\b",
           r"\blink\b.{0,10}\b(bhejo|bhej do|send)\b", r"\bscan\b.{0,10}\b(a |the )?qr\b.{0,25}\bpay",
           r"\b(online|upi|gpay|g pay|google ?pay|phone ?pe|paytm|payment link|pay link|pay now|card)",
           r"ऑनलाइन|भुगतान|यूपीआई|कार्ड से|गूगल ?पे|जी ?पे|फ़ोन ?पे|फोन ?पे|पेटीएम",
           r"ஆன்லைன்|செலுத்த|கூகுள் ?பே|ஜி ?பே|போன் ?பே|பேடிஎம்|யுபிஐ|யூபிஐ"]
# Saying NO to paying online, or only asking about it, is not a wish to pay online.
PREPAID_NO = [r"\bonline\s+(reviews?|order\w*|shopping|dekh\w*|store|site)\b", r"\b(don'?t|do not|not|never|no|can'?t|cannot)\s+(want( to)?\s+)?(use\s+|pay\s+(by\s+|via\s+|through\s+|with\s+)?)?(online|upi|gpay|card|pay online)\b",
              r"\b(upi|gpay|card|online|payment|phonepe|paytm)\b.*\b(not working|isn'?t working|failed|nahi chal|kaam nahi|doesn'?t work)",
              r"\bwhy (should|would|do|must) i (have to )?pay online\b", r"\bcash (only|dunga|dungi|de dunga|tharen|tharuven)\b",
              r"(ऑनलाइन|यूपीआई)\s*(नहीं चाहिए)|नकद (दूँगा|दूंगा|दूँगी)", r"\b(online|upi)\s+nahi chahiye\b",
              r"\b(online|upi|gpay|card)\s+(payment\s+|pay\s+)?(nahi|nahin|mat|venaam|vendam|venam|illa|illai|not)\b",
              r"\b(safe|secure|fraud)\b.*\?", r"\bno (upi|online)\b",
              r"(ऑनलाइन|यूपीआई)\s*(भुगतान\s*|पेमेंट\s*)?(नहीं|मत)", r"(ஆன்லைன்|யுபிஐ|யூபிஐ)\s*(பேமெண்ட்\s*)?(வேண்டாம்|இல்லை)"]
HELP_SHORT = r"^\s*(agent|human|person|executive|customer care|manager)\s*(please|pls|plz|chahiye|do|de do|ji)?[.!]*\s*$"
HELP = [HELP_SHORT, r"ஒருத்தர்\s*கிட்ட\s*பேச|ஒருவரிடம்\s*பேச|ஆள்\s*கிட்ட\s*பேச|மனுஷன்\s*கிட்ட\s*பேச", r"^(help|human|agent|person)[.! ]*$", r"talk to (a )?(person|human|someone|agent)",
        # The call demo's key 9 sends one of these exact phrases (the whole message).
        r"^(kisi person se baat|किसी व्यक्ति से बात|ஒருவரிடம் பேச|talk to a person)[.!]*$",
        # Typed: only with an ask beside it, so "delivery wale aadmi se baat ho gayi" is not a request.
        r"\b(speak|talk) (to|with) (a |an |some |your |the )?(someone|somebody|person|human|agent|executive|customer care|real person)\b",
        r"\b(need|want) (a |an |to talk to a |to speak to a )?(human|person|agent|executive)\b",
        r"\b(human|insaan|insan|person|agent|banda|executive) chahiye\b",
        r"\b(kisi|person|human|agent|insaan|insan|vyakti|aadmi|banda|customer care|executive) se baat "
        r"(karni hai|karna hai|karwao|karwaiye|karao|karaiye|karni he)\b",
        r"(किसी|व्यक्ति|इंसान|आदमी|एजेंट|कस्टमर केयर|मैनेजर|सुपरवाइजर) से बात (करनी है|करना है|कराइए|करवाइए|कराओ|करवाओ)",
        r"\b(get me|connect (me )?(to|with)) (your |the |an |a )?(manager|supervisor|executive|agent|person|human|someone)\b",
        r"\bcustomer (care|support)\b.{0,25}\bbaat (karni|karna) hai\b",
        r"\b(customer care|oruthar|yaaravathu)\b.{0,15}\b(pesanum|pesa venum|pesa vendum)\b",
        r"(ஒருவரிடம்|மனிதரிடம்|ஆளிடம்)\s*பேச (வேண்டும்|வேணும்)",
        r"\b(talk|speak) to (your |the )?(manager|supervisor|senior|boss)\b", r"\bmanager se baat\b"]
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
    # Things that went wrong on our side: a person must look, never a return or prepaid.
    "delivered_not_received": [r"\b(shows?|says?|showing|marked|status)\b.*\bdelivered\b.*\b(not|never|didn'?t)\b",
                               r"\bdelivered\b.*\b(but|par|lekin)\b.*\b(not|nahi|nahin)\b|\bdelivered dikha",
                               r"डिलीवर(ड)? (दिखा|हो गया).*(नहीं|मिला नहीं)", r"டெலிவர் ஆச்சு.*(கிடைக்கல|கிடைக்கவில்லை)"],
    "courier_extra_money": [
        # The rider asked for money, an OTP, a tip or a payment to his own UPI or QR: a report, never a wish to pay online.
        rf"\b{_RIDER}\b.{{0,50}}(?<!\bi )(?<!\bwe )\b{_ASKED}\b.{{0,50}}{_WHAT}",
        rf"\b{_RIDER}\b.{{0,50}}{_WHAT}.{{0,40}}\b{_ASKED}",
        r"\b(his|her|uska|uske|unka|apne|apna)\s+(personal\s+|own\s+|khud ke\s+)?(gpay|g pay|google pay|upi|phonepe|phone pe|paytm|qr|scanner)\b",
        r"(डिलीवरी|कूरियर|राइडर|डिलिवरी).{0,30}(पैसे|ओटीपी|otp|यूपीआई|upi|टिप|क्यूआर).{0,30}(माँग|मांग|कहा|बोला|मांगे|माँगे)",
        r"(கூரியர்|டெலிவரி|ரைடர்).{0,30}(பணம்|ஓடிபி|otp|யுபிஐ|upi|டிப்).{0,30}கேட்",
        r"\b(courier|delivery (boy|guy|man|person)|rider|driver)\b.*\b(extra|more|additional)\b.*\b(money|cash|rs|rupees|charge)",
        # KK1: this agent never asks for an OTP, so any OTP talk gets the same care.
        rf"(\b(otp|one[- ]time password|sms code|verification code)\b|ओटीपी|ஓடிபி).{{0,40}}{_OTP_REPORT}"
        rf"|{_OTP_REPORT}.{{0,40}}(\b(otp|one[- ]time password|sms code|verification code)\b|ओटीपी|ஓடிபி)",
        r"\bcode (on|in) my sms\b|\bwhat is the code\b",
        # KK2: a payment link or QR they didn't expect.
        r"\b(sent|got|received)\b.{0,20}\b(a |the )?(qr|qr code|scanner|link)\b.{0,40}\b(pay|payment|paise|money)\b.{0,40}(\?|\breal\b|\bgenuine\b|\bfake\b)"
        r"|\b(someone|somebody|kisi ne|koi)\b.{0,40}\b(qr|scanner|link)\b",
        r"\b(link|qr)\b.{0,30}\baaya\b.{0,30}\b(pay|payment|paise)\b",
        # KK3: an amount on top, a tip, "pay first then the parcel".
        r"\b(\d+|fifty|hundred|sau|pachas|pachaas|do sau)\s*(rs\.?|rupees?|rupay|rupaye|₹)\s*(more|extra|alag se|upar se|zyada|jyada)\b",
        r"(rs\.?|₹)\s*\d+\s*(more|extra|alag se|upar se|zyada|jyada)\b",
        r"\bpehle\s+(\d+|paise|pachas|sau)\b.{0,20}\b(de|do|dena)\b",
        r"\b(he|she|they|agent|executive)\s+(wanted|asked for|wants|demanded|is demanding|was demanding|demanding)\s+(a\s+)?"
        r"(tip|money|cash|otp|(extra|more|additional)\s+(money|cash|rupees|paise)|\d+\s*(rs|rupees|rupay|₹)?)\b",
        r"\b(agent|executive)\b.{0,30}\b(demand\w*|maang\w*)\b.{0,30}\b(rupees|money|cash|tip|extra|more)\b",
        # KK4: "send money to his number".
        r"(उसने|वो|वह).{0,20}(अपने|अपना)\s*(नंबर|यूपीआई|upi).{0,30}(पैसे|पेमेंट|भेज)", r"தன் (நம்பருக்கு|நம்பர்|யுபிஐ).{0,30}(பணம்|அனுப்ப)",
                            r"\b(courier|delivery (boy|guy|man|person)|rider|driver)\b.*\b(rs\.?|rupees?|rupaye|₹)\s*\d*\s*(extra|more|zyada|jyada)\b",
                            r"\b(courier|delivery (boy|guy|man|person)|rider|driver)\b.*\d+\s*(rs\.?|rupees?|rupaye)\s*(extra|more|zyada|jyada)\b",
                            r"\b(extra|zyada|jyada)\b.*\bpaise\b.*\b(maange|maang|liye|bola|mange)",
                            r"(कूरियर|डिलीवरी बॉय).*(ज़्यादा|ज्यादा|अतिरिक्त|एक्स्ट्रा) पैसे", r"(கூடுதல்|அதிக) பணம் கேட்ட"],
    "told_to_collect": [r"\b(collect|pick (it )?up)\b.*\b(myself|yourself|from (the |your )?(office|hub|branch|warehouse))\b|\bself[- ]collect",
                        r"\bkhud (aake|aa ke|aakar) le (jao|jaana|jaiye)\b|\bkhud le (jao|jaana)\b",
                        r"खुद (आकर|आ कर) ले (जाओ|जाइए|जाना)", r"நீங்களே வந்து (எடுத்து|வாங்கி)"],
    "payment_link_broken": [r"\blink\b.*\b(not working|isn'?t working|doesn'?t work|not opening|failed|broken|expired|error)\b",
                            r"\blink\b.*\b(nahi chal|kaam nahi|nahi khul|chal nahi)", r"लिंक.*(काम नहीं|नहीं चल|नहीं खुल)",
                            r"(லிங்க்|இணைப்பு).*(வேலை செய்யவில்லை|வேலை செய்யல|திறக்கவில்லை)"],
    "no_bot": [r"\b(don'?t|do not|dont)\b.*\b(want|like)\b.*\b(bot|robot|machine)\b|\bno (bot|robot)s?\b|\b(talk|speak) to (a )?(real )?(human|person)\b",
               r"\b(bot|robot)\b.*\b(baat nahi|nahi chahiye)\b", r"(बॉट|रोबोट).*(बात नहीं|नहीं चाहिए)", r"(பாட்|ரோபோ).*வேண்டாம்"],
    # A death in the family, a parcel opened or missing, a courier who misbehaved: only a person.
    "bereavement": [r"\b(passed away|demise|funeral|no more with us|passed on|is no more)\b", r"\bdeath ho (gayi|gaya)\b",
                    r"(पापा|पिताजी|माँ|मां|मम्मी|पति|पत्नी|बेटा|बेटी|भाई|बहन|दादा|दादी|नाना|नानी)\s+(अब\s+)?नहीं रहे",
                    r"\b(papa|mummy|maa|pitaji|dad|father|mother|husband|wife|bhai|behen|dada|dadi|nana|nani)\s+(ab\s+)?nahi rahe\b",
                    r"\b(father|mother|dad|mom|papa|mummy|husband|wife|son|daughter|brother|sister|grand\w*|uncle|aunt|"
                    r"nana|nani|dada|dadi|relative|friend|someone|he|she)\b[^.!?]{0,30}\b(died|has died|expired)\b", r"\b(guzar gaye|gujar gaye|expire ho gaye|chal base)\b",
                    r"देहांत|निधन|गुज़र गए|गुजर गए|स्वर्गवास|चल बसे", r"இறந்து|இறந்துவிட்ட|காலமான|மறைந்த"],
    "tampered_or_missing": [r"\b(box|package|parcel|seal|packet)\b.*\b(open|opened|tampered|torn open)\b",
                            r"\b(item|phone|product|thing|things|something)\b.*\bmissing\b|\bmissing\b.*\b(item|phone|product)\b",
                            r"\b(dabba|box|seal)\b.*\b(khula|khuli|tuti|tuta)\b", r"(डिब्बा|बॉक्स|सील).*(खुला|खुली|टूटी)|गायब",
                            r"(பெட்டி|பார்சல்).*(திறந்த|திறந்து)|காணவில்லை"],
    "courier_misbehaved": [r"\b(misbehav\w*|rude|abused|harass\w*|threaten\w*|slapped|shouted)\b",
                           r"\b(badtameezi|badtamizi|gaali|gali di|dhamki)\b", r"बदतमीज़ी|बदतमीजी|गाली|धमकी|बदसलूकी",
                           r"மரியாதை இல்லாம|திட்டினா|மிரட்டினா|தவறாக நடந்த"],
    # An exchange is the brand's to decide: a person takes it.
    "exchange": [r"\b(exchange|replacement|replace)\b(?!\s+(offer|rate))", r"एक्सचेंज|बदलकर|बदल कर दो", r"மாற்றித் தர|எக்ஸ்சேஞ்ச்"],
    "call_me": [r"(?<!don't )(?<!dont )(?<!do not )(?<!never )\bcall me\b|\bphone me\b|give me a call",
                r"(?<!mat )\b(call|phone) kar(o|iye|na)\b(?! mat)",
                r"कॉल कर|फ़ोन कर|फोन कर", r"அழைக்கவும்|கால் பண்ண"],
}

# Questions we answer briefly before going back to the open question.
ASK = {
    "link_real": [r"\b(link|qr)\b.{0,25}\b(real|genuine|safe|fake|asli|nakli|sahi|correct)\b", r"लिंक.{0,20}(असली|सही)"],
    "otp": [r"\botp\b", r"ओटीपी", r"ஓடிபி"],
    "scam": [r"\b(scam|fraud|froud|genuine|fake message|real message|spam)\b", r"\bdhokha\b",
             r"धोखा|फ्रॉड|फ़्रॉड|असली है|(?<!सामान )(?<!पार्सल )नकली", r"மோசடி|ஏமாற்று|போலி"],
    "bot": [r"\b(are|r) (you|u) (a |an )?(bot|robot|human|real person|machine|ai)\b",
            r"\b(bot|robot) (ho|hai|hain)\b|\b(tum|aap) (bot|robot)\b|\binsaan ho\b",
            r"(बॉट|रोबोट|इंसान) (हो|हैं)", r"ரோபோவா|பாட்டா|மனிதரா|\b(robot|bot)-?aa?\b"],
    "amount": [r"\bhow much\b", r"\b(kitna|kitne|kitni)\b.*\b(dena|dene|paise|pay|amount|rupay|rs)\b",
               r"कितने पैसे|कितना (देना|भुगतान)|कितनी रकम", r"எவ்வளவு|\b(evlo|evvalavu)\b"],
    "where": [r"\bwhen (will|is|does)\b.{0,20}\b(come|coming|arrive|arriving|reach|delivered)\b|\bkab (tak )?(aa?yega|aayegi|aa?ega|milega|pahunchega)\b", r"कब (तक )?(आएगा|आयेगा|मिलेगा|पहुँचेगा)|எப்ப(ோது)? வரும்", r"\bwhere\b.*\b(parcel|order|package|shipment)\b|\bwhere is it\b",
              r"\b(parcel|order|saman|samaan)\b.*\bkahan\b", r"(पार्सल|ऑर्डर|सामान).*कहाँ", r"(பார்சல்|ஆர்டர்).*எங்கே|\benga irukk"],
    "contents": [r"\bwhat('?s| is) (in|inside)\b|\bwhat did i order\b", r"\bis ?(me|mein|main) kya (hai|h|tha)\b|इसमें क्या|இதுல என்ன|இதில் என்ன", r"\b(andar|mein) kya hai\b|\bkya hai (andar|isme)\b",
                 r"(पार्सल|इस) में क्या है|अंदर क्या|क्या है अंदर|के अंदर", r"உள்ளே என்ன|க்குள் என்ன|\bulla enna\b"],
    "open_first": [r"\bopen\b.*\b(before|first)\b|\bcheck (it|the parcel) (before|first)\b",
                   r"\bpehle khol|khol ke dekh|kholke dekh", r"पहले खोल|खोलकर देख", r"திறந்து பார்|\bthirandhu paa?r"],
    "upi_courier": [r"\b(courier|delivery (boy|guy|person|agent)|rider)\b.*\b(upi|gpay|phonepe|paytm)\b|\b(upi|gpay|phonepe|paytm)\b.*\b(courier|delivery (boy|guy))\b",
                    r"कूरियर.*(यूपीआई|ऑनलाइन)", r"கூரியர.*(upi|யுபிஐ)"],
    "someone_else": [r"\b(brother|sister|wife|husband|mother|father|mom|dad|neighbou?r|friend|son|daughter|someone else|family|guard|watchman)\b.*\b(receive|take|collect|accept)",
                     r"\b(bhai|bhaiya|behen|didi|papa|mummy|maa|biwi|padosi|dost|saala|saali|chacha|chachi|uncle|aunty|koi aur)\b.*\b(le lega|le legi|le lenge|lega|legi)\b",
                     r"(भाई|बहन|पापा|मम्मी|पत्नी|पड़ोसी|दोस्त|कोई और).*(ले लेगा|ले लेगी|ले लेंगे)",
                     r"(அண்ணன்|தம்பி|அக்கா|அம்மா|அப்பா|மனைவி|கணவர்|நண்பர்|வேற யாராவது).*(வாங்கி|வாங்கு|பெற்று)"],
}
# "hello", "who is this?", "kis parcel ki baat": say again who we are and what we ask.
GREETING = (r"(hi+|hello+|hey+|hlo|helo|namaste|namaskar|vanakkam|good (morning|afternoon|evening)|hi there|hello there|anyone there|"
            r"नमस्ते|नमस्कार|हेलो|हैलो|வணக்கம்|ஹலோ)[\s,.!?]*")
WHO = [r"\bwho (is|are|r) (this|you|u|it)\b|\bwho'?s this\b|\bwhich (parcel|order|company|delivery)\b|\bwhat is this about\b|\bwhat (parcel|order)\b",
       r"^\s*(bhai |aap |tum |ye |yeh )?(kaun|kon)( hai| ho| hain)?( bol rahe ho| bol raha hai| bhai| aap)?[\s?.!]*$|\b(kaun ?sa|kis) (parcel|order)\b",
       r"^\s*(आप |ये |यह )?कौन( है| हैं| हो| बोल रहे हैं)?[\s?.!।]*$|(कौन सा|किस) (पार्सल|ऑर्डर)", r"யார் (இது|நீங்க)|நீங்க(ள்)? யார்|எந்த (பார்சல்|ஆர்டர்)|\b(yaar|yaaru) (idhu|neenga)\b"]
# "address galat hai", "I want to change my address": they want to fix it but gave no address yet.
ADDRESS_WRONG = [r"\b(wrong|incorrect|old|new|different) address\b|\baddress\b.{0,12}\b(wrong|incorrect|changed|not correct|not right|galat|badal\w*|change)\b",
                 r"\b(change|update|correct|fix)\b.{0,12}\baddress\b|\b(pata|address) (galat|badal\w*|change)\b|\bgalat (pata|address)\b",
                 r"(लैंडमार्क|पिन ?कोड).{0,4}(गलत|ग़लत)|\b(landmark|pin ?code) (is )?(wrong|galat|incorrect)\b", r"पता.{0,8}(गलत|ग़लत|बदल)|(गलत|नया|नये|नए) पता", r"(முகவரி|அட்ரஸ்).{0,6}(தவறு|மாறி|மாற்ற|தப்பு)|(தவறான|புதிய|புது) (முகவரி|அட்ரஸ்)"]
# "Cash nahi hai": offer to pay online instead (still asks YES).
NO_CASH = [r"\b(no|not have|don'?t have|dont have|out of)\b.{0,8}\b(cash|money)\b", r"\b(cash|paise|paisa)\b.{0,8}\b(nahi|nahin)\b",
           r"(कैश|पैसे|नकद).{0,6}नहीं", r"(காசு|பணம்|கேஷ்).{0,3}இல்ல", r"\b(kaasu|panam|cash) illa\w*\b"]
# "Cash is ready now": carry on and ask for the day.
CASH_READY = [r"\bcash\b.{0,10}\b(ready|available|arranged|hai|hain|aa gaya)\b|\bhave (the )?(cash|money)\b",
              r"\b(paise|paisa) (ready |taiyar |aa gaye )?(hai|hain|hai ab)\b|(कैश|पैसे|नकद) (तैयार |अब )?(है|हैं)", r"(காசு|பணம்|கேஷ்) (ரெடி|இருக்கு)"]
# "Same address", "address sahi hai", "पता सही है": the address we have is right, so ask for the day instead.
ADDRESS_OK = [r"\bsame address\b", r"\baddress (is )?(also |already |absolutely |perfectly )?(correct|right|same|ok|fine)\b",
              r"\b(address|pata|patta) (to |toh |bilkul |ekdum )?(sahi|theek|thik|same|wahi|correct) (hi )?(hai|h)\b",
              r"पता (तो |बिल्कुल )?(सही|ठीक|वही) (ही )?है", r"(முகவரி|அட்ரஸ்) (சரி|சரியாக|அதே)"]
ADDRESS_NOT_OK = r"\b(not|isn'?t|nahi|nahin)\b|\?|नहीं|இல்ல"
# "Any time is fine", "kabhi bhi": they want it; we still need one day.
ANY_DAY = [r"\b(change|shift|move) (the |my )?(delivery )?(day|date|time|slot|timing)\b|\breschedule\b|\b(din|date|time) (badal\w*|change)\b", r"\bany ?time\b|\bany ?day\b|\bwhenever\b", r"\b(kabhi|kisi din) bhi\b|\bjab bhi\b|कभी भी|किसी भी दिन",
           r"எப்ப வேணா|எப்போது வேண்டுமானாலும்|எந்த நாளும்"]
# "Nobody came", "I never refused": the customer disputes the courier's attempt.
DISPUTE = [r"\b(nobody|no one|no-one|noone)\b.{0,20}\b(came|come|visited|rang|knocked|called|showed up)\b",
           r"\b(never|didn'?t|did not|dint)\b.{0,10}\brefuse", r"\bnever came\b",
           r"\b(he|she|they|rider|courier|delivery (boy|guy|person)|your (boy|guy|person))\b.{0,15}\b(didn'?t|did not|never|dint)\b.{0,8}\b(call|phone|ring)\b",
           r"\b(call|phone) (bhi )?(nahi|nahin) (kiya|aaya)\b|(कॉल|फोन|फ़ोन) (भी )?नहीं (किया|आया)|(கால்|போன்) (பண்ணல|பண்ணவில்லை|வரல)",
           r"\b(i was|i am|i'?m|was) (at )?home (all day|the whole day)\b",
           r"\b(courier|rider|delivery (boy|guy|person|wala))( toh?)?( (kabhi|mere ghar|ghar))? (nahi aaya|nahin aaya|aaya hi nahi|aaya nahi|aaye nahi|nahi aaye)\b",
           r"(कूरियर|डिलीवरी ?(बॉय|वाला)?|राइडर)( तो)? (आया ही नहीं|नहीं आया)", r"(கூரியர்|டெலிவரி (பாய்|பையன்)) (வரவே இல்லை|வரவில்லை|வரல)",
           r"\bkoi (nahi|nahin|bhi nahi) aaya\b|\bkoi aaya hi nahi\b|\bkoi call nahi aaya\b",
           r"\bmana nahi kiya\b|\bmana nahin kiya\b|\bmain ghar (pe|par) hi tha\b",
           r"कोई (नहीं|भी नहीं) आया|कोई आया ही नहीं|मना नहीं किया|मैं घर पर ही था",
           r"யாரும் (வரவில்லை|வரல)|\byaarum varala\b|மறுக்கவில்லை|மறுக்கல|வீட்டில் தான் இருந்தேன்|வீட்ல தான் இருந்தேன்"]
THANKS = [r"\b(thanks|thank you|thank u|thx|tysm)\b", r"\b(dhanyavaad|dhanyavad|shukriya)\b", r"धन्यवाद|शुक्रिया", r"நன்றி|\bnandri\b"]
NOT_HOME = [r"\b(won'?t|will not|wont|cannot|can'?t) be (at )?home\b|\bnot (be )?(at )?home\b|\bout of town\b",
            r"\bghar (pe|par|mein) nahi\b|\bghar nahi rahunga\b|\bbahar (rahunga|hoon)\b",
            r"घर पर नहीं|घर में नहीं|बाहर रहूँगा", r"வீட்டில் இருக்க (மாட்டேன்|முடியாது)|வீட்ல இருக்க மாட்டேன்|\bveetla irukka maatt?en\b"]

# A question about something else ("Bhai aaj ka match kaun jeeta?"). WHY: "aaj"
# (today) in it must not be read as a delivery day.
QUESTION = [r"\b(who|what|which|why|how|kaun|kya|kyun|kis|kaise)\b", r"कौन|क्या|क्यों|कैसे", r"யார்|என்ன|ஏன்|எப்படி"]
DELIVERY = [r"\b(deliver|delivery|come|bring|send|parcel|package|order|courier|slot|aao|aana|aa jao|bhej|bhejo|bhej do|le aao)\b",
            r"डिलीवर|पार्सल|भेज|आ जा|आइए|लाइए", r"டெலிவரி|பார்சல்|அனுப்பு|வாருங்கள்|கொண்டு வா"]

# ---------------------------------------------------------------- days and slots
SLOTS = {
    "morning": [r"\bbefore lunch\b|\blunch se pehle\b", r"\b(morning|mrng|morng|mornin)\b", r"\bsubah\b", r"सुबह", r"காலை",
                r"\b(kaalai|kaalaila|kalaila|kaalayil|kaalaiyil)\b"],
    "afternoon": [r"\b(after|post) lunch\b|\blunch ke ba+d\b|लंच के बाद", r"\b(afternoon|aftrnoon|afternun)\b", r"\bnoon\b", r"\bdopahar\b", r"दोपहर", r"மதியம்|மத்தியானம்",
                  r"\b(madhiyam|mathiyam|madiyam|mathiyanam|madhiyanam)\b"],
    "evening": [r"\b(evening|evng|eveng|evenin)\b|^eve[.!]*$", r"\b(maalai|malai|maalaila|maalaiyil|maalaiku|maalaikku)\b", r"\bnight\b", r"\b(shaam|raat)\b", r"शाम|रात",
                r"மாலை|இரவு|சாயங்காலம்|சாயந்திரம்", r"\b(saayangalam|sayangalam|saayankalam|sayankalam|saayandhiram|iravu)\b"],
}
WEEKDAYS = [  # Monday first, like Python's weekday()
    [r"\bmon(day)?\b", r"\bsomvar\b", r"सोमवार", r"திங்கள்", r"\bthingal"],
    [r"\btue(s|sday)?\b", r"\bmangalvar\b", r"मंगलवार", r"செவ்வாய்", r"\bsevvaai?"],
    [r"\bwed(nesday)?\b", r"\bbudhvar\b", r"बुधवार", r"புதன்", r"\b(budhan|pudhan)"],
    [r"\bthu(r|rs|rsday)?\b", r"\bguruvar\b", r"गुरुवार", r"வியாழன்|வியாழக்கிழமை", r"\b(viyazhan|viyalan|viyazha)"],
    [r"\bfri(day)?\b", r"\bshukravar\b", r"शुक्रवार", r"வெள்ளி", r"\bvelli"],
    [r"\bsat(urday)?\b", r"\bshanivar\b", r"शनिवार", r"சனி", r"\bsani\b|\bsani ?kizhamai"],
    [r"\bsun(day)?\b", r"\bravivar\b", r"रविवार", r"ஞாயிறு", r"\b(nyayiru|gnayiru)"],
]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
PAST = r"\b(tha|thi|the|gaya|gayi|hua|was|were|missed)\b|था|थी|थे|गया|நேற்று"


# Day words, longest first: "naalai maruthinam" (day after) also holds "naalai" (tomorrow).
DAY_WORDS = [
    (2, [r"day after tomorrow", r"\bday after\b", r"\bparso(n|on)?\b", r"परसों", r"நாளை மறுநாள்",
         r"நாளன்னைக்கு|நாளன்னிக்கு", r"\bnaa?lai ?maru ?(thinam|naal)\b", r"\bnaa?lann?aikk?u\b"]),
    (1, [r"\btomorrow\b", r"\btmrw\b", r"\btomorow\b", r"\btmr\b", r"\bkal\b", r"कल",
         r"நாளை(க்கு|க்கி)?", r"\bnaa?lai(kku|ku|kki)?\b", r"\bnalaiku\b"]),
    (0, [r"\btoday\b", r"\btonight\b", r"\baaj\b", r"आज", r"இன்று|இன்னைக்கு|இன்னிக்கு", r"\b(inniki|innaikku|indru)\b"]),
]
# "not tomorrow", "I can't tomorrow": English negations, anywhere in the part of the sentence.
NEG_ANY = r"\b(not|cannot|can'?t|won'?t|unable|busy|out of town|out of station|don'?t|do not|instead of|anything but|except|at work|closed|vee?tt?u?la illa\w*)\b"
# Hindi and Tamil put "not" AFTER the day: "kal nahi", "நாளை இல்லை". ("nahi, kal" is "no, tomorrow".)
NEG_AFTER = (r"\b(nahi|nahin|nai|illa|illai|venam|venaam|vendam|vendaam|mudiyathu|mat|bahar|band hai|band h|band rahega|chutti|chhutti|ke badle|ki jagah)\b|"
             r"नहीं|न हो|मत|बाहर|की जगह|के बदले|இல்லை|வேண்டாம்|முடியாது|அனுப்பாதீ|அனுப்பாதே|பதிலா|பதில்|யாரும் இல்ல")
# "Not home tomorrow, come after that": the day after the one they can't do.
AFTER_THAT = r"after that|\buske ba+d\b|\bus ke ba+d\b|उसके बाद|அதுக்கு அப்புறம்|அதன் பிறகு|அதுக்கப்புறம்|\ba[dt]h?ukku ap+r[ao]m\b"
# "Exam hai kal, uske agle din shaam": the day after the one they named, even if they didn't refuse it.
NEXT_DAY_AFTER = (r"\b(us ?)?ke agle din\b|(उस ?)?के अगले दिन|\b(the )?(very )?next day after( that)?\b|\bthe (day after that|following day)\b"
                  r"|அதுக்கு அடுத்த நாள்|அதற்கு அடுத்த நாள்")
# "I am in Delhi till Thursday, send Friday": a day right beside "till" is when they are away, if another day is named.
TILL_BEFORE = r"\b(till|until|upto|up to)\s*$"
TILL_AFTER = r"^\s*(tak\b|तक|வரை)"
CLAUSE = (r"[,.;।!?]|\bbut\b|\blekin\b|\bmagar\b|लेकिन|ஆனால்|\bso\b|"
          r"\b(?:make it|change it to|change to|shift it to|move it to|do it on)\b")


# Month names in Hindi and Tamil, as the day buttons show them ("शनिवार 26 दिसंबर").
from app.templates import MONTHS as _MONTH_NAMES      # noqa: E402
NATIVE_MONTHS = {name: i + 1 for lang in ("hi", "ta") for i, name in enumerate(_MONTH_NAMES[lang])}
NATIVE_MONTHS.update({"दिसम्बर": 12, "नवम्बर": 11, "सितम्बर": 9, "फरवरी": 2})   # other common spellings
NATIVE_DATE = r"(\d{1,2})\s*(" + "|".join(sorted(NATIVE_MONTHS, key=len, reverse=True)) + ")"

# "On 25th evening", "25 tarikh", "25 तारीख", "25ஆம் தேதி": a day of the month with no month name.
# Not "1st floor" or "2nd cross", which are parts of an address.
DAY_NUMBER = (r"\b(\d{1,2})(?:st|nd|rd|th)\b(?!\s*(floor|flr|cross|main|street|st\b|block|stage|phase|sector|lane|road|rd\b|avenue|ave\b))"
              r"|\bon (?:the )?(\d{1,2})\b(?!\s*(%|items?|pcs|rs|rupees|baje|bje|am|pm|o'?clock|[:.]\d))"
              r"|\b(\d{1,2})\s*(?:tarikh|tareekh|tarik|tareek)\b|(\d{1,2})\s*तारीख|(\d{1,2})\s*(?:ஆம்|ம்)?\s*தேதி"
              r"|^\s*(\d{1,2})\s+(?:ko|को)\s+(?=(?:subah|dopahar|shaam|raat|morning|afternoon|evening|सुबह|दोपहर|शाम)\b)"
              # "come 25 evening": a number that can't be an hour (13 to 31) right before a slot word is a date
              r"|(?<!flat )(?<!house )(?<!no )(?<!no\. )(?<!plot )(?<!room )(?<!door )(?<![\d/.-])\b(1[3-9]|2\d|3[01])\s+"
              r"(?:(?:ko|को)\s+)?(?=(?:subah|dopahar|shaam|raat|morning|afternoon|evening|eve|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை)\b)")


N_DAYS = re.compile(r"\b(?:after|in)\s+([1-9])\s+days?\b|\b([1-9])\s+(?:days?\s+later|din\s+(?:baad|bad|ke\s+baad))\b"
                    r"|([1-9])\s*(?:दिन\s+बाद|दिन\s+के\s+बाद)|([1-9])\s*நாள்\s*(?:கழிச்சு|கழித்து|பிறகு)")


def _days_in(clause, now):
    """(day, position) for every day named in one part of a sentence."""
    found, rest = [], clause
    for m in N_DAYS.finditer(rest):                       # "after 3 days": the day 3 days ahead, not "afternoon"
        found.append((int(next(g for g in m.groups() if g)), m.start(), m.end()))
    rest = N_DAYS.sub(lambda m: " " * len(m.group(0)), rest)
    for day, patterns in DAY_WORDS:
        for p in patterns:
            for m in _compiled(p).finditer(rest):
                found.append((day, m.start(), m.end()))
            rest = _compiled(p).sub(lambda m: " " * len(m.group(0)), rest)   # so "naalai maruthinam" isn't read twice
    for day, patterns in enumerate(WEEKDAYS):
        for p in patterns:
            m = _compiled(p).search(rest)
            if m:
                found.append(((day - now.weekday()) % 7, m.start(), m.end()))
                break
    m = re.search(r"\b(\d{1,2})(st|nd|rd|th)?\s*(" + "|".join(MONTHS) + r")", rest) \
        or re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*\s*(\d{1,2})\b", rest)
    if m:
        g = m.groups()
        num, month = (int(g[0]), g[2]) if g[0].isdigit() else (int(g[1]), g[0])
        off = _offset_to(now, num, MONTHS.index(month[:3]) + 1)
        if off is not None:
            found.append((off, m.start(), m.end()))
    elif (m := re.search(NATIVE_DATE, rest)):            # "26 दिसंबर", "26 டிசம்பர்" (the day buttons)
        off = _offset_to(now, int(m.group(1)), NATIVE_MONTHS[m.group(2)])
        if off is not None:
            found.append((off, m.start(), m.end()))
    elif (m := re.search(DAY_NUMBER, rest)):
        num = int(next(g for g in m.groups() if g))
        off = _offset_to(now, num, now.month)                 # "25th": this month, or next if it has passed
        if off is None or off > 31:
            nxt = (now.replace(day=1) + timedelta(days=32))
            off = _offset_to(now, num, nxt.month)
        if off is not None:
            found.append((off, m.start(), m.end()))
    return sorted(found, key=lambda f: f[1])


def read_day(text, now):
    """Days from today (0 = today), or None. Never guessed: a day they say
    they CAN'T do is not the day, and "kal" with a past verb means yesterday.

    "Kal main ghar pe nahi tha, parso aana" -> 2. "aaj nahi, kal shaam" -> 1.
    "Not home tomorrow, come after that" -> 2. "kal nahi" -> None (ask them).
    """
    text = re.sub(r"\bday after that\b", "following day", text)          # not "day after" (tomorrow)
    if has(text, NEXT_DAY_AFTER):
        named = {d for d, _, _ in _days_in(re.sub(NEXT_DAY_AFTER, " ", text), now)}
        return named.pop() + 1 if len(named) == 1 else None
    wanted, refused, till = [], [], []
    for clause in re.split(CLAUSE, text):
        days = _days_in(clause, now)
        if not days:
            if has(clause, AFTER_THAT) and refused:
                wanted.append(refused[-1] + 1)
            continue
        prev_negated = False
        for i, (day, start, end) in enumerate(days):
            if day == 1 and has(clause, PAST) and has(clause[start:end], r"\bkal\b", r"कल"):
                continue                                    # "kal ... tha": yesterday
            # Only the words up to the next day or time belong to this day: "kal subah nahi, shaam"
            # refuses the morning, not the day; "kal ke badle parso" refuses kal, not parso.
            after = clause[end:days[i + 1][1]] if i + 1 < len(days) else clause[end:]
            after = after[:_first_slot_word(after)]
            # Only the words since the previous day count: "not at home today, will be home tomorrow"
            # refuses today, not tomorrow. Joined by "or" ("not today or tomorrow") it shares the "not".
            before = clause[days[i - 1][2]:start] if i else clause[:start]
            if re.search(TILL_BEFORE, before) or re.search(TILL_AFTER, clause[end:]):
                till.append(day)
                prev_negated = False
                continue
            if i and re.fullmatch(r"[\s,/]*(or|ya|aur|and|nor|अथवा|या|और|அல்லது)?[\s,/]*", before):
                negated = prev_negated
            else:
                negated = has(before, NEG_ANY) or has(after, NEG_AFTER)
            prev_negated = negated
            (refused if negated else wanted).append(day)
        if has(clause, AFTER_THAT) and refused and not wanted:
            wanted.append(refused[-1] + 1)
    wanted = wanted or till
    if len(set(wanted)) > 1:
        return None                                         # two days still wanted: ask which, never guess
    return wanted[0] if wanted else None


def _first_slot_word(text):
    """Where the first time-of-day word starts in text (len(text) if none)."""
    starts = [m.start() for ps in SLOTS.values() for p in ps for m in _compiled(p).finditer(text)]
    starts += [m.start() for m in CLOCK.finditer(text)]
    return min(starts) if starts else len(text)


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


NOT_BEFORE = (r"((\bnot|\bnahi|\bnahin)\s+(in the\s+)?|\b(don'?t|do not) send( it)?( in the| in| on the| on)?\s+|"
              r"\b(anything but|except|but not|instead of|not in the)\s+)$")
NOT_AFTER = (r"^\s*[,.]?\s*((is |are )?(not possible|not ok|not okay|not convenient|won'?t work|doesn'?t work|no good)|"
             r"(i am |i'?m |main |mai )?(at work|busy|out|bahar|not (at )?home|ghar pe nahi)\b|"
             r"(nahi|nahin|illa|venam|venaam|vendam)\b|नहीं|வேண்டாம்|இல்லை|mat\b|मत|அனுப்பாதீ|அனுப்ப வேண்டாம்|"
             r"nahi chalega|नहीं चलेगा|ke badle|की जगह)")


# Slot windows in hours (IST). The same start times as dates.SLOT_START.
WINDOWS = [("morning", 9, 13), ("afternoon", 13, 17), ("evening", 17, 21)]
CLOCK = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|a\.m\.|pm|p\.m\.|baje|o'?clock|बजे|மணி\S*|mani\S*)"
                   r"|\b(after|before|by|around|at|from)\s+(\d{1,2})(?:[:.](\d{2}))?\b(?!\s*(%|st|nd|rd|th|items?|pcs))")
AFTER_WORDS = r"after|from|ke ba+d|के बाद|மேல்|பிறகு|அப்புறம்|\bmela\b|\bapram\b|\baprom\b"
BEFORE_WORDS = r"before|\bby\b|se pehle|ke pehle|से पहले|முன்|\bmunnadi\b"


def _clock_slot(text, m=None):
    """'5 baje ke baad' -> evening, 'tomorrow 11 am' -> morning, 'before 12' -> morning."""
    m = m or CLOCK.search(text)
    if not m:
        return None
    hour = int(m.group(1) or m.group(5))
    mark = (m.group(3) or "").replace(".", "")
    if mark == "am":
        hour = 0 if hour == 12 else hour
    elif mark == "pm":
        hour = hour if hour == 12 else hour + 12
    elif hour <= 6:
        hour += 12                       # "5 baje", "after 5": nobody means 5 in the morning
    if hour > 23:
        return None
    near = text[max(0, m.start() - 12): m.end() + 15]
    if has(near, AFTER_WORDS):           # free from this hour on
        if mark != "am" and hour in (7, 8) and not re.match(r"\s*a\.?m\b", text[m.end():]):
            return "evening"             # "7 baje ke baad": after work, not after sunrise
        for name, start, end in WINDOWS:
            if hour < end - 1:
                return name
        return "evening"
    if has(near, BEFORE_WORDS):          # free until this hour
        hour -= 1
    for name, start, end in WINDOWS:
        if hour < end:
            return name
    return "evening"


def read_slot(text):
    """The slot asked for. "evening, not morning" is evening: a slot right
    after "not" or right before "nahi" is the one they don't want. Slot words
    win over clock times; a clock time alone is read with _clock_slot."""
    text = N_DAYS.sub(" ", text)                            # "after 3 days" is a day, never "after 3 (pm)"
    wanted = []
    for slot, patterns in SLOTS.items():
        for p in patterns:
            for m in _compiled(p).finditer(text):
                if not _slot_refused(text, m):
                    wanted.append(slot)
    if wanted:
        # Two different times still wanted ("evening or morning"): ask which, never take the first.
        return wanted[0] if len(set(wanted)) == 1 else None
    if any(_compiled(p).finditer(text) for ps in SLOTS.values() for p in ps) and not CLOCK.search(text):
        return None                                         # every time named was refused: ask
    clocks = {_clock_slot(text, m) for m in CLOCK.finditer(text) if not _slot_refused(text, m)}
    clocks.discard(None)
    return clocks.pop() if len(clocks) == 1 else None


def _slot_refused(text, m):
    before = text[:m.start()]
    leading_no = re.fullmatch(r"\s*((no|nahi|nahin|nai|nope)[\s,!.]*)+", before)
    return bool((re.search(NOT_BEFORE, before) and not leading_no) or re.search(NOT_AFTER, text[m.end():]))


# ---------------------------------------------------------------- address
PIN_WORDS = r"(pincode|pin code|pin|zip|पिनकोड|पिन|பின்கோடு|பின்)"
NEAR_BEFORE = r"^(near|nr\.?|landmark|opp\.?|opposite|behind|next to|beside|above|below|in front of)\s+"
NEAR_AFTER = (r"\s+(ke paas|ke pass|ke pas|k paas|k pass|k pas|ke saamne|ke samne|ke peeche|ke piche|ke upar|ke neeche|ke bagal mein|"
              r"के पास|के सामने|के पीछे|के ऊपर|அருகில்|எதிரில்|எதிரே|பின்னால்)$")
INTRO = (r"^((please |pls |kindly )?(change|update|correct) (the |my |delivery |my delivery |the delivery )?address (to|as|is):?|(it'?s |it is )?(the )?same address( only| hai)?[.,]?|my address (has )?changed[.,]?\s*(and )?(the |my )?new (one|address) is|(the )?new (one is|address( is)?:?)|"
         r"address badal gaya( hai)?[.,]?\s*naya (address|pata) hai|पता बदल गया( है)?[।,]?\s*नया पता है|"
         r"முகவரி மாறிவிட்டது[.,]?\s*புதிய முகவரி|"
         r"my (home|house|flat|delivery) address is|my (house|home|flat) is|the delivery address is|"
         r"delivery address is|the address is|i live at|i stay at|i'?m at|we live at|"
         r"(here is |this is )?my (current )?location( is)?:?|location( is)?:|meri location( hai)?|yeh (meri )?location hai|"
         r"mera ghar ka (address|pata) hai|mera ghar ka (address|pata)|mera ghar hai|mera ghar|ghar ka (address|pata) hai|"
         r"मेरा घर का पता है|मेरे घर का पता है|मेरा घर है|मेरा घर|घर का पता है|घर का पता|"
         r"என் வீட்டு முகவரி|என் வீடு|எங்க வீடு|\ben veettu mugavari\b|\ben veedu\b|\benga veedu\b|"
         r"it is|it's|its|address is|my address is|my new address is|new address is|correct address is|"
         r"address:|full address:|mera address hai|mera address|address hai|mera pata hai|naya address|"
         r"मेरा पता है|मेरा पता|पता है|என் முகவரி|முகவரி)\s*")
# Filler before an address: "no, Flat 7 ..." or "haan ji, House 3 ...".
FILLER = r"^(no|nope|yes|ok|okay|haan|han|ji|nahi|sorry|hello|hi|अरे|हाँ|नहीं|ஆம்|இல்லை|sari)$"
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
    sentences = re.split(r"(?<=[.।])(?<![Nn][Oo]\.)(?<![Ss][Tt]\.)(?<![Rr][Dd]\.)\s+", text)   # "H.No. 14" is not two sentences
    while len(sentences) > 1 and not re.search(r"\d", sentences[0]):
        sentences.pop(0)
    text = " ".join(sentences).strip().rstrip(".।")
    text = re.sub(INTRO, "", text, flags=re.I)
    # "Tomorrow evening at Flat 7, ...": a day or time in front is not part of the address.
    # Only when a joining word, a comma or a house number comes next: "Morning Glory Apartments" keeps
    # its first word, "tomorrow evening, Flat 7" and "kal shaam 12 Nehru Street" don't.
    when = (r"(?:tomorrow|today|day after tomorrow|kal|parso|aaj|morning|afternoon|evening|night|subah|shaam|"
            r"dopahar|monday|tuesday|wednesday|thursday|friday|saturday)")
    text = re.sub(rf"^\s*(?:{when}[\s,]+)*{when}\s*(?:(?:at|pe|par|on|ko)\s+|,\s*|(?=\d))", "", text, flags=re.I)
    text = re.sub(r"^\s*ko\s+", "", text, flags=re.I)                 # "ko Flat 7, ..."
    text = re.sub(r"[\s,]*\b(?:thanks|thank you|thx|dhanyavaad|shukriya|jaldi(?: se)?(?: bhejo| bhej do| karo)?|please|pls|(?:par|pe|pr) (?:bhejo|bhej do|bhejna|deliver karo|aa jao|aana)|"
                  r"bhej do|bhejo|deliver karo|aa jao)\s*[.!]*\s*$", "", text, flags=re.I)
    # "..., not the old one" at the end is not part of the address either.
    text = re.sub(r"[\s,]*\b(?:not the old (?:one|address)|not old (?:one|address)|purana nahi|पुराना नहीं)\b\s*$",
                  "", text, flags=re.I)

    line_parts, landmark, pincode, bad_pin = [], None, None, None
    # "near post office pincode is 560041": no commas, so put them in before the pincode and the landmark.
    text = re.sub(rf"\s+(?={PIN_WORDS}\s*(?:is\s*|:\s*)?\d)", ", ", text, flags=re.I)
    text = re.sub(r"(?<=\S)\s+(?=(near|nr\.?|landmark|opposite|opp\.|behind|next to|beside|above|below)\s)", ", ", text, flags=re.I)
    text = re.sub(r"\b(park|mandir|temple|school|masjid|church|hospital)\s+ke\s+(peeche|piche)\b", r"\1 ke peeche", text, flags=re.I)
    # "near metro 560038": the pincode is its own part (but "pincode 560038", "pin is 560038" stay together).
    text = re.sub(r"(\S+)\s+(?=\d{6}\b)",
                  lambda m: m.group(0) if re.fullmatch(rf"{PIN_WORDS}|is|:|-|,|\d+|code", m.group(1).strip(":-").lower())
                  or m.group(1).endswith((",", ":")) else m.group(1) + ", ", text, flags=re.I)
    text = re.sub(r"(?<=\d)[.।]\s+", ", ", text)                        # "560041. come tomorrow morning"
    text = re.sub(r"\b(\d{6})\s*(?:[-–]|\band\b|\bso\b|\baur\b|\bthen\b|\bpls\b|\bplease\b|और)?\s+(?=\S)", r"\1, ", text)
    parts = [p.strip(" .।") for p in text.split(",") if p.strip(" .।")]
    # "deliver Friday evening", "कल शाम को आना": a time, not part of the address (the day is read elsewhere).
    parts = [p for p in parts if not _time_part(p)]
    parts = [p for p in parts if not (read_wishes(p.lower()) and not re.search(r"\d", p))]   # "call before coming"
    # A phone number is never part of the address: "my number 98xxxxxxxx".
    parts = [p for p in parts if not re.search(r"(?<!\d)[6-9]\d{9}(?!\d)", p)
             and not re.fullmatch(r"(my\s+)?(number|phone|mobile|contact)(\s+(is|no\.?))?", p.strip().lower())]
    # "yes but it is Flat 9", "landmark is wrong, it is near City Hospital": lead-in words, not the house.
    parts = [re.sub(r"^(yes|ok|okay|no|haan|nahi)?\s*,?\s*(but\s+)?(it is|it's|its|the address is|the|"
                    r"(the\s+)?landmark\s+is(\s+wrong)?)\s+", "", p, flags=re.I).strip() for p in parts]
    parts = [p for p in parts if p and not re.fullmatch(r"(the\s+)?landmark\s+is(\s+wrong)?|wrong|galat", p.lower())]
    city = None
    for p in list(parts):                             # "Bengaluru 560038": the city they typed
        m = re.fullmatch(rf"({CITY_WORDS})\s*(\d{{6}})?", p, flags=re.I)
        if m:
            city = CITY_NAMES.get(m.group(1).lower(), m.group(1).title())
            parts.remove(p)
            if m.group(2):
                parts.append(m.group(2))
    while parts and re.fullmatch(FILLER, parts[0].lower()):
        parts.pop(0)                                  # never save "no," as part of the address
    if parts:
        parts[0] = re.sub(INTRO, "", parts[0], flags=re.I).strip()
    for part in [p for p in parts if p]:
        low = part.lower()
        pin_match = re.fullmatch(rf"(?:{PIN_WORDS}\s*(?:is\s*)?:?\s*)?(\d{{5,7}})", low)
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
    tidy = lambda t: re.sub(r"^[\s;,\-–]+|[\s;,\-–]+$", "", re.sub(r"\s*;\s*", ", ", t)) if t else t
    line_parts = [p for p in (tidy(p) for p in line_parts) if p]
    landmark = tidy(landmark) or None              # "Flat 7; Lake Road;," and "Bengaluru -" keep no stray marks
    if landmark and re.fullmatch(r"(hn|hnji|haan?|ha+|ji|jee|ok|okay|yes|ya|haanji|हाँ|हां|हा|जी|ஆம்|aama?)[.!]*", landmark.lower()):
        landmark = None                              # "hn ke paas": a yes word is never a landmark
    line1 = ", ".join(line_parts) or None
    if line1 and landmark and not re.search(r"\d", line1) and not re.search(HOUSE, line1.lower()) \
            and not re.search(STREET, line1.lower()):
        line1 = None                                  # "there is nothing" near a landmark is not a house
    if not (pincode or bad_pin or landmark or (line1 and re.search(HOUSE, line1.lower()))):
        return None
    out = {"line1": line1, "landmark": landmark, "pincode": pincode, "bad_pincode": bad_pin}
    if city:
        out["city"] = city
    return out


TIME_WORDS = (r"\b(today|tomorrow|tmrw|tonight|day after|monday|tuesday|wednesday|thursday|friday|saturday|morning|"
              r"afternoon|evening|aaj|kal|parso|parson|subah|shaam|sham|dopahar|naalai|nalai|maalai|kaalai|deliver|come|bring|"
              r"aana|aao|aaiye|vaanga|varunga)\b|आज|कल|परसों|सुबह|शाम|दोपहर|आना|आओ|आइए|இன்று|நாளை|மாலை|காலை|மதியம்|வாங்க|வாருங்கள்")


def _time_part(part):
    """A comma part that only says when to come: nothing but day, time and joining words.
    Any other word keeps the part ("Shaam Nagar", "सुबह अपार्टमेंट", "காலை மலர் குடியிருப்பு")."""
    low = part.lower()
    if not re.search(TIME_WORDS, low):
        return False
    rest = re.sub(TIME_WORDS, " ", low)
    rest = re.sub(r"\b(at|pe|par|on|ko|ke|se|please|pls|ji|after|before|baje|o'?clock|the|in|this|next|day|"
                  r"karo|kar|do|dena|jao|ya|or|and|aur|ok)\b|को|पर|या|और|ஆ|அல்லது", " ", rest)
    return not re.sub(r"[\s,.!?:\-]+", "", rest)


STREET = (r"\b(road|rd|street|st|lane|marg|nagar|colony|bazaar|bazar|market|sector|block|apts?|apartments?|society|chowk|"
          r"gali|villa|niwas|nivas|tower|enclave|vihar|layout|cross|main)\b|रोड|मार्ग|नगर|गली|சாலை|தெரு|நகர்")
# Big cities, with the first two digits of their pincodes (to tell when a new pincode is in another city).
CITY_PIN = {"Delhi": "11", "New Delhi": "11", "Mumbai": "40", "Bengaluru": "56", "Chennai": "60", "Kolkata": "70",
            "Hyderabad": "50", "Pune": "41", "Ahmedabad": "38", "Jaipur": "30", "Lucknow": "22", "Ranchi": "83",
            "Patna": "80", "Chandigarh": "16", "Noida": "20", "Gurugram": "12", "Kochi": "68", "Coimbatore": "64",
            "Indore": "45", "Bhopal": "46", "Madurai": "62", "Mysuru": "57", "Surat": "39", "Nagpur": "44"}
CITY_NAMES = {"delhi": "Delhi", "new delhi": "New Delhi", "mumbai": "Mumbai", "bombay": "Mumbai", "bengaluru": "Bengaluru",
              "bangalore": "Bengaluru", "chennai": "Chennai", "madras": "Chennai", "kolkata": "Kolkata", "calcutta": "Kolkata",
              "hyderabad": "Hyderabad", "pune": "Pune", "ahmedabad": "Ahmedabad", "jaipur": "Jaipur", "lucknow": "Lucknow",
              "ranchi": "Ranchi", "patna": "Patna", "chandigarh": "Chandigarh", "noida": "Noida", "gurgaon": "Gurugram",
              "gurugram": "Gurugram", "kochi": "Kochi", "cochin": "Kochi", "coimbatore": "Coimbatore", "indore": "Indore",
              "bhopal": "Bhopal", "madurai": "Madurai", "mysore": "Mysuru", "mysuru": "Mysuru", "surat": "Surat",
              "nagpur": "Nagpur", "दिल्ली": "Delhi", "मुंबई": "Mumbai", "बेंगलुरु": "Bengaluru", "चेन्नई": "Chennai",
              "रांची": "Ranchi", "पटना": "Patna", "சென்னை": "Chennai", "பெங்களூரு": "Bengaluru", "கோயம்புத்தூர்": "Coimbatore",
              "மதுரை": "Madurai"}
CITY_WORDS = "|".join(sorted((re.escape(k) for k in CITY_NAMES), key=len, reverse=True))


def city_for(old_city, pincode, typed=None):
    """The city to save with a new address: the one they typed; else the parcel's city if the
    new pincode is in that city; else none (we don't guess, and the TMS pincode check gives no city)."""
    if typed:
        return typed
    prefix = CITY_PIN.get((old_city or "").strip().title())
    if prefix and pincode and not pincode.startswith(prefix):
        return ""
    return old_city or ""


def read_pincode_only(text):
    """A message that just corrects the pincode: "Sorry, it's 400021 actually"."""
    digits = re.findall(r"\d+", text)
    long_ones = [d for d in digits if 5 <= len(d) <= 7]      # a 10-digit phone number is not a pincode
    if len(long_ones) == 1 and len(text) < 60:
        return long_ones[0]
    return None


# ---------------------------------------------------------------- one message
MAP_HOSTS = {"maps.app.goo.gl", "goo.gl", "google.com", "www.google.com", "maps.google.com",
             "google.co.in", "www.google.co.in", "maps.google.co.in"}
COORDS = re.compile(r"(?<![\w.₹])(?<!rs )(?<!rs\. )(-?\d{1,2}\.\d{4,8})\s*,\s*(-?\d{2,3}\.\d{4,8})(?![\d.])", re.I)
MEDIA_PART = re.compile(r"<\s*media omitted\s*>|\b(image|photo|audio|video|sticker|gif|document) omitted\b"
                        r"|\[\s*(photo|image|picture|voice|voice note|voice message|audio|audio message|video|sticker|gif)\s*\]"
                        r"|(?<!\S)[\w-]+\.(jpe?g|png|webp|heic|opus|ogg|m4a|mp3|aac|amr|mp4|3gp|webm)(?!\S)", re.I)
MEDIA_ALONE = re.compile(r"^\s*(voice (note|message)|audio message|photo|image|sticker)\s*$", re.I)


def map_link(text):
    """A Google Maps link that stands on its own, or coordinates inside India. The host is read with a URL
    parser and must be on a short list; https only, no user name or port. Never opened. Returns it or None."""
    for token in re.findall(r"(?:(?<=\s)|^)(https?://[^\s<>\"']+)", text or ""):
        try:
            u = urlsplit(token.rstrip(".,!)"))
            port = u.port
        except ValueError:
            continue
        host = (u.hostname or "").lower()
        if u.scheme != "https" or u.username or u.password or port or host not in MAP_HOSTS:
            continue
        if host == "goo.gl" and not u.path.startswith("/maps"):
            continue
        if host in ("google.com", "www.google.com", "google.co.in", "www.google.co.in") and not u.path.startswith("/maps"):
            continue
        if host.startswith("maps.google.") and not (u.path.startswith(("/maps", "/place"))
                                                     or (u.path in ("", "/") and re.fullmatch(r"q=-?\d{1,2}\.\d+,-?\d{1,3}\.\d+", u.query))):
            continue                                       # Google's redirect pages (/url?q=...) are not a map
        return token.rstrip(".,!)")
    for m in COORDS.finditer(text or ""):
        lat, lon = float(m.group(1)), float(m.group(2))
        if 6 <= lat <= 38 and 68 <= lon <= 98:              # inside India only
            return f"{m.group(1)},{m.group(2)}"
    return None


def read(original, now):
    """Everything the rules can see in one message. Keys only appear when found."""
    original = original or ""
    # A photo or voice note placeholder is taken out first; a caption beside it ("STOP") is still read.
    if MEDIA_ALONE.match(original):
        return {"media": True}
    stripped = MEDIA_PART.sub(" ", original)
    if stripped != original and not re.search(r"[^\W_]", stripped):
        return {"media": True}                                 # only a photo or voice note: we can't open it
    original = stripped
    # A Google Maps link or coordinates: kept for the rider, never opened, and never read as an address line.
    link = map_link(original)
    if link:
        original = original.replace(link, " ") if link in original else COORDS.sub(" ", original)
    original = re.sub(r"https?://\S+|\bwww\.\S+", " ", original)   # no other link is ever read as an address
    original = re.sub(r"[ \t]{2,}", " ", original).strip()
    original = re.sub(r"\S+@\S+\.\w+", " ", original)   # an email is never a pincode, a day or an AWB
    text = fold(clean(original))
    # "Good evening, kal subah": a greeting in front is never the time they want.
    text = re.sub(r"^(hi |hello |hey )?good (morning|afternoon|evening)[\s,.!]+(?=\S)", "", text)
    found = {}
    calls_only = has(text, r"\b(call|calls|calling|phone)\b|कॉल|फोन|फ़ोन|கால்|போன்") and not has(text, MSG_WORD) \
        and not has(text, r"^((please|pls|ok)\s+)?stop[.! ]*$|\bunsubscribe\b|\bremove\b|\bnumber\b|नंबर|நம்பர")
    courier_only = has(text, COURIER) and has(text, *DONT_SEND) and not has(text, r"\b(message|messages|msg|msgs|sms|text|texts|whatsapp|calls?)\b", r"मैसेज|संदेश|மெசேஜ்|செய்தி")
    band_turned = has(text, BAND_NOT_STOP)                   # "band mat karo", "bus stop", "full stop"
    stop_hit = has(text, *STOP) and not has(text, r"wasting|idiot|time\b") and not has(text, NOT_ABOUT_MESSAGES) \
        and not courier_only and not calls_only and not band_turned
    starts_with_stop = re.match(r"\s*stop\s*([.!,:;\-–—]|$)|\s*stop (this|it|now)[.! ]*$", text) or any(
        re.fullmatch(r"\s*((please|pls|plz|ok|okay|so|just|now|bas|not interested|no)[\s,]+)*stop(\s+(it|now|please|this|pls))?\s*", part)
        for part in re.split(r"[.!?\n]+", text))             # "enough!! stop.", "Not interested, stop.", "ok ok stop."
    wants = still_wants(text, now) and not starts_with_stop
    stop_then_plan = (starts_with_stop and not has(text, MSG_WORD)
                      and bool(_days_in(text, now)) and bool(read_slot(text)))
    if stop_then_plan:
        # "Stop. Wrong day. Friday evening": "stop, not that day", not surely an opt-out. Ask once.
        for k in ("return", "day", "slot", "prepaid", "no"):
            found.pop(k, None)
        found["stop_unsure"] = True
    elif (stop_hit or starts_with_stop) and not wants and has(text, UPDATES_WANTED):
        for k in ("return", "day", "slot", "prepaid", "no"):
            found.pop(k, None)
        found["stop_unsure"] = True                    # "msg mat bhejna band, updates chahiye": ask, never act
    elif (stop_hit or starts_with_stop) and not wants:  # "STOP" alone acts; "stop at the gate and call me" does not
        found["stop"] = True
    elif (not wants or has(text, THIRD_PERSON)) and has(text, MSG_WORD, r"\bspam\w*\b|स्पैम") and has(text, NEGATIVE) \
            and not has(text, NOT_ABOUT_MESSAGES) and not courier_only and not calls_only \
            and not has(text, r"wasting|idiot|time\b") \
            and not has(text, r"\b(don'?t|do not|never|pls don'?t|please don'?t)\s+stop\b") \
            and not has(text, *CONTACT_ME) and not has(text, r"\bstop at\b|\bnon[- ]?stop\b"):
        # Messages and a "no" together, with no sure reading: never read a return or a day
        # from it ("I don't want your messages" is not "I don't want the parcel"). Ask once.
        for k in ("return", "day", "slot", "prepaid", "no"):
            found.pop(k, None)
        found["stop_unsure"] = True
    elif has(text, *DONT_SEND) and not has(text, *ABOUT_PARCEL) and not _days_in(text, now) \
            and not read_slot(text) and not courier_only and not still_wants(text, now):
        found["stop"] = True                         # bare "मत भेजो": an opt-out
    # The "no" has to sit right beside the ask ("baat nahi karni", "don't want to talk"), not anywhere:
    # in "samajh nahi aa raha, kisi insaan se baat karwao" the "nahi" belongs to "don't understand".
    if has(text, *HELP) and not has(text, r"\bbaat (nahi|nahin|mat)\b|बात (नहीं|मत)|பேச (வேண்டாம்|மாட்டேன்)",
                                    r"\b(don'?t|do not|no need to) (want to )?(talk|speak)\b"):
        found["handoff"] = "asked_for_person"
        found.pop("return", None)                    # "ye sab nahi chahiye, agent se baat karni hai" is not a return
        found.pop("prepaid", None)
    unwish = []
    wishes = read_wishes(text, unwish)
    if wishes:
        found["wishes"] = wishes
    if unwish:
        found["unwish"] = unwish                     # "no, don't leave it with the guard"
        found["_drop_no"] = True
    for reason, patterns in HANDOFF.items():
        if reason == "call_me" and any(w in ("call_before", "call_on_arrival") for w in wishes):
            continue                                 # "call me before coming" is a wish for the rider
        if reason == "damaged" and "lift" in wishes and not has(text, r"\b(parcel|box|item|product|package|order)\b"):
            continue                                 # "the lift is broken" is a wish for the rider, not damage
        if has(text, *patterns):
            if reason == "tampered_or_missing" and "?" in text and has(text, r"\b(open|sealed)\s+or\b|\bor\s+(open|sealed)\b"):
                continue                             # "is the parcel open or sealed?": a question
            found["handoff"] = reason
    if found.get("handoff"):
        found.pop("prepaid", None)                   # set below; a hand-off is never a return or prepaid
    for kind, patterns in ASK.items():
        if has(text, *patterns):
            found["question"] = kind
            break
    if has(text, *DISPUTE):
        found["dispute"] = True
        if found.get("handoff") == "call_me":
            found.pop("handoff")                     # "he didn't call me": a complaint, not "call me"
        found.pop("no", None)                        # "nobody came" is not a no to our question
        found.pop("return", None)                    # "I never refused" is not a return
        found.pop("refused", None)
    # "return my second order", "दूसरा पार्सल वापस कर दो", "இன்னொரு பார்சலை": about a parcel this chat is not about.
    # ("dusra din", "another day" have no parcel word, so they still mean another day.)
    if (has(text, OTHER_PARCEL) and not has(text, BOUGHT_ANOTHER)
            and not (has(text, OTHER_IS_NOT_A_PARCEL) and (read_slot(text) or _days_in(text, now) or has(text, r"\bwith\b|\bsaath\b")))) \
            or has(text, THEIR_PARCEL_TOO):
        found["other_parcel"] = True
    elif has(text, BOTH_PARCELS):
        found["both_parcels"] = True
    if has(text, *THANKS):
        found["thanks"] = True
    if has(text, *NOT_HOME):
        found["not_home"] = True
    if has(text, *ABUSE):
        found["abuse"] = True
    if has(text, *MONEY):
        found["money"] = True
    if has(text, *PREPAID) and not has(text, *PREPAID_NO) and not found.get("handoff") \
            and found.get("question") != "upi_courier":
        found["prepaid"] = True
    if has(text, *KEEP):
        found["keep"] = True                         # "I didn't cancel", "मुझे चाहिए": they want the parcel
    if has(text, *RETURN) and not has(text, *KEEP) and not found.get("handoff"):
        found["return"] = True
    if found.get("stop"):
        for k in ("return", "prepaid"):              # "I don't want your messages" is not about the parcel
            found.pop(k, None)
    if found.get("return") and has(text, *PREPAID_NO) and not has(text, *RETURN_ACT):
        del found["return"]                          # "mujhe online nahi chahiye, cash dunga": about paying
    if found.get("return") and has(text, *DONT_SEND) and (_days_in(text, now) or has(text, *[p for ps in SLOTS.values() for p in ps])):
        del found["return"]                          # "நாளை அனுப்ப வேண்டாம்": not tomorrow, not a return
    if found.get("return") and (read_day(text, now) is not None or read_slot(text)) \
            and not has(text, *RETURN_ACT):
        # "I didn't want it, but send it tomorrow morning": a delivery request.
        del found["return"]
    after_hello = re.sub(rf"^({GREETING}){{1,3}}((sir|madam|ji|bhai|bhaiya)[\s,.!?]+)?(?=\S)", "", text)      # "hello, kaun?"
    if "?" in text and not found.get("question") and has(text, *QUESTION) and not has(text, *DELIVERY) and not read_slot(text) \
            and not has(after_hello, *WHO):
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
    elif address and address["line1"] and re.search(r"\d", address["line1"]) and "day" not in found \
            and "slot" not in found and not read_pincode_only(text) \
            and (re.search(HOUSE, address["line1"].lower()) or re.search(STREET, address["line1"].lower())):
        found["address_line"] = address["line1"]      # one piece of an address sent in parts
    elif (pin := read_pincode_only(text)):
        found["pincode_only"] = pin
    if has(text, *YES):
        found["yes"] = True
    elif clear_yes(original) and has_yes_word(original):
        found["yes"] = True                          # "haa", "hn krdo", "aamaam": every word a yes word
    if has(text, *NO) and not found.get("return") and not has(text, NO_ISSUE) and not found.pop("_drop_no", False):
        found["no"] = True
    found.pop("_drop_no", None)
    if found.get("return"):
        found.pop("yes", None)       # "return kar do" holds "kar do", but it asks for a return, not a yes
    if (found.get("yes") or found.get("return")) and has(text, *UNSURE):
        found.pop("yes", None)       # not a clear yes: the agent asks again and writes nothing
        found["unsure"] = True
    if has(text, *ADDRESS_OK) and not re.search(ADDRESS_NOT_OK, re.sub(r"आया ही नहीं|नहीं आया", " ", text)) \
            and not any(k in found for k in ("address", "pincode_only", "stop", "handoff", "return")):
        found["address_ok"] = True
        found.pop("address_line", None)
    if has(text, *ANY_DAY) and not (found.keys() - {"yes", "thanks"}):
        found["any_day"] = True
    if calls_only and has(text, *STOP) and not wants and not (found.keys() - {"no", "abuse"}):
        found["stop_unsure"] = True                  # "stop calling me again and again": ask if we should stop
    nothing_else = not (found.keys() - {"yes", "no", "unsure", "thanks", "off_topic"})
    if nothing_else and has(after_hello, *WHO):
        found["who"] = True
    elif not (found.keys() - {"slot"}) and re.fullmatch(rf"({GREETING}){{1,3}}" + r"(sir|madam|ji|bhai|there)?[\s,.!?]*", text):
        found.pop("slot", None)                      # "good morning" is not a morning slot
        found["who"] = True
    elif nothing_else and has(text, *ADDRESS_WRONG) and not found.get("address_ok"):
        found["address_wrong"] = True
    elif nothing_else and has(text, *NO_CASH):
        found["no_cash"] = True
        found.pop("no", None)
    elif nothing_else and has(text, *CASH_READY) and not has(text, NEGATIVE, r"\?"):
        found["any_day"] = True
    elif not (found.keys() - {"no"}) and len({d for d, _, _ in _days_in(text, now)}) > 1 and not has(text, NEGATIVE):
        found["any_day"] = True                      # "tomorrow morning or Tuesday evening": ask which one
    if link:
        found["map_link"] = link
        found.pop("address_line", None)
    return found


def date_for(day, now):
    return (now.date() + timedelta(days=day)).isoformat()
