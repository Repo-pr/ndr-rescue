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

## Screenshots (made-up data only)

| | |
|---|---|
| ![Sample desk](docs/screens/sample-desk.png) | ![Customer chat in Hindi](docs/screens/customer-chat-hindi.png) |
| The console on its Sample desk tab: made-up customers. | A demo customer chat in Hindi, on a phone. |
| ![Attempt check](docs/screens/attempt-check.png) | ![Failure lab](docs/screens/failure-lab.png) |
| The attempt check: a disputed or night-time attempt, "needs checking". | The failure lab: the same failures against a simple retry and against our outbox. |

## Try it in 2 minutes

1. Open https://ndr.priyanshuraj.xyz/console and log in with the judge password you were given.
   The judge login can look at everything and try demo chats, but can't change brand settings or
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
| Sample desk | **Simulated.** Eight made-up chats played through the real agent against a made-up TMS in memory, labelled and never counted as live. |
| Test suite | **Simulated TMS.** A fake TMS with the same rules, so the tests run anywhere with no keys (GitHub Actions runs them on every push). |
