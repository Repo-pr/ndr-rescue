# Yes and opt-out fixes on the live site

Run with scripts/live_fix_check.py through the two test endpoints of https://ndr.priyanshuraj.xyz, each case on its own parcel of a fresh sandbox key, results read back from the TMS. Live version: 0d2f22b.

```
22/22 as expected on https://ndr.priyanshuraj.xyz at 2026-12-25 20:59 UTC
ok   not_booked who said yes {'opt_out': False, 'booked': 0, 'returns': 0}
ok   not_booked अभी हाँ मत समझो {'opt_out': False, 'booked': 0, 'returns': 0}
ok   not_booked சரி, நான் பார்க்கிறேன் {'opt_out': False, 'booked': 0, 'returns': 0}
ok   not_booked haan dekhte hain {'opt_out': False, 'booked': 0, 'returns': 0}
ok   not_booked हाँ देखता हूँ {'opt_out': False, 'booked': 0, 'returns': 0}
ok   not_booked yes if my husband agrees {'opt_out': False, 'booked': 0, 'returns': 0}
ok   booked     yes {'opt_out': False, 'booked': 1, 'returns': 0}
ok   no_opt_out कल मत भेजो, परसों भेजो {'opt_out': False, 'booked': 0, 'returns': 0}
ok   booked     haan koi dikkat nahi {'opt_out': False, 'booked': 1, 'returns': 0}
ok   booked     சரி சரி {'opt_out': False, 'booked': 1, 'returns': 0}
ok   booked     हाँ जी, ठीक है {'opt_out': False, 'booked': 1, 'returns': 0}
ok   no_opt_out वापस मत भेजो {'opt_out': False, 'booked': 0, 'returns': 0}
ok   opt_out    STOP {'opt_out': True, 'booked': 0, 'returns': 0}
ok   no_opt_out don't send the same delivery boy {'opt_out': False, 'booked': 0, 'returns': 0}
ok   no_opt_out திருப்பி அனுப்பாதீங்க {'opt_out': False, 'booked': 0, 'returns': 0}
ok   opt_out    stop bhejna band karo {'opt_out': True, 'booked': 0, 'returns': 0}
ok   no_opt_out don't send it back {'opt_out': False, 'booked': 0, 'returns': 0}
ok   no_opt_out thiruppi anuppadheenga {'opt_out': False, 'booked': 0, 'returns': 0}
ok   no_opt_out वही लड़का मत भेजो {'opt_out': False, 'booked': 0, 'returns': 0}
ok   opt_out    என்னை தொடர்பு கொள்ளாதீர்கள் {'opt_out': True, 'booked': 0, 'returns': 0}
ok   opt_out    contact mat karo {'opt_out': True, 'booked': 0, 'returns': 0}
ok   opt_out    मैसेज मत भेजो {'opt_out': True, 'booked': 0, 'returns': 0}
```
