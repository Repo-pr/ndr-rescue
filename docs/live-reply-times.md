# Reply times on the live site

Measured 26 Dec 2026, 18:53 UTC against https://ndr.priyanshuraj.xyz, from a machine outside the server (so the network both ways is
included), over 10 chats with fresh sandbox parcels. Script: `scripts/reply_times.py`.

| Message | Median | Slowest | Messages |
| --- | --- | --- | --- |
| plain message | 0.64 s | 0.83 s | 10 |
| YES, with the TMS write | 1.48 s | 3.42 s | 10 |
| question after booking | 0.64 s | 0.71 s | 10 |
| all messages | 0.66 s | 3.42 s | 30 |

The YES is slower than a plain message because it waits for the TMS to save the booking before
the customer is told it is booked. A message the rules can't read waits for the AI model, which
takes a few seconds.
