# Architecture

NDR Rescue is one small Python program (FastAPI, SQLite, plain HTML/CSS/JS). It finds failed
cash-on-delivery deliveries in the TMS, talks to each customer in their language, and writes the
fix back to the TMS exactly once. The file-by-file tour is in [docs/how-it-works.md](docs/how-it-works.md).

## One diagram

```mermaid
flowchart LR
    TMS[(Dellivery TMS<br/>sandbox)]
    subgraph Server["One server: FastAPI + SQLite"]
        IN[Intake<br/>webhook at once<br/>full list every 5 min]
        DB[(SQLite<br/>ndrs, chats,<br/>outbox, timeline)]
        AG[Agent<br/>rules first,<br/>fixed replies in 4 languages]
        OB[Outbox<br/>key saved before sending,<br/>same key on every retry]
        JOBS[Every minute:<br/>finish pending writes,<br/>reminders, intake]
    end
    AI[Gemini<br/>only when rules can't tell,<br/>masked text, 1 word back]
    CUST[Customer chat page<br/>/c/&lt;private link&gt;]
    DESK[Ops console<br/>/console]

    TMS -- NDR events --> IN --> DB
    CUST -- message --> AG
    AG -- reply --> CUST
    AG <-. unclear text, masked .-> AI
    AG -- "after the customer's YES" --> OB
    OB -- "write + Idempotency-Key" --> TMS
    TMS -- "reply must show our change" --> OB
    OB --> DB
    JOBS --> OB
    DB --> DESK
    DESK -- "takeover, correct a slot" --> AG
```

The three rules that matter most:

1. **Nothing is written until the customer says yes.** The agent repeats the plan and waits.
2. **Every write is saved with its own key before it is sent,** and every retry uses that same key,
   so the TMS never books twice. If all retries fail, we read the shipment before trying again.
3. **A write counts only when the TMS reply shows our change.** Otherwise a person looks, and the
   customer is never told it is booked.

## Data model

One SQLite file, made by `app/db.py`. `tenant` is a short hash of the TMS key, so one key never sees another's data.

```mermaid
erDiagram
    ndrs ||--o| conversations : "starts at most one"
    conversations ||--o{ messages : has
    ndrs ||--o{ events : "timeline by parcel"
    ndrs ||--o{ outbox : "changes to the TMS"
    ndrs ||--o{ attempt_flags : "needs checking"
    conversations ||--o{ ai_calls : "asked the AI"
    ndrs {
        text tenant PK
        text ndr_id PK
        text awb
        text reason
        text conversation_id
    }
    conversations {
        text id PK
        text awb
        text lang
        text state
        text plan
    }
    messages {
        int id PK
        text conversation_id
        text sender
        text text
        text note
    }
    outbox {
        int id PK
        text awb
        text action
        text payload
        text idem_key UK
        text status
    }
```

| Table | One row is | Why it matters |
|---|---|---|
| `ndrs` | One failed delivery | The key is (tenant, ndr_id), so seeing it twice never starts two chats. No phone or address is kept here. |
| `conversations` | One chat | `state` says where it is (open, confirm, processing, done, closed, human, opted_out); `plan` is what waits for YES. |
| `messages` | One message | `note` is the reason behind each agent reply. |
| `outbox` | One change to the TMS | `idem_key` is unique and saved before sending. An index allows only one live booking per parcel. |
| `events` | One step in a parcel's timeline | Found, saved, sent, result, takeover. |
| `opt_outs` | One customer's STOP (it covers all their parcels) | Checked before every message, for good. |
| `brands`, `settings` | Settings from the console | Tone, allowed actions, languages; the pause switch. |
| `ai_calls`, `attempt_flags` | One AI call; one disputed attempt | Tokens for the cost, never the text; attempts the customer disputes. |

## Trade-offs

| We chose | Instead of | What we give up |
|---|---|---|
| Rules first, AI only for a label | An AI model that writes the replies | New phrasings need a new pattern; until then the customer gets a numbered menu or a person. In return no reply can promise a refund. |
| Ask for YES before every write | Booking at once | One more message for the customer; far fewer wrong bookings. |
| Save the write, then send it | Calling the TMS directly | A write can take up to a minute when the TMS is down. In return it survives a crash and is never sent twice under a new key. |
| One process and one SQLite file | Postgres and several workers | One server only. Enough for 400 NDRs a day; more needs Postgres and a shared lock. |
| Polling as well as the webhook | The webhook alone | A few extra TMS calls; the webhook drops events. |
| A chat page | Real WhatsApp | It is not the customer's own app; WhatsApp needs a business account. |

## Screenshots (made-up data only)

| | |
|---|---|
| ![Sample desk](docs/screens/sample-desk.png) | ![Customer chat in Hindi](docs/screens/customer-chat-hindi.png) |
| The console on its Sample desk tab: made-up customers. | A demo customer chat in Hindi, on a phone. |
| ![Attempt check](docs/screens/attempt-check.png) | ![Failure lab](docs/screens/failure-lab.png) |
| The attempt check: an attempt the customer disputes, "needs checking". | The failure lab: the same failures against a simple retry and against our outbox. |

## Try it in 2 minutes

1. Open https://ndr.priyanshuraj.xyz/console and press **Open as a judge**. No password needed.
   This view can look at everything and try demo chats, but can't change brand settings or
   touch a live customer's chat, and always sees phone numbers and addresses masked.
2. Press **Sample desk**. Open **SAMPLE004**: the customer said nobody came, the agent said sorry,
   flagged the attempt for checking, and still booked a new slot.
3. Press **Try a demo chat**, pick a reason and a language, and reply as the customer in the page
   that opens, for example "kal shaam ko" and then "haan". Back in the console, the chat shows the
   reason for every reply, the progress steps tick, and **Compare with the TMS** shows the live TMS
   record beside ours.
4. Press **Failure lab**, then **Run side by side**: the simple retry books parcels several times,
   ours books each one once.

To run it yourself: `pip install -r requirements.txt`, then `python -m pytest -q`, then
`TMS_API_KEY=<a sandbox key> ADMIN_PASSWORD=<a password you choose> uvicorn app.main:app`.

## What is real and what is simulated

| Part | Real or simulated |
|---|---|
| TMS | **Real.** The AccioJob Dellivery sandbox, over HTTP, with its real 30-calls-a-minute limit, its 500s and its lost replies. |
| Failed deliveries (NDRs) | **Real sandbox records.** The sandbox makes up the customers and parcels; none is a real person. |
| Messaging the customer | **Simulated channel.** The customer chat page stands in for WhatsApp or SMS. The live server messages nobody by itself (`CONTACT_PER_RUN=0`); chats start from "Try a demo chat" or the test endpoints. |
| Writes back to the TMS | **Real.** Re-attempt, address, pay online, return and opt-out go to the sandbox with an Idempotency-Key. |
| AI model | **Real, optional.** Gemini is asked only when the rules can't tell, gets masked text (no name, phone or address), and returns one word. Without a key the rules carry on alone. |
| Payment link | **From the sandbox.** It points at an example domain; no money moves. |
| Failure lab, our side | **Real sandbox.** Our outbox books fresh demo parcels while replies are lost and calls fail on purpose. |
| Failure lab, simple retry | **Simulated.** A pretend TMS inside the server, because a simple retry double-books and we won't do that to the sandbox. |
| Browser call demo | **Simulated, labelled so everywhere.** For customers who don't reply to chat: the browser reads the agent's messages aloud with the device's own voices and the customer answers with a keypad. Each key sends the same text a quick reply would, through the same agent and the same YES step. No phone line, no microphone, nothing recorded; where the device has no voice for the language, the text is shown. |
| Sample desk | **Simulated.** Ten made-up chats played through the real agent against a made-up TMS in memory, labelled and never counted as live. |
| Test suite | **Simulated TMS.** A fake TMS with the same rules, so the tests run anywhere with no keys (GitHub Actions runs them on every push). |
