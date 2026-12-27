# How it works, file by file

Written for someone who is learning to code. Read the files in this order: each one only uses the ones
above it.

## The path of one customer message

1. The customer types "kal shaam ko aao" on the chat page (`app/static/chat.html`).
2. The page sends it to `app/routes/chat.py`, which calls `agent.handle()`.
3. `agent.handle()` asks `understand.read()` what the message means: `{"day": 1, "slot": "evening"}`.
4. `agent._decide()` makes a plan (tomorrow evening), checks it with `dates.py`, and replies with a
   fixed sentence from `templates.py` asking the customer to confirm.
5. The customer says "haan". `agent._execute()` calls `outbox.write()`.
6. `outbox.write()` checks the write, **saves it with a new Idempotency-Key**, then sends it through
   `tms.py`. If the reply is lost, it retries with the **same** key, so the TMS books it only once.
7. Every step lands on the timeline (`timeline.py`), which the console shows.

## app/ (the program)

| File | What it does | The one idea to remember |
| --- | --- | --- |
| `config.py` | Reads settings like the TMS key and console password from environment variables. | Secrets are never written in code; on the server they sit in a `.env` file that git ignores. |
| `db.py` | Opens the SQLite database and creates the tables: `outbox` (writes), `conversations`, `messages`, `opt_outs`, `ndrs`, `events`, `brands`, `ai_calls`. | Two unique indexes make the database itself refuse a second live booking for the same parcel. |
| `dates.py` | The delivery rules: today to 3 days ahead, no Sunday, a slot that already started today is not allowed. `nearest_valid()` finds the closest allowed slot. | All times are India time (IST). |
| `tms.py` | Talks to the TMS over HTTP. Waits on a 429, retries 500s and lost replies, walks pages, and keeps to 29 calls a minute (polling keeps to 15, in `intake.py`). | A write without an Idempotency-Key is refused before it is sent. |
| `outbox.py` | The safe write. Check, save with a key, send, record the result. `flush()` finishes writes left pending. `correct()` lets a person fix a wrong slot. | Save first, then send. If the program crashes in between, `flush()` sends the saved row with the saved key. |
| `understand.py` | Rules that read a message: language, day, slot, address, pincode, STOP, insults, money, return, hand-off asks, photo or voice note placeholders, and Google Maps links (checked against an exact host list, never opened). | "parso" beats "kal", "kal" counts only in a part of the sentence with no past verb, and "Stop wasting my time" is not STOP. |
| `templates.py` | Every sentence the agent can send, in English, Hinglish, Hindi and Tamil. | The agent never writes its own sentences, so it can't promise a refund. |
| `brands.py` | Per-brand settings: tone, allowed actions, languages. | A blocked action goes to a person; re-attempt is always allowed. |
| `ai.py` | Asks Gemini for a label when the rules understood nothing. | Masked text only, never an address, one label from a fixed list, 5 seconds, and it never writes anything. |
| `agent.py` | The conversation: opening, reading each message, the plan, asking for YES, writing, reminders, hand-offs. | No write without YES (except STOP), and it never says "booked" while a write is still on its way. |
| `timeline.py` | Adds and shows events for one parcel: found, contacted, saved, sent (with every try), result, correction. | Messages carry the rule that fired, so the timeline answers "why". |
| `intake.py` | Finds NDRs by polling (last page first) and the webhook, and starts one chat per NDR. | Walking backwards means an NDR closing mid-walk can never make us skip one. |
| `jobs.py` | Runs every minute: finish pending writes, tell customers, one reminder then a person, intake. | It runs once at start-up too, so writes left by a crash are finished at once. |
| `lab.py` | The failure lab: books demo parcels while losing replies on purpose, then counts bookings in the TMS. | Proof you can watch, on demo data only. |
| `auth.py` | Console login: the desk password or the judge password, then a signed cookie. Anyone can open the judge view with no password, with the organisers' test chats once submissions close. Five wrong tries lock you out for 10 minutes. | The cookie holds the expiry, the role and a signature, so a judge cookie can't be edited into a desk one. |
| `main.py` | Builds the web app and plugs in all routes. Start it with `uvicorn app.main:app`. `/health` also says which commit is live (from `app/VERSION`, which `deploy/update.sh` writes). | One worker only, because the locks live in this one process. |
| `main_paths.py` | Where the HTML pages are. | Kept apart so routes can import it without a loop. |
| `privacy.py` | Hides phone numbers and addresses on the console: the last 4 digits of a phone, the first letter of each word, the first 3 digits of a pincode. Links become [link] and map coordinates [location]. | Seeing the full text needs a reason, and the reason is written on the timeline. The judge view is always masked: a phone typed with spaces or in Hindi or Tamil digits too, and a customer message that held an address shows as [address]. |
| `attempts.py` | The attempt check: flags an attempt for a person when the customer says nobody came or they never refused. Counts the flags by city and reason for the console. | A flag never stops or changes a rescue. Night stamps are not flags, because the pilot's attempt times are spread evenly over the day (36.6% at night, against 37.5% for random times). |
| `compare.py` | "Compare with the TMS": reads the live shipment and puts it beside the last change the TMS accepted from us, marking any difference. | Read only. If the TMS doesn't answer, it says so instead of guessing. |
| `what_happened.py` | The "What happened?" card for a disputed booking: every message that set the plan, the read-back, the exact YES, what we sent and with which key, who changed it after, and what the TMS holds now. | The last line is chosen by a rule, never by an AI, and it knows a delivered parcel has no next attempt. |
| `scorecard.py` | The pilot scorecard: cost per rescued shipment (messages, AI calls, desk minutes) and the brief's goals. | Goals we can't measure yet (returns, re-attempt success) say so, instead of showing a made-up number. |
| `pause.py` | One switch that pauses the agent: no new chats, no reminders, no writes from chats. STOP still works. | The tester's chats are never paused, so a forgotten pause can't make the hidden evaluation score zero. |
| `lab_compare.py` | The failure lab side by side: a simple retry against our outbox, with the same failures, on a pretend TMS that lives only in memory. | The simple retry double-books on purpose, so it must never touch a real parcel, even a test one. |
| `sample_desk.py` | Eight made-up customers played through the real agent at start-up, on a made-up TMS, so the console is never empty. | Read-only and never counted as live. |
| `try_chat.py` | The home page's "try it" chat: anyone can be the customer, with no login, on the made-up TMS. Also the panel beside it that shows what the courier system got. | No real parcel changes. 20 chats an hour per visitor; old ones are deleted after a day. |
| `selfcheck.py` | Checks run by hand on the server: a restart in the middle of a write (exactly one booking after), and one masked message to Gemini. | Prints no key, password, phone number or address. |

## app/routes/ (the web addresses)

| File | Addresses |
| --- | --- |
| `eval.py` | `POST /api/eval/conversations` and `.../{id}/messages`, exactly as the problem statement says. 404 for an unknown parcel, 503 when the TMS is down. |
| `webhook.py` | `POST /api/tms/webhook/<secret>`. It only takes a parcel number and reads the NDR from the TMS itself. |
| `chat.py` | `/c/<token>` (the customer's page) and its two API calls. 20 messages a minute per chat. `_suggest()` picks the quick-reply buttons. |
| `console.py` | `/api/console/*`: login, session, list, metrics, queue, one conversation, takeover, hand back, write as a person, correct a slot, demo chat, brands, failure lab. |

## app/static/ (the pages)

- `home.html`: the public page at `/`: the problem, how it works, and the measured proof.
- `console.html`: the ops console. Plain HTML, CSS and JavaScript, no framework.
- `chat.html`: the WhatsApp-style customer page, with quick-reply buttons and a typing state.

## tests/ (2,208 tests)

- `fake_tms.py` behaves like the real TMS: replays by key, books twice on a new key, loses replies after
  saving, forgets a key after a 422, and can be made slow or down.
- `test_tms.py`, `test_outbox.py`, `test_never_twice.py`: retries, deadlines, never booking twice
  (900 confirms with lost replies, a crash between save and send).
- `test_understand.py`, `test_agent.py`: every known trap and many messy chats.
- `test_eval_api.py`, `test_webhook.py`, `test_console.py`: the web addresses over real HTTP.
- `test_intake.py`, `test_jobs.py`, `test_chat_brands_ai.py`: intake, the minute job, chat page, brands, AI limits,
  failure lab.
- `test_judge_privacy.py`: the judge view never gives out a customer's chat link and masks every way a phone,
  an address or a name can be typed.
- `test_return_keep.py`: "return it", then "yes I want it" or "wait", never returns the parcel.
- `data/messy_chats.jsonl`: 35 chats we wrote ourselves.

## scripts/ (run by hand against the real sandbox)

`probe_tms.py` and `probe_followups.py` (how the TMS behaves), `smoke_tms.py` (client and outbox),
`smoke_intake.py` (polling), `run_samples.py` (scores chat files through the real endpoints, locally,
on the server with `--base`, or from outside with `--remote`), `live_load.py` (30 chats at once on one key).

## deploy/ and the server files

`Dockerfile` (the app container), `docker-compose.yml` (app plus Caddy), `Caddyfile` (HTTPS),
`deploy/setup.sh` (one-time server setup), `deploy/update.sh` (pull and restart), `deploy/live-test.sh`
(every live test), `deploy/restart-test.sh`, `deploy/check-gemini.sh`, `deploy/set-judge-password.sh`.
