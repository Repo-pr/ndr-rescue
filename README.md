# Dellivery NDR Rescue

[![tests](https://github.com/Repo-pr/ndr-rescue/actions/workflows/tests.yml/badge.svg)](https://github.com/Repo-pr/ndr-rescue/actions/workflows/tests.yml)

A chat agent that reaches customers whose cash-on-delivery parcel failed (an NDR), fixes what can be
fixed, and writes the result into Dellivery's TMS exactly once. Built for India AI Open Round 2.

- **Pitch deck:** https://drive.google.com/file/d/119Sy-oWyupBjw0I3EEl_zz7ga3I4Mgzk/view?usp=sharing
- **Live:** https://ndr.priyanshuraj.xyz (the console is at `/console`: press **Open as a judge**, no password needed)
- **Discovery note:** [docs/discovery.md](docs/discovery.md)
- **Architecture, try it in 2 minutes, what is real and what is simulated:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **What we measure in week 1:** [docs/week1.md](docs/week1.md)
- **New parts, in plain words:** [docs/features.md](docs/features.md)
- **How every file works, in plain words:** [docs/how-it-works.md](docs/how-it-works.md)

## Proof, measured

| What | Result | Where |
| --- | --- | --- |
| Sample chats on the live site, 27 Dec 2026 9:22 PM IST (version c4cdcf3) | 279/279 | [live result](docs/results/live-sample-results.md) |
| The 21 no-reply samples (need the server's clock, so run on the sandbox) | 300/300 with them, on the real sandbox, 27 Dec 2026 9:04 PM IST (commit a00e3f2) | [all 300](docs/results/sample-results.md) |
| 30 chats at the same moment on one TMS key, live (run twice, 25 Dec) | every write in the TMS exactly once (24 bookings, 6 returns) | [result](docs/results/live-load-results.md) |
| Our own 35 harder chats (typos, emoji, mixed scripts) | 34/35 on 26 Dec (35/35 on 25 Dec): MESSY06 asks for "30 dec", now past the 3-day window, so the agent rightly offers 29 Dec instead of the 28 Dec the chat expected | [result](docs/results/messy-results.md) |
| 50 new chats with complaints, committed before the first run | first try 49/50, after one fix 50/50; on the live site 50/50; on the real sandbox again 27 Dec (a00e3f2) 50/50 | [first try](docs/results/new-chats-first-try.md), [now](docs/results/new-chats-results.md), [live](docs/results/live-new-chats-results.md) |
| New chats from a second AI session kept apart from the coding session (same person, so not independent; made-up courier, rules only) | each set of 60 scored once, on its first run: 55/60 (23fd3cf), 59/60 (6601d36), and 56/60 on the final unseen set (5aeb56f, 27 Dec), with no wrong booking | [what it tested](docs/results/second-tester.md) |
| Last review before submitting, 27 Dec: about 250 new chats, made-up courier, rules only, plus the live site by hand | no booking without a YES and no double booking. One plan read back the wrong day; about 35 replies were weak; on the live site one chat was passed to a person and then stayed silent. All fixed, each kind with a test | `tests/test_final_review.py`, `tests/test_carry_on.py` |
| Second AI session's check of the final changes, 27 Dec evening | four mistakes found (judge view privacy, a lost complaint, a wrong Hindi opt-out, a return after "yes I want it"); all fixed with tests and checked again on the live site (c4cdcf3) | `tests/test_judge_privacy.py`, `tests/test_carry_on.py`, `tests/test_opt_out_rule.py`, `tests/test_return_keep.py` |
| Automated tests | 2,208, on GitHub Actions on every push | `tests/` |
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

## Feature status

Every item in the brief, and where to look.

| Item | Status | Where |
| --- | --- | --- |
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md) |
| M2 TMS client: retries, backoff, rate limit, pages, idempotent writes | Done | `app/tms.py`, `app/outbox.py`; console: Failure lab |
| M3 Agent: each failure reason, 4 languages, confirms back, one reminder, polite close | Done | `app/agent.py`, `app/understand.py`; console: Try a demo chat |
| M4 Write-back and a timeline for each shipment | Done | `app/outbox.py`, `app/timeline.py`; console: open any chat |
| M5 Console: live list, filters, chat view, takeover, metrics | Done | `app/routes/console.py`, `app/static/console.html` |
| M6 Safety: masked text, no promises, STOP | Done | `app/privacy.py`, `app/ai.py`, `app/templates.py` |
| G1 Score on the 300 samples, ₹ per rescue | Done: 300/300, about ₹4 (an estimate) | `scripts/run_samples.py`, [docs/cost.md](docs/cost.md) |
| G2 Settings for each brand: tone, actions, languages | Done | `app/brands.py`; console: Brand settings |
| Bonus: pincode serviceability check | Done, live | asked from the TMS before an address is saved |
| Bonus: replies in Tamil and Hindi script | Done, live | `app/templates.py` |
| Bonus: voice call for customers who don't reply | Demo only: a call in the browser, no phone line | home page: "Start as a browser call" |
| Real WhatsApp messages, real phone calls | Not built: both need a paid business account | the chat page stands in |

## Test logins

| Who | How | What they can do |
| --- | --- | --- |
| Judge | https://ndr.priyanshuraj.xyz/console?judge, no password | See everything (phones and addresses masked), start demo chats, take over a demo chat, run the failure lab |
| Customer | the form on https://ndr.priyanshuraj.xyz, no login | Play a customer; answers come from the real agent |
| Desk (admin) | password kept on the server, not shared | Also live chats, brand settings and the pause switch |

## Run it on your computer

Python 3.13. The settings are explained in [.env.example](.env.example); copy it to `.env` and set `ADMIN_PASSWORD`.
```
python -m pip install -r requirements.txt
cp .env.example .env
```
Mac or Linux:
```
set -a; . ./.env; set +a
uvicorn app.main:app --port 8000
```
Windows (Command Prompt), without the file:
```
set ENABLE_EVAL_HOOKS=1
set ADMIN_PASSWORD=pick-one
uvicorn app.main:app --port 8000
```
Open http://localhost:8000/console. Set `TMS_API_KEY` (a sandbox key) too, to turn on polling and the demo
chat. Run the tests with `python -m pytest`; they need no keys.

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

## AI usage log

- **In the product:** Gemini (free tier) labels a message only when the rules understand nothing. It gets
  masked text (digits, links, emails and the customer's name removed), never a message that may hold an
  address, must answer one label from a fixed list, has 5 seconds, and never writes to the TMS or the
  customer: a label only picks a fixed reply, and every write still needs YES. Tests check each of
  these limits (`tests/test_chat_brands_ai.py`).
- **In building it:** I led the project, made the decisions and wrote code; Claude (Anthropic) improvised and added code, tests and
  docs under my direction, and I checked every result.

**What I did**

- Chose the FDE track at Build level, solo, and decided to build from an empty folder.
- Wrote the full brief the build followed: the stack (FastAPI, SQLite, plain JavaScript, pytest), the
  design, the traps to test, the order of the 9 steps, and the safety rules: a YES before every write to
  the TMS, STOP once and then silence, no refunds or discounts promised, no personal data in logs or sent
  to an outside AI.
- Set the rules for every change: all tests pass and a scan finds no keys, phones or pilot data before a
  push, and never rewrite history.
- Reviewed the work in rounds and sent the misses back as fix lists: the TMS client review, the hidden
  review of how replies are read (71 of 86, then 83, 85 and 86), and a screen review of the console, the
  chat page and the phone layout.
- Chose what to build after studying rival products, and asked for much harder tests.
- Set up and ran the live site: the AWS Lightsail server, the domain and HTTPS, the Gemini key and the
  passwords kept on the server, and every server update and live check.
- Made the last review round myself, including the judge view that opens with no password.

**What Claude helped with**

| When | Helped with | How I checked it |
| --- | --- | --- |
| 23 Dec | Probing the TMS, the TMS client and outbox, the first agent rules and console | [docs/tms-probe.md](docs/tms-probe.md), tests against a fake TMS with the same faults |
| 24 to 25 Dec | Server scripts, the console redesign from my screen review | Live runs on my server: 30 chats at once, a restart in the middle of a write |
| 26 Dec | More ways customers write, in four languages | The 300 samples on the real sandbox, and new chats from a second AI session kept apart |
| 27 Dec | Fixes from my last review and from a second AI session's check, and the docs | A failing test for each fix first; 2,208 tests on every push; the fixes checked again on the live site |

  The screens were checked in real Chromium at 1440px and 390px.
