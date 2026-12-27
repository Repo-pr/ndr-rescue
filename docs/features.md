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

## Numbered menu when nothing is understood

**What it does:** when the rules (and the AI step) understand nothing, the agent answers in the
customer's language: "I can only help with this delivery. Reply with a number: 1 another day, 2 fix
the address, 3 return the parcel, 4 talk to a person." It catches every sentence nobody thought of.

**Rules:** a number counts only as the very next message, and only a bare number ("4", "4."), so
"kal 4 baje" is a time, not a choice. 1 asks for a day and time, 2 asks for the address, 3 reads the
return back and waits for YES, 4 hands the chat to a person. Nothing is written without the usual
read-back and YES. The reply keeps its first sentence and stays one message, so the test endpoints'
shape doesn't change.

**Code:** `_menu_choice` and the `asked = "menu"` mark in `app/agent.py`, tests in `tests/test_menu.py`.

## Questions own their answer

When the agent asks something other than "Reply YES" (the numbered menu, or "Should we stop messaging
you?"), it marks the plan with `asked`. The next message answers that question first: a yes to the stop
question opts out and never confirms a booking waiting underneath it.

## A note for the rider

**Why:** customers say more than a day and a time: "call before coming", "leave it with the guard",
"the lift is broken". Before, the TMS note always said "NDR Rescue: customer confirmed", so the wish
was lost and the next attempt could fail the same way.

**What it does:** seven wishes are found by fixed patterns in all four languages: call before coming,
call on arrival, leave with the security guard, leave with a neighbour or family member, don't ring
the bell, the lift is not working, and a gate number (1 to 99). Each one is read back with the plan
("The rider will be told: call before coming"), so the customer's YES covers it. The TMS gets a
fixed English line per wish, never the customer's own words, because those could hold a phone number,
an address or an insult. If the customer said nobody came last time, the note adds "Customer says
nobody came last time. Please call on arrival."

**Safe write-back:** the same day and slot is the same decision whatever the note says, so a second
YES never books twice and never sends a changed body under the old key. A wish after the booking goes
to a person, like any other change. "call me before coming" is a wish; "call me" alone still goes to
a person.

**Taking a wish back:** "leave with the guard" and "give it to my neighbour" replace each other, and
"don't leave it with the guard" removes that wish and reads the plan back. A complaint ("he didn't call
me before coming") or a question is not a wish. For a cash parcel left with the guard or a neighbour,
the read-back and the note add the cash amount, because the guard has to pay. A desk correction keeps
the rider's lines.

**Code:** `read_wishes` in `app/understand.py`, `_with_wishes` and the note in `_execute` in
`app/agent.py`, `RIDER_LINES` in `app/templates.py`, tests in `tests/test_rider_note.py`.

## What the courier system got, beside the try chat

**Why:** a judge who opens the live link without a password only sees the customer's half. The
strongest part of NDR Rescue, saving each change exactly once, was behind the login.

**What it does:** on the public "try it" chat only, a panel beside the phone (a fold-out on a phone)
shows four steps: what the agent understood, "waiting for your YES", saving, and saved in the courier
system. Under them: the shipment's status, next attempt, payment mode and rider note, and each write
with its status, the last 4 characters of its key, and how many times it changed the shipment. The
button "Send my last YES again" shows both guards against a double booking. First, the same YES goes
through our outbox, which already has that decision, so nothing is sent. Second, it pretends the reply
was lost: it sends the saved request again, with the same key, straight to the made-up courier system,
which answers with its first answer ("replayed"). The panel shows how many times the shipment changed
before and after: 1 and 1. After an address fix or an online payment switch the saved step stays
ticked, with "Now pick a day". If the server restarted, the panel says so, because the made-up courier
system lives in memory.

**Safe by design:** it runs on the same made-up courier system as every try chat, so no real parcel
changes. A real, tester, demo or sample chat link gets 404 from the panel. It never shows a key, the
tenant or an address: addresses are stored as "***" on the made-up system.

**Code:** `panel` and `yes_again` in `app/try_chat.py`, the two routes in `app/routes/chat.py`, the
panel in `app/static/chat.html`, tests in `tests/test_try_panel.py`.

## English for the desk

**Why:** the desk is in Gurugram, and Tamil customers mostly reply in Tamil. If a Tamil chat lands with
someone who can't read it, "take over" isn't real.

**What it does, with no AI and no outside service:**
- Our replies are fixed templates, so each one keeps its exact English when it is made (`text_en`).
  The console shows it in small type under every Hindi, Hinglish and Tamil reply ("In English: ...").
  Dates and slots inside a reply come out in English too.
- Under each customer message the console shows "What the agent understood", for example
  "Mon 28 Dec, evening, rider: don't ring the bell" or "asks if this is a scam", or "Not understood".
  It is labelled as what the agent understood, never as a translation. It never holds an address or a
  phone number: an address shows as "gave address details".
- When a person holds a non-English chat, seven ready replies in the customer's language appear, each
  with its English meaning. A tap only fills the box; nothing is sent until the person presses Send,
  and the check for refund, discount and free-delivery promises still runs. None of them promises
  anything or says that something is booked, and they speak as "we", so anyone on the desk can send
  them.
- A menu number or part of an address shows what it meant ("chose 2: fix the address", "gave part of
  the address"), so "Not understood" only appears when nothing was understood.
- The English lines are masked like everything else, and the judge view always masks them.

**Code:** `Said` and `say` in `app/templates.py` (every reply carries `.en`), `understood_en` and
`add_message` in `app/agent.py`, `READY` in `app/templates.py`, the console in
`app/static/console.html`, tests in `tests/test_desk_english.py`.

## Failed twice first

**Why:** 1,015 of the 2,000 pilot failures are second failures. We assume a second failure is closer
to being sent back to the seller than a first one. Nothing in the client's pack says how many tries a
parcel gets, so this is an assumption: **to ask Karan: how many tries does a parcel get before it goes
back?** Ordering by rupees alone would message a ₹1,600 first failure before a ₹1,500 second one.

**What it does:** the agent contacts NDRs in this order: the most failures first, then the most rupees
at risk, then the oldest. The console's live list uses the same order and marks attempt 2 and up with
"Failed twice". The timeline says which rule picked each contact. A missing attempt number counts as
the first failure.

**Code:** `CONTACT_ORDER` in `app/intake.py`, the list query in `app/routes/console.py`, tests in
`tests/test_last_chance.py`.

## One switch that pauses the agent

**Why:** the first question of any operations head is "how do I stop it if it goes wrong?"

**What it does:** the desk login has a "Pause the agent" button. While paused there are no new chats
and no reminders, and no chat can write to the TMS, not even after a YES. A customer who writes gets
one line ("a person from our team will reply here shortly") and the chat goes to "Needs a person".
STOP still works at once, and writes that were already saved still finish, because the customer
confirmed them. A yellow banner says since when it is paused, and the switch shows in the live
activity feed ("The desk paused the agent"). The setting is kept in the database, so
it survives a restart. The judge login can see it but not press it.

**The one danger, handled:** the tester's chats are never paused. If they were, the hidden evaluation
would score zero because someone forgot to switch the agent back on. Try and sample chats use a
made-up courier system, so they are not paused either. This is written in `app/pause.py` and tested.

**Code:** `app/pause.py`, the check at the top of `_decide` and in `nudge` in `app/agent.py`, in
`contact_next` in `app/intake.py`, the routes at the end of `app/routes/console.py`, tests in
`tests/test_pause.py`.

## "What happened?" for a disputed booking

**Why:** "a customer says you booked the wrong day, show me" is the question an operations head asks.
The parts existed in different places on the screen.

**What it does:** one button on any chat opens one printable card in plain English: what the customer
wrote and when, what the agent understood, what we read back (in English), their exact YES, what we
sent to the TMS and with which key, who changed it after (a person's correction and their reason),
and what the TMS holds right now. The last line is picked by a rule: "The booking matches what the
customer confirmed", "The TMS holds a different slot from what the customer confirmed", "The TMS holds
what a person corrected it to", "Delivered. The booking we sent was ...", "The TMS shows no booking now
... we can't tell from here whether the attempt happened", or, if the TMS does not answer, "Can't tell
yet". A write that is saved but not yet confirmed says so, and a later STOP or address change gets a
line of its own. Times are in India
time. It is masked like the rest of the chat, and always masked for the judge.

**Code:** `app/what_happened.py`, the route in `app/routes/console.py`, the card in
`app/static/console.html`, tests in `tests/test_what_happened.py`.

## When the sandbox can't make a demo parcel

Since about 4:50 AM IST on 26 Dec the TMS sandbox answers 500 to every request that creates something
(a test key or a demo parcel), while reads and writes on existing parcels still work. "Try a demo
chat" now falls back to the made-up courier system, like the home page's try chat, and says so in
plain words. Nothing in the running app needs a new sandbox key.


## Honest screens when something is missing (tester round 22)

- **Failure lab:** if the sandbox makes no test parcels, the lab says "nothing was tested" instead of
  showing "0 booked twice" for zero tests. If it made fewer than asked, it says "tested 3 of 6". A
  parcel whose history can't be read back is counted neither way, never as a red 0.
- **Try chats:** 20 an hour per visitor (judges in one office can share one address) and 400 a day.
  AI model calls have two daily caps: 200 in any 24 hours for the public try and demo chats
  (`AI_CALLS_PER_DAY_PUBLIC`), and 500 for everything else, the tester's chats included
  (`AI_CALLS_PER_DAY`). Strangers on the home page can't use up the tester's share. Past a cap the
  rules answer alone, so a busy demo can never cost more.
- **Scorecard:** on the Sample, Demo and Tester tabs it says plainly that the numbers show the layout,
  not a result. On Live it stays hidden until someone has been messaged, and a note explains why this
  demo server messages nobody by itself.
- **Chat page:** the line under the name says "A person will reply here" or "Messages stopped" when
  that is true. Key 9 in a call sends "talk to a person" in the customer's own language.

## Where it works and where it doesn't

**Why:** week 1 of a pilot is about finding where the agent fails, and a list of messages it couldn't
read is the to-do list for new rules.

**What it does:** a console panel shows rescued out of contacted, by language and by reason, as plain
counts ("1 of 2 rescued"), never a percentage on small numbers. Under it, the last 20 customer messages
the agent did not understand, newest first, each linked to its chat. A menu number or part of an
address is not listed, because the agent did understand it. Phone numbers, pincodes and known address
parts are masked, and a message that looks like it holds an address is masked whole. Email addresses,
links (which can carry a sign-in token) and a name after "my name is" are masked too, here and in the
chat view, for the judge always. Sample, demo,
tester and live chats are kept apart by the tabs.

**Code:** `where_it_works` in `app/routes/console.py`, the panel in `app/static/console.html`, tests in
`tests/test_where_it_works.py`.


## A first screen that explains itself (polish, tester rounds 22 and 26)

- **Home page:** a short example chat sits beside the headline on wide screens (failure, a Hinglish
  reply with a wish for the rider, the read-back, YES, "saved once"). The proof section adds the
  first-run scores of a second AI session, kept apart from the coding session, on chats it never showed us (55
  of 60, then 59 of 60), linked to `docs/results/second-tester.md`, which says where it ran and that it is not
  independent.
- **Console on a phone:** a "See the agent work in two minutes" guide sits above the numbers, with
  buttons for a demo chat and the Sample desk. On a computer the same guide is in the side panel.
- **Sample desk:** two more scripted chats on a second failure, so a judge sees "Failed twice", a rider
  note in Tamil, the numbered menu and an address fix. A server that already has the old eight adds
  the new two at its next start.

## Replies typed the way phones send them (26 Dec)

**What it does:** before reading a reply, the agent makes its own copy with one spelling for the words people
shorten on a phone: "tmrw evng" becomes "tomorrow evening", "kl shm" becomes "kal shaam", "msg mt kro" becomes
"message mat karo". Stretched letters are squeezed ("kallll", "haaaa"). A long day or time word that is one
letter off (two for words of 8 letters or more), with the same first letter, counts as that word
("tomorrw", "thrusday"). "day aftr tmrw" is always the day after tomorrow, never tomorrow.

**What it never does:** the address that will be saved is read from the customer's own text, so "Sham Nagar",
"Aj Colony" and "Eve Homes" are saved exactly as typed. Ordinary words like "moving" or "evenings" are
never turned into times. The read-back still shows the full date before any YES.

**Also:** "haa", "hn", "hnji", "jee" and "हा" count as yes, but only as the whole reply. "nr metro mall" and
"metro mall k paas" are landmarks, and a yes word is never saved as a landmark. In "not at home today, I
will be home tomorrow", the "not" belongs to today only.

**Where:** `fold()` in `app/understand.py`; tests in `tests/test_sms_typing.py`.

## One rule for YES, and names that sound like a time (26 Dec, evening)

**YES:** while a plan waits for a yes, a reply counts as a yes when every word in it is a yes word or a
harmless extra (the list in `CLEAR_YES_WORDS`), at least one is a real yes, and there is no question mark.
So "haa", "hmm haan", "hn krdo", "हांजी" and "ஆமாங்க" book, while "haa lekin subah", "hn ruko" and "haa?"
get the question again.

**Names:** "Shyam", "Sham", "Sandhya", "Subha" and "श्याम" are common names. They count as a time only right
after a day ("kal shyam ko", "कल श्याम को"), before a clock time ("sham 6 baje"), or as the whole reply.
"Shyam bhaiya ko de dena kal subah" reads tomorrow morning and nothing else.

## One chat, one parcel (26 Dec, night)

**What it does:** a chat is about one parcel. If a message names another parcel's AWB ("his parcel is AWB0007,
cancel his") or says "other / second / dusra / दूसरा / இன்னொரு parcel", the agent plans nothing for this parcel.
It says the chat is only about this brand's parcel and offers a person ("reply 4"). "Both parcels tomorrow
evening" plans this one and says it covers only this one. The return read-back names the parcel and its AWB,
so a YES can't be about something else. "dusra din" (another day) still means another day.
It turns away no real customer: "I already bought another one, return this" is a reason to return this
parcel; emails, dates, order ids and address codes ("TWR0912B") are not another parcel's number, because only a
word that starts like this chat's AWB, or a code right after "awb / tracking / parcel", counts; "her parcel"
alone is this one; "the other one, evening" is the other slot.

**Where:** `mentions_other_awb()` in `app/agent.py`, `OTHER_PARCEL` in `app/understand.py`;
tests in `tests/test_other_parcel.py`.

## STOP means the person, not one parcel (26 Dec, night)

**What it does:** the kick-off call said "if someone says STOP, we never message them again". A STOP now also
covers the same customer's other parcels: no first message and no reminder is sent for them, and the chat
waits for a person, who can still write by hand. The console shows "Customer said STOP on another parcel".

**How, without keeping phone numbers:** with the opt-out we save a one-way fingerprint (SHA-256) of the last
10 digits of the phone, mixed with the courier account. "+91 98...", "098..." and "98 ..." give the same
fingerprint. It is not a secret: a 10-digit number can be guessed, so it only avoids storing the number
itself. No phone number is written to the database.

**Left out on purpose:** tester, demo, try and sample chats, which may share one phone.

**Where:** `phone_hash()` and `person_opted_out()` in `app/agent.py`; tests in `tests/test_stop_person.py`.

## The rider asked for money, an OTP or a personal UPI (26 Dec, night)

**What it does:** "he said pay on his personal gpay number", "your rider asked for my OTP", "rider ne extra
paise maange", "डिलीवरी वाला ज़्यादा पैसे मांग रहा है" are reports, not a wish to pay online. The customer is told,
in their language: don't pay more than the cash-on-delivery amount, don't pay to anyone's personal UPI or QR,
don't share an OTP. A person takes the chat, nothing is written to the courier system, and the attempt check
gets a "money asked" line ("customer reports", never an accusation).

Any talk of an OTP gets the same care (this agent never asks for one), and so do a pay link or QR the customer
didn't expect, an amount on top ("100 rupay alag se", "pehle 50 de phir parcel") and "send money to his
number". The advice on OTPs allows a genuine one: share it only with the rider at your door, after you have
the parcel in hand.

**Still the same:** "I'll pay by gpay" is a switch to paying online, and "can I pay the rider by UPI?" is a
question.

**Where:** `courier_extra_money` in `app/understand.py`, the reply in `app/agent.py`; tests in
`tests/test_rider_asked.py`.

## Never overwrite what the courier system already changed (26 Dec, night)

**What it does:** just before writing a YES, the agent reads the shipment once. If it was delivered or returned
since the chat began, or someone other than us booked a new attempt, nothing is sent: the customer is told
that nothing was changed and a person checks it with them. Our own earlier booking can still be changed. If the
read fails, the write goes ahead as before (the outbox and the courier's own checks still apply).

A booking on the record counts only while its slot is still ahead: after a second failure (status back to NDR)
an old date left there means nothing. "Out for delivery" is held too, because the rider already has it.

**Why:** the real sandbox accepted a re-attempt after a confirmed return and reopened the shipment, so our own
"a return is final" check, which sees only our writes, was not enough.

**Where:** `_courier_changed()` in `app/agent.py`; tests in `tests/test_courier_changed.py`.

## Small things that could break a real day (26 Dec, night)

- **One bad record never stops the run:** a courier record with no NDR id, no AWB or no customer is skipped and
  logged; polling and outreach carry on with the rest, and a chat that couldn't start is tried again next time.
- **The desk and the agent take turns on a chat:** a slot correction waits for a YES that is still being written,
  so the customer never reads a slot the courier no longer holds. Correcting to the slot already booked, or
  pressing it twice, sends nothing and sends no apology.
- **Hidden characters:** "ＳＴＯＰ" in full-width letters, or STOP with a zero-width space inside, is still STOP.
- **Prepaid parcels and missing brands:** a prepaid parcel never gets a "cash on delivery" opening, and a missing
  brand never gives "your your parcel". A 3,000-letter name is cut.
- **Bad requests are not server errors:** JSON nested thousands deep gets a 422, and a TMS key with a line break
  gets a 401.

## An address typed one piece per message (26 Dec, night)

**What it does:** on a phone, people type "flat 12", then "Rose Apartments", then "near city mall", then
"560038". While an address is being collected, a short message that no other rule claims is one more piece of
the address line, kept in the order typed ("flat 12, Rose Apartments"). A house number alone asks for the
building or street. A place name sent after the read-back is added and read back again, never taken as a yes.

Pieces are always added while collecting, in any order, even when a piece has a number ("H.No 88" + "Shyam
Nagar" + "Gali 5"). A place name after only a house number is the street, not the landmark. A whole new line
replaces only after the read-back or when the message says it is a correction ("actually it is Flat 9, Hill
Road").

**Never a piece:** a question, a day or time, yes / no / ok / wait, a phone number, an insult, STOP, a return, a
lone digit, or a correction ("the road is Hill Road, not Lake Road" still asks for the full line). Street names
with a day in them ("Sunday Bazaar Road") are pieces.

**Where:** `_place_piece()` and `_address()` in `app/agent.py`; tests in `tests/test_address_pieces.py`.

### Honest questions are answered, not reported (round 53)
- "Can you send the link to pay?" is a wish to pay online. Only a link or QR that already came is a worry.
- "Do I need an OTP?" gets the OTP line and the plan is still read back. Only "he asked for / I gave the OTP" goes to a person.
- "He wants more time" is not a money report: "more" needs money, cash or an amount beside it.
- "Agent please" goes to a person. "Is this link real?" after we sent one: "Yes, it is from us." With no link sent, a person checks.
- The same yes sent again after a booking says where it stands, and no person is needed.

### Address pieces, round 55
- A bare landmark ("Block D") moves into the address line when a "near ..." landmark comes after it.
- "khasra", "ward", "survey no" and "shop" are house-number words; "Plaza", "Mall", "Marg", "Market", "Main Road" are places.
- Chatter is never saved: "acha", "theek hai", anything starting with I / my / मैं, or "I don't know". "I don't know the
  pincode" asks again for what is still missing.

### Short answers and paying online (rounds 50, 52, 56)
- "Pay online and bring tomorrow evening": the payment is confirmed first and the day is kept. Once the link is sent,
  the day is read back for YES, so neither wish is dropped.
- When we asked "which day?": "25", "25th", "25 ko", "25/12" and "26 ko subah" are dates.
- When we asked "what time?": "5 ke baad", "between 4 and 6", "first half", "second half" and 1 / 2 / 3 (but not "2 baje")
  are times. "Anytime" offers the first slot that day for YES.
- "Another day", "koi aur din", "किसी और दिन", "வேற நாள்" ask which day.
- After the link is sent: "send the link again" sends the same link; "should I pay the rider too?" gets "No"; "I paid"
  says thank you and asks for the day; "is this link real?" says yes, then asks for the day.
- The chat page rebuilds its quick-reply buttons and the call keypad only when they change, so the 4-second refresh
  never drops keyboard focus or a tap.

### Photos, voice notes and map links (feature C)
- A photo, voice note, video or sticker (WhatsApp shows these as "<Media omitted>", "voice message", a file name like
  IMG-...jpg) gets: "I can't open photos or voice notes here. Please type it in a message." Then the open question.
- A caption beside a photo is still read: "<Media omitted> STOP" opts out.
- A Google Maps link or coordinates are never opened. The host is read with a URL parser and must be one of
  maps.app.goo.gl, goo.gl (/maps only), google.com, www.google.com, maps.google.com, google.co.in, www.google.co.in,
  maps.google.co.in; https only, no user name or port, and the link must stand on its own. Coordinates count only
  inside India. Any other link is ignored, and never read as an address.
- The link goes to the rider right after the header of the booking note, whole. A link too long for the note is
  replaced by its coordinates, or, with none, the customer is told it couldn't be passed on. A link sent after the
  booking gets "Your delivery is already booked, so I can't add this map link to it now", never a promise.
- The console masks map links as [link] and coordinates as [location], in messages, the timeline and the rider note.

### Which version is live (feature E)
- deploy/update.sh writes the commit into app/VERSION before it builds. /health answers {"ok": true, "version": "..."},
  and the home page footer links "Live version ..." to that commit on GitHub, so the site and the repo can be matched.

### Today's report (feature D)
- In the console, "Today's report" shows per brand: contacted, rescued, value rescued, needs a person, attempts to check
  and messages not understood, for chats that began today (IST), plus the cost per rescued shipment so far.
- Print shows only the report. Save as CSV downloads the same table. The CSV starts with a byte-order mark so Excel
  shows Hindi and Tamil names, and no cell can start a formula (= + - @). It holds no names, phones or addresses.
- Only the four known tabs and a real date are accepted; anything else is refused with 400.

### A yes with a number (round 61)
- While "Thu 24, evening" waits for YES, "yes 25", "haan 25" or "25 yes" do not book Thursday: a day inside the window
  moves the plan and reads it back; any other number asks again. "yes 24" books. House and flat numbers are ignored.
- A bare "3" or "12" while a plan waits is not a date (it is outside today to 3 days ahead), so the plan stays.

### The tester's final unseen set (round 62)
- 56 of 60 on version 5aeb56f, run once. The four misses, fixed by rule afterwards: paying "on / by phone" is paying
  online; "after 3 days", "in 2 days", "2 din baad", "3 நாள் கழிச்சு" are the day that many days ahead (never
  "afternoon"); the Tamil "ஒருத்தர் கிட்ட பேசணும்" reaches a person; "band karo ye msgs" is STOP.

### "Band" means closed too (round 64)
- "band" is a stop only as an order (band karo, band kar do, बंद करो) with the message word in the same clause.
  "dukaan band hai", "office band hoga", "band ho gaya" are a state, never a stop. "band mat karo", "बंद मत करना",
  "bus stop" and "full stop" are never a stop. "updates chahiye" beside a stop word asks "reply STOP?".
- After a switch to paying online, the finished chat says "All set. Please pay by the link above before the delivery."

