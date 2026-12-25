# New parts, in plain words

One short section per part added on 26 Dec, so each can be explained in a minute.

## Pilot scorecard (console)

**What it shows:** for the tab you are on (live, tester, demo or sample), the cost per rescued
shipment and the brief's goals.

**Cost per rescue** = (messages sent, ours and the desk's, x ₹0.115 + AI calls x ₹0.0075 + desk
minutes x ₹250 an hour) ÷ rescued shipments. Each part is a line with its count, so you can check it
by hand. Desk minutes are time a person worked on a chat: from a takeover to their last message or
action plus 5 minutes, so a takeover left open for days doesn't count days. Beside the number is
Ritu's ₹10 limit; above it, one sentence names the biggest part, which is the story for finance.
With no rescue yet it says "No rescues yet", never ₹0.

**Goals:** messaged within 30 minutes, out of every failure we saw (not only the ones we messaged),
from when we first saw it, because the courier's own attempt time can't be trusted; median time to
resolve against 2 hours; how many went to a person.
Returns and re-attempt success say "Not measurable until the courier delivers": we never make up a
number.

**Code:** `app/scorecard.py` (one function, `build`), endpoint `GET /api/console/scorecard?label=`,
tests in `tests/test_scorecard.py`.
