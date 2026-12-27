"""Masking for the console: phone numbers and addresses are hidden by default.

The desk sees enough to work (the last 4 digits of a phone, the first letter
of each word, the first 3 digits of a pincode). A person who really needs the
full text presses "Show", gives a reason, and that is written on the timeline.
"""
import re

# A phone may be typed with spaces or dashes ("98123 45678") or in Hindi or Tamil digits.
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9}(?!\d)")
DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")
PINCODE = re.compile(r"(?<!\d)(\d{3})\d{3}(?!\d)")
WORD = re.compile(r"[^\s,./()-]+")


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
LINK = re.compile(r"\bhttps?://\S+|\bwww\.\S+")
COORDS = re.compile(r"(?<![\d.])-?\d{1,2}\.\d{4,8}\s*,\s*-?\d{1,3}\.\d{4,8}(?![\d.])")
NAME = re.compile(r"(?i)\b(my name is|i am|i'm|this is|mera naam|naam hai|मेरा नाम|என் பெயர்)\s+([^\s,.!?]+(?:\s+[^\s,.!?]+)?)")


def mask_words(text):
    """'Flat 302, Shanti Apartments' -> 'F••• 3••, S••••• A•••••••••'"""
    return WORD.sub(lambda m: m.group()[0] + "•" * (len(m.group()) - 1), text or "")


def mask_pin(pin):
    return PINCODE.sub(lambda m: m.group(1) + "•••", str(pin or ""))


def _mask_name(m):
    """"I am Rahul" holds a name; "I am not at home" doesn't: a name starts with a capital letter."""
    if m.group(1).lower() in ("i am", "i'm") and not m.group(2)[0].isupper():
        return m.group()
    return m.group(1) + " " + mask_words(m.group(2))


def mask_text(text, parts=(), names=True):
    """Mask phones, pincodes and any known address part inside free text."""
    text = (text or "").translate(DIGITS)
    # Known address parts first, while the text still reads as the customer typed it (a part may hold a phone).
    for part in sorted({p.translate(DIGITS) for p in parts if p and len(p) > 2}, key=len, reverse=True):
        text = re.sub(re.escape(part), mask_words(part), text, flags=re.I)
    text = PHONE.sub(lambda m: "••••••" + re.sub(r"\D", "", m.group())[-4:], text)
    text = EMAIL.sub("[email]", text)
    text = LINK.sub("[link]", text)                    # a link can carry a sign-in token
    text = COORDS.sub("[location]", text)              # map coordinates are an address
    text = NAME.sub(_mask_name, text) if names else text
    return mask_pin(text)


def mask_customer(text, parts=()):
    """A customer's own message, masked for a masked view. If the message held an address, the whole
    text becomes "[address]": we mask by what was read in it, not only by what the plan holds now,
    so an address the customer sent and later changed, or sent with a day, never shows."""
    from app import understand                     # here, so privacy stays light to import
    try:
        found = understand.read_address(text or "")
    except Exception:
        found = None
    if found and (found.get("line1") or found.get("pincode")):
        return "[address]"
    return mask_text(text, parts, names=True)


def mask_address(d):
    """Mask the address fields of a write payload or a plan, keep the rest."""
    if not isinstance(d, dict):
        return d
    out = dict(d)
    for k in ("line1", "landmark"):
        if out.get(k):
            out[k] = mask_words(out[k])
    if out.get("pincode"):
        out["pincode"] = mask_pin(out["pincode"])
    if isinstance(out.get("note"), str):
        out["note"] = mask_text(out["note"])           # a rider note can carry a map link
    return out


def parts_from_messages(texts):
    """Every address part the customer ever sent, so our own read-backs of it are masked too, even when
    the plan has moved on (a return after an address, an address sent with a day)."""
    from app import understand
    found = []
    for text in texts:
        try:
            got = understand.read_address(text or "")
        except Exception:
            got = None
        if got:
            found += [got.get("line1"), got.get("landmark")]
    return found


def address_parts(*dicts):
    return [d.get(k) for d in dicts if isinstance(d, dict) for k in ("line1", "landmark")]
