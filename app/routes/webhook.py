"""POST /api/tms/webhook/{token}: the TMS tells us about a new NDR.

Register it once with:  POST /v1/webhooks {"url": "https://<our host>/api/tms/webhook/<WEBHOOK_TOKEN>"}
We answer 200 fast, even for a repeat, so the TMS does not retry forever.
"""
import hmac
import logging

from fastapi import APIRouter, Body, HTTPException, Request

from app import config, intake
from app.tms import TMSUnavailable

log = logging.getLogger("ndr.webhook")
router = APIRouter()


@router.post("/api/tms/webhook/{token}")
def tms_webhook(token: str, request: Request, payload: dict = Body(default={})):
    # A plain def, not async: FastAPI runs it in a worker thread, so the TMS
    # call below can't freeze the whole server while it waits.
    # compare_digest: takes the same time for any wrong token, so it can't be guessed letter by letter
    if not config.WEBHOOK_TOKEN or not hmac.compare_digest(token, config.WEBHOOK_TOKEN):
        raise HTTPException(404)
    store, make_tms = request.app.state.store, request.app.state.make_tms
    try:
        new = intake.from_webhook(store, make_tms(config.TMS_API_KEY), payload)
    except TMSUnavailable:
        return {"ok": False, "reason": "TMS down; polling will find it"}   # still 200: polling covers it
    log.info("webhook: %s", "new NDR" if new else "already known or not found")
    return {"ok": True, "new": bool(new)}
