# How the TMS sandbox really behaves

Measured with `scripts/probe_tms.py` on 23 Dec 2026, 5:26 to 5:32 PM IST:
144 calls on our own sandbox key. Raw results are in `probe_report.json`
(kept out of git; personal data masked).

## Basics
- A new key comes back as `api_key` (starts `tms_`), with its own copy of 2,000 NDRs.
- Errors look like `{"error": {"code": "...", "message": "..."}}`.
- No key or a wrong key: `401 UNAUTHORIZED`. Unknown AWB: `404 NOT_FOUND`.
- Replies took 260 ms (median), 650 ms at worst.

## Limits and failures
- **Rate limit:** calls 1 to 30 in a burst passed, call 31 got `429 RATE_LIMITED`
  with header `retry-after: 8` (lower case). After waiting 8 s the next call passed.
- **Random 500s:** 7 of 144 calls (about 5%), all on reads. Two 500s in a row
  happened twice, so one retry is not enough.
- **Lost replies:** none seen in this run. The statement says their test TMS
  loses some write replies, so we still check the shipment before retrying.

## Paging
- Feed reply: `data`, `page`, `per_page`, `total`, `next_page` (null at the end).
- `per_page=100` still returns 50, so the maximum is 50.
- 2,000 open NDRs means 40 pages per full walk, more than one minute's 30 calls.
- New NDRs are added at the END of the feed, not on page 1.
- `status=closed` was empty at the start. A re-attempt or a return closes the NDR.
  An address change, a prepaid switch and an opt-out leave it open.
- `?awb=` returns one NDR with its `status` (`open` or `closed`).

## Writes and Idempotency-Key
| Test | What the TMS did |
| --- | --- |
| Same key, same body | Replayed the first answer, header `idempotent-replay: true`, no new timeline entry |
| New key, same body | Booked it AGAIN: second timeline entry |
| New key, new slot | Changed the slot and added a third entry |
| Same key, different body | Silently replayed the OLD answer and ignored the new body |
| No key, sent twice | Booked twice |

So the TMS dedupes only on the key. Our code must keep one key per decision,
reuse it on every retry, and never reuse a key for a different decision.

## Rules the TMS checks, and rules it does not
- Re-attempt dates: today to today+3 only (`422 BAD_DATE`, the message names the window).
  Sunday 27 Dec, +4 days, yesterday and `24-12-2026` were all refused.
- Slot must be morning, afternoon or evening (`422 BAD_SLOT`), and is required.
- **Not checked:** it accepted TODAY MORNING at 5:30 PM. We must skip slots that have passed.
- **Not checked:** a re-attempt AFTER a confirmed return (RTO) was accepted and reopened
  the shipment. We must treat RTO as final.
- Address: 5-digit pincode gives `422 BAD_PINCODE`, an unserved one gives `422 NOT_SERVICEABLE`.
  It accepted city Delhi with a Mumbai pincode, so it does not match city to pincode.
- An address change does not schedule a re-attempt; status stays `NDR`.
- Prepaid: status becomes `PREPAID_PENDING` and the reply carries a `payment_link`.
  Only `prepaid` is allowed (`422 BAD_MODE`).
- Opt-out: `opted_out: true`; a later re-attempt gets `409 OPTED_OUT`.

## Pincode endpoint
`GET /v1/pincodes/{pin}` returns `{"pincode", "valid", "serviceable"}`:
41102 is invalid, 999999 is valid but not served, letters give 404.

## Not tested yet
- The webhook needs a public URL, so it waits for the live server (step 5).
- How often their test TMS loses a write reply.

## Follow-up questions (23 Dec 2026, 5:52 PM IST, `scripts/probe_followups.py`)
| Question | Answer from the sandbox |
| --- | --- |
| a) After a 422, does the same key replay the error, even with a corrected body? | **No.** The 422 was not saved under the key. The same key with a fixed body was booked normally (200, no replay header). A new key then booked it a second time. So a key is only remembered after a success. We still use a new key for every corrected decision, so a fix never depends on this. |
| b) Prepaid, then re-attempt: still prepaid? | **Yes.** Payment stays `PREPAID_PENDING`, and the timeline shows `PAYMENT_LINK_SENT` then `REATTEMPT_SCHEDULED`. |
| c) Re-attempt, then address change: does the booking survive? | **Yes.** `next_attempt` is unchanged and the new pincode is saved (`ADDRESS_UPDATED` after `REATTEMPT_SCHEDULED`). |
| d) Re-attempt, then opt-out: does the booking survive? | **Yes.** `next_attempt` stays and `opted_out` becomes true. Opt-out stops messages only, not the delivery. |
