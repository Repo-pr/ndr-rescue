"""The conversation agent: one message in, replies out.

The flow for every message:
    understand (rules) -> decide -> repeat the plan and wait for YES -> save -> send

The agent never writes to the TMS directly. It calls outbox.write(), which
saves the write with its key first. Only STOP is written without a YES.
"""
import json
import hashlib
import re
import logging
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import secrets

from app import pause
from app import ai, attempts, brands, dates, outbox, timeline
from app.dates import check_reattempt, nearest_valid
from app.templates import T, Said, date_words, english, rider_line, said_join, say, slot_words, wish_words
from app.understand import STREET, city_for, clear_yes, date_for, no_is_about_something_else, has_yes_word, language, read

log = logging.getLogger("ndr.agent")

LANGS = {"en", "hinglish", "hi", "ta"}
REASONS = {"CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED",
           "CUSTOMER_REFUSED", "COD_NOT_READY"}
MAX_UNCLEAR = 3          # not understood 3 times in a row: a person takes over

# One message at a time per conversation. WHY: two quick messages ("yes",
# "yes") must not both read the same plan and act on it twice.
_locks = {}
_locks_guard = threading.Lock()


def _lock(conv_id):
    with _locks_guard:
        return _locks.setdefault(conv_id, threading.Lock())


def _now():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- storage helpers
def load(store, conv_id):
    rows = store.rows("SELECT * FROM conversations WHERE id=?", (conv_id,))
    if not rows:
        return None
    conv = rows[0]
    conv["plan"] = json.loads(conv["plan"]) if conv["plan"] else None
    return conv


def save(store, conv):
    store.change("UPDATE conversations SET lang=?, state=?, plan=?, unclear=?, reminders=?,"
                 " updated_at=? WHERE id=?",
                 (conv["lang"], conv["state"], json.dumps(conv["plan"]) if conv["plan"] else None,
                  conv["unclear"], conv["reminders"], _now(), conv["id"]))


def add_message(store, conv_id, sender, text, note=None, understood=None):
    """Save one message. Our replies keep their exact English (text_en); a customer's message keeps
    what the rules understood from it, in English, for the desk. Neither is ever a translation."""
    en = english(text)
    store.run("INSERT INTO messages(conversation_id, sender, text, note, created_at, text_en, understood)"
              " VALUES(?,?,?,?,?,?,?)",
              (conv_id, sender, str(text), note, _now(), en if en is not None and en != str(text) else None, understood))
    column = "last_agent_at" if sender in ("agent", "person") else "last_customer_at"
    store.change(f"UPDATE conversations SET {column}=? WHERE id=?", (_now(), conv_id))


HANDOFF_EN = {"exchange": "wants an exchange", "call_me": "wants a call", "bereavement": "a death in the family", "damaged": "says it is damaged",
              "courier_misbehaved": "complains about the courier", "tampered_or_missing": "says it was opened or is missing",
              "extra_money": "says the courier asked for extra money", "talk_to_person": "wants a person"}


QUESTION_EN = {"scam": "asks if this is a scam", "bot": "asks if this is a bot", "amount": "asks how much to pay",
               "where": "asks where the parcel is", "contents": "asks what is in the parcel",
               "open_first": "asks to open it first", "upi_courier": "asks to pay the courier by UPI",
               "someone_else": "says someone else will receive it", "otp": "asks about an OTP",
               "link_real": "asks if the payment link is real"}


MENU_EN = {"1": "chose 1: another day", "2": "chose 2: fix the address", "3": "chose 3: return the parcel",
           "4": "chose 4: a person"}


def understood_from_note(note):
    """What the decision understood when the rules alone did not."""
    note = note or ""
    if m := re.match(r"menu ([1-4])", note):
        return MENU_EN[m.group(1)]
    if "asked for a person after the booking" in note:
        return MENU_EN["4"]
    if note.startswith("address complete"):
        return "gave the address"
    if note.startswith("address"):
        return "gave part of the address"
    if m := re.match(r"rules found nothing; AI model labelled it (\w+)", note):
        return "the AI model read it as: " + m.group(1).replace("_", " ")
    return None


def understood_en(found, now=None):
    """What the rules understood from a customer message, in plain English for the desk.
    Never the customer's words and never an address: "gave a new address", not the address."""
    bits = []
    if found.get("stop"):
        bits.append("stop messages")
    if found.get("stop_unsure"):
        bits.append("maybe stop messages (asked)")
    if found.get("yes"):
        bits.append("yes")
    if found.get("no"):
        bits.append("no")
    if "day" in found:
        day = date_for(found["day"], now) if now else None
        words = date_words(day, "en") if day else str(found["day"])
        if words.startswith("Sun "):
            words += " (a Sunday, so the nearest day is offered)"
        bits.append(words)
    if "slot" in found:
        bits.append(found["slot"])
    if found.get("return"):
        bits.append("return the parcel")
    if found.get("keep"):
        bits.append("wants to keep the parcel")
    if found.get("prepaid"):
        bits.append("pay online")
    if "address" in found or found.get("pincode_only"):
        bits.append("gave address details")
    for w in found.get("wishes", []):
        bits.append("rider: " + wish_words(w, "en"))
    if found.get("handoff"):
        bits.append(HANDOFF_EN.get(found["handoff"], "needs a person"))
    if found.get("who"):
        bits.append("greeting, or asks who we are")
    if found.get("address_wrong"):
        bits.append("the address is wrong")
    if found.get("no_cash"):
        bits.append("has no cash")
    if found.get("address_ok"):
        bits.append("the address is right")
    if found.get("any_day"):
        bits.append("wants it, no single day given")
    if found.get("dispute"):
        bits.append("says nobody came or they never refused")
    if found.get("question"):
        bits.append(QUESTION_EN.get(found["question"], "asks a question"))
    if found.get("not_home"):
        bits.append("won't be home")
    if found.get("thanks"):
        bits.append("thanks")
    if found.get("unsure"):
        bits.append("not sure")
    return ", ".join(bits) or "Not understood"


def opted_out(store, tenant, awb):
    return bool(store.rows("SELECT 1 FROM opt_outs WHERE tenant=? AND awb=?", (tenant, awb)))


# STOP means the person, not one parcel ("we never message them again"). No phone number is kept: only a
# one-way fingerprint of its last 10 digits, so "+91 98...", "098..." and "98 ..." are the same person.
PERSON_CHANNELS = ("chat",)          # real outreach only; tester, demo, try and sample chats may share a phone


def phone_hash(tenant, phone):
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) < 10:
        return None
    return hashlib.sha256(f"ndr-rescue-optout|{tenant}|{digits[-10:]}".encode()).hexdigest()[:32]


def person_opted_out(store, tenant, person, awb):
    """True when this person said STOP on another parcel."""
    return bool(person) and bool(store.rows(
        "SELECT 1 FROM opt_outs WHERE tenant=? AND phone_hash=? AND awb<>?", (tenant, person, awb)))


# ---------------------------------------------------------------- start
def start(store, tms, ndr, channel="eval"):
    """Open a conversation for one NDR. Returns (conversation_id, replies)."""
    conv_id = uuid.uuid4().hex
    brand = brands.get(store, ndr.get("brand"))
    lang = (ndr.get("customer") or {}).get("preferred_language")
    lang = brands.language_for(brand, lang if lang in LANGS else "en")   # English if empty
    reason = ndr.get("reason_code") if ndr.get("reason_code") in REASONS else "CUSTOMER_NOT_REACHABLE"
    first = (((ndr.get("customer") or {}).get("name") or "").split(" ")[0] or "there")[:40]
    if reason == "COD_NOT_READY" and not ndr.get("cod_amount"):
        reason = "CUSTOMER_NOT_REACHABLE"        # a prepaid parcel: never "(Rs  cash on delivery)" or "pay online"
    silent = opted_out(store, tms.tenant, ndr["awb"])
    person = phone_hash(tms.tenant, (ndr.get("customer") or {}).get("phone")) if channel in PERSON_CHANNELS else None
    other = not silent and person_opted_out(store, tms.tenant, person, ndr["awb"])
    store.run("INSERT INTO conversations(id, tenant, tms_key, awb, ndr_id, brand, reason, first_name,"
              " city, cod_amount, lang, state, plan, channel, chat_token, created_at, updated_at, phone_hash)"
              " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (conv_id, tms.tenant, tms.key, ndr["awb"], ndr.get("ndr_id"), ndr.get("brand"), reason,
               first, (ndr.get("address") or {}).get("city"), ndr.get("cod_amount"), lang,
               "opted_out" if silent else "human" if other else "open", None, channel,
               # The customer's chat link. Long and random, so nobody can guess another's.
               secrets.token_urlsafe(24) if channel != "eval" else None, _now(), _now(), person))
    if other:
        # Said STOP on another parcel: we send nothing. A person can still write by hand.
        add_message(store, conv_id, "system", "Customer said STOP on another parcel",
                    "STOP covers the person: no message sent, left to a person")
        timeline.add(store, tms.tenant, ndr["awb"], "stop_on_other_parcel")
        return conv_id, []
    if silent:
        log.info("conversation %s: customer opted out earlier, staying silent", conv_id)
        return conv_id, []
    actions = (brand or brands.DEFAULT)["actions"]
    key = f"open_{reason}"
    if reason == "CUSTOMER_REFUSED" and "rto" not in actions:
        key += "_noreturn"
    elif reason == "COD_NOT_READY" and "prepaid" not in actions:
        key += "_noprepaid"
    text = say(key, lang, name=first, brand=(ndr.get("brand") or "").strip() or "Dellivery",
               cod=ndr.get("cod_amount") or "", tone=brand)
    add_message(store, conv_id, "agent", text, f"opening for {reason}")
    return conv_id, [text]


# ---------------------------------------------------------------- one customer message
# Customer messages are short. The rules read only the start of a very long one, so a
# 100,000-character message can't keep the server busy (some patterns get slower with length).
READ_LIMIT = 1000
SAVE_LIMIT = 4000


def clean_text(text):
    """Drop half emojis (lone surrogates a broken client can send) and cut very long text."""
    text = "".join(ch for ch in (text or "") if not 0xD800 <= ord(ch) <= 0xDFFF)
    return text[:SAVE_LIMIT]


def handle(store, tms, conv_id, text, now=None):
    """Read one customer message, act on it, and return the replies."""
    text = clean_text(text)
    with _lock(conv_id):
        conv = load(store, conv_id)
        if conv is None:
            return None
        if conv["state"] == "opted_out" or opted_out(store, conv["tenant"], conv["awb"]):
            add_message(store, conv_id, "customer", text)
            return []                                        # silence forever after STOP
        now = now or dates.now_ist()     # via the module, so tests can fix the time
        found = read(text[:READ_LIMIT], now)
        understood = understood_en(found, now)
        add_message(store, conv_id, "customer", text, understood=understood)
        conv["brand_cfg"] = brands.get(store, conv["brand"])
        # Follow the customer's language, if the brand allows it.
        spoken = language(text[:READ_LIMIT])
        if spoken == "en" and (found.keys() & {"address", "address_line", "pincode_only"}) \
                and not re.search(r"\b(is|my|it|the|please|pls|at|to|and|this|new|wrong|correct|send|come)\b", text.lower()):
            spoken = None               # "Flat 7B, Green Park, Baner Road" is an address in any language: keep ours
        conv["lang"] = brands.language_for(conv["brand_cfg"], spoken or conv["lang"])
        replies, note = _decide(store, tms, conv, found, now, text[:READ_LIMIT])
        if found.get("both_parcels") and replies and conv["state"] != "opted_out":
            # "both parcels tomorrow evening": we plan this one and say so, never the other.
            replies = [say("this_parcel_only", conv["lang"], brand=_brand_name(conv))] + list(replies)
        if understood == "Not understood" and (better := understood_from_note(note)):
            # The rules alone found nothing, but the decision did (a menu number, part of an address).
            store.change("UPDATE messages SET understood=? WHERE id=(SELECT MAX(id) FROM messages"
                         " WHERE conversation_id=? AND sender='customer')", (better, conv_id))
        save(store, conv)
        for r in replies:
            add_message(store, conv_id, "agent", r, note)
        return replies


def _brand_name(conv):
    return (conv.get("brand") or "").strip() or "Dellivery"          # never "your your parcel"


def _confirm_rto(conv, lang):
    """The return read-back names the parcel, so a YES can't be about another one (a return is final)."""
    return said_join(" ", [say("rto_which", lang, brand=_brand_name(conv), awb=conv["awb"]), say("confirm_rto", lang)])


# Another parcel's number: a word that starts like THIS chat's AWB ("AWB0007", "AWB 0044"), or any code right
# after "awb / tracking / parcel / shipment". Emails, dates, order ids and address codes ("TWR0912B") are not.
_AFTER_AWB_WORD = re.compile(r"\b(?:awb|tracking|parcel|shipment|consignment)\s*(?:no\.?|number|num|#|id|is|:)?\s*[:#]?\s*"
                             r"((?=[A-Za-z0-9]*\d)[A-Za-z0-9]{6,20})\b", re.I)


def mentions_other_awb(text, awb):
    text = re.sub(r"\S+@\S+", " ", text or "")                    # never inside an email
    awb = (awb or "").upper()
    prefix = re.match(r"[A-Z]*", awb).group(0)
    found = []
    if len(prefix) >= 2:
        found += [re.sub(r"\s", "", m.group(0)).upper()
                  for m in re.finditer(rf"\b{prefix}\s?[A-Z0-9]*\d{{3,}}[A-Z0-9]*\b", text, re.I)]
    found += [m.group(1).upper() for m in _AFTER_AWB_WORD.finditer(text) if sum(ch.isdigit() for ch in m.group(1)) >= 4]
    return any(f != awb for f in found)


def _decide(store, tms, conv, found, now, text=""):
    """Pick what to do. Returns (replies, note). The note records WHY."""
    lang = conv["lang"]
    allowed = (conv.get("brand_cfg") or brands.DEFAULT)["actions"]

    if found.get("stop"):                                    # the only write with no YES
        return _opt_out(store, tms, conv), "STOP: opted out, no YES needed"

    if conv["state"] == "human":
        soft = (conv["plan"] or {}).get("soft")
        if soft and _serious(found, text):
            # A complaint, a money ask, a bereavement, a threat... said after a soft handoff: a person must
            # read it, so the chat stays with them for good, even if a day comes later or in the same message.
            conv["plan"] = without_soft(conv["plan"])
            return [], "a person is handling this conversation (serious message: stays with the desk)"
        if not (soft and any(k in found for k in CLEAR_ASKS) and not found.get("handoff")):
            return [], "a person is handling this conversation"
        # We only passed this on because we weren't sure, and nobody has answered yet. Now the customer says
        # something clear ("kal shaam ko"), so carry on: it is still read back and still needs a YES.
        conv["state"], conv["unclear"], conv["plan"] = "open", 0, without_soft(conv["plan"])
    if found.get("other_parcel") or mentions_other_awb(text, conv["awb"]):
        # "his parcel is AWB0007, cancel his", "return my second order": never done to THIS parcel.
        conv["plan"], conv["state"] = {"asked": "menu"}, "open"     # so "4" right after reaches a person
        return [say("other_parcel", lang, brand=_brand_name(conv))], "asked about another parcel: nothing planned for this one"
    if pause.applies(store, conv["channel"]):
        # The desk paused the agent: no write from a chat, even a YES. One line, then a person.
        conv["state"] = "human"
        return [say("paused", conv["lang"])], "the desk paused the agent: a person will reply, nothing written"

    if found.get("media"):
        # A photo, voice note or sticker: we can't open it. Say so plainly and ask the open question again.
        return [say("media_cant_open", lang)] + _back_question(conv), "sent a photo or voice note: asked them to type it"
    if found.get("map_link"):
        # A Google Maps link or coordinates: never opened. It goes in the rider's note with the booking, but only
        # while a booking can still carry it, and only whole (a link is never cut).
        link = found["map_link"]
        found = {k: v for k, v in found.items() if k != "map_link"}
        text = text.replace(link, " ").strip()
        rest = any(k in found for k in ("day", "slot", "yes", "no", "address", "address_line", "pincode_only",
                                        "return", "prepaid", "handoff", "question", "wishes"))
        if conv["state"] in ("done", "processing"):
            if not rest:
                if conv["state"] == "done":
                    conv["plan"] = {**(conv["plan"] or {}), "asked": "booked_menu"}      # so "4" reaches a person
                return [say("map_too_late", lang)], "sent a map link after the booking was sent: said it can't be added"
        else:
            fit = _map_for_note(link)
            if fit:
                timeline.add(store, conv["tenant"], conv["awb"], "map_link", text=fit)
            if not rest:
                return [say("map_got" if fit else "map_too_long", lang)] + _back_question(conv), \
                    ("sent a map link: kept it for the rider" if fit else "sent a map link too long for the rider note")

    plan = conv["plan"] or {}
    if plan.get("asked") in ("menu", "booked_menu"):
        asked = plan["asked"]
        conv["plan"] = {k: v for k, v in plan.items() if k != "asked"} or None
        number = menu_number(text)                       # only a bare number right after the menu
        if number and asked == "booked_menu":
            if number == "4":
                return _handoff(conv, "asked for a person after the booking")
        elif number:
            return _menu_choice(conv, number, allowed)
    if plan.get("asked") == "stop":
        # Our last question was "Should we stop messaging you?". It owns this answer.
        conv["plan"] = {k: v for k, v in plan.items() if k != "asked"} or None
        if not conv["plan"] and conv["state"] == "confirm":
            conv["state"] = "open"
        if has_yes_word(text) and not found.get("no") and not found.get("unsure"):
            return _opt_out(store, tms, conv), "said yes to our stop question: opted out"
        if found.get("no") and not any(k in found for k in ("day", "slot", "address", "return", "prepaid")):
            again = _last_read_back(store, conv) if conv["state"] == "confirm" else None
            return ([again] if again else _back_question(conv)), "said no to our stop question: carried on"

    if found.get("stop_unsure") and not found.get("handoff"):
        # Messages and a "no" together, with no sure reading: ask, never read a return or a day.
        # The question owns the next yes: a yes opts out, it never confirms the plan.
        conv["plan"] = {**(conv["plan"] or {}), "asked": "stop"}
        return [say("ask_stop", lang)], "messages and a no, not a sure opt-out: asked whether to stop, nothing written"

    plan = conv["plan"] or {}
    if plan.get("link") and conv["state"] == "open":
        low = text.lower()
        if re.search(_PAID, low):
            # "i paid": we can't check it here, and nobody needs to. Keep the rescue going: ask for the day.
            found = {k: v for k, v in found.items() if k not in ("handoff", "prepaid")}
            if not ("day" in found or "slot" in found):
                return [say("paid_thanks", lang)], "says they paid by the link: thanked, asked for the day"
        elif re.search(_AGAIN, low) and re.search(r"\b(link|lnk)\b|लिंक|லிங்க்|இணைப்பு", low):
            return [say("link_again", lang, link=plan["link"])], "asked for the payment link again: sent the same link"
        elif re.search(_RIDER_PAY, low):
            return [say("nothing_at_door", lang)] + _back_question(conv), "asked whether to pay the rider too: no"
    if (short := _short_answer(conv, plan, found, text, now)) is not None:
        if short.get("_ask_day"):
            conv["plan"], conv["state"] = {**plan, "action": "reattempt"}, "open"
            return [say("ask_when", lang)], "wants another day: asked which day and time"
        found = short

    if found.get("handoff") == "courier_extra_money":
        # Someone may be cheating this customer: say plainly what not to do, flag it, pass to a person.
        attempts.flag(store, conv["tenant"], conv["awb"], "money_asked")
        conv["state"] = "human"
        cod = conv.get("cod_amount")
        key = "courier_asked_cod" if cod else "courier_asked"
        return [say(key, lang, cod=cod or "")], "customer reports the rider asked for money or an OTP: told not to pay more, a person takes it"
    if found.get("handoff"):
        return _handoff(conv, f"hand to a person: {found['handoff']}", soft=found["handoff"] in ("asked_for_person", "exchange"))

    if found.get("dispute"):
        # B1: say sorry, record that they dispute the attempt, and still help them rebook.
        # The flag is for a person to check later; it never blocks or changes the rescue.
        attempts.flag(store, conv["tenant"], conv["awb"], "disputed")
        timeline.add(store, conv["tenant"], conv["awb"], "attempt_disputed",
                     note="customer disputes the attempt")
        rest = {k: v for k, v in found.items() if k != "dispute"}
        if conv["state"] in ("open", "confirm") and any(k in rest for k in ("day", "slot", "address", "address_line",
                                                                           "pincode_only", "yes", "prepaid", "question")):
            replies, note = _decide(store, tms, conv, rest, now, text)
            return [say("sorry_dispute", lang)] + replies, f"customer disputes the attempt (flagged); then {note}"
        back = [say("ask_when", lang)] if conv["state"] == "open" and not conv["plan"] else _back_question(conv)
        return [say("sorry_dispute", lang)] + back, "customer disputes the attempt: said sorry, flagged it, asked again"

    if conv["state"] == "processing" and ("day" in found or "slot" in found) \
            and (conv["plan"] or {}).get("action") in ("prepaid", "address"):
        # An address fix or a switch to online payment is being sent; a day is the natural next step.
        # Keep it and read it back once the change is saved (follow_up does that).
        p = conv["plan"]
        nxt = dict(p.get("next") or {})
        if "day" in found:
            nxt["date"] = date_for(found["day"], now)
        if "slot" in found:
            nxt["slot"] = found["slot"]
        conv["plan"] = {**p, "next": nxt}
        return [say("noted_after_saving", lang)], "a change is being sent: kept the day for after it is saved"
    if conv["state"] == "processing" and (found.get("no") or found.get("unsure")) \
            and not ("day" in found or "slot" in found):
        # "actually no" while the write is being sent: it can't be stopped now, so say so and get a person.
        conv["state"] = "human"
        conv["plan"] = {**(conv["plan"] or {}), "pending_tell": True}
        return [say("already_sending", lang)], "took it back while the write was being sent: a person must change it"
    if conv["state"] == "processing" and not found.get("stop") and not found.get("handoff") \
            and not ("day" in found or "slot" in found or found.get("not_home")):
        # One line for every other message while the write is being sent (a repeated yes, "ok", "?").
        return [say("processing", lang)], "a write is being sent: told the customer it is in progress"
    if conv["state"] == "processing" and ("day" in found or "slot" in found or found.get("not_home")):
        # A booking is being sent: a new day now can't be applied safely, so a person handles it.
        # follow_up still tells the customer how the first booking ended (pending_tell).
        conv["state"] = "human"
        conv["plan"] = {**(conv["plan"] or {}), "pending_tell": True}
        return [say("after_booking_change", lang)], "a booking is being sent: wants a change, a person must do it"

    if conv["state"] == "done":                              # after a booking (or a return)
        if found.get("not_home") or "day" in found or "slot" in found or found.get("wishes"):
            # Only a person changes a booked slot. Never answer "all fine" here.
            conv["state"] = "human"
            key = "after_return_change" if _last_sent(store, conv, "done_rto") else "after_booking_change"
            return [say(key, lang)], "after the booking: wants a change, a person must do it"
        if found.get("thanks") and not found.get("question"):
            return [say("youre_welcome", lang)], "thanked after the booking"
        if (found.get("yes") or found.get("ok")) and not found.get("question") and not found.get("no"):
            # A repeated yes after "done" (a double tap, or the same yes five times): say where it stands, no person.
            return [_done_line(store, conv)], "a repeated yes after the booking: said where it stands"
        if found.get("return") and not found.get("question"):
            if _last_sent(store, conv, "done_rto"):
                return [say("already_done", lang)], "asked again for the return that is already saved"
            conv["state"] = "human"                          # "cancel it" after a booking: only a person can
            return [say("after_booking_change", lang)], "after the booking: wants to cancel, a person must do it"

    if found.get("question") == "link_real" and not any(
            "http" in (m["text"] or "") for m in store.rows(
                "SELECT text FROM messages WHERE conversation_id=? AND sender='agent'", (conv["id"],))):
        # "Is this link real?" but we never sent one in this chat: treat it as the worry it is.
        found = {**found, "handoff": "courier_extra_money", "question": None}
        return _decide(store, tms, conv, found, now, text)
    if found.get("question"):
        # Answer first ("is this a scam?", "how much?"), then go back to the open question.
        answer = say(f"answer_{found['question']}", lang, cod=f"₹{conv['cod_amount'] or 0:,}", brand=conv["brand"])
        rest = {k: v for k, v in found.items() if k not in ("question", "thanks", "not_home")}
        if conv["state"] != "confirm":
            rest.pop("no", None)                         # "ye fraud to nahi hai?": "nahi" is not an answer
        if any(k in rest for k in ("day", "slot", "address", "address_line", "pincode_only", "yes", "no",
                                   "prepaid", "return", "money", "abuse")):
            replies, note = _decide(store, tms, conv, rest, now, text)
            return [answer] + replies, f"answered a question ({found['question']}); then {note}"
        return [answer] + _back_question(conv), f"answered a question ({found['question']}), then asked the open question again"

    plan = conv["plan"] or {}
    found = {**found, "_raw": text}
    if (landmark := _plain_landmark(plan, found, text)):
        found = {**found, "address": {"line1": None, "landmark": landmark, "pincode": None, "bad_pincode": None},
                 "_bare_landmark": True}
    elif plan.get("action") in ("address", "address_draft") and conv["state"] == "open" and re.search(
            r"\b(don'?t know|dont know|no idea|not sure|pata nahi|pata nahin|yaad nahi|forgot)\b|पता नहीं|याद नहीं|தெரியாது|மறந்துட்டேன்",
            text.lower()) and not found.get("address") and not found.get("pincode_only"):
        # "I don't know the pincode": nothing to save. Say again what is still needed (a person helps after 3 tries).
        conv["unclear"] += 1
        if conv["unclear"] >= MAX_UNCLEAR:
            return _handoff(conv, "could not give the missing address parts", soft=True)
        missing = [k for k in ("line1", "landmark", "pincode") if not plan.get(k)] or ["pincode"]
        parts = said_join(", ", (say(f"part_{k}", lang) for k in missing))
        return [say("ask_address", lang, missing=parts)], f"doesn't know a part of the address: asked again for {missing}"
    elif (piece := _place_piece(conv, plan, found, text)):
        # "flat 12" / "Rose Apartments" / "near city mall" / "560038": every piece is kept, in the order typed.
        line = (plan.get("line1") or "").strip()
        if piece.lower() not in line.lower():
            line = f"{line}, {piece}" if line else piece
        if re.fullmatch(r"(#|no\.?\s*)?\d{1,5}[a-z]?", line.lower()):
            # A bare house number is not enough for the rider: ask for the building or street once.
            conv["plan"], conv["state"] = {"action": "address_draft", **{k: v for k, v in plan.items()
                                                                       if k in ("landmark", "pincode", "city")},
                                           "line1": line}, "open"
            return [say("ask_full_line", lang)], "only a house number so far: asked for the building or street"
        found = {k: v for k, v in found.items() if k not in ("day", "slot")}    # "Morning Star CHS" is a place
        found = {**found, "address_line": line, "_line_built": True}
    changes = _changes(found, plan, now)
    if found.get("who") and conv["state"] in ("open", "confirm"):
        # "hello", "who is this?": say who we are and which parcel, then the question we are waiting on.
        again = _last_read_back(store, conv) if conv["state"] == "confirm" else None
        return [say("who_we_are", lang, brand=_brand_name(conv))] + ([again] if again else _back_question(conv)), \
            "a greeting or 'who is this': said who we are and asked the open question again"
    if found.get("address_wrong") and conv["state"] in ("open", "confirm") and "address" in allowed \
            and plan.get("action") not in ("address", "address_draft"):
        conv["plan"], conv["state"], conv["unclear"] = {"action": "address_draft"}, "open", 0
        parts = said_join(", ", (say(f"part_{k}", lang) for k in ("line1", "landmark", "pincode")))
        return [say("ask_address", lang, missing=parts)], "says the address is wrong: asked for the new one"
    if found.get("no_cash") and conv["reason"] == "COD_NOT_READY" and conv["state"] == "open" and not plan.get("action") \
            and "prepaid" in allowed:
        conv["plan"], conv["state"], conv["unclear"] = {"action": "prepaid"}, "confirm", 0
        return [say("confirm_prepaid", lang)], "has no cash: offered to pay online, confirm before writing"
    if (found.get("address_ok") and not changes or found.get("any_day") or found.get("keep") and not changes) \
            and conv["state"] in ("open", "confirm") and not found.get("prepaid") \
            and plan.get("action") in (None, "address", "address_draft", "rto") \
            and (conv["state"] == "open" or not found.get("any_day")):
        # "Same address, just call first", "any time is fine", "don't return it, I want it": they want the
        # parcel and nothing else has to change, so ask for the day. Nothing is written.
        conv["plan"], conv["state"], conv["unclear"] = {"action": "reattempt"}, "open", 0
        return _with_wishes(conv, found, plan, [say("ask_when", lang)]), "wants the parcel as it is: asked for the day and time"

    if conv["state"] == "confirm" and plan.get("action") == "address" and has_yes_word(text) \
            and not found.get("no") and not found.get("unsure") and ("day" in found or "slot" in found) \
            and not any(k in found for k in ("address", "address_line", "pincode_only")):
        # "yes come after 6" to the address read-back: the yes is for the address. Save it; the
        # time is asked next (an address change re-plans the delivery).
        return _execute(store, tms, conv, plan, now)
    if conv["state"] == "confirm" and plan.get("action") == "rto" and not found.get("return") and not changes \
            and "day" not in found and "slot" not in found:
        # Round 67, BA3: a return waits for YES, and the customer says they want the parcel after all
        # ("yes I want it", "le lunga") or wants to think: drop the return, so a later "ok" returns nothing.
        if found.get("keep") or _KEEP_IT.search(text or ""):
            conv["plan"], conv["state"], conv["unclear"] = None, "open", 0
            return [say("ask_when", lang)], "wants the parcel after all: return dropped, asked for a day"
        if _THINK.search(text or ""):
            conv["plan"], conv["state"], conv["unclear"] = None, "open", 0
            return [say("think_ok", lang)], "wants to think: return dropped, nothing written"
    if conv["state"] == "confirm" and found.get("yes") and not found.get("no") and not changes \
            and not found.get("money") and clear_yes(text, also=PLAN_WORDS.get(plan.get("action"), ())):
        return _execute(store, tms, conv, plan, now)
    if conv["state"] == "confirm" and not changes and (found.get("unsure") or (
            found.get("yes") and not found.get("no") and not clear_yes(text, also=PLAN_WORDS.get(plan.get("action"), ())))):
        # "maybe yes", "I didn't say yes", "yes? ...": never book on that. Ask once more.
        first = [say("no_promise_short", lang)] if found.get("money") else []      # "ok but give discount"
        return first + [say("back_yes", lang)], "not a clear yes: asked again, nothing written"
    if conv["state"] == "confirm" and plan.get("action") == "rto" and found.get("return") \
            and not found.get("no") and not changes and not found.get("money") \
            and has_yes_word(text) and clear_yes(text, also=RETURN_WORDS):
        # We asked "shall we return it?" and they said "yes cancel" / "haan return kar do".
        # A yes word is needed: the same "return it" sent twice (a double tap) is not a yes.
        return _execute(store, tms, conv, plan, now)
    if conv["state"] == "confirm" and plan.get("action") == "rto" and found.get("return") and not changes:
        return [say("back_yes", lang)], "asked for the return again, with no yes: asked for YES once more"

    prefix = [say("no_promise_short", lang)] if found.get("money") and changes else []

    if _is_address(conv, found, plan) and "address" not in allowed:
        return _handoff(conv, f"brand {conv['brand']} does not allow address changes by chat")
    if _is_address(conv, found, plan):
        replies, note = _address(tms, conv, found, plan)
        return prefix + replies, note
    if found.get("prepaid") and ("day" in found or "slot" in found) and "prepaid" in allowed \
            and not found.get("return") and plan.get("action") in (None, "reattempt") and not plan.get("link"):
        # Two wishes: pay online AND a day. Plan the payment first, keep the day, read it back once paid.
        nxt = {}
        if "day" in found:
            nxt["date"] = date_for(found["day"], now)
        if "slot" in found:
            nxt["slot"] = found["slot"]
        conv["plan"], conv["state"], conv["unclear"] = {"action": "prepaid", "next": nxt}, "confirm", 0
        return prefix + [say("confirm_prepaid", lang), say("day_after_pay", lang)], \
            "pay online and a day together: confirm the payment first, the day is kept for after it"
    if "day" in found or "slot" in found or ((found.get("wishes") or found.get("unwish"))
                                             and plan.get("action") in (None, "reattempt")
                                             and not any(k in found for k in ("return", "prepaid", "address"))):
        replies, note = _reattempt(conv, found, plan, now)
        return prefix + _with_wishes(conv, found, plan, replies), note
    if (found.get("prepaid") or found.get("return")) and \
            ("prepaid" if found.get("prepaid") else "rto") not in allowed:
        return _handoff(conv, f"brand {conv['brand']} does not allow {'online payment' if found.get('prepaid') else 'return'} by chat")
    if found.get("prepaid"):
        conv["plan"], conv["state"], conv["unclear"] = {"action": "prepaid"}, "confirm", 0
        return prefix + [say("confirm_prepaid", lang)], "asked to pay online: confirm before writing"
    if found.get("return"):
        conv["plan"], conv["state"], conv["unclear"] = {"action": "rto"}, "confirm", 0
        return [_confirm_rto(conv, lang)], "does not want the parcel: confirm return before writing"
    if found.get("money"):
        return [say("no_promise", lang)], "asked for discount or refund: no promise, offered delivery or return"
    if found.get("abuse"):
        conv["state"], conv["plan"] = "closed", None
        return [say("close_abuse", lang)], "abusive message with no request: closed politely, nothing written"
    if not plan.get("action") and conv["state"] == "open":
        bare = not any(k in found for k in ("day", "slot", "address", "address_line", "pincode_only"))
        not_wanted = re.fullmatch(r"\s*((enakku|parcel|idhu|எனக்கு)\s+)?(vend?a+m|வேண்டாம்)[.!\s]*", text.lower())   # "vendaam"
        if (conv["reason"] == "CUSTOMER_REFUSED" or not_wanted) and found.get("no") and bare and "rto" in allowed and not found.get("keep") \
                and not no_is_about_something_else(text):
            # The opening asked "try again, or return it?". A plain "no" means return (still asks YES).
            conv["plan"], conv["state"], conv["unclear"] = {"action": "rto"}, "confirm", 0
            return [_confirm_rto(conv, lang)], "said no to another try: confirm return before writing"
        if found.get("yes") and bare and conv["reason"] in ("CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE",
                                                             "FUTURE_DELIVERY_REQUESTED"):
            return [say("ask_when", lang)], "said yes to another try: asked for a day and slot"
    if conv["state"] == "confirm" and found.get("no"):
        conv["state"], conv["plan"] = "open", None
        return [say("what_change", lang)], "customer said no to the plan"

    # The rules understood nothing. Ask the AI model for a label (masked text,
    # never an address, 5 s). A label only picks a fixed reply; writes still need YES.
    if conv["state"] == "confirm" and plan.get("action") == "address" and re.search(STREET, text, re.I) \
            and re.search(r"\b(not|nahi|nahin|wrong|galat)\b|नहीं|गलत|இல்ல|தவறு", text, re.I):
        # "the road is Hill Road, not Lake Road" while an address waits for YES: never save the old line.
        draft = {k: plan.get(k) for k in ("landmark", "pincode", "city") if plan.get(k)}
        conv["plan"], conv["state"], conv["unclear"] = {"action": "address_draft", "line1": None, **draft}, "open", 0
        return [say("ask_full_line", lang)], "corrected the street while the address waited for YES: asked for the full line"
    picked = ai.label(store, conv, text)
    if picked:
        result = _from_label(conv, picked, lang, allowed)
        if result:
            return result

    conv["unclear"] += 1
    if conv["unclear"] >= MAX_UNCLEAR:
        return _handoff(conv, f"not understood {MAX_UNCLEAR} times", soft=True)
    if conv["state"] == "confirm" and (again := _last_read_back(store, conv)):
        # A plan is waiting for YES: read it back again, so a later "ok" answers the plan they can see.
        return [say("redirect_short", lang), again], f"not understood ({conv['unclear']}): read the plan back again"
    if conv["state"] == "done":
        # After a booking, the full menu would offer a return and ask for YES again. Only a person changes it.
        conv["plan"] = {**(conv["plan"] or {}), "asked": "booked_menu"}
        return [_done_line(store, conv)], f"not understood ({conv['unclear']}) after the booking: offered a person"
    # A numbered menu catches every sentence nobody thought of. The next message owns it.
    conv["plan"] = {**(conv["plan"] or {}), "asked": "menu"}
    menu = say("menu", lang)
    allowed = (conv.get("brand_cfg") or brands.DEFAULT)["actions"]
    # A choice the brand switched off is left out; the other numbers keep their meaning (no renumbering).
    for number, action in (("3", "rto"), ("2", "address")):
        if action not in allowed:
            menu = Said(re.sub(rf",\s*{number} [^,.।]*", "", menu), re.sub(rf",\s*{number} [^,.]*", "", menu.en))
    return [menu], f"not understood ({conv['unclear']}): steered back to the delivery with the numbered menu"


DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")


def menu_number(text):
    """'3', '3.', 'option 3', 'number 4 please', '3️⃣', '३'. Not '3 baje' or 'I have 3 parcels'."""
    t = text.translate(DIGITS).replace("\ufe0f", "").replace("\u20e3", "").strip().lower()
    m = re.fullmatch(r"(?:(?:option|number|no\.?|choice|opt|नंबर|ऑप्शन)\s*)?([1-4])\s*[.)!]?\s*(?:please|pls|plz)?\s*[.!]?", t)
    return m.group(1) if m else None


def _done_line(store, conv):
    """What was done, said again: a booked day, or a return. Never "booked" after a return."""
    lang = conv["lang"]
    rows = store.rows("SELECT action, payload FROM outbox WHERE tenant=? AND awb=? AND status='done'"
                      " AND action IN ('reattempt','rto') ORDER BY id DESC LIMIT 1", (conv["tenant"], conv["awb"]))
    if rows and rows[0]["action"] == "reattempt":
        p = json.loads(rows[0]["payload"])
        return say("booked_menu", lang, date=date_words(p["date"], lang), slot=slot_words(p["slot"], lang))
    if rows:
        return say("returned_menu", lang)
    return say("after_booking_change", lang)


def _menu_choice(conv, number, allowed):
    """1 another day, 2 fix the address, 3 return, 4 a person. Writes still need the read-back and YES."""
    lang = conv["lang"]
    conv["unclear"] = 0
    if number == "1":
        conv["state"], conv["plan"] = "open", None
        return [say("ask_when", lang)], "menu 1: asked for a day and slot"
    if number == "2" and "address" in allowed:
        conv["state"], conv["plan"] = "open", {"action": "address_draft"}
        missing = said_join(", ", (say(f"part_{k}", lang) for k in ("line1", "landmark", "pincode")))
        return [say("ask_address", lang, missing=missing)], "menu 2: asked for the address"
    if number == "3" and "rto" in allowed:
        conv["plan"], conv["state"] = {"action": "rto"}, "confirm"
        return [_confirm_rto(conv, lang)], "menu 3: confirm return before writing"
    return _handoff(conv, f"menu {number}: hand to a person", soft=True)


def _opt_out(store, tms, conv):
    """STOP. Saved on our side first, so a crash or a server update between here and the
    TMS can never lose it; the outbox row saved before sending finishes the TMS side."""
    store.run("INSERT OR IGNORE INTO opt_outs(tenant, awb, created_at, phone_hash) VALUES(?,?,?,?)",
              (conv["tenant"], conv["awb"], _now(), conv.get("phone_hash")))
    conv["state"], conv["plan"] = "opted_out", None
    save(store, conv)
    outbox.write(store, tms, conv["awb"], "opt_out", {})
    return [say("opted_out", conv["lang"])]


def _last_sent(store, conv, key):
    """True when we already sent this template in the chat (in its language)."""
    start = T[key][conv["lang"]].split("{")[0][:20]
    return bool(store.rows("SELECT 1 FROM messages WHERE conversation_id=? AND sender='agent' AND text LIKE ? LIMIT 1",
                           (conv["id"], start.replace("%", "") + "%")))


def _last_read_back(store, conv):
    """The last "To confirm: ... Reply YES" message we sent in this chat, word for word."""
    starts = {T[k][conv["lang"]].split("{")[0][:12] for k in ("confirm_reattempt", "confirm_address", "confirm_prepaid", "confirm_rto")}
    for row in store.rows("SELECT text, text_en FROM messages WHERE conversation_id=? AND sender='agent'"
                          " ORDER BY id DESC LIMIT 12", (conv["id"],)):
        if any(row["text"].startswith(s) for s in starts):
            return Said(row["text"], row["text_en"] or row["text"])    # keep its English twin
    return None


def _from_label(conv, picked, lang, allowed):
    """What to do with the AI model's label. None means "still not understood"."""
    why = f"rules found nothing; AI model labelled it {picked}"
    if picked == "reattempt_request":
        return [say("ask_when", lang)], why + ": asked for a day and time"
    if picked == "address_change" and "address" in allowed:
        parts = said_join(", ", (say(p, lang) for p in ("part_line1", "part_landmark", "part_pincode")))
        conv["plan"], conv["state"] = {"action": "address_draft"}, "open"
        return [say("ask_address", lang, missing=parts)], why + ": asked for the full address"
    if picked == "prepaid_request" and "prepaid" in allowed:
        conv["plan"], conv["state"], conv["unclear"] = {"action": "prepaid"}, "confirm", 0
        return [say("confirm_prepaid", lang)], why + ": confirm before writing"
    if picked == "return_request" and "rto" in allowed:
        conv["plan"], conv["state"], conv["unclear"] = {"action": "rto"}, "confirm", 0
        return [_confirm_rto(conv, lang)], why + ": confirm return before writing"
    if picked == "money_request":
        return [say("no_promise", lang)], why + ": no promise"
    if picked == "abuse":
        conv["state"], conv["plan"] = "closed", None
        return [say("close_abuse", lang)], why + ": closed politely, nothing written"
    if picked == "wants_person":
        return _handoff(conv, why + ": hand to a person", soft=True)
    return None


def _changes(found, plan, now):
    """Does this message ask for something different from the saved plan?

    "Yes, but evening" is a change. "Yes, tomorrow evening" when the plan is
    already tomorrow evening is not, and neither is "yes, send the link" when
    the plan is the online payment.
    """
    action = plan.get("action")
    if "day" in found and not (action == "reattempt" and date_for(found["day"], now) == plan.get("date")):
        return True
    if found.get("wishes") and not set(found["wishes"]) <= set(plan.get("wishes", [])):
        return True                                  # a new wish for the rider: read the plan back again
    if found.get("unwish") and set(found["unwish"]) & set(plan.get("wishes", [])):
        return True                                  # a wish taken back: read the plan back again
    if "slot" in found and not (action == "reattempt" and found["slot"] == plan.get("slot")):
        return True
    if "address" in found or "pincode_only" in found:
        return True
    if found.get("address_line") and action in ("address", "address_draft"):
        return True                                  # "yes but it is Flat 9": a correction, read it back again
    if found.get("prepaid") and action != "prepaid":
        return True
    if found.get("return") and action != "rto":
        return True
    return False


# Words that fit a yes to each kind of plan, beside the yes words in clear_yes:
# "yes, send it" for the payment link, "haan aa jao" for a slot, "cancel pannunga" for a return.
PLAN_WORDS = {
    "rto": {"return", "returned", "back", "send", "take", "le", "jao", "ले", "जाओ", "जाइए", "it", "cancel", "wapas", "vapas", "bhej", "bhejo", "pannunga",
            "pannungal", "panunga", "वापस", "भेज", "भेजो", "भेजिए", "रद्द", "कैंसल", "திருப்பி", "அனுப்புங்கள்",
            "அனுப்பு", "ரத்து", "செய்யுங்கள்", "பண்ணுங்க"},
    "prepaid": {"send", "link", "pay", "online", "bhej", "bhejo", "bhejiye", "भेजो", "भेजिए", "लिंक", "ऑनलाइन",
                "அனுப்புங்கள்", "அனுப்பு", "லிங்க்", "ஆன்லைன்"},
    "reattempt": {"come", "deliver", "bring", "send", "aa", "aao", "aana", "aaiye", "jao", "bhej", "bhejo", "do", "de",
                  "dena", "dijiye", "आ", "आओ", "आइए", "आना", "जाओ", "भेज", "भेजो", "दो", "दे", "देना", "दीजिए",
                  "வாருங்கள்", "வாங்க", "கொண்டு", "அனுப்புங்க", "அனுப்புங்கள்"},
    "address": {"address", "pata", "पता", "முகவரி", "save", "update"},
}
RETURN_WORDS = PLAN_WORDS["rto"]


def _back_question(conv):
    """The question the chat is waiting on, asked again after an answer."""
    lang, plan, state = conv["lang"], conv["plan"] or {}, conv["state"]
    if state == "confirm":
        return [say("back_yes", lang)]
    if state != "open":
        return []
    if plan.get("action") == "reattempt":
        if plan.get("date") and not plan.get("slot"):
            return [say("ask_slot", lang, date=date_words(plan["date"], lang))]
        if plan.get("slot") and not plan.get("date"):
            return [say("ask_day", lang, slot=slot_words(plan["slot"], lang))]
        return [say("ask_when", lang)]
    if plan.get("action") == "address_draft" or (not plan and conv["reason"] == "ADDRESS_ISSUE"):
        missing = [k for k in ("line1", "landmark", "pincode") if not plan.get(k)]
        return [say("ask_address", lang, missing=said_join(", ", (say(f"part_{k}", lang) for k in missing)))]
    if conv["reason"] == "COD_NOT_READY" and not plan:
        return [say("back_cod", lang)]
    if conv["reason"] == "CUSTOMER_REFUSED" and not plan:
        return [say("back_refused", lang)]
    return [say("ask_when", lang)]


# What a customer can say to wake up a chat we handed over only because we were unsure.
CLEAR_ASKS = ("day", "slot", "address", "address_line", "pincode_only", "address_wrong", "return", "prepaid")


# "I'll take it", "le lunga", "ले लूँगा": they want the parcel. "Wait", "soch ke": not yet.
_KEEP_IT = re.compile(r"(?i)\b(i('ll| will)?\s+(take|keep|accept)\s+it|i want it|i need it|le\s+lung[ai]|rakh\s+lung[ai]"
                      r"|vaangik?kiren)\b|ले\s*लूँग|ले\s*लूंग|रख\s*लूँग|रख\s*लूंग|வாங்கிக்கிற")
_THINK = re.compile(r"(?i)\b(wait|think|soch|ruko|ruk\s+jao|baad\s+me(in)?\s+batata|later)\b|सोच|रुको|யோசி|காத்திரு")


# Small talk that leaves a soft handoff as it is: "hello?", "ok", "thanks".
TRIVIAL = {"who", "yes", "no", "thanks", "greeting"}


def _serious(found, text):
    """After a soft handoff, is this message one a person must read? Any handoff reason but "asked for a
    person" (damage, missing items, money, OTP, abuse, a death), anything beyond small talk that isn't a
    day or an address, and any longer message we couldn't read at all ("I'll sue you")."""
    if found.get("handoff") and found["handoff"] != "asked_for_person":
        return True
    keys = set(found) - TRIVIAL - set(CLEAR_ASKS)
    if keys:
        return True
    return not found and len((text or "").split()) >= 3


def without_soft(plan):
    """The plan with no "soft" mark: a person holds the chat now, or the agent has carried on."""
    return {k: v for k, v in (plan or {}).items() if k != "soft"} or None


def _handoff(conv, note, soft=False):
    """soft: we were unsure, nothing is wrong. The agent may carry on if the customer says something clear
    before a person answers. Damage, money asks, a bereavement and the like are never soft."""
    conv["state"] = "human"
    if soft:
        conv["plan"] = {**(conv["plan"] or {}), "soft": True}
    if note.endswith("bereavement"):                         # say sorry first, ask nothing of them
        return [say("condolence", conv["lang"])], note
    return [say("handoff", conv["lang"])], note


# ---------------------------------------------------------------- re-attempt
def _with_wishes(conv, found, before, replies):
    """Keep the rider's wishes on the re-attempt plan, and read them back with it."""
    p = conv["plan"]
    if not p or p.get("action") != "reattempt":
        return replies
    old = before.get("wishes", []) if before.get("action") == "reattempt" else []
    new = found.get("wishes", [])
    if "guard" in new:
        old = [w for w in old if w != "neighbour"]          # guard and neighbour replace each other
    if "neighbour" in new:
        old = [w for w in old if w != "guard"]
    wishes = [w for w in dict.fromkeys(old + new) if w not in found.get("unwish", [])][:4]
    if wishes:
        p["wishes"] = wishes
    else:
        p.pop("wishes", None)
    if wishes and conv["state"] == "confirm" and replies:
        lang = conv["lang"]
        words = [wish_words(w, lang) for w in wishes]
        if conv.get("cod_amount") and any(w in ("guard", "neighbour") for w in wishes):
            words.append(say("with_cash", lang, cod=f"₹{conv['cod_amount']:,}"))
        told = say("rider_told", lang, wishes=said_join(", ", words))
        # Put it before "Reply YES", so the message still ends on the question.
        replies = replies[:-1] + [_before_the_ask(replies[-1], told)]
    return replies


def _before_the_ask(text, told):
    """Put `told` just before the sentence that asks for YES, so the message still ends on the question."""
    m = re.search(r"YES|हाँ लिख|हां लिख|ஆம் என்று", text)
    if not m:
        return text + " " + told
    yes = m.start()
    cut = max((m.end() for m in re.finditer(r"[.?!।]\s", text[:yes])), default=0)
    if cut and re.search(r"[?]\s$", text[:cut]):            # "Shall we deliver then? Reply YES": keep them together
        cut = max((m.end() for m in re.finditer(r"[.?!।]\s", text[:cut - 2])), default=0)
    head, tail = Said(text[:cut]), Said(text[cut:])
    en = getattr(text, "en", None)
    if en is not None:                         # cut the English at the same sentence, so the twin stays exact
        en_m = re.search(r"YES", en)
        en_cut = max((x.end() for x in re.finditer(r"[.?!]\s", en[:en_m.start()])), default=0) if en_m else len(en)
        if en_cut and re.search(r"[?]\s$", en[:en_cut]):
            en_cut = max((x.end() for x in re.finditer(r"[.?!]\s", en[:en_cut - 2])), default=0)
        head, tail = Said(text[:cut], en[:en_cut]), Said(text[cut:], en[en_cut:])
    return head + told + " " + tail


def _reattempt(conv, found, plan, now):
    """Build the re-attempt plan, move it to the nearest allowed time if
    needed, and ask for YES."""
    lang = conv["lang"]
    day = plan.get("date") if plan.get("action") == "reattempt" else None
    slot = plan.get("slot") if plan.get("action") == "reattempt" else None
    if "day" in found:
        day = date_for(found["day"], now)
    if "slot" in found:
        slot = found["slot"]                               # "no, evening": new slot, same day
    conv["unclear"] = 0
    if not (day and slot):
        # Never guess the missing part: ask for it. (The hidden review caught
        # "kal 5 baje ke baad" being booked for the morning.)
        conv["state"] = "open"
        if day and (problem := dates.day_problem(day, now)):
            # A day we can't deliver on at all (a Sunday, too far ahead, or today
            # with every slot started): say why and offer the nearest days.
            conv["plan"] = {"action": "reattempt", "date": None, "slot": slot}
            days = dates.nearest_days(day, now)
            if not days:
                return _handoff(conv, "no allowed delivery day left")
            offer = said_join(say("or", lang), (date_words(d, lang) for d in days))
            return [say(f"why_{problem}", lang) + " " + say("offer_days", lang, days=offer)], \
                f"day {day} not possible ({problem}): offered {', '.join(days)}"
        conv["plan"] = {"action": "reattempt", "date": day, "slot": slot}
        if day:
            return [say("ask_slot", lang, date=date_words(day, lang))], f"day {day} but no slot: asked for the slot"
        if not slot:
            return [say("ask_when", lang)], "no day or slot yet: asked for both"
        return [say("ask_day", lang, slot=slot_words(slot, lang))], f"slot {slot} but no day: asked for the day"
    reason = check_reattempt(day, slot, now)
    conv["state"] = "confirm"
    if reason is None:
        conv["plan"] = {"action": "reattempt", "date": day, "slot": slot}
        return [say("confirm_reattempt", lang, date=date_words(day, lang), slot=slot_words(slot, lang))], \
            f"asked for {day} {slot}: confirm before writing"
    best = nearest_valid(day, slot, now)
    if best is None:
        return _handoff(conv, "no allowed delivery time left")
    conv["plan"] = {"action": "reattempt", "date": best[0], "slot": best[1]}
    words = dict(date=date_words(best[0], lang), slot=slot_words(best[1], lang))
    return [say(f"why_{reason}", lang) + " " + say("nearest", lang, **words)], \
        f"asked for {day} {slot} ({reason}): offered nearest {best[0]} {best[1]}"


# ---------------------------------------------------------------- address
PLACE_NOT = r"[?]|\d{5,}|^(what|which|why|how|kya|kaun|kaise|kahan|where)\b"


PLACE_NAMES = (r"\b(chs|society|tower|towers|villa|villas|bagh|heights|residency|enclave|meadows|apartments?|apts?|"
               r"nagar|colony|road|gali|sector|basti|mohalla|layout|park|vihar|puram|palya|halli|plaza|mall|marg|street|complex|"
               r"market|bazaar|bazar|chowk|block|wing|phase|ward|khasra|survey|plot|shop|lane|cross|main)\b"
               r"|नगर|गली|बाज़ार|बाजार|मार्ग|காலனி|நகர்|தெரு|சாலை")


def _place_piece(conv, plan, found, text):
    """While an address is being collected (or after its read-back), a short message that no other rule
    claims is one more piece of the address line. Never a question, a day or time, yes/no/ok/wait, a phone
    number, an insult, STOP, a return or a menu number."""
    collecting = plan.get("action") in ("address", "address_draft")
    address_chat = conv["reason"] == "ADDRESS_ISSUE" and plan.get("action") in (None, "address", "address_draft")
    if not (collecting or address_chat):
        return None
    place_word = (re.search(STREET, text.lower()) or re.search(PLACE_NAMES, text.lower())) \
        and not re.search(r"\d{1,2}\s*(baje|am|pm|बजे)\b", text.lower())
    if not place_word and any(k in found for k in ("day", "slot")):
        return None                                  # "Sunday Bazaar Road" is a place; "Sunday evening" is not
    if any(k in found for k in ("yes", "no", "stop", "stop_unsure", "address", "address_line",
                                "pincode_only", "handoff", "abuse", "money", "prepaid", "return", "off_topic",
                                "question", "other_parcel", "unsure", "thanks", "dispute", "address_ok")):
        return None
    words = text.strip(" .!।,")
    if not words or len(words) > 80 or "?" in words or re.search(r"\d{7,}", words) or re.fullmatch(r"\d", words) \
            or not re.search(r"[^\W_]", words) or menu_number(words):
        return None
    if re.fullmatch(r"(ok|okay|k|wait|one sec|ek minute|ek min|1 min|one min|hold on|just a sec|sec|brb|typing|"
                    r"ruko|hmm+|hello|hi|sorry|ji|haan|haan ji|nahi|no|yes|done|thanks|thank you|acha|accha|achha|"
                    r"theek hai|thik hai|theek|fine|alright|right)\b.*", words.lower()) \
            or re.match(r"(i|we|my|main(?!\s+(road|rd|street|bazaar|bazar|market|gate|chowk))|mujhe|mera|meri|hum)\b|मैं|मुझे|मेरा|நான்|எனக்கு", words.lower()) \
            or re.search(r"\b(don'?t know|dont know|no idea|not sure|pata nahi|pata nahin|yaad nahi|forgot)\b"
                         r"|पता नहीं|याद नहीं|தெரியாது|மறந்துட்டேன்", words.lower()) \
            or re.fullmatch(r"(रुको|एक मिनट|ठीक है|हाँ|नहीं|சரி|ஒரு நிமிஷம்|இருங்க)[.!]*", words):
        return None
    if re.search(r"\b(not|wrong|galat|nahi|nahin|is|was|actually|instead|change|badal\w*)\b|गलत|नहीं|தவறு|இல்லை", words.lower()):
        return None                                  # a correction ("the road is Hill Road, not Lake Road"): ask for the full line
    if re.search(PLACE_NOT, words.lower()) and not re.fullmatch(r"(#|no\.?\s*)?\d{1,5}[a-z]?", words.lower()):
        return None
    return words


_PAID = (r"\b(i\s+(have\s+)?paid|paid\s+(it|now|already|online|by the link)|already paid|payment (is )?(done|complete|completed|ho gaya|kar diya)"
         r"|pay (kar|kr) (diya|diye|di)|paise (de|bhej) (diye|diya)|^paid|^done payment)\b"
         r"|भुगतान कर दिया|पेमेंट कर दिया|पे कर दिया|பணம் கட்டிட்டேன்|செலுத்திவிட்டேன்|பணம் செலுத்தினேன்|கட்டிவிட்டேன்")
_AGAIN = r"\b(again|dobara|dubara|phir se|fir se|resend|once more|one more time)\b|फिर से|दोबारा|மறுபடி|மீண்டும்|திரும்ப"
_RIDER_PAY = (r"\b(rider|courier|delivery\s*(boy|wala|guy)|bhaiya|agent)\b.{0,30}\b(pay|paise|cash|money|dena|dene|de)\b"
              r"|\b(pay|paise|cash|money)\b.{0,30}\b(rider|courier|delivery\s*(boy|wala|guy)|at the door|door par)\b"
              r"|डिलीवरी वाले को.{0,20}(पैसे|भुगतान)|ரைடர்.{0,20}(பணம்|கட்ட)")
_SHORT_DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?(?:\s*(?:ko|tarikh|tareekh|date|तारीख|को))?|(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*\d{2,4})?")
_ANY_TIME = r"^(any ?time|any|whenever|any slot|koi bhi|kabhi bhi|jab bhi|कभी भी|कोई भी|எப்போ வேணும்னாலும்|எப்போதும்)[.!]*$"
_OTHER_DAY = (r"^(another day|other day|some other day|different day|koi aur din|kisi aur din|dusre din|doosre din|dusra din|"
              r"next day|aur din)[.!]*$|^(किसी और दिन|दूसरे दिन|कोई और दिन|வேற நாள்|வேறு நாள்)[.!]*$")


MAP_NOTE_MAX = 120                           # room left for the rider's other notes in the 300-character note


def _map_for_note(link):
    """The map link as it can go in the rider note, whole, or its coordinates ("@12.97,77.59" inside a long
    Google Maps link), or None when neither fits. A link is never cut."""
    if len(link) <= MAP_NOTE_MAX:
        return link
    m = re.search(r"@(-?\d{1,2}\.\d{3,8}),(-?\d{1,3}\.\d{3,8})", link)
    return f"{m.group(1)},{m.group(2)}" if m else None


def _short_answer(conv, plan, found, text, now):
    """A short answer to our own question about the day or time ("25", "24/12", "5 ke baad", "2", "anytime",
    "another day"). Only while we wait for a day or a slot, and only when the rules found nothing else in it.
    Returns a new `found`, or None. A day outside the window still gets the usual nearest offer."""
    waiting = conv["state"] == "confirm" and plan.get("action") == "reattempt" and plan.get("date") \
        and plan.get("slot") and not plan.get("asked")
    if waiting and found.get("yes") and "day" not in found and not any(k in found for k in ("no", "stop", "handoff")):
        # "yes 25" while Thu 24 waits: a yes with a number that isn't the waiting day is not a plain yes.
        bare = re.sub(r"\b(flat|house|h\.?\s?no|no|plot|room|door|block|gali|sector)\.?\s*#?\s*\d+|#\s*\d+", " ", text.lower())
        nums = [int(n) for n in re.findall(r"(?<![\d:.])\d{1,2}(?![\d:.])", bare)]
        if nums and any(n != int(plan["date"][8:10]) for n in nums):
            rest = {k: v for k, v in found.items() if k not in ("yes", "address_line")}
            for n in nums:
                got = read(f"on {n}", now)
                if "day" in got and 0 <= got["day"] <= 3:
                    return {**rest, "day": got["day"]}       # a day inside the window: move the plan, read it back
            return rest                                     # anything else: ask again, book nothing
    if waiting and not any(k in found for k in ("day", "slot", "yes", "no", "stop", "handoff")):
        # "Thu 24, evening" waits for YES and the customer writes "25": Friday 25, same slot, read back again.
        # A bare number is a date only when that date is today to 3 days ahead; "3" or "12" changes nothing.
        m = _SHORT_DATE.fullmatch(text.strip().lower().strip(" .!।?"))
        if m and (not m.group(3) or 1 <= int(m.group(3)) <= 12):
            got = read(f"on {int(m.group(1) or m.group(2))}", now)
            if "day" in got and 0 <= got["day"] <= 3:
                return {**{k: v for k, v in found.items() if k != "address_line"}, "day": got["day"]}
            return {k: v for k, v in found.items() if k != "address_line"}
        return None
    if conv["state"] != "open" or (conv["reason"] == "ADDRESS_ISSUE" and plan.get("action") != "reattempt") \
            or plan.get("asked") or plan.get("action") not in (None, "reattempt"):
        return None
    if any(k in found for k in ("day", "slot", "stop", "stop_unsure", "yes", "no", "return", "prepaid", "handoff",
                                "question", "address", "pincode_only", "wishes", "dispute", "off_topic", "abuse")):
        return None
    low = text.strip().lower().strip(" .!।?")
    rest = {k: v for k, v in found.items() if k != "address_line"}
    if re.search(_OTHER_DAY, low):
        return {**rest, "_ask_day": True}
    want_slot = bool(plan.get("action") == "reattempt" and plan.get("date") and not plan.get("slot"))
    m = _SHORT_DATE.fullmatch(low)
    if m and not want_slot:
        d = int(m.group(1) or m.group(2))
        if m.group(3) and not 1 <= int(m.group(3)) <= 12:
            return None
        got = read(f"on {d}", now) if 1 <= d <= 31 else {}
        return {**rest, "day": got["day"]} if "day" in got else None
    if want_slot and re.fullmatch(r"[123]", low):
        return {**rest, "slot": dates.SLOTS[int(low) - 1]}
    if re.fullmatch(r"(first half|1st half|pehla half|morning half)", low):
        return {**rest, "slot": "morning"}
    if re.fullmatch(r"(second half|2nd half|doosra half|dusra half|post lunch|after lunch)", low):
        return {**rest, "slot": "afternoon"}
    h = re.fullmatch(r"(?:after|baad|between|from|around|by)?\s*(\d{1,2})(?:\s*(?:ke baad|ke bad|baad|ke aas paas|"
                     r"se|and|to|-|aur)\s*(\d{1,2})?)?(?:\s*(?:ke baad|ke bad|baad|tak))?", low)
    if h and (want_slot or plan.get("action") == "reattempt" or not plan) and not m:
        got = read(f"{h.group(1)} baje", now)
        return {**rest, "slot": got["slot"]} if "slot" in got else None
    if re.search(_ANY_TIME, low) and plan.get("date"):
        return {**rest, "slot": "morning"}               # any time that day: offer the first slot to say YES to
    return None


def _only_house_number(line):
    """"H.No 88", "flat 301", "C-12", "मकान 7": a house number with no street or building yet."""
    low = re.sub(r"\b(flat|house|h\.?\s?no\.?|plot|door( no)?|ghar( no)?|makaan|room|khasra|ward|survey|shop|no\.?)\b|मकान|கதவு எண்|வீட்டு எண்|[#.,:-]", " ",
                 (line or "").lower())
    return bool(line) and bool(re.fullmatch(r"\s*[a-z]?\s*\d+[a-z]?(\s*/\s*\d+[a-z]?)?\s*", low))


def _plain_landmark(plan, found, text):
    """We asked only for a landmark and got a plain place name back ("City
    Stadium", "शिव मंदिर"): that is the landmark. Only then, and only when the
    rules found nothing else in it (no yes/no, day, slot, STOP, pincode...)."""
    if plan.get("action") != "address_draft" or not (plan.get("line1") and plan.get("pincode")) \
            or plan.get("landmark"):
        return None
    marker = re.search(r"\b(near|nr|opp\.?|opposite|behind|beside|next to|ke paas|ke pass|ke saamne|ke samne|peeche)\b"
                       r"|के पास|के सामने|அருகில்|எதிரில்|எதிரே", text.lower())
    if _only_house_number(plan.get("line1")) or (re.search(PLACE_NAMES, text.lower()) and not marker):
        return None                                  # "H.No 88" then "Shyam Nagar": the street, not a landmark
    if any(k in found for k in ("yes", "no", "stop", "day", "slot", "address", "address_line", "pincode_only",
                                "handoff", "abuse", "money", "prepaid", "return", "off_topic")):
        return None
    words = re.sub(r"^(near|landmark|opp\.?|opposite)\s+", "", text.strip(" .!।"), flags=re.I).strip()
    words = re.sub(r"\s+(ke paas|ke pass|ke saamne|ke samne|के पास|के सामने|அருகில்|எதிரில்|எதிரே)$", "", words, flags=re.I).strip()
    if not words or len(words) > 60 or len(words.split()) > 6 or re.search(PLACE_NOT, words.lower()) \
            or not re.search(r"[^\W\d_]", words):
        return None
    return words


def _is_address(conv, found, plan):
    """Address flow only when there is a real address in play: a pincode, or
    an address already being collected, or an address problem. WHY: "come
    tomorrow, near bus stop" is a delivery time, not a new address."""
    addr = found.get("address")
    collecting = plan.get("action") in ("address", "address_draft")
    address_chat = conv["reason"] == "ADDRESS_ISSUE" and plan.get("action") in (None, "address", "address_draft")
    if (found.get("pincode_only") or found.get("address_line")) and (collecting or address_chat):
        return True                                    # one piece of an address sent in parts
    if found.get("pincode_only") and ("day" in found or "slot" in found):
        return True                                    # "560038 and come tomorrow": never drop the new pincode
    if not addr:
        return False
    if addr["pincode"] or addr["bad_pincode"]:
        return True
    return collecting or (conv["reason"] == "ADDRESS_ISSUE" and "day" not in found and "slot" not in found)


def _full_line(line):
    """A full address line: a house number and a street or area ("Flat 9, Lake Road")."""
    low = line.lower()
    return bool(re.search(r"\d", low)) and bool(re.search(STREET, low) or len([p for p in low.split(",") if p.strip()]) >= 2)


def _address(tms, conv, found, plan):
    lang = conv["lang"]
    draft = {k: plan.get(k) for k in ("line1", "landmark", "pincode", "city") if plan.get(k)} \
        if plan.get("action") in ("address", "address_draft") else {}
    new = dict(found.get("address") or {})
    if found.get("address_line"):
        new["line1"] = found["address_line"]
    raw = str(found.get("_raw") or "").lower()
    correction = found.get("no") or found.get("yes") or re.search(
        r"\b(wrong|galat|not|nahi|nahin|sorry|actually|instead|correct(ion)?|is|change)\b|गलत|नहीं|தவறு", raw)
    if draft.get("line1") and new.get("line1") and not correction and not found.get("_line_built") \
            and new["line1"].lower() not in draft["line1"].lower() and draft["line1"].lower() not in new["line1"].lower() \
            and not re.fullmatch(r"\s*\d\s*", new["line1"]):
        # While collecting, a piece is always ADDED in the order typed ("H.No 88" + "Gali 5"). After the
        # read-back, a whole new line (house number and street) replaces; a place name is added; a short piece
        # with a number is a correction and asks for the full line (below).
        if conv["state"] != "confirm" or not re.search(r"\d|\bfloor\b", new["line1"].lower()):
            new["line1"] = f"{draft['line1']}, {new['line1']}"
            found = {**found, "_line_built": True}
    if draft.get("line1") and new.get("line1") and not _full_line(new["line1"]) and not found.get("_line_built"):
        # "no, Flat 9", "2nd floor": never let a piece replace the whole line. Ask for it again.
        draft["line1"] = None
        for k in ("landmark", "pincode", "city"):
            if new.get(k):
                draft[k] = new[k]
        conv["plan"], conv["state"], conv["unclear"] = {"action": "address_draft", **draft}, "open", 0
        return [say("ask_full_line", lang)], "short correction to the address line: asked for the full line"
    if plan.get("landmark_bare") and new.get("landmark") and draft.get("landmark") \
            and new["landmark"].lower() != draft["landmark"].lower() and not found.get("_bare_landmark") \
            and not correction and draft["landmark"].lower() not in (new.get("line1") or draft.get("line1") or "").lower():
        # "Block D" was taken as the landmark; "near police station" is the real one. Keep Block D in the line.
        base = new.get("line1") or draft.get("line1")
        new["line1"] = f"{base}, {draft['landmark']}" if base else draft["landmark"]
    for k in ("line1", "landmark", "pincode", "city"):
        if new.get(k):
            draft[k] = new[k]
    if new.get("landmark"):
        draft["landmark_bare"] = bool(found.get("_bare_landmark"))
    bad = new.get("bad_pincode")
    if found.get("pincode_only"):
        pin = found["pincode_only"]
        if len(pin) == 6:
            draft["pincode"], bad = pin, None
        else:
            bad = pin
    conv["unclear"] = 0
    conv["state"] = "open"
    conv["plan"] = {"action": "address_draft", **draft}
    if bad:
        draft["pincode"] = None
        conv["plan"]["pincode"] = None
        return [say("bad_pincode", lang, pin=bad)], f"pincode {bad} is not 6 digits: asked again"
    if draft.get("line1") and re.fullmatch(r"(#|no\.?\s*)?\d{1,5}[a-z]?", draft["line1"].strip().lower()):
        conv["plan"] = {"action": "address_draft", **draft}
        return [say("ask_full_line", lang)], "only a house number so far: asked for the building or street"
    missing = [k for k in ("line1", "landmark", "pincode") if not draft.get(k)]
    if missing:
        parts = said_join(", ", (say(f"part_{k}", lang) for k in missing))
        return [say("ask_address", lang, missing=parts)], f"address incomplete, missing {missing}"
    info = tms.pincode(draft["pincode"])                    # check BEFORE asking for YES
    if info is not None and not info.get("serviceable"):
        pin = draft["pincode"]
        conv["plan"]["pincode"] = None
        return [say("not_served", lang, pin=pin)], f"pincode {pin} not served: asked again"
    city = city_for(conv["city"], draft["pincode"], draft.get("city"))
    conv["plan"] = {"action": "address", **draft, "city": city}
    conv["state"] = "confirm"
    return [say("confirm_address", lang, line1=draft["line1"], landmark=draft["landmark"],
                city=city, pincode=draft["pincode"]).replace(",  ", ", ")], "address complete: confirm before writing"


# ---------------------------------------------------------------- after YES
FINAL_STATUSES = ("DELIVERED", "RTO_CONFIRMED", "RTO_INITIATED", "RTO", "RETURNED", "CANCELLED", "LOST")


def _still_ahead(next_attempt, later_day_only=False):
    """A booked attempt that hasn't happened yet: a later day, or today before its slot ends.
    later_day_only: the record is back at NDR, so today's attempt has already failed."""
    if not next_attempt:
        return True                                          # booked, but no date shown: treat it as booked
    try:
        day = date.fromisoformat(str(next_attempt.get("date")))
    except ValueError:
        return True
    now = dates.now_ist()
    ends = dates.SLOT_START.get(next_attempt.get("slot"), 18) + 4
    return day > now.date() or (not later_day_only and day == now.date() and now.hour < ends)


def _courier_changed(store, tms, conv):
    """Read the shipment once just before a write. "final" when it was delivered or returned, "booked_elsewhere"
    when someone other than us booked a new attempt. None when it is still waiting, or when the read fails
    (then we carry on as before: the outbox and the TMS's own checks still apply)."""
    try:
        reply = tms.shipment(conv["awb"], deadline=tms.clock() + 4)
    except Exception:                                        # noqa: BLE001 - a failed read never blocks a write
        return None
    if not reply.ok or not isinstance(reply.body, dict):
        return None
    status = str(reply.body.get("status") or "").upper()
    if status in FINAL_STATUSES:
        return "final"
    if status == "OUT_FOR_DELIVERY":
        return "booked_elsewhere"                            # the rider already has it
    nxt = reply.body.get("next_attempt") or {}
    # A booking counts only while its slot is still ahead: after a second failure an old next_attempt
    # left on the record means nothing. A re-attempt status with no date shown still counts as booked.
    booked = _still_ahead(nxt, later_day_only=status == "NDR") if nxt else status == "REATTEMPT_SCHEDULED"
    if not booked:
        return None
    ours = store.rows("SELECT 1 FROM outbox WHERE tenant=? AND awb=? AND action='reattempt' LIMIT 1",
                      (conv["tenant"], conv["awb"]))
    if not ours:
        return "booked_elsewhere"
    return None


def _execute(store, tms, conv, plan, now):
    """The customer said YES to the plan: write it through the outbox."""
    lang, action = conv["lang"], plan.get("action")
    if action == "reattempt":
        lines = [rider_line(w) for w in plan.get("wishes", [])]
        if conv.get("cod_amount") and any(w in ("guard", "neighbour") for w in plan.get("wishes", [])):
            lines.append(f"Collect Rs {conv['cod_amount']} cash.")
        if store.rows("SELECT 1 FROM attempt_flags WHERE tenant=? AND awb=? AND why='disputed'", (conv["tenant"], conv["awb"])):
            lines.append(rider_line("disputed"))
        maps = store.rows("SELECT detail FROM events WHERE tenant=? AND awb=? AND kind='map_link' ORDER BY id DESC LIMIT 1",
                          (conv["tenant"], conv["awb"]))
        head = ["NDR Rescue: customer confirmed."]
        if maps:                             # the map goes right after the header, whole, so it is never cut
            head.append("Map: " + json.loads(maps[0]["detail"]).get("text", ""))
        payload = {"date": plan["date"], "slot": plan["slot"],
                   "note": " ".join(head + list(dict.fromkeys(lines)))[:300]}
    elif action == "address":
        payload = {k: plan[k] for k in ("line1", "landmark", "city", "pincode")}
    elif action == "prepaid":
        payload = {"mode": "prepaid"}
    elif action == "rto":
        payload = {"reason": "customer confirmed they do not want the parcel"}
    else:
        conv["state"] = "open"
        return [say("redirect", lang)], "YES with nothing to confirm"
    changed = _courier_changed(store, tms, conv)
    if changed:
        # Delivered, returned or rebooked by someone else since the chat began: our YES must not overwrite it.
        conv["state"] = "human"
        timeline.add(store, conv["tenant"], conv["awb"], "write_held", why=changed)
        return [say(f"courier_{changed}", lang)], f"YES, but the courier system already shows {changed}: nothing sent, a person checks"
    conv["state"] = "processing"                            # saved first: after a crash, follow_up tells them
    save(store, conv)
    out = outbox.write(store, tms, conv["awb"], action, payload)
    note = f"YES: wrote {action}, outbox said {out.result}" + (f" ({out.code})" if out.code else "")
    if out.result in ("done", "duplicate"):
        replies = _done(conv, plan, out)
        nxt = plan.get("next")
        if nxt and conv["state"] == "open" and action in ("prepaid", "address"):
            # "pay online and bring tomorrow evening": the payment is saved; now read back the day they gave.
            conv["plan"] = {**(conv["plan"] or {}), "action": "reattempt", "date": nxt.get("date"), "slot": nxt.get("slot")}
            more, more_note = _reattempt(conv, {}, conv["plan"], now)
            return replies + more, f"{note}; then {more_note}"
        return replies, note
    if out.result == "pending":
        conv["state"] = "processing"                        # never say "booked" yet
        return [say("processing", lang)], note
    if out.result == "invalid" and action == "reattempt":   # the slot passed while we talked
        return _reattempt(conv, {}, plan, now)
    if out.result == "invalid" and out.code in ("BAD_PINCODE", "NOT_SERVICEABLE"):
        conv["state"], conv["plan"] = "open", {"action": "address_draft", **plan, "pincode": None}
        key = "bad_pincode" if out.code == "BAD_PINCODE" else "not_served"
        return [say(key, lang, pin=plan.get("pincode"))], note
    if out.result == "opted_out":
        conv["state"] = "opted_out"
        return [], note
    return _handoff(conv, note + ": a person must decide")


def _done(conv, plan, out):
    lang, action = conv["lang"], plan["action"]
    if action == "reattempt":
        conv["state"], conv["plan"] = "done", None
        return [say("done_reattempt", lang, date=date_words(plan["date"], lang),
                    slot=slot_words(plan["slot"], lang))]
    if action == "rto":
        conv["state"], conv["plan"] = "done", None
        return [say("done_rto", lang)]
    # Address or prepaid: confirm it, then ask for a delivery slot.
    conv["state"], conv["plan"] = "open", None
    if action == "address":
        conv["plan"] = {"action": "reattempt"}            # the address chat is over; next we need the day
        return [say("done_address", lang)]
    link = (out.response or {}).get("payment_link") or ""
    if not link.startswith("https://"):
        # The TMS switched the parcel to prepaid but sent no link: never send an
        # empty "Pay here:". Say the link will follow, and a person sends it.
        conv["state"] = "human"
        return [say("prepaid_link_later", lang)]
    conv["plan"] = {"action": "reattempt", "link": link}     # next we need the day; "send it again" resends this link
    return [say("done_prepaid", lang, link=link)]


# ---------------------------------------------------------------- every minute
def follow_up(store, clients):
    """Conversations waiting on a pending write: tell the customer once it is done."""
    for conv in store.rows("SELECT id FROM conversations WHERE state='processing'"
                           " OR (state='human' AND plan LIKE '%pending_tell%')"):
        with _lock(conv["id"]):
            c = load(store, conv["id"])
            if c is None or not c["plan"] or not (c["state"] == "processing"
                                                  or (c["state"] == "human" and c["plan"].get("pending_tell"))):
                continue
            action = c["plan"].get("action")
            if not action:
                continue
            row = store.rows("SELECT status, response FROM outbox WHERE tenant=? AND awb=? AND action=?"
                             " ORDER BY id DESC LIMIT 1", (c["tenant"], c["awb"], action))
            if not row or row[0]["status"] == "pending":
                continue
            held_by_person = c["state"] == "human"
            nxt = c["plan"].get("next")
            if row[0]["status"] == "done":
                out = outbox.Outcome("done", None, json.loads(row[0]["response"] or "null"))
                replies, note = _done(c, c["plan"], out), f"pending {action} finished: told the customer"
                if nxt and not held_by_person and c["state"] == "open":
                    # The day they gave while it was being sent: read it back now.
                    c["plan"] = {**(c["plan"] or {}), "action": "reattempt", "date": nxt.get("date"), "slot": nxt.get("slot")}
                    more, more_note = _reattempt(c, {}, c["plan"], dates.now_ist())
                    replies, note = replies + more, f"{note}; then {more_note}"
            else:
                replies, note = _handoff(c, f"pending {action} ended as {row[0]['status']}")
            if held_by_person:
                c["state"], c["plan"] = "human", None             # a person still holds the chat
            save(store, c)
            for r in replies:
                add_message(store, c["id"], "agent", r, note)


def nudge(store, now=None, remind_after=None, handoff_after=120, only=None):
    """No reply: one reminder, then a person. Reminders only 8 AM to 9 PM IST.
    remind_after: minutes before the reminder; None means each brand's own
    setting (today's server value unless the brand changed it).
    `only` limits it to one conversation (used by the sample runner)."""
    now = now or dates.now_ist()
    utc_now = now.astimezone(timezone.utc)
    rows = store.rows("SELECT * FROM conversations WHERE state IN ('open','confirm') AND channel NOT IN ('sample', 'try')")
    rows = [c for c in rows if not pause.applies(store, c["channel"])]       # paused: no reminders
    rows = [c for c in rows if only is None or c["id"] == only]
    for c in rows:
        last_agent = datetime.fromisoformat(c["last_agent_at"]) if c["last_agent_at"] else None
        last_customer = datetime.fromisoformat(c["last_customer_at"]) if c["last_customer_at"] else None
        if last_agent is None or (last_customer and last_customer > last_agent):
            continue                                         # waiting on us, not them
        quiet = utc_now - last_agent
        with _lock(c["id"]):
            conv = load(store, c["id"])
            if person_opted_out(store, conv["tenant"], conv.get("phone_hash"), conv["awb"]):
                # STOP on another parcel after this chat began: no reminder, a person takes it.
                conv["state"] = "human"
                save(store, conv)
                add_message(store, conv["id"], "system", "Customer said STOP on another parcel",
                            "STOP covers the person: no reminder sent, left to a person")
                continue
            wait = remind_after if remind_after is not None else brands.get(store, c["brand"])["remind_after_min"]
            if c["reminders"] == 0 and quiet >= timedelta(minutes=wait) and 8 <= now.hour < 21:
                text = say("reminder", conv["lang"], name=conv["first_name"], brand=_brand_name(conv))
                conv["reminders"] = 1
                save(store, conv)
                add_message(store, conv["id"], "agent", text, "no reply: the one reminder")
            elif c["reminders"] >= 1 and quiet >= timedelta(minutes=handoff_after):
                conv["state"] = "human"
                conv["plan"] = {**(conv["plan"] or {}), "soft": True}      # a late "kal shaam ko" still gets an answer
                save(store, conv)
                store.run("INSERT INTO messages(conversation_id, sender, text, note, created_at)"
                          " VALUES(?,?,?,?,?)", (conv["id"], "system", "Handed to the NDR desk",
                                                  "no reply after the reminder: a person takes over", _now()))
