# Reply times on the live site

Measured 25 Dec 2026, 16:57 UTC against https://ndr.priyanshuraj.xyz, from a machine outside the server (so the network both ways is
included), over 10 chats with fresh sandbox parcels, on the code of 4796ae6. Script: `scripts/reply_times.py`.

| Message | Median | Slowest | Messages |
| --- | --- | --- | --- |
| plain message | 0.63 s | 0.76 s | 10 |
| YES, with the TMS write | 1.07 s | 1.13 s | 10 |
| question after booking | 0.63 s | 0.65 s | 10 |
| all messages | 0.63 s | 1.13 s | 30 |

The YES is slower than a plain message because it waits for the TMS to save the booking before
the customer is told it is booked. A message the rules can't read waits for the AI model, which
takes a few seconds.

An earlier run the same morning, on older code, had a slowest reply of 5.78 s: that code sent "thank you"
after a booking to the AI model. The current code answers it from a fixed reply.
