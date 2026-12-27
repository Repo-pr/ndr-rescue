# Discovery note: Dellivery NDR Rescue

*From the client brief, the kick-off call, 2,000 pilot NDRs, 300 sample chats and our own tests on the
TMS sandbox (23 to 25 Dec 2026).*

## 1. The problem

18% of cash-on-delivery parcels fail on the first try, and each return costs the brand ₹150 to ₹200.

**Today:** a 40-person desk phones customers from a spreadsheet and reaches about 35%, often after the
courier has marked the parcel for return.

**Success in 4 weeks:** RTO (return) rate from 31% to under 24%, re-attempt success over 70%, median time
to resolve under 2 hours, under ₹10 per rescued parcel.

**We build** a chat agent that reaches every NDR customer fast, in their language, fixes what can be
fixed (new slot, corrected address, pay online), writes it into the TMS exactly once, and lets the desk
see and take over any chat.

## 2. Users and what they need

| Person | Needs | Our answer |
| --- | --- | --- |
| Ritu, ops head | Rescues, cost, one screen | Console metrics; about ₹4 per rescue with desk time (`docs/cost.md`) |
| Fatima, desk lead | Hinglish, Tamil, Hindi script; polite exits | Rules in 4 languages; abuse closes politely |
| Karan, TMS | No double bookings; poll, the webhook drops events | Key saved before sending; poll plus webhook |
| Legal | STOP is final; no phone or address in AI logs | Silence forever after opt-out; masked text only |
| Brands | No refunds, discounts or free delivery promised | Fixed reply templates; "no promise" answer |

## 3. What the data says

- **Reasons:** not reachable 757, address 462, future date 270, refused 266, cash not ready 245. New
  delivery times and addresses are 74% of the work.
- **Language:** 31% have no preferred language. We open in English and follow the customer.
- **Volume:** 2,000 NDRs in 5 days, about 400 a day.
- **Attempt times** are spread evenly over 24 hours (36.6% between 10 PM and 7 AM). Real rounds never look
  like that, so we don't trust them, and flag only attempts the customer disputes.
- **Second failures:** 1,015 of 2,000 are on attempt 2, so we contact those first.
- **Samples:** 300 chats but only about 130 different ones, so we also test our own messier chats.

## 4. What the TMS really does (we tested it)

- Same key, same body: replays, books nothing new. New key: **books again**. Same key, changed body:
  silently replays the **old** answer. A 422 is not remembered.
- It accepts what we must block: a slot already passed today, a re-attempt after a confirmed return,
  and a city that doesn't match the pincode.
- 30 calls a minute, then 429 with `retry-after`. About 5% of reads fail with 500. New NDRs join the
  **end** of the list and closed ones drop out, so pages shift.

## 5. Scope

**In:** finding every NDR, chat in 4 languages, new slot, corrected address with a pincode check, pay online,
confirmed return, one reminder, STOP, write-back, the desk console, settings per brand.
**Out:** real phone calls, real WhatsApp sending (a chat page stands in), refunds or any money decision, a
city-pincode match, delivery success after the re-attempt (needs the courier's next run).

**Trade-offs**
- **Rules first, AI last.** Rules can be explained line by line. The AI is asked only when they
  understand nothing (18 of 499 sample messages, 3.6%), returns a label, and has 5 seconds.
- **Never guess.** A missing day or slot is asked for, and nothing is written before the customer's YES.
- **Save the write, then send it,** always with the same key. When the TMS is down a write can take a
  minute, and we say "being processed".
- **A person when it matters:** damaged, already paid, "call me", three messages not understood, or no
  reply after one reminder.

## 6. Risks

| Risk | What we do |
| --- | --- |
| A wrong day is booked | Plan read back, YES first; the desk can correct it and the timeline shows why |
| A parcel is booked twice | Same key on every retry, one live booking per parcel; the desk can compare any parcel with the TMS (a daily check is for week 1) |
| A phrase is misread | Unclear means ask, then a menu, then a person; the console lists what we missed |
| Customers ignore the chat | Reply rate by language in week 1; one reminder, then the desk |
| One server stops | It restarts by itself and finishes saved writes; the database is copied daily |

## 7. Questions for Ritu

1. **Slot times.** We assume 9 AM, 1 PM and 5 PM IST. Right?
2. **Attempts.** What does attempted_at hold, and how many tries does a parcel get? (Karan)
3. **City and pincode.** Should we stop an address whose city and pincode don't match?
4. **Reminder.** We remind once after 60 minutes (8 AM to 9 PM) and hand over 2 hours later. Does that
   fit your shifts?
5. **"I never ordered this."** We confirm a return. Should repeats from one address go to a person?

## 8. Week-1 metrics

Reach time, rescue rate by reason and language, re-attempt success on the next run, hand-offs and why,
"not understood" messages, cost per rescue, and zero double bookings checked against the TMS daily.
