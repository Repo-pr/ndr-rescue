# Dellivery NDR Rescue

[![tests](https://github.com/Repo-pr/ndr-rescue/actions/workflows/tests.yml/badge.svg)](https://github.com/Repo-pr/ndr-rescue/actions/workflows/tests.yml)

A chat agent that reaches customers whose cash-on-delivery parcel failed (an NDR), fixes what can be
fixed, and writes the result into Dellivery's TMS exactly once. Built for India AI Open Round 2.

- **Live:** https://ndr.priyanshuraj.xyz (the console is at `/console`: press **Open as a judge**, no password needed)
- **Discovery note:** [docs/discovery.md](docs/discovery.md)
- **Architecture, try it in 2 minutes, what is real and what is simulated:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **What we measure in week 1:** [docs/week1.md](docs/week1.md)
- **New parts, in plain words:** [docs/features.md](docs/features.md)
- **How every file works, in plain words:** [docs/how-it-works.md](docs/how-it-works.md)

## Proof, measured

| What | Result | Where |
| --- | --- | --- |
| Sample chats on the live site, 26 Dec 2026 (version 64000bd) | 279/279 | [live result](docs/results/live-sample-results.md) |
| The 21 no-reply samples (need the server's clock, so run on the sandbox) | 300/300 with them, on the real sandbox, 26 Dec 2026 11:53 PM IST (commit 91dde1a) | [all 300](docs/results/sample-results.md) |
| 30 chats at the same moment on one TMS key, live (run twice, 25 Dec) | every write in the TMS exactly once (24 bookings, 6 returns) | [result](docs/results/live-load-results.md) |
| Our own 35 harder chats (typos, emoji, mixed scripts) | 34/35 on 26 Dec (35/35 on 25 Dec): MESSY06 asks for "30 dec", now past the 3-day window, so the agent rightly offers 29 Dec instead of the 28 Dec the chat expected | [result](docs/results/messy-results.md) |
| 50 new chats with complaints, committed before the first run | first try 49/50, after one fix 50/50; on the live site 50/50; on the real sandbox again 26 Dec (91dde1a) 50/50 | [first try](docs/results/new-chats-first-try.md), [now](docs/results/new-chats-results.md), [live](docs/results/live-new-chats-results.md) |
| New chats from a second AI session kept apart from the builder (same person, so not independent; made-up courier, rules only) | each set of 60 scored once, on its first run: 55/60 (23fd3cf), 59/60 (6601d36), and 56/60 on the final unseen set (5aeb56f, 27 Dec), with no wrong booking | [what it tested](docs/results/second-tester.md) |
| Last review before submitting, 27 Dec: about 250 new chats, made-up courier, rules only, plus the live site by hand | no booking without a YES and no double booking. One plan read back the wrong day; about 35 replies were weak; on the live site one chat was passed to a person and then stayed silent. All fixed, each kind with a test | `tests/test_final_review.py`, `tests/test_carry_on.py` |
| Automated tests | 2,140, on GitHub Actions on every push | `tests/` |
| Reply time on the live site, measured from outside, 26 Dec (version 64000bd) | median 0.66 s for all messages; a YES that writes to the TMS: median 1.48 s, slowest 3.42 s (it reads the shipment first, then writes) | [result](docs/results/live-reply-times.md) |
| What the TMS really does | probed and written down | [docs/tms-probe.md](docs/tms-probe.md) |
| Cost per rescued parcel | about ₹4 with desk time, ₹1 without (estimate, 40% rescue rate assumed) | [docs/cost.md](docs/cost.md) |

## What it does

1. **Finds new NDRs** by polling the TMS and through its webhook. One conversation per NDR, however often
   we see it. Parcels that already failed twice are contacted first, then the most rupees at risk.
2. **Talks to the customer** in English, Hinglish, Hindi script or Tamil script, opening by the failure
   reason and then following the customer's language.
3. **Understands with rules first:** days ("kal", "parso", "நாளை"), slots, addresses, pincodes, STOP,
   insults, money asks, returns. A free AI model is asked only when the rules understand nothing.
4. **Repeats the plan and waits for YES** before every write. Only STOP needs no YES.
5. **Writes to the TMS safely:** every write is saved with its own Idempotency-Key before it is sent,
   retried with the same key, and finished after a crash.
6. **Lets the desk see everything:** live list by failures and rupees at risk, chat view with the reason behind every
   reply, a timeline in plain sentences, takeover, hand back, a needs-a-person queue, metrics with a
   tooltip each, and a slot correction flow. Works on a phone.
7. **Makes replying easy for the customer:** quick-reply buttons for the day, the slot and Yes in their
   language, which send ordinary text through the same agent and the same YES step.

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
curl -fsSL https://raw.githubusercontent.com/Repo-pr/ndr-rescue/main/deploy/setup.sh | DOMAIN=ndr.example.com bash
```
It asks for the console password and an optional Gemini key on the server itself; nothing secret is in
this repo. Then:
- check it: `bash ~/ndr-rescue/deploy/check.sh`
- update it: `bash ~/ndr-rescue/deploy/update.sh`
- set a judge password too (optional; `OPEN_JUDGE=0` in `.env` turns the free view off): `bash ~/ndr-rescue/deploy/set-judge-password.sh`
- add the Gemini key later: `bash ~/ndr-rescue/deploy/add-gemini-key.sh`
- run every live test (samples, 30 at once, restart mid-write, Gemini): `bash ~/ndr-rescue/deploy/live-test.sh`
- move it to a new domain: `bash ~/ndr-rescue/deploy/set-domain.sh ndr.example.com`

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
- **Rules need new patterns** for phrasings we have not seen. The console lists the last 20 messages the agent
  did not understand.
- **A write can take up to a minute** when the TMS is down; the customer is told it is being processed.
- **The chat page stands in for WhatsApp.** Sending real WhatsApp messages needs a business account.
- **Not built:** real phone calls (the browser call is a demo of the idea, it needs a paid phone service to ring
  anyone); a check that the pincode belongs to the city (a question for Ritu). Pincode serviceability is checked.

## Where AI was used, and how it was checked

- **In the product:** Gemini (free tier) labels a message only when the rules understand nothing. It gets
  masked text (digits, links, emails and the customer's name removed), never a message that may hold an
  address, must answer one label from a fixed list, has 5 seconds, and never writes to the TMS or the
  customer: a label only picks a fixed reply, and every write still needs YES. Tests check each of
  these limits (`tests/test_chat_brands_ai.py`).
- **In building it:** Claude helped write the code and tests. Every piece was checked by tests (2,140,
  on GitHub Actions on every push), by runs against the real TMS sandbox and the live site
  (probe, smoke tests, the samples, our own 35 chats, 30 chats at once, the failure lab), and by code
  reviews whose findings were each fixed with a failing test first. The screens were checked in real
  Chromium at 1440px and 390px.
