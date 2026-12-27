"""The customer's chat page: /c/<token>, a link nobody can guess.

The customer sees only the messages: never our notes on why, never keys.
One message at a time per conversation (agent.handle holds a lock).
"""
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import agent, dates, try_chat
from app.templates import date_words
from app.main_paths import STATIC

router = APIRouter()
_sent, _sent_lock = {}, threading.Lock()


class Text(BaseModel):
    text: str


class TryChat(BaseModel):
    reason: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "en"


@router.post("/api/try")
def start_try_chat(body: TryChat, request: Request):
    """Start a home-page chat with no login. Made-up TMS, made-up parcel, rate limited."""
    if body.reason not in try_chat.REASONS or body.language not in try_chat.LANGS:
        raise HTTPException(422, "Pick a reason and a language from the list")
    visitor = request.client.host if request.client else "?"
    if not try_chat.allowed(visitor):
        raise HTTPException(429, f"That's {try_chat.PER_VISITOR_HOUR} chats this hour, the most we allow. "
                                 "The sample chats in the console are still open.")
    token = try_chat.create(request.app.state.store, body.reason, body.language)
    return {"chat_path": f"/c/{token}"}


@router.get("/call/{token}", include_in_schema=False)
@router.get("/c/{token}", include_in_schema=False)
def chat_page(token: str):
    return FileResponse(STATIC / "chat.html", headers={"Referrer-Policy": "no-referrer"})


@router.get("/api/chat/{token}")
def read_chat(token: str, request: Request):
    store = request.app.state.store
    conv = _conv(store, token)
    return _view(store, conv)


@router.post("/api/chat/{token}/messages")
def send(token: str, body: Text, request: Request):
    store = request.app.state.store
    conv = _conv(store, token)
    text = body.text.strip()
    if not text or len(text) > 500:
        raise HTTPException(422, "Please send a message of 1 to 500 characters")
    _slow_down(token)
    # A home-page "try it" chat talks to a made-up TMS in memory, never the real one.
    tms = try_chat.client() if conv["channel"] == try_chat.SOURCE else request.app.state.make_tms(conv["tms_key"])
    agent.handle(store, tms, conv["id"], text)
    return _view(store, agent.load(store, conv["id"]))


@router.get("/api/try/{token}/panel")
def try_panel(token: str, request: Request):
    """Beside a home-page try chat: what the agent understood and what the made-up courier system got."""
    store = request.app.state.store
    return try_chat.panel(store, _try_conv(store, token))


@router.post("/api/try/{token}/yes-again")
def try_yes_again(token: str, request: Request):
    store = request.app.state.store
    conv = _try_conv(store, token)
    _slow_down(token)
    again = try_chat.yes_again(store, conv)
    return {"again": again, **try_chat.panel(store, agent.load(store, conv["id"]))}


def _try_conv(store, token):
    conv = _conv(store, token)
    if conv["channel"] != try_chat.SOURCE:
        raise HTTPException(404, "This chat link is not valid")      # real and tester chats never show this
    return conv


def _conv(store, token):
    rows = store.rows("SELECT id FROM conversations WHERE chat_token=?", (token[:64],))
    if not rows:
        raise HTTPException(404, "This chat link is not valid")
    return agent.load(store, rows[0]["id"])


def _suggest(store, conv):
    """Which quick replies fit now. The page shows them in the customer's
    language and sends them as ordinary text, through the same agent and the
    same YES step, so a button can never do more than typing could."""
    state, plan = conv["state"], conv["plan"] or {}
    if state == "confirm":
        return ["yes", "no"]
    if state != "open":
        return []                                   # done, closed, opted out, or with a person
    if plan.get("action") == "reattempt":           # asking for the missing day and/or slot
        return [k for k, have in (("day", plan.get("date")), ("slot", plan.get("slot"))) if not have]
    if plan:
        return []
    # No plan yet: is the agent asking when to come?
    fixed = store.rows("SELECT 1 FROM outbox WHERE tenant=? AND awb=? AND status='done'"
                       " AND action IN ('address','prepaid')", (conv["tenant"], conv["awb"]))
    if fixed or conv["reason"] in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"):
        return ["day", "slot"]                      # e.g. after an address fix or a prepaid switch
    if conv["reason"] == "COD_NOT_READY":
        return ["prepaid", "day"]                   # "pay online, or another day?"
    if conv["reason"] == "CUSTOMER_REFUSED":
        return ["return", "day"]                    # "another day, or return it?"
    return []


def _view(store, conv):
    msgs = store.rows("SELECT sender, text, created_at FROM messages WHERE conversation_id=? AND sender!='system'"
                      " ORDER BY id", (conv["id"],))
    # The day buttons: only days we can really deliver on, with their real date.
    days = [date_words(d, conv["lang"]) for d in dates.allowed_days()]
    return {"brand": conv["brand"], "lang": conv["lang"], "state": conv["state"], "suggest": _suggest(store, conv), "days": days,
            "try": conv["channel"] == try_chat.SOURCE,
            # Switched to paying by link: the end note asks them to pay, never "nothing more is needed".
            "pays_by_link": bool(store.rows("SELECT 1 FROM outbox WHERE tenant=? AND awb=? AND action='prepaid' AND status='done'",
                                            (conv["tenant"], conv["awb"]))),
            "messages": [{"from": "you" if m["sender"] == "customer" else "us", "text": m["text"],
                          "at": m["created_at"]} for m in msgs]}


def _slow_down(token):
    """At most 20 messages a minute per chat, so one link can't flood us."""
    now = time.time()
    with _sent_lock:
        recent = [t for t in _sent.get(token, []) if now - t < 60]
        if len(recent) >= 20:
            raise HTTPException(429, "Too many messages. Please wait a minute.")
        _sent[token] = recent + [now]
