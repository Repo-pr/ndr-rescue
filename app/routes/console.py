"""The ops console API. Every route except login needs the login cookie.

The page itself is app/static/console.html; it calls these routes.
Data labels: source 'poll'/'webhook' = live NDRs, 'eval' = organisers' test
chats, 'demo' = the failure lab. Metrics are shown per label, never mixed,
and nothing is made up.
"""
import csv
import io
import json
import random
import re
import statistics
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

import threading

from app.templates import ready_replies
from app import pause, try_chat, what_happened
from app import ai, agent, attempts, auth, brands, compare, config, dates, intake, lab, lab_compare, outbox, privacy, scorecard, timeline
from app.tms import TMSUnavailable
from app.templates import date_words, say, slot_words

router = APIRouter(prefix="/api/console")
login_needed = [Depends(auth.require_login)]
ops_only = [Depends(auth.require_ops)]

LABEL = {"poll": "live", "webhook": "live", "eval": "tester", "demo": "demo", "sample": "sample", "try": "try"}
RESOLVED = ("done", "closed", "opted_out")


class Login(BaseModel):
    password: str


class Text(BaseModel):
    text: str


class Demo(BaseModel):
    reason: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "en"


class BrandSettings(BaseModel):
    tone: str
    actions: list[str]
    languages: list[str]
    remind_after_min: int | None = None


class Reveal(BaseModel):
    reason: str


class Correction(BaseModel):
    date: str
    slot: str
    reason: str


# ---------------------------------------------------------------- login
@router.post("/login")
def login(body: Login, request: Request, response: Response):
    ip = request.client.host if request.client else "?"
    role = auth.login_role(body.password, ip)
    if role is None:
        raise HTTPException(401, "Wrong password")
    response.set_cookie(auth.COOKIE, auth.make_token(role), max_age=auth.HOURS * 3600, httponly=True,
                        secure=request.url.scheme == "https", samesite="strict")
    return {"ok": True, "role": role}


@router.post("/judge")
def open_as_judge(request: Request, response: Response):
    """The judge view with no password. See auth.py for what such a visitor can't see or do."""
    if not config.OPEN_JUDGE:
        raise HTTPException(403, "The judge view needs a password on this server")
    if auth.role_of(request.cookies.get(auth.COOKIE)) not in ("ops", "judge"):      # never lowers a real login
        response.set_cookie(auth.COOKIE, auth.make_token("guest"), max_age=auth.HOURS * 3600, httponly=True,
                            secure=request.url.scheme == "https", samesite="strict")
    return {"ok": True}


@router.get("/session")
def session(request: Request):
    """Is this browser logged in? Answers 200 either way, so opening the
    console before logging in leaves no error in the browser's console."""
    return {"role": auth.role_of(request.cookies.get(auth.COOKIE)), "open_judge": config.OPEN_JUDGE}


@router.get("/me", dependencies=login_needed)
def me(request: Request):
    return {"role": request.state.role, "guest": request.state.guest, "hide_tester": request.state.hide_tester}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


# ---------------------------------------------------------------- list and metrics
@router.get("/ndrs", dependencies=login_needed)
def ndrs(request: Request, status: str = "open", reason: str = "", state: str = "", brand: str = "",
         label: str = "", q: str = "", flagged: int = 0, limit: int = 200):
    """The live list: failed twice first, then the most rupees at risk (as the agent contacts them)."""
    where, args = ["1=1"], []
    if status in ("open", "closed"):
        where.append("n.status=?"), args.append(status)
    for column, value in (("n.reason", reason), ("n.brand", brand)):
        if value:
            where.append(f"{column}=?"), args.append(value)
    if state == "none":                                  # not contacted yet
        where.append("c.state IS NULL")
    elif state:
        where.append("c.state=?"), args.append(state)
    if label:
        sources = [s for s, lab in LABEL.items() if lab == label] or ["-"]
        where.append(f"n.source IN ({','.join('?' * len(sources))})"), args.extend(sources)
    if request.state.hide_tester:
        where.append("n.source != 'eval'")               # the organisers' test chats stay private
    if q:
        where.append("n.awb LIKE ?"), args.append(f"%{q.strip()[:40]}%")
    if flagged:
        where.append("EXISTS (SELECT 1 FROM attempt_flags f WHERE f.tenant=n.tenant AND f.awb=n.awb AND f.why IN ('disputed', 'money_asked'))")
    rows = request.app.state.store.rows(
        "SELECT n.awb, n.brand, n.reason, n.cod_amount, n.payment_mode, n.city, COALESCE(c.lang, n.lang) AS lang,"
        " n.status, n.source,"
        " n.attempt_no, n.first_seen, c.id AS conversation_id, c.state, c.updated_at,"
        " (SELECT GROUP_CONCAT(f.why) FROM (SELECT why FROM attempt_flags f WHERE f.tenant=n.tenant"
        " AND f.awb=n.awb AND f.why IN ('disputed', 'money_asked') ORDER BY why) f) AS flags"
        " FROM ndrs n LEFT JOIN conversations c ON c.id = n.conversation_id"
        f" WHERE {' AND '.join(where)} ORDER BY COALESCE(n.attempt_no,1) DESC, COALESCE(n.cod_amount,0) DESC,"
        " n.first_seen LIMIT ?",
        (*args, max(1, min(limit, 500))))
    for r in rows:
        r["label"] = LABEL.get(r["source"], r["source"])
        r["flags"] = r["flags"].split(",") if r["flags"] else []
    return rows


@router.get("/attempt-check", dependencies=login_needed)
def attempt_check(request: Request, label: str = ""):
    """Counts of attempts flagged for checking, by why, city and reason."""
    sources = [s for s, lab in LABEL.items() if lab == label] if label else None
    if request.state.hide_tester and not sources:
        sources = [s for s in LABEL if s != "eval"]
    return attempts.summary(request.app.state.store, sources or None)


@router.get("/metrics", dependencies=login_needed)
def metrics(request: Request):
    """Contacted, resolved, rescued %, time to resolve: one block per data label."""
    store = request.app.state.store
    now = datetime.now(timezone.utc)
    convs = store.rows("SELECT c.id, c.tenant, c.awb, c.state, c.created_at, c.updated_at, n.source, n.cod_amount"
                       " FROM conversations c LEFT JOIN ndrs n ON n.conversation_id = c.id")
    rescued_writes = {(r["tenant"], r["awb"]): r["updated_at"] for r in store.rows(
        "SELECT tenant, awb, MIN(updated_at) updated_at FROM outbox WHERE status='done'"
        " AND action IN ('reattempt','address','prepaid') GROUP BY tenant, awb")}
    returned = {(r["tenant"], r["awb"]) for r in store.rows(
        "SELECT DISTINCT tenant, awb FROM outbox WHERE status='done' AND action='rto'")}
    out = {}
    for lab in ("live", "tester", "demo", "sample"):
        mine = [c for c in convs if LABEL.get(c["source"], "tester") == lab]
        # Resolved: the chat ended, or the TMS already has its outcome (a rescue or a return).
        # Rescued is always a part of resolved: a fixed address counts even if the chat goes on.
        resolved = [c for c in mine if c["state"] in RESOLVED or (c["tenant"], c["awb"]) in rescued_writes
                    or (c["tenant"], c["awb"]) in returned]
        rescued = [c for c in resolved if (c["tenant"], c["awb"]) in rescued_writes]
        minutes = []
        for c in resolved:
            end = rescued_writes.get((c["tenant"], c["awb"])) or c["updated_at"]
            minutes.append((_t(end) - _t(c["created_at"])).total_seconds() / 60)
        out[lab] = {
            "contacted": len(mine),
            "resolved": len(resolved),
            "rescued": len(rescued),
            "rescued_pct": round(100 * len(rescued) / len(mine), 1) if mine else None,
            "median_minutes_to_resolve": round(statistics.median(minutes), 1) if minutes else None,
            "rupees_rescued": sum(c["cod_amount"] or 0 for c in rescued),
            "needs_person": sum(1 for c in mine if c["state"] == "human"),
            # How long the oldest chat in "Needs a person" has waited since it got there.
            "longest_wait_minutes": round(max((now - _t(c["updated_at"])).total_seconds() / 60
                                              for c in waiting)) if (waiting := [c for c in mine if c["state"] == "human"]) else None,
        }
    open_ndrs = store.rows("SELECT COUNT(*) n, COALESCE(SUM(cod_amount),0) rs FROM ndrs WHERE status='open'"
                           " AND source IN ('poll','webhook')")[0]
    out["live"]["open_ndrs"], out["live"]["rupees_at_risk"] = open_ndrs["n"], open_ndrs["rs"]
    return out


def _report(store, label, day=None):
    """Today's report for the desk lead: per brand, from what the scorecard already counts. Read only, and it
    holds no names, phones or addresses. `day` is an IST date (YYYY-MM-DD); chats that began that day count."""
    day = day or datetime.now(dates.IST).strftime("%Y-%m-%d")
    start = datetime.fromisoformat(day).replace(tzinfo=dates.IST).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    sources = [s for s, lab in LABEL.items() if lab == label] or ["-"]
    marks = ",".join("?" * len(sources))
    convs = store.rows(f"SELECT c.id, c.tenant, c.awb, c.state, n.brand, n.cod_amount FROM conversations c JOIN ndrs n"
                       f" ON n.conversation_id = c.id WHERE n.source IN ({marks}) AND c.created_at >= ? AND c.created_at < ?",
                       (*sources, start.isoformat(), end.isoformat()))
    rescued = {(r["tenant"], r["awb"]) for r in store.rows(
        "SELECT DISTINCT tenant, awb FROM outbox WHERE status='done' AND action IN ('reattempt','address','prepaid')")}
    flagged = {(r["tenant"], r["awb"]) for r in store.rows("SELECT DISTINCT tenant, awb FROM attempt_flags")}
    lost = {r["conversation_id"]: r["n"] for r in store.rows(
        "SELECT conversation_id, COUNT(*) n FROM messages WHERE sender='customer' AND understood='Not understood'"
        " GROUP BY conversation_id")}
    rows = {}
    for c in convs:
        r = rows.setdefault(c["brand"] or "Not set", {"brand": c["brand"] or "Not set", "contacted": 0, "rescued": 0,
                                                       "rupees_rescued": 0, "needs_person": 0, "checks": 0,
                                                       "not_understood": 0})
        key = (c["tenant"], c["awb"])
        r["contacted"] += 1
        if key in rescued:
            r["rescued"] += 1
            r["rupees_rescued"] += c["cod_amount"] or 0
        r["needs_person"] += c["state"] == "human"
        r["checks"] += key in flagged
        r["not_understood"] += lost.get(c["id"], 0)
    card = scorecard.build(store, sources)
    return {"day": day, "label": label, "rows": sorted(rows.values(), key=lambda r: -r["contacted"]),
            "per_rescue_rupees": card["cost"]["per_rescue_rupees"], "limit_rupees": card["cost"]["limit_rupees"]}


def _cell(value):
    """A CSV cell that a spreadsheet can never run as a formula (= + - @ at the start, also after a tab)."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _check_report(label, day):
    """Only a known tab, and only a real date (2026-02-30 is not one)."""
    if label not in ("live", "tester", "demo", "sample"):
        raise HTTPException(400, "label must be live, tester, demo or sample")
    if day:
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, "day must be a real date, YYYY-MM-DD")


@router.get("/report", dependencies=login_needed)
def report(request: Request, label: str = "live", day: str | None = None):
    _check_report(label, day)
    return _report(request.app.state.store, label, day)


@router.get("/report.csv", dependencies=login_needed)
def report_csv(request: Request, label: str = "live", day: str | None = None):
    _check_report(label, day)
    rep_ = _report(request.app.state.store, label, day)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Brand", "Contacted", "Rescued", "Rupees rescued", "Needs a person", "Attempts to check", "Messages not understood"])
    for r in rep_["rows"]:
        w.writerow([_cell(r[k]) for k in ("brand", "contacted", "rescued", "rupees_rescued", "needs_person", "checks", "not_understood")])
    # A byte-order mark first, so Excel shows Hindi and Tamil brand names correctly.
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="ndr-report-{rep_["day"]}-{label}.csv"'})


@router.get("/where-it-works", dependencies=login_needed)
def where_it_works(request: Request, label: str = "live"):
    """Where the agent works and where it doesn't: rescued out of contacted by language and by reason,
    as plain counts ("3 of 4", never a % on small numbers), and the last 20 customer messages the agent
    did not understand, masked, each linked to its chat. Each one is a rule to add."""
    store = request.app.state.store
    sources = [s for s, lab in LABEL.items() if lab == label] or ["-"]
    marks = ",".join("?" * len(sources))
    convs = store.rows(f"SELECT c.id, c.tenant, c.awb, c.lang, c.reason, c.plan FROM conversations c JOIN ndrs n"
                       f" ON n.conversation_id = c.id WHERE n.source IN ({marks})", tuple(sources))
    rescued = {(r["tenant"], r["awb"]) for r in store.rows(
        "SELECT DISTINCT tenant, awb FROM outbox WHERE status='done' AND action IN ('reattempt','address','prepaid')")}

    def table(key, words):
        groups = {}
        for c in convs:
            g = groups.setdefault(words.get(c[key], c[key] or "Not set"), [0, 0])
            g[0] += 1
            g[1] += (c["tenant"], c["awb"]) in rescued
        return [{"name": n, "contacted": a, "rescued": b, "text": f"{b} of {a}"}
                for n, (a, b) in sorted(groups.items(), key=lambda kv: -kv[1][0])]

    ids = {c["id"]: c for c in convs}
    lost = store.rows(f"SELECT m.conversation_id, m.text, m.created_at FROM messages m JOIN conversations c"
                      f" ON c.id = m.conversation_id JOIN ndrs n ON n.conversation_id = c.id WHERE m.sender='customer'"
                      f" AND m.understood='Not understood' AND n.source IN ({marks}) ORDER BY m.id DESC LIMIT 20",
                      tuple(sources))
    not_understood = []
    for m in lost:
        c = ids.get(m["conversation_id"])
        plan = json.loads(c["plan"]) if c and c["plan"] else None
        parts = privacy.address_parts(plan)
        text = privacy.mask_customer(m["text"], parts)
        if ai.may_hold_address(text):       # a message the agent couldn't read may hide an address: mask it all
            text = privacy.mask_words(text)
        not_understood.append({"conversation_id": m["conversation_id"], "awb": c["awb"] if c else "",
                               "text": text, "at": m["created_at"]})
    said = store.rows(f"SELECT COUNT(*) n FROM messages m JOIN ndrs n ON n.conversation_id = m.conversation_id"
                      f" WHERE m.sender='customer' AND n.source IN ({marks})", tuple(sources))[0]["n"]
    return {"by_language": table("lang", LANG_WORDS), "by_reason": table("reason", REASON_WORDS),
            "not_understood": not_understood, "customer_messages": said}


@router.get("/scorecard", dependencies=login_needed)
def pilot_scorecard(request: Request, label: str = "live"):
    """Cost per rescue, part by part, and the brief's four goals, for one data label."""
    sources = [s for s, lab in LABEL.items() if lab == label] or ["-"]
    return scorecard.build(request.app.state.store, sources)


@router.get("/activity", dependencies=login_needed)
def activity(request: Request, label: str = "live", limit: int = 15):
    """The latest things that happened, newest first. Event kinds only: no messages, no addresses."""
    sources = [s for s, lab in LABEL.items() if lab == label] or ["-"]
    rows = request.app.state.store.rows(
        "SELECT e.at, e.awb, e.kind, e.detail, (SELECT n.conversation_id FROM ndrs n WHERE n.tenant = e.tenant"
        " AND n.awb = e.awb AND n.conversation_id IS NOT NULL LIMIT 1) AS conversation_id FROM events e"
        " WHERE e.kind NOT IN ('write_saved', 'details_shown') AND (EXISTS (SELECT 1 FROM ndrs n WHERE"
        f" n.tenant = e.tenant AND n.awb = e.awb AND n.source IN ({','.join('?' * len(sources))}))"
        " OR (e.tenant = 'desk' AND ? = 'live'))"                 # the pause switch shows in the live feed
        " ORDER BY e.id DESC LIMIT ?", (*sources, label, max(1, min(limit, 50))))
    feed = []
    for r in rows:
        detail = json.loads(r.pop("detail") or "{}")
        feed.append({**r, **{k: detail[k] for k in ("action", "result") if k in detail}})
    return feed


def _t(text):
    return datetime.fromisoformat(text)


@router.get("/queue", dependencies=login_needed)
def queue(request: Request):
    """Everything waiting for a person, oldest first."""
    store = request.app.state.store
    chats = store.rows("SELECT c.id, c.awb, c.reason, c.lang, c.updated_at, n.cod_amount, n.source FROM conversations c"
                       " LEFT JOIN ndrs n ON n.conversation_id = c.id WHERE c.state='human' ORDER BY c.updated_at")
    writes = store.rows("SELECT id, awb, action, error, updated_at FROM outbox WHERE status='needs_human'"
                        " ORDER BY updated_at")
    for c in chats:
        c["label"] = LABEL.get(c["source"], "tester")
    if request.state.hide_tester:
        chats, writes = [c for c in chats if c["label"] != "tester"], []
    return {"chats": chats, "writes": writes}


# ---------------------------------------------------------------- one conversation
@router.get("/conversations/{conv_id}", dependencies=login_needed)
def conversation(conv_id: str, request: Request):
    store = request.app.state.store
    conv = _conv(store, conv_id)
    messages = store.rows("SELECT sender, text, note, created_at, text_en, understood FROM messages"
                          " WHERE conversation_id=? ORDER BY id", (conv_id,))
    writes = store.rows("SELECT action, payload, status, attempts, error, created_at, updated_at FROM outbox"
                        " WHERE tenant=? AND awb=? ORDER BY id", (conv["tenant"], conv["awb"]))
    for w in writes:
        w["payload"] = json.loads(w["payload"])
    public = _public(conv, request)
    events = timeline.show(store, conv["tenant"], conv["awb"])
    masked = _masked_for(request, conv_id)
    if masked:                      # phone numbers and addresses hidden unless "Show" was used
        parts = privacy.address_parts(conv["plan"], *[w["payload"] for w in writes]) + privacy.parts_from_messages(
            m["text"] for m in messages if m["sender"] == "customer")
        public["plan"] = privacy.mask_address(conv["plan"])
        for w in writes:
            w["payload"] = privacy.mask_address(w["payload"])
        for m in messages + events:
            for field in ("text", "note", "why", "text_en"):
                if isinstance(m.get(field), str):
                    # Only a customer's own words can hold a name; "I am passing this on" is ours.
                    from_customer = m.get("sender") == "customer" or m.get("kind") == "message_customer"
                    m[field] = (privacy.mask_customer(m[field], parts) if from_customer
                                else privacy.mask_text(m[field], parts, names=False))
    ready = ready_replies(conv["lang"]) if conv["state"] == "human" and conv["lang"] != "en" else []
    return {"conversation": public, "messages": messages, "writes": writes, "masked": masked, "ready": ready,
            "timeline": events,
            "summary": summary({**conv, "plan": public["plan"]}, messages, writes),
            "progress": progress(messages, writes),
            "checks": [attempts.WHY_WORDS[w] for w in attempts.for_shipment(store, conv["tenant"], conv["awb"])]}


REASON_WORDS = {"CUSTOMER_NOT_REACHABLE": "Customer not reachable", "ADDRESS_ISSUE": "Address problem",
                "FUTURE_DELIVERY_REQUESTED": "Asked for a later day", "CUSTOMER_REFUSED": "Refused at the door",
                "COD_NOT_READY": "Cash not ready"}
LANG_WORDS = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi", "ta": "Tamil"}
STATE_WORDS = {"open": "talking", "confirm": "waiting for the customer's yes", "processing": "sending to the TMS",
               "human": "needs a person", "done": "done", "closed": "closed politely", "opted_out": "opted out"}
ACTION_WORDS = {"reattempt": "re-attempt", "address": "new address", "prepaid": "pay online", "rto": "return",
                "opt_out": "opt-out"}
WRITE_WORDS = {"done": "saved in the TMS", "pending": "waiting to send", "rejected": "refused by the TMS",
               "superseded": "replaced by a later change", "needs_human": "a person must decide"}


def progress(messages, writes):
    """The five steps of a rescue, and which are done."""
    senders = {m["sender"] for m in messages}
    return [{"step": "Failed delivery", "done": True},
            {"step": "Contacted", "done": bool(senders & {"agent", "person"})},
            {"step": "Customer replied", "done": "customer" in senders},
            {"step": "Agreed", "done": any(w["action"] != "opt_out" for w in writes)},   # a write starts only on their yes
            {"step": "Saved in the TMS", "done": any(w["status"] == "done" and w["action"] != "opt_out" for w in writes)}]


def summary(conv, messages, writes):
    """The ready summary a person reads before taking over, in plain words."""
    said = [m["text"] for m in messages if m["sender"] == "customer"][-2:]
    why = next((m["note"] for m in reversed(messages) if m["note"]), "")
    plan = conv["plan"] or {}
    lines = [f"{REASON_WORDS.get(conv['reason'], conv['reason'])}, ₹{conv['cod_amount'] or 0:,} cash on delivery, "
             f"{LANG_WORDS.get(conv['lang'], conv['lang'])}. Now: {STATE_WORDS.get(conv['state'], conv['state'])}."]
    if said:
        lines.append("Customer last said: " + " / ".join(f'"{s}"' for s in said))
    if plan.get("action"):
        bits = [ACTION_WORDS.get(plan["action"], plan["action"])] + \
               [str(v) for k, v in plan.items() if k not in ("action", "address", "soft", "asked") and v]
        lines.append("Waiting for yes on: " + ", ".join(bits))
    if why:
        why = why.replace("YES: wrote reattempt", "customer said yes: re-attempt sent").replace("YES: wrote", "customer said yes: sent")
        lines.append(f"Agent's last reason: {why}")
    for w in writes:
        lines.append(f"{ACTION_WORDS.get(w['action'], w['action']).capitalize()}: {WRITE_WORDS.get(w['status'], w['status'])}"
                     + (f" ({w['error']})" if w["error"] else ""))
    return lines


@router.post("/conversations/{conv_id}/takeover", dependencies=login_needed)
def takeover(conv_id: str, request: Request):
    store = request.app.state.store
    with agent._lock(conv_id):
        conv = _conv(store, conv_id)
        _may_act(request, conv)
        if conv["state"] == "opted_out":
            raise HTTPException(409, "The customer said STOP. We do not message them.")
        conv["state"], conv["plan"] = "human", agent.without_soft(conv["plan"])      # a person holds it now
        agent.save(store, conv)
    timeline.add(store, conv["tenant"], conv["awb"], "takeover", by="ops", why="a person took over the chat")
    return {"ok": True}


@router.post("/conversations/{conv_id}/handback", dependencies=login_needed)
def handback(conv_id: str, request: Request):
    store = request.app.state.store
    with agent._lock(conv_id):
        conv = _conv(store, conv_id)
        _may_act(request, conv)
        if conv["state"] != "human":
            raise HTTPException(409, "Only a chat a person holds can be handed back")
        conv["state"], conv["unclear"], conv["plan"] = "open", 0, agent.without_soft(conv["plan"])
        agent.save(store, conv)
        agent.add_message(store, conv_id, "agent", say("back_to_agent", conv["lang"]), "handed back by ops")
    timeline.add(store, conv["tenant"], conv["awb"], "handback", by="ops", why="the agent answers again")
    return {"ok": True}


@router.post("/conversations/{conv_id}/messages", dependencies=login_needed)
def person_message(conv_id: str, body: Text, request: Request):
    """A person writes to the customer. Only while they hold the chat."""
    store = request.app.state.store
    conv = _conv(store, conv_id)
    _may_act(request, conv)
    if conv["state"] != "human":
        raise HTTPException(409, "Take over the chat first")
    text = body.text.strip()[:1000]
    if not text:
        raise HTTPException(422, "Empty message")
    if any(re.search(p, text, re.I) for p in PROMISES):
        raise HTTPException(422, "Not sent: this reads like a promise of a refund, discount or free delivery. "
                                 "Only the brand can promise those. Please reword it without the promise.")
    with agent._lock(conv_id):
        conv = _conv(store, conv_id)
        conv["plan"] = agent.without_soft(conv["plan"])           # a person answered: the agent stays out
        agent.save(store, conv)
    agent.add_message(store, conv_id, "person", text, "written by ops")
    return {"ok": True}


# Words a desk person must not promise (all 4 languages). Checked before sending.
PROMISES = [r"\b(refund|refunded|cashback|cash back|money back|compensat\w*|voucher|coupon|discount|waive\w*)\b",
            r"\bfree\b.{0,20}\b(delivery|shipping|of cost|next time)\b|\b(delivery|shipping|order|it)\b.{0,20}\b(is|will be) free\b",
            r"\d+\s*%\s*off\b",
            r"\bpaise wapas\b|\bpaisa wapas\b|\bmuft\b|\bchhoot\b|\bchoot\b",
            r"रिफंड|रिफ़ंड|पैसे वापस|पैसा वापस|छूट|मुफ़्त|मुफ्त|डिस्काउंट|कैशबैक",
            r"இலவச|தள்ளுபடி|பணம் திரும்ப|ரீஃபண்ட்|கேஷ்பேக்"]
SHOWN_FOR = timedelta(minutes=10)
_shown = {}                         # conv_id -> when ops' "Show" ends (ops only, never judges)


@router.get("/conversations/{conv_id}/compare", dependencies=login_needed)
def compare_with_tms(conv_id: str, request: Request):
    """The live TMS record beside ours, with any difference marked. Read only."""
    store = request.app.state.store
    conv = _conv(store, conv_id)
    if conv["channel"] == "sample":
        return {"ok": False, "error": "This sample chat is made up, so it has no TMS record to compare."}
    tms = request.app.state.make_tms(conv["tms_key"])
    return compare.compare(store, tms, conv["tenant"], conv["awb"], masked=_masked_for(request, conv_id))


@router.get("/conversations/{conv_id}/what-happened", dependencies=login_needed)
def what_happened_card(conv_id: str, request: Request):
    """One printable card for a disputed booking. Read only."""
    store = request.app.state.store
    conv = _conv(store, conv_id)
    if conv["channel"] in ("sample", "try"):
        return {"booked": False, "steps": [], "verdict": "A made-up chat: there is no real TMS record."}
    tms = request.app.state.make_tms(conv["tms_key"])
    return what_happened.card(store, tms, conv, masked=_masked_for(request, conv_id))


@router.post("/conversations/{conv_id}/reveal", dependencies=ops_only)
def reveal(conv_id: str, body: Reveal, request: Request):
    """Show the full phone and address for a while. Needs a reason, which is logged."""
    store = request.app.state.store
    conv = _conv(store, conv_id)
    reason = body.reason.strip()[:200]
    if len(reason) < 5:
        raise HTTPException(422, "Please give a reason for showing the full details")
    until = datetime.now(timezone.utc) + SHOWN_FOR
    _shown[conv_id] = until
    timeline.add(store, conv["tenant"], conv["awb"], "details_shown", by=request.state.role, reason=reason)
    return {"ok": True, "until": until.isoformat()}


def _masked_for(request, conv_id):
    until = _shown.get(conv_id)
    return not (request.state.role == "ops" and until and until > datetime.now(timezone.utc))


@router.post("/conversations/{conv_id}/correct", dependencies=login_needed)
def correct(conv_id: str, body: Correction, request: Request):
    """Fix a wrong reschedule: new slot to the TMS, then tell the customer."""
    store = request.app.state.store
    conv = _conv(store, conv_id)
    _may_act(request, conv)
    if not body.reason.strip():
        raise HTTPException(422, "Say why, so the timeline explains it")
    tms = request.app.state.make_tms(conv["tms_key"])
    # The same per-chat lock as the agent: a YES finishing at this moment can't leave the customer
    # reading a slot the courier no longer holds.
    with agent._lock(conv_id):
        conv = _conv(store, conv_id)
        result = outbox.correct(store, tms, conv["awb"], body.date, body.slot, body.reason.strip(), by="ops")
        if result.result == "done" and conv["state"] != "opted_out":
            text = say("corrected", conv["lang"], date=date_words(body.date, conv["lang"]),
                       slot=slot_words(body.slot, conv["lang"]))
            agent.add_message(store, conv_id, "person", text, f"slot corrected by ops: {body.reason.strip()}")
    return {"result": result.result, "code": result.code}


def _conv(store, conv_id):
    conv = agent.load(store, conv_id)
    if conv is None:
        raise HTTPException(404, "No such conversation")
    return conv


def _may_act(request, conv):
    """Judges may take over, write and correct only on demo chats, never a live customer's.
    Nobody acts on a sample chat: its customers are made up."""
    if conv.get("channel") == "sample":
        raise HTTPException(409, "Sample chats are made up and read-only")
    if getattr(request.state, "role", "ops") != "ops" and conv.get("channel") != "demo":
        raise HTTPException(403, "The judge login can act only on demo chats")


def _public(conv, request=None):
    """Everything about a conversation except the tester's TMS key. Only the ops login gets the customer's
    private chat link (and the ids behind it) for a real chat: with that link anyone could answer as the
    customer. Judges and visitors keep it only for demo chats, which they made themselves."""
    out = {k: v for k, v in conv.items() if k != "tms_key"}
    if getattr(getattr(request, "state", None), "role", "ops") != "ops" and conv.get("channel") != "demo":
        for k in ("chat_token", "phone_hash", "tenant"):
            out.pop(k, None)
        out["link_hidden"] = True
    return out


# ---------------------------------------------------------------- demo chat and brands
SANDBOX_LANG = {"en": "en", "hi": "hi", "ta": "ta", "hinglish": "hi"}


@router.post("/demo", dependencies=login_needed)
def demo_chat(body: Demo, request: Request):
    """Make a fresh sandbox NDR and a customer chat for it, labelled demo, so
    anyone can try the customer side. Uses our own sandbox key."""
    if not config.TMS_API_KEY:
        raise HTTPException(409, "No TMS key on this server")
    auth.guest_limit(request, "demo")
    store, tms = request.app.state.store, request.app.state.make_tms(config.TMS_API_KEY)
    made = tms._call("POST", "/v1/sandbox/ndr", {"reason_code": body.reason, "language": SANDBOX_LANG.get(body.language, "en"),
                                                 "customer_name": "Asha Demo"})
    ndr = None
    if made.ok:
        try:
            ndr = tms.ndr(made.body["awb"])
        except TMSUnavailable:
            ndr = None
    if ndr is None:
        # The sandbox can't make a new parcel right now. A judge's first step must still work, so the demo
        # runs on the made-up courier system (like the home page's try chat) and says so plainly.
        token = try_chat.create(store, body.reason if body.reason in try_chat.REASONS else "CUSTOMER_NOT_REACHABLE",
                                body.language if body.language in try_chat.LANGS else "en")
        return {"conversation_id": None, "awb": None, "chat_path": f"/c/{token}", "made_up": True,
                "message": "The TMS sandbox can't make a new parcel right now, so this demo runs on a made-up "
                           "courier system. Everything else works the same, and no real parcel changes."}
    ndr.setdefault("customer", {})["preferred_language"] = body.language
    intake.record(store, tms.tenant, ndr, "demo")
    conv_id, _ = agent.start(store, tms, ndr, channel="demo")
    store.change("UPDATE ndrs SET conversation_id=? WHERE tenant=? AND ndr_id=?", (conv_id, tms.tenant, ndr["ndr_id"]))
    token = agent.load(store, conv_id)["chat_token"]
    return {"conversation_id": conv_id, "awb": ndr["awb"], "chat_path": f"/c/{token}"}


@router.get("/brands", dependencies=login_needed)
def list_brands(request: Request):
    return {"brands": brands.all_brands(request.app.state.store), "actions": brands.ACTIONS,
            "languages": brands.LANGUAGES, "tones": brands.TONES,
            "default_remind_after_min": config.REMIND_AFTER_MIN, "remind_range": brands.WAIT_RANGE}


@router.post("/brands/{name}", dependencies=ops_only)
def save_brand(name: str, body: BrandSettings, request: Request):
    error = brands.save(request.app.state.store, name[:60], body.tone, body.actions, body.languages,
                        body.remind_after_min)
    if error:
        raise HTTPException(422, error)
    return {"ok": True}


# ---------------------------------------------------------------- failure lab
@router.post("/lab", dependencies=login_needed)
def start_lab(request: Request):
    """Start the failure lab in the background; the page polls GET /lab."""
    if not config.TMS_API_KEY:
        raise HTTPException(409, "No TMS key on this server")
    if lab.LAST.get("state") == "running":
        raise HTTPException(409, "Already running")
    auth.guest_limit(request, "lab")
    threading.Thread(target=lab.run, args=(request.app.state.store, config.TMS_BASE_URL, config.TMS_API_KEY),
                     daemon=True).start()
    return {"ok": True}


@router.post("/lab/compare", dependencies=login_needed)
def lab_compare_run(request: Request):
    """The same failures against a simple retry and our outbox, on a pretend TMS in memory."""
    auth.guest_limit(request, "compare")
    seed = random.randrange(1_000_000)
    return {"seed": seed, **lab_compare.run(seed=seed)}


@router.get("/lab", dependencies=login_needed)
def lab_result():
    return lab.LAST


# ---------------------------------------------------------------- pause switch
class PauseBody(BaseModel):
    paused: bool


@router.get("/pause", dependencies=login_needed)
def pause_state(request: Request):
    return pause.state(request.app.state.store)


@router.post("/pause", dependencies=ops_only)
def pause_switch(body: PauseBody, request: Request):
    """Desk only. Tester chats are never paused (see app/pause.py)."""
    return pause.set(request.app.state.store, body.paused, by="desk")
