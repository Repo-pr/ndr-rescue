# Sample conversations: 300/300 correct

Run 26 Dec 2026 04:29 IST against the real TMS sandbox, through the real /api/eval endpoints, in 68 s.
**This run was on commit 022c458.** The sandbox has refused to create new test keys since about 4:50 AM
IST, so later commits have not been rerun on the real sandbox yet. An outside replay of all 300 on a
stand-in courier, with this checker, gave 1,200 of 1,200 at 4147248, but that is not the real sandbox.
The 300 samples hold only about 130 different conversations, so this score proves less than it looks. Our own messier chats are scored in docs/messy-results.md.

| Group | Correct |
| --- | --- |
| action: address_update | 55/55 |
| action: close_politely | 20/20 |
| action: no_promise | 17/17 |
| action: no_reply | 21/21 |
| action: opt_out | 15/15 |
| action: prepaid | 31/31 |
| action: reattempt | 97/97 |
| action: redirect | 18/18 |
| action: rto | 26/26 |
| language: en | 94/94 |
| language: hi | 69/69 |
| language: hinglish | 88/88 |
| language: ta | 49/49 |

Asked the customer a question again (not a clear yes, a repeated request, or the plan read back after an off-topic message) in 11 of 300 chats.

## Misses

None.
