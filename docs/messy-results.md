# Our own messier chats: 34/35 correct

Run 26 Dec 2026 04:19 IST against the real TMS sandbox, through the real /api/eval endpoints, in 11 s.
Chats we wrote ourselves (tests/data/messy_chats.jsonl): typos, emoji, mixed scripts, insults with requests, split pincodes, Sunday and too-far dates. One expected answer was corrected after review: MESSY31 asks us to stop messaging, so opt-out is right.

| Group | Correct |
| --- | --- |
| action: address_update | 4/4 |
| action: close_politely | 1/1 |
| action: no_promise | 2/2 |
| action: no_reply | 2/2 |
| action: opt_out | 3/3 |
| action: prepaid | 2/2 |
| action: reattempt | 17/18 |
| action: redirect | 1/1 |
| action: rto | 2/2 |
| language: en | 18/19 |
| language: hi | 4/4 |
| language: hinglish | 9/9 |
| language: ta | 3/3 |

Asked the customer a question again (not a clear yes, a repeated request, or the plan read back after an off-topic message) in 1 of 35 chats.

## Misses

- **MESSY06** (en, reattempt): next_attempt {'date': '2026-12-29', 'slot': 'evening'} != {'date': '2026-12-28', 'slot': 'evening'}  
  customer: ["deliver on 30 dec evening", "yes"]  
  agent's reasons: opening for CUSTOMER_NOT_REACHABLE / asked for 2026-12-30 evening (OUT_OF_WINDOW): offered nearest 2026-12-29 evening / YES: wrote reattempt, outbox said done
