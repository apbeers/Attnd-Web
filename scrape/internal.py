"""
Keeping Attnd's internal text out of what attendees read (event-creator round 2, Dec 4, 2026).

A prospect's staff notes and sales reasons ("Staff notes: Mark at Create Texas wants a call after the holidays") were
sent to the import as content on the prospect-details path and came back in the event's description and FAQ. They
are no longer sent (prospects.testing.facts), and this guard is the second line: after the extraction, any sentence
in an attendee-facing field (the event's name, description and context; places' and items' text) that names Attnd's
records or staff notes, or repeats a run of words from the internal text (`hints['internal']`), is removed, and a
schedule item made from it is dropped. Pure: no database, no network.
"""

import re

MARKERS = re.compile(r"(staff notes?|sales notes?|internal notes?|attnd(['’]s)? records?|attnd staff|"
                     r"according to (the )?(notes|records)|the prospect\b|prospect['’]s|pitch(ed|ing)? (it|them|this)|"
                     r"wants a call|follow[- ]up call)", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
RUN = 5  # this many words in a row from the internal text is a copy of it


def _words(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _runs(internal):
    """Every RUN-word sequence of the internal text."""
    out = set()
    for text in internal or ():
        words = _words(text)
        out.update(tuple(words[i:i + RUN]) for i in range(len(words) - RUN + 1))
    return out


def leaks(sentence, runs):
    """The sentence names internal records or repeats internal text."""
    if MARKERS.search(sentence or ""):
        return True
    words = _words(sentence)
    return any(tuple(words[i:i + RUN]) in runs for i in range(len(words) - RUN + 1))


def clean_text(text, runs):
    """The text without its leaking sentences ('' when nothing is left)."""
    if not isinstance(text, str) or not text:
        return text
    parts = [p for p in SENTENCE.split(text) if p is not None]
    kept = [p for p in parts if p.strip() and not leaks(p, runs)]
    if len(kept) == len([p for p in parts if p.strip()]):
        return text
    return " ".join(p.strip() for p in kept).strip()


def _clean_value(value, runs, removed):
    if isinstance(value, str):
        cleaned = clean_text(value, runs)
        if cleaned != value:
            removed.append(value[:120])
        return cleaned
    if isinstance(value, list):
        out = [_clean_value(v, runs, removed) for v in value]
        return [v for v in out if v not in ("", None, {})]
    if isinstance(value, dict):
        out = {k: _clean_value(v, runs, removed) for k, v in value.items()}
        # An FAQ entry or note whose answer went is dropped whole.
        if ("a" in value and not out.get("a")) or ("text" in value and not out.get("text")):
            return {}
        return out
    return value


def strip_internal(data, internal=()):
    """Remove internal text from the extraction's attendee fields in place. Returns what was removed (for the job's
    note and the log), [] when nothing was."""
    runs = _runs([t for t in internal or () if isinstance(t, str)])
    removed = []
    for key in ("description",):
        data[key] = _clean_value(data.get(key) or "", runs, removed)
    if isinstance(data.get("context"), dict):
        data["context"] = _clean_value(data["context"], runs, removed)
    if leaks(data.get("name") or "", runs):
        removed.append(str(data.get("name"))[:120])
        data["name"] = re.sub(MARKERS, "", data["name"]).strip(" -:") or data["name"]
    for loc in data.get("locations") or []:
        for key in ("description", "snippet"):
            if loc.get(key):
                loc[key] = _clean_value(loc[key], runs, removed)
        if isinstance(loc.get("context"), dict):
            loc["context"] = _clean_value(loc["context"], runs, removed)
    items = []
    for item in data.get("schedule") or []:
        if leaks(item.get("name") or "", runs):
            removed.append(str(item.get("name"))[:120])
            continue  # an item made from internal text
        if item.get("description"):
            item["description"] = _clean_value(item["description"], runs, removed)
        if isinstance(item.get("context"), dict):
            item["context"] = _clean_value(item["context"], runs, removed)
        items.append(item)
    data["schedule"] = items
    return removed
