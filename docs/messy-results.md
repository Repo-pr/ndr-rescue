# Our own messier chats: 35/35 correct

Run 25 Dec 2026 04:17 IST against the real TMS sandbox, through the real /api/eval endpoints, in 4 s.
Chats we wrote ourselves (tests/data/messy_chats.jsonl): typos, emoji, mixed scripts, insults with requests, split pincodes, Sunday and too-far dates. One expected answer was corrected after review: MESSY31 asks us to stop messaging, so opt-out is right.

| Group | Correct |
| --- | --- |
| action: address_update | 4/4 |
| action: close_politely | 1/1 |
| action: no_promise | 2/2 |
| action: no_reply | 2/2 |
| action: opt_out | 3/3 |
| action: prepaid | 2/2 |
| action: reattempt | 18/18 |
| action: redirect | 1/1 |
| action: rto | 2/2 |
| language: en | 19/19 |
| language: hi | 4/4 |
| language: hinglish | 9/9 |
| language: ta | 3/3 |

## Misses

None.
