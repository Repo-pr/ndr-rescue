# New parts, in plain words

One short section per part added on 26 Dec, so each can be explained in a minute.

## Pilot scorecard (console)

**What it shows:** for the tab you are on (live, tester, demo or sample), the cost per rescued
shipment and the brief's goals.

**Cost per rescue** = (messages we sent x ₹0.115 + AI calls x ₹0.0075 + desk minutes x ₹250 an hour)
÷ rescued shipments. Each part is a line with its count, so you can check it by hand. Desk minutes
run from a takeover to the next handback; a takeover still open counts until now and is named.
With no rescue yet it says "No rescues yet", never ₹0.

**Goals:** reached within 30 minutes (from when we first saw the failure, because the courier's own
attempt time can't be trusted), median time to resolve against 2 hours, how many went to a person.
Returns and re-attempt success say "Not measurable until the courier delivers": we never make up a
number.

**Code:** `app/scorecard.py` (one function, `build`), endpoint `GET /api/console/scorecard?label=`,
tests in `tests/test_scorecard.py`.
