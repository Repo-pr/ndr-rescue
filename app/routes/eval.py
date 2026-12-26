"""The two test endpoints the organisers call. Names, fields and replies
match the problem statement exactly. Only switched on when
ENABLE_EVAL_HOOKS=1, because anyone who can reach them can start a chat.

POST /api/eval/conversations                 {"awb", "tms_api_key"}
     -> {"conversation_id", "messages": [{"text"}]}
POST /api/eval/conversations/{id}/messages   {"text"}
     -> {"messages": [{"text"}]}   (after acting on it, TMS write-back included)
"""
import logging
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import agent, intake
from app.tms import TMSUnavailable

log = logging.getLogger("ndr.eval")
router = APIRouter()


class Start(BaseModel):
    awb: str
    tms_api_key: str


class Message(BaseModel):
    text: str


def _messages(texts):
    return [{"text": t} for t in texts]


@router.post("/api/eval/conversations")
def start_conversation(body: Start, request: Request):
    key = body.tms_api_key.strip()
    if not re.fullmatch(r"[\x21-\x7e]{1,200}", key):
        # A key with a line break or other hidden characters can't be sent as a header: say so, never a 500.
        raise HTTPException(401, "That TMS key is not valid.")
    store, tms = request.app.state.store, request.app.state.make_tms(key)
    try:
        ndr = tms.ndr(body.awb)
    except TMSUnavailable:
        raise HTTPException(503, "The TMS is not answering. Please try again shortly.")
    if ndr is None:
        raise HTTPException(404, "No NDR found for this AWB.")
    shipment = tms.shipment(body.awb)                    # was STOP said somewhere else?
    if shipment.ok and (shipment.body or {}).get("opted_out"):
        store.run("INSERT OR IGNORE INTO opt_outs(tenant, awb, created_at) VALUES(?,?,datetime('now'))",
                  (tms.tenant, body.awb))
    intake.record(store, tms.tenant, ndr, "eval")      # so it shows in the console and timeline
    conv_id, texts = agent.start(store, tms, ndr, channel="eval")
    store.change("UPDATE ndrs SET conversation_id=? WHERE tenant=? AND ndr_id=?",
                 (conv_id, tms.tenant, ndr.get("ndr_id")))
    log.info("eval conversation %s started", conv_id)    # never the key, never the text
    return {"conversation_id": conv_id, "messages": _messages(texts)}


@router.post("/api/eval/conversations/{conversation_id}/messages")
def send_message(conversation_id: str, body: Message, request: Request):
    store = request.app.state.store
    conv = agent.load(store, conversation_id)
    if conv is None or conv.get("channel") != "eval":
        # Only chats started on this address. A real customer's chat id is shown in the console, and this
        # address needs no login, so any other chat answers exactly as an unknown one.
        raise HTTPException(404, "No such conversation.")
    tms = request.app.state.make_tms(conv["tms_key"])
    texts = agent.handle(store, tms, conversation_id, body.text)
    return {"messages": _messages(texts or [])}
