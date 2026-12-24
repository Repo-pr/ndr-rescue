# Dellivery NDR Rescue

A chat agent that reaches customers whose cash-on-delivery parcel failed (an NDR), fixes what can be
fixed, and writes the result into Dellivery's TMS exactly once. Built for India AI Open Round 2.

- **Live:** https://13-210-84-152.sslip.io (console at `/console`), moving to https://ndr.priyanshuraj.xyz once its DNS works
- **Discovery note:** [docs/discovery.md](docs/discovery.md)
- **How every file works, in plain words:** [docs/how-it-works.md](docs/how-it-works.md)
- **Proof:** [300 samples](docs/sample-results.md), [our own messier chats](docs/messy-results.md),
  [what the TMS really does](docs/tms-probe.md), [cost per rescue](docs/cost.md)

## What it does

1. **Finds new NDRs** by polling the TMS and through its webhook. One conversation per NDR, however often
   we see it. The most rupees at risk are contacted first.
2. **Talks to the customer** in English, Hinglish, Hindi script or Tamil script, opening by the failure
   reason and then following the customer's language.
3. **Understands with rules first:** days ("kal", "parso", "நாளை"), slots, addresses, pincodes, STOP,
   insults, money asks, returns. A free AI model is asked only when the rules understand nothing.
4. **Repeats the plan and waits for YES** before every write. Only STOP needs no YES.
5. **Writes to the TMS safely:** every write is saved with its own Idempotency-Key before it is sent,
   retried with the same key, and finished after a crash.
6. **Lets the desk see everything:** live list by rupees at risk, chat view with the rule behind every
   reply, timeline, takeover, hand back, a needs-a-person queue, metrics and a slot correction flow.

## Run it on your computer

```
python -m pip install -r requirements.txt
set ENABLE_EVAL_HOOKS=1            (Mac/Linux: export ENABLE_EVAL_HOOKS=1)
set ADMIN_PASSWORD=pick-one
uvicorn app.main:app --port 8000
```
Open http://localhost:8000/console. Set `TMS_API_KEY` (a sandbox key) to turn on polling and the demo
chat. Run the tests with `python -m pytest`.

## Put it on a server

On a fresh Ubuntu 24.04 server (AWS Lightsail, $7 a month), with ports 80 and 443 open:
```
curl -fsSL https://raw.githubusercontent.com/Repo-pr/ndr-rescue/main/deploy/setup.sh | DOMAIN=13-210-84-152.sslip.io bash
```
It asks for the console password and an optional Gemini key on the server itself; nothing secret is in
this repo. Then:
- check it: `bash ~/ndr-rescue/deploy/check.sh`
- update it: `bash ~/ndr-rescue/deploy/update.sh`
- move it to a new domain: `bash ~/ndr-rescue/deploy/set-domain.sh ndr.priyanshuraj.xyz`

On the server, sandbox NDRs are recorded but nobody is messaged automatically (`CONTACT_PER_RUN=0`),
because sandbox customers can't reply. Use "Try a demo chat" in the console to play the customer.

## Test hooks (as the problem statement specifies)

On when `ENABLE_EVAL_HOOKS=1`.
- `POST /api/eval/conversations` `{awb, tms_api_key}` → `{conversation_id, messages: [{text}]}`
- `POST /api/eval/conversations/{id}/messages` `{text}` → `{messages: [{text}]}`, after acting, write-back included

Unknown parcel: 404. TMS down: 503.

## Architecture

```
TMS NDR list (poll, last page first) ─┐
TMS webhook (names a parcel) ─────────┼─> intake ─> ndrs table ─> agent.start ─> opening message
                                      │
customer chat page / eval endpoint ───┴─> agent.handle
        understand (rules) ─> (AI label if rules found nothing) ─> decide ─> plan + ask for YES
        YES ─> outbox.write: check ─> save with key ─> send ─> retry with same key ─> result
every minute: flush pending writes, tell customers, one reminder then a person, intake
console: list, metrics, chat + why, timeline, takeover, correction, failure lab, brand settings
```
One Python process (FastAPI with one worker) and one SQLite file. Caddy in front for HTTPS, both in
Docker with automatic restart; the database lives on the server's disk with a daily backup.

## Trade-offs and limits

- **One worker, one SQLite file.** Simple and enough for 400 NDRs a day; the locks that stop double
  bookings live in one process. More volume needs Postgres and a shared lock.
- **Rules need new patterns** for phrasings we have not seen. The console shows every message the agent
  did not understand.
- **A write can take up to a minute** when the TMS is down; the customer is told it is being processed.
- **The chat page stands in for WhatsApp.** Sending real WhatsApp messages needs a business account.
- **Not built:** voice calls for non-repliers; a city-pincode check (a question for Ritu).

## Where AI was used, and how it was checked

- **In the product:** Gemini (free tier) labels a message only when the rules understand nothing. It gets
  masked text (digits, links, emails and the customer's name removed), never a message that may hold an
  address, must answer one label from a fixed list, has 5 seconds, and never writes to the TMS or the
  customer: a label only picks a fixed reply, and every write still needs YES. Tests check each of
  these limits (`tests/test_step7.py`).
- **In building it:** Claude helped write the code and tests. Every piece was checked by tests (203,
  run five times in a row before each commit), by runs against the real TMS sandbox (probe, smoke
  tests, the 300 samples, our own 35 chats, the failure lab), and by a code review that found nine
  problems, each fixed with a failing test first.
