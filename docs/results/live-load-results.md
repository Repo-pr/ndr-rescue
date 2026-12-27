# 30 chats at the same moment on one TMS key: PASS

Run again 25 Dec 2026 22:20 IST (code of 4796ae6), with the same result; first run 25 Dec 04:45 IST, against the live site https://ndr.priyanshuraj.xyz and the real TMS
sandbox, from outside the server, with `python scripts/live_load.py --base https://ndr.priyanshuraj.xyz --db ""`.

- One fresh sandbox key, 30 new failed deliveries under it: 24 "not reachable", 6 "refused".
- All 30 chats started, then all answered at the same moment ("kal shaam ko aana" or
  "return kar do"), then "haan". One key allows 30 TMS calls a minute, so many writes had to wait.
- 2 minutes later, every parcel was read back from the TMS.

| Check | Result |
| --- | --- |
| Re-attempts booked exactly once | 24/24 |
| Returns confirmed exactly once | 6/6 |
| Time for all 30 chats to answer | 136 s |
| Total time with the 2-minute wait | 316 s |
