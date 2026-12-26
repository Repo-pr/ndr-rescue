# 50 new chats with complaints: 50/50 correct (commit 91dde1a)

Run 26 Dec 2026 23:53 IST against the real TMS sandbox, through the real /api/eval endpoints, in 6 s.
Chats we wrote ourselves (tests/data/messy_chats.jsonl): typos, emoji, mixed scripts, insults with requests, split pincodes, Sunday and too-far dates. One expected answer was corrected after review: MESSY31 asks us to stop messaging, so opt-out is right.

| Group | Correct |
| --- | --- |
| action: address_update | 4/4 |
| action: answer | 8/8 |
| action: handoff | 12/12 |
| action: opt_out | 4/4 |
| action: prepaid | 4/4 |
| action: reattempt | 14/14 |
| action: rto | 4/4 |
| language: en | 14/14 |
| language: hi | 12/12 |
| language: hinglish | 12/12 |
| language: ta | 12/12 |

Asked the customer a question again (not a clear yes, a repeated request, or the plan read back after an off-topic message) in 9 of 50 chats.

## Misses

None.
