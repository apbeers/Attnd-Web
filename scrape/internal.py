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


# Event-creator round 4: the model's remarks about its sources and the import in attendee text ("(text from the 2026
# registration page)", "per the children's page", "Events named in the sources include…", "Attnd will move it to the
# 2027 edition days"): seven events had them. The extraction prompt forbids them; this removes what still comes.
SOURCE_SENTENCE = re.compile(
    r"\b(?:Attnd (?:will|has|moved|shifted)|this import|(?:the|these) sources? (?:do(?:es)? not|don't|doesn't|say|"
    r"give|list|name|show|mention)|(?:not|isn't|aren't) (?:named|listed|given|stated|mentioned) in the sources|"
    r"the sources (?:are|were) (?:silent|unclear))\b", re.I)
SOURCE_PARENS = re.compile(
    r"\s*\((?:[^()]{0,40}?\b)?(?:(?:20\d\d|this|that|the) )?(?:[\w'’-]+ ){0,3}?(?:page|website|pdf|flyer|"
    r"sources?)(?: text)?\)", re.I)
SOURCE_PHRASES = (
    (re.compile(r"\b((?:named|listed|mentioned|given) )in the sources\b\s*", re.I), ""),
    (re.compile(r",?\s*\b(?:per|according to|as stated on) the (?:[\w'’-]+ ){0,3}?(?:page|website|site|sources?)"
                r"\b", re.I), ""),
    (re.compile(r"\bin the sources\b,?\s*", re.I), ""),
)


def scrub_source_talk(text):
    """The attendee text without talk about its sources: such sentences go, such parentheses and phrases are cut."""
    if not isinstance(text, str) or not text:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    kept = [s for s in sentences if not SOURCE_SENTENCE.search(s)]
    out = " ".join(kept) if len(kept) != len(sentences) else text
    out = SOURCE_PARENS.sub("", out)
    for pattern, new in SOURCE_PHRASES:
        out = pattern.sub(new, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out).strip()
    return out[:1].upper() + out[1:] if out else out


def _scrub(value):
    if isinstance(value, str):
        return scrub_source_talk(value)
    if isinstance(value, list):
        return [x for x in (_scrub(v) for v in value) if x not in ("", None)]
    if isinstance(value, dict):
        return {k: (v if k in ("url", "href", "image_url", "website") else _scrub(v)) for k, v in value.items()}
    return value


def strip_source_talk(data):
    """scrub_source_talk on every attendee text field of an extraction, in place. Returns how many fields changed."""
    changed = 0

    def clean(obj, key):
        nonlocal changed
        if obj.get(key) in (None, "", [], {}):
            return
        new = _scrub(obj[key])
        if new != obj[key]:
            changed += 1
            obj[key] = new
    for key in ("description", "context"):
        clean(data, key)
    for loc in data.get("locations") or []:
        for key in ("snippet", "description", "context"):
            clean(loc, key)
    for item in data.get("schedule") or []:
        for key in ("description", "context"):
            clean(item, key)
    return changed


def drop_dead_links(data, report, urls=()):
    """Links and place websites the import itself found dead or refusing (a 4xx in its fetch log, a host that
    blocked it) are not attendee links (round 4: West Main's 404 and Grapevine's 403s in Links). Returns how many
    were dropped."""
    from urllib.parse import urlparse

    def key(url):
        p = urlparse(str(url or "").strip())
        return (p.netloc.lower().removeprefix("www."), p.path.rstrip("/"))
    rows = (report or {}).get("fetch_log") or []
    dead = {key(r.get("url")) for r in rows if (r.get("status") or 0) >= 400}
    blocked = {h.removeprefix("www.") for h in ((report or {}).get("summary") or {}).get("blocked") or []}
    dead_hosts = set(blocked)
    for host in {key(u)[0] for u in urls or ()}:  # an asked-for site with no page used at all
        mine = [r for r in rows if key(r.get("url"))[0] == host and not r.get("note")]
        if mine and not any(r.get("used") for r in mine) and all((r.get("status") or 0) >= 400 for r in mine):
            dead_hosts.add(host)

    def bad(url):
        k = key(url)
        return bool(k[0]) and (k in dead or k[0] in dead_hosts)
    dropped = 0

    def links(ctx):
        nonlocal dropped
        if isinstance(ctx, dict) and isinstance(ctx.get("links"), list):
            keep = [link for link in ctx["links"] if not (isinstance(link, dict) and bad(link.get("url")))]
            dropped += len(ctx["links"]) - len(keep)
            ctx["links"] = keep
    links(data.get("context"))
    for loc in data.get("locations") or []:
        links(loc.get("context"))
        if loc.get("website") and bad(loc["website"]):
            loc["website"] = None
            dropped += 1
    for item in data.get("schedule") or []:
        links(item.get("context"))
    return dropped
