# Discovery note: Dellivery NDR Rescue

*Two pages. Written from the client brief, the kick-off call, the 2,000 pilot NDRs, the 300 sample
chats, and our own tests against the TMS sandbox (23 to 24 Dec 2026).*

## 1. The problem in Dellivery's words

18% of cash-on-delivery parcels fail on the first try. A 40-person desk phones customers from a
spreadsheet, reaches about 35%, and often too late: the courier has already marked the parcel for
return. Each return costs the brand ₹150 to ₹200. Ritu's 4-week targets: returns on pilot brands from
31% to under 24%, re-attempt success over 70%, median time to resolve under 2 hours. Her own line for
cost: under ₹10 per rescued parcel.

**What we build:** a chat agent that reaches every NDR customer fast, in their language, fixes what can
be fixed (new slot, corrected address, pay online), writes the result into the TMS exactly once, and
lets the desk see and take over any chat.

## 2. Who needs what

| Person | Needs | How the build answers it |
| --- | --- | --- |
| Ritu, ops head | Rescues, cost, one screen | Console metrics per data label; `docs/cost.md` (about ₹1 per rescue) |
| Fatima, desk lead | Hinglish, Tamil, Hindi script; polite exits; no data to outside AI | Rules in 4 languages; abuse closes politely; AI only sees masked text, never an address |
| Karan, TMS | No double bookings; poll because the webhook drops events | Idempotency-Key saved before sending; poll plus webhook, one chat per NDR |
| Legal | STOP is final; no phone numbers or addresses in AI logs | Opt-out with no YES needed, silence forever, even in a new chat; masking and address block |
| Brands | No promises of refunds, discounts, free delivery | Replies are fixed templates; money asks get "no promise, here is what we can do" |

## 3. What the data says

- **Reasons (2,000 NDRs):** not reachable 757, address issue 462, future delivery asked 270, refused 266,
  cash not ready 245. So new delivery times and addresses are 74% of the work.
- **Language:** 31% of customers have no preferred language. We open in English and switch to the
  language the customer writes in.
- **Volume:** 2,000 NDRs in 5 days, so about 400 a day for the pilot brands.
- **Night attempts:** 37% of failed attempts are stamped 10 PM to 7 AM IST. Either the clock is wrong
  or some attempts did not really happen. That matters: a fake attempt is a delivery problem, not a
  customer problem.
- **Samples:** 300 chats but only about 130 different ones. We score 300/300, and also 35/35 on chats we
  wrote ourselves with typos, emoji, mixed scripts and harder dates.

## 4. What the TMS really does (we tested it)

- Same key, same body: replays the first answer and books nothing new. New key, same body: **books
  again**. Same key, changed body: silently replays the **old** answer. A 422 is not remembered.
- It accepts things we must block ourselves: a slot that has already passed today, a re-attempt after a
  confirmed return (it reopens the parcel), and a city that does not match the pincode.
- 30 calls a minute per key, then 429 with `retry-after`. About 5% of reads fail with 500, sometimes twice
  in a row. New NDRs are added at the **end** of the list and closed ones drop out, so pages shift.

## 5. Decisions and trade-offs

- **Rules first, AI last.** Rules handle every known case and can be explained line by line. The AI
  model is asked only when rules understand nothing (8.6% of messages in the samples), only returns a
  label, and has 5 seconds. Trade-off: rules need new patterns for new phrasings; the console shows
  every "not understood" so the desk can spot them.
- **Save the write, then send it.** Every write gets its own key, is saved before sending and retried
  with the same key. A crash between save and send is finished by the every-minute job. Trade-off: a
  write can take up to a minute to land when the TMS is down; the customer is told it is "being
  processed", never "booked".
- **One booking per parcel.** The agent never changes a booked slot. A person can, with the correction
  flow, which records who, why and what was replaced.
- **A person when it matters.** Damaged item, already paid, already received, "call me", three messages
  not understood, or no reply after one reminder: the chat goes to the desk with a ready summary.
- **Left out of the pilot:** voice calls, real WhatsApp sending (the chat page stands in for it), and a
  city-pincode check (question 3 below).

## 6. Questions for Ritu

1. **Slot times.** When does each slot start? We assume 9 AM, 1 PM and 5 PM IST and only offer today's
   slot before it starts.
2. **Night attempts.** Are the 37% of attempts stamped at night real?
3. **City and pincode.** Should we stop an address whose city does not match its pincode?
4. **Reminder timing.** We remind once after 60 minutes (only 8 AM to 9 PM) and hand to the desk 2 hours
   later. Is that right for your team's shifts?
5. **"I never ordered this."** We confirm a return, as you said. Should repeat cases from one address go
   to a person instead?

## 7. What we watch in week 1

Reach time (NDR to first message), rescue rate by reason and language, re-attempt success on the next
courier run, share of chats handed to a person and why, "not understood" messages (to add rules), cost
per rescue, and zero double bookings (checked against the TMS history every day).
