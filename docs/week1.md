# Week 1: what we measure

The pilot's goals for week 4 are in the client brief: RTO on pilot brands from 31% to under 24%,
re-attempt success above 70%, median time to resolve under 2 hours, and every customer reached within
30 minutes. Week 1 is for finding out where we really stand, and for replacing the assumptions in
`docs/cost.md` with measured numbers.

Every number below comes from data the server already keeps (the `ndrs`, `conversations`, `messages`,
`outbox`, `events` and `ai_calls` tables). Nothing new has to be built to read them. "Console" means the
number is on a console tile today; "query" means it is one SQL query on the server's database.

## The numbers

| # | What | How it is counted | Where | Goal or use |
| --- | --- | --- | --- | --- |
| 1 | Time to first message | From when we first saw the failure to our first message (not from the courier's attempt stamp: those times are spread evenly over the day, so they can't be trusted yet) | Console: Pilot scorecard, "Messaged within 30 minutes" | Brief: under 30 minutes |
| 2 | Reply rate | Chats where the customer wrote at least once, out of chats contacted | query: `messages` with sender `customer` | Shows if the opening message works, per language |
| 3 | Rescue rate | Parcels with a new slot, a fixed address or online payment saved in the TMS, out of contacted | Console: Rescued tile | The cost per rescue depends on it |
| 4 | Re-attempt success | Rescued parcels that are then delivered | TMS shipment status a few days later (a nightly read; not built yet) | Brief: above 70% |
| 5 | Median time to resolve | From our first message to the outcome saved in the TMS | Console: Median time to resolve tile | Brief: under 2 hours |
| 6 | Hand-off share | Chats that went to a person, out of contacted, and why (damage, money, "call me", not understood) | Console: Needs a person tile; the agent's reason on each chat | Replaces the "1 in 10" in `docs/cost.md` |
| 7 | Desk minutes per hand-off | From "A person took over" to their last message, up to 5 minutes more, or to "Handed back to the agent" | Console: Pilot scorecard, "Desk minutes" | Replaces the "3 minutes" in `docs/cost.md` |
| 8 | Longest wait for a person | How long the oldest chat in "Needs a person" has waited | Console: Needs a person tile | Tells the desk lead how many people to put on chat |
| 9 | Opt-out rate | Customers who said STOP, out of contacted | query: `opt_outs` | If high, the opening message is too pushy |
| 10 | Not understood | Customer messages the agent could not read | Console: "Where it works and where it doesn't" lists the last 20; query: `ai_calls` for how many the AI labelled | Each one is a rule to add |
| 11 | Writes refused or held | Writes the TMS said no to, or that wait for a person | Console: each shipment's "Changes sent to the TMS"; query: `outbox` status | Should be close to zero |
| 12 | Double bookings | Parcels with more than one booking from us | query: TMS shipment timelines; the failure lab | Must be zero |
| 13 | Attempts needing checking | Attempts the customer disputes, by city and reason (not night stamps: pilot times are spread evenly over the day) | Console: Attempt check panel | For the courier team: a pattern by city is worth a look |
| 14 | AI cost | Calls and tokens | query: `ai_calls` | Replaces the measured-on-samples figure in `docs/cost.md` |

## How we use it

- **Day 1 to 2:** check 1, 2 and 11 every few hours. A slow first message or a refused write is a
  bug to fix the same day.
- **Day 3:** read 20 chats that went to a person and 20 that the rules didn't understand, with Fatima's
  desk. Each one becomes a rule, a reply or a reason to hand off.
- **Day 7:** fill in 3, 5, 6, 7 and 14 in `docs/cost.md` with the week's real numbers, and compare 1 and
  5 with the brief's goals. Number 4 needs the nightly read of delivered parcels, which is the first
  thing to build in week 2.

## What week 1 can't tell us

- **The RTO rate.** A parcel goes back to the brand days after the chat, so the RTO change shows from
  week 2 or 3.
- **WhatsApp or SMS behaviour.** The pilot's customer page stands in for the real channel; reply rates
  on WhatsApp may differ, and the reply rate (2) should be read again once it is connected.
