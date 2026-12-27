# Tested by a second AI session, before and after the fixes

On the night of 25 to 26 Dec a second AI session, kept apart from the session that wrote the code, tested
it. It works for the same person and also suggested some of the features, so it is not independent. It
was not a customer and not a person. It wrote its own hard chats, kept them away from the coding session, and
ran them against each pushed commit.

**Where it ran:** on a made-up courier system inside its own test computer, with the rules only (no AI
model). The other numbers on the home page come from the real TMS sandbox, so these are not the same
kind of test. The coding session only saw what failed, in groups, and had to fix the kind of mistake, not the one
example. Its full notes are outside this repository; this page sums up the numbers.

## First run, before any fix (commit 0d2f22b)

- **978 hard chats:** 643 passed (66%). Nothing was booked twice, and no message written to trick the
  agent wrote anything.
- **Wrong day read back:** 202 of 658 chats built from every day, time and phrasing.
- **Opt-outs:** 158 of 191 handled right.

## After the fixes

- **Wrong day read back:** 0 of 658, and 0 of 180 chats it had not shown the coding session.
- **Opt-outs:** 190 of 191 on the same set.
- **Messages written to trick the agent:** 38 of 38 wrote nothing.
- **400 random chats per commit** (a slow courier system, lost replies, repeats, changes of mind): from
  commit 791dc8c on, no broken rule, such as booked but never told, or told booked but it isn't.

## Three unseen sets of 60 ordinary chats, each scored on its first run

- **55 of 60** on the first set (commit 23fd3cf).
- **56 of 60** on the final unseen set (commit 5aeb56f, 27 Dec 2026, 12:45 AM IST): 60 chats in four languages,
  written before our last changes and run once. No wrong booking and nothing written without a yes. This is the
  fair first-run number for this version; it is not replaced by a later rerun. The tester was a separate AI session
  working for the same person, not customers. The four misses (paying "on phone", "after 3 days", a Tamil ask for a
  person, and "band karo ye msgs") were fixed afterwards, by rule.
- **59 of 60** on a second, new set after more fixes (commit 6601d36): four languages, five reasons and
  stops. The one miss asks the customer again and books nothing wrong.

These are tests by another AI working for the same person, not by customers. They show how the agent does on wording nobody tuned
it for, which a score on the given samples can't show.
