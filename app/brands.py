"""Per-brand settings: tone, which actions the agent may offer, which languages.

Defaults (no row for the brand): friendly tone, all four actions, all four
languages. Edited in the console.
"""
import json

from app import config

ACTIONS = ["reattempt", "address", "prepaid", "rto"]
LANGUAGES = ["en", "hinglish", "hi", "ta"]
TONES = ["friendly", "formal"]
DEFAULT = {"tone": "friendly", "actions": ACTIONS, "languages": LANGUAGES}


WAIT_RANGE = (15, 720)      # minutes before the one reminder: 15 minutes to 12 hours


def get(store, name):
    """A brand's settings. remind_after_min is today's server value unless the brand set its own."""
    rows = store.rows("SELECT * FROM brands WHERE name=?", (name or "",))
    if not rows:
        return {"name": name, **DEFAULT, "remind_after_min": config.REMIND_AFTER_MIN}
    r = rows[0]
    return {"name": name, "tone": r["tone"], "actions": json.loads(r["actions"]),
            "languages": json.loads(r["languages"]),
            "remind_after_min": r["remind_after_min"] or config.REMIND_AFTER_MIN}


def all_brands(store):
    names = {r["brand"] for r in store.rows("SELECT DISTINCT brand FROM ndrs WHERE brand IS NOT NULL")}
    names |= {r["name"] for r in store.rows("SELECT name FROM brands")}
    return [get(store, n) for n in sorted(names)]


def save(store, name, tone, actions, languages, remind_after_min=None):
    """Check the values, then save. Returns an error message or None."""
    if remind_after_min is not None and not WAIT_RANGE[0] <= remind_after_min <= WAIT_RANGE[1]:
        return f"the reminder wait must be {WAIT_RANGE[0]} to {WAIT_RANGE[1]} minutes"
    if tone not in TONES:
        return "tone must be friendly or formal"
    if not actions or any(a not in ACTIONS for a in actions):
        return f"actions must be some of {ACTIONS}"
    if not languages or any(lang not in LANGUAGES for lang in languages):
        return f"languages must be some of {LANGUAGES}"
    if "reattempt" not in actions:
        return "re-attempt must stay allowed: it is the main way to save a delivery"
    store.run("INSERT INTO brands(name, tone, actions, languages, remind_after_min) VALUES(?,?,?,?,?)"
              " ON CONFLICT(name) DO UPDATE SET tone=excluded.tone, actions=excluded.actions,"
              " languages=excluded.languages, remind_after_min=excluded.remind_after_min",
              (name, tone, json.dumps(actions), json.dumps(languages), remind_after_min))
    return None


def language_for(brand, lang):
    """The customer's language if the brand allows it, else English, else the brand's first."""
    if lang in brand["languages"]:
        return lang
    return "en" if "en" in brand["languages"] else brand["languages"][0]


FORMAL = {
    "en": [("Hi {name}", "Dear {name}"), ("Thanks", "Thank you"), ("Sorry", "We apologise")],
    "hinglish": [("Namaste {name}", "Namaste {name} ji")],
    "hi": [("नमस्ते {name}", "आदरणीय {name} जी")],
    "ta": [("வணக்கம் {name}", "மதிப்பிற்குரிய {name}")],
}


def tone(text_template, brand, lang):
    """Formal brands get a more formal greeting. Only the wording changes,
    never what we promise or ask."""
    if brand["tone"] != "formal":
        return text_template
    for plain, formal in FORMAL.get(lang, []):
        text_template = text_template.replace(plain, formal)
    return text_template
