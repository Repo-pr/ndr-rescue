"""The AI model's one small job: label a message the rules did not understand.

Rules always go first. The model is asked only when they found nothing, and:
- it gets MASKED text: every digit becomes #, emails and links are removed,
  and the customer's name is replaced, so no phone number, pincode or
  address detail can leave our server;
- a message that may hold an address is never sent at all;
- it must answer with one label from LABELS; anything else counts as "unclear";
- it has 5 seconds; if it is slow, down or has no key, we carry on with rules;
- it never writes to the TMS or to the customer. A label only picks which
  fixed reply we send, and every write still needs the customer's YES.
"""
import json
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from app import config

log = logging.getLogger("ndr.ai")

LABELS = ["reattempt_request", "address_change", "prepaid_request", "return_request",
          "money_request", "abuse", "wants_person", "other_question", "unclear"]
TIMEOUT = 5.0

PROMPT = (
    "You label one customer message about a failed parcel delivery in India. The message may be in "
    "English, Hinglish, Hindi or Tamil. Answer with exactly one label and nothing else:\n"
    "reattempt_request (wants delivery again / gives a time), address_change (says the address is wrong "
    "or gives directions), prepaid_request (wants to pay online), return_request (does not want the "
    "parcel), money_request (asks for discount, refund or compensation), abuse (insults only), "
    "wants_person (clearly asks to talk to a human being), other_question (about something else), "
    "unclear (greetings, 'who is this', single words, anything you are not sure of).\n"
    "Message: "
)

# Words that suggest an address. WHY: an address is personal data, and the
# brief says it must never reach an outside AI, even masked.
ADDRESS_HINTS = re.compile(
    r"\d{3,}|\b(flat|house|plot|door|street|road|lane|nagar|colony|sector|apartment|apt|block|floor|"
    r"near|landmark|opposite|behind|pin|pincode|gali|mohalla)\b|पता|गली|मकान|के पास|முகவரி|தெரு|அருகில்",
    re.IGNORECASE)


def may_hold_address(text):
    return bool(ADDRESS_HINTS.search(text or ""))


def mask(text, name=None):
    """Remove anything personal before the text leaves our server."""
    text = re.sub(r"\S+@\S+", "[email]", text or "")
    text = re.sub(r"https?://\S+|www\.\S+", "[link]", text)
    text = re.sub(r"\d", "#", text)
    if name and len(name) > 1:
        text = re.sub(re.escape(name), "[name]", text, flags=re.IGNORECASE)
    return text[:300]


PUBLIC = ("try", "demo")                       # chats anyone can start: their own, smaller AI cap


def label(store, conv, text, post=None):
    """One label from LABELS, or None if the model was not asked or failed."""
    if not config.GEMINI_API_KEY or conv.get("channel") == "sample" or may_hold_address(text):
        return None
    # Two daily caps. The public try and demo chats get their own smaller share, so strangers on the home
    # page can never use up what the tester's chats (and real customers) need. Past a cap, rules alone.
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    public = conv.get("channel") in PUBLIC
    cap = config.AI_CALLS_PER_DAY_PUBLIC if public else config.AI_CALLS_PER_DAY
    used = store.rows("SELECT COUNT(*) n FROM ai_calls WHERE at > ? AND COALESCE(channel, '') "
                      + ("IN" if public else "NOT IN") + " (%s)" % ",".join("?" * len(PUBLIC)), (since, *PUBLIC))[0]["n"]
    if used >= cap:
        return None
    started = time.monotonic()
    result, tokens = None, (None, None)
    try:
        raw, tokens = (post or _gemini)(PROMPT + mask(text, conv.get("first_name")))
        word = (raw or "").strip().lower().strip(".`'\" \n")
        result = word if word in LABELS else "unclear"
    except Exception as e:                    # slow, down, quota, bad answer: rules carry on
        log.info("AI label skipped: %s", type(e).__name__)
        result = "timeout" if isinstance(e, TimeoutError) else "error"
    store.run("INSERT INTO ai_calls(at, conversation_id, label, input_tokens, output_tokens, ms, channel)"
              " VALUES(?,?,?,?,?,?,?)",
              (datetime.now(timezone.utc).isoformat(), conv.get("id"), result, tokens[0], tokens[1],
               int((time.monotonic() - started) * 1000), conv.get("channel")))
    return result if result in LABELS else None


def _gemini(prompt):
    """Call Gemini's REST API. Returns (text, (input_tokens, output_tokens))."""
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent")
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 10}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "x-goog-api-key": config.GEMINI_API_KEY})   # key in a header, not the URL, so it is never logged
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read())
    except (urllib.error.URLError, OSError) as e:
        if "timed out" in str(e):
            raise TimeoutError from e
        raise
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    usage = data.get("usageMetadata", {})
    return text, (usage.get("promptTokenCount"), usage.get("candidatesTokenCount"))
