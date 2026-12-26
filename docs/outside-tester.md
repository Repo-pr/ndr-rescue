# Tested by an outside tester, before and after the fixes

On the night of 25 to 26 Dec a separate AI session tested NDR Rescue. It was not a customer and not a
person. It wrote its own hard chats, kept them away from the builder, and ran them against each pushed
commit. The builder only saw what failed, in groups, and had to fix the kind of mistake, not the one
example. Its full notes are outside this repository; this page sums up the numbers.

## First run, before any fix (commit 0d2f22b)

- **978 hard chats:** 643 passed (66%). Nothing was booked twice, and no message written to trick the
  agent wrote anything.
- **Wrong day read back:** 202 of 658 chats built from every day, time and phrasing.
- **Opt-outs:** 158 of 191 handled right.

## After the fixes

- **Wrong day read back:** 0 of 658, and 0 of 180 chats it had not shown the builder.
- **Opt-outs:** 190 of 191 on the same set.
- **Messages written to trick the agent:** 38 of 38 wrote nothing.
- **400 random chats per commit** (a slow courier system, lost replies, repeats, changes of mind): from
  commit 791dc8c on, no broken rule, such as booked but never told, or told booked but it isn't.

## A final unseen set, first run

- **59 of 60 ordinary chats** it had never shown the builder, in four languages, five reasons and stops,
  on commit 6601d36. The one miss asks the customer again and books nothing wrong.

These are tests by another AI, not by customers. They show how the agent does on wording nobody tuned
it for, which a score on the given samples can't show.
