# Reply times on the live site

Measured 25 Dec 2026, 01:13 UTC against https://ndr.priyanshuraj.xyz, from a machine outside the server (so the network both ways is
included), over 10 chats with fresh sandbox parcels. Script: `scripts/reply_times.py`.

| Message | Median | Slowest | Messages |
| --- | --- | --- | --- |
| plain message | 0.66 s | 0.89 s | 10 |
| YES, with the TMS write | 1.05 s | 1.38 s | 10 |
| question after booking | 4.46 s | 5.78 s | 10 |
| all messages | 1.05 s | 5.78 s | 30 |

The YES is slower than a plain message because it waits for the TMS to save the booking before the
customer is told it is booked.

**Which code ran:** the live server was still on the code from the morning of 25 Dec (before "answer
before asking", the attempt check and the safety changes; it had no `/api/try` yet). That code did not
know "thank you" after a booking, so it asked the AI model, which is why that row takes about 4.5 s.
The current code answers "thank you" from a fixed reply without the AI, so that row should come down to
about the plain-message time. I'll measure again once the server is updated.
