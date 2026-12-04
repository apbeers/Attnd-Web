"""
Event scraping service.

Reads the sources (scrape.crawler: the event's website through the SSRF-guarded AttndBot fetcher, feeds, PDFs and
schedule images), then sends the combined text to Claude (Haiku, structured output) to extract a structured Event +
Locations payload, and pins the event and its places on the map (attnd/google.py). No browser required.
"""

import json
import logging
import re
import textwrap
from datetime import datetime


logger = logging.getLogger(__name__)


class NoContent(ValueError):
    """The sources gave no text at all (a site that blocks readers, needs a sign-in or is down, an empty page): an
    expected outcome the job explains, not a bug (scrape.jobs: `task.ingest.no_content`, no error group). `fetch` is
    the crawl's report (every page asked for and its status), kept on the job."""

    def __init__(self, message, fetch=None):
        super().__init__(message)
        self.fetch = fetch or {}


# ---------------------------------------------------------------------------
# JSON schema for Claude's structured output (attnd/claude.structured)
# ---------------------------------------------------------------------------

def _nullable(t, description):
    return {"type": [t, "null"], "description": description}


def _text(description):
    return {"type": "string", "description": description + "; empty string if the sources don't say"}


def _rows(item, description):
    return {"type": "array", "items": item, "description": description + "; empty list if none"}


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


# API-018: details an attendee's on-device assistant answers questions from, offline (events.context).
_LINK = _object({"title": {"type": "string", "description": "Short link title"},
                 "url": {"type": "string", "description": "Absolute https URL that appears in the sources"}})

_EVENT_CONTEXT = _object({
    "about": _text("Long attendee-facing description of the event beyond `description` (max 4000 chars)"),
    "faq": _rows(_object({"q": {"type": "string"}, "a": {"type": "string"}}),
                 "Questions attendees ask, answered from the sources (max 40): parking, shuttles, bag policy, re-entry, "
                 "rules, weather, tickets at the door, pets, smoking, strollers, cash/cards"),
    "amenities": _rows(_object({
        "kind": {"type": "string", "enum": ["restrooms", "water", "atm", "first_aid", "charging", "lockers", "info",
                                            "accessible_entrance", "food", "merch", "parking", "shuttle", "other"]},
        "name": {"type": "string", "description": "e.g. Restrooms by the north gate"},
        "location_name": _nullable("string", "Exact name of the location in locations[] where it is, if any"),
        "note": {"type": "string", "description": "Short note (hours, cost); may be empty"},
    }), "Amenities on site (max 60)"),
    "accessibility": _text("Accessibility: step-free routes, seating, viewing areas, interpreters, sensory (max 1500)"),
    "policies": _text("Policies: bags, re-entry, age limits, prohibited items (max 1500)"),
    "getting_there": _text("Getting there: parking, transit, rideshare, shuttles, bikes (max 1500)"),
    "weather_plan": _text("Rain / heat plan (max 600)"),
    "links": _rows(_LINK, "Useful attendee links from the sources: tickets, map, FAQ (max 10)"),
})

_LOCATION_CONTEXT = _object({
    "about": _text("Vendor / venue story beyond the description (max 2000)"),
    "menu": _rows(_object({"name": {"type": "string"},
                           "price": {"type": "string", "description": "As written, e.g. $8; may be empty"},
                           "note": {"type": "string", "description": "e.g. vegetarian, gluten-free; may be empty"}}),
                  "Menu or products with prices (max 40)"),
    "hours": _text("Opening hours (max 300)"),
    "accessibility": _text("Accessibility of this place (max 300)"),
    "age_limit": _text("Age limit such as 21+ (max 300)"),
    "links": _rows(_LINK, "Links for this place (max 5)"),
})

_ITEM_CONTEXT = _object({
    "about": _text("More about this session / performance beyond the description (max 2000)"),
    "performers": _rows(_object({
        "name": {"type": "string"},
        "bio": {"type": "string", "description": "Short bio from the sources (max 600); may be empty"},
        "genres": {"type": "array", "items": {"type": "string"}, "description": "Up to 5 lower-case genres/styles"},
    }), "Performers, speakers or hosts (max 10)"),
    "age_limit": _text("Age limit (max 300)"),
    "price": _text("Price if separate from entry, as written (max 300)"),
    "accessibility": _text("Accessibility notes (max 300)"),
    "links": _rows(_LINK, "Links for this item (max 5)"),
})

_LOCATION = {
    "type": "object",
    "properties": {
        "existing_id": _nullable("integer", "id of the matching CURRENT location when refreshing; null if new"),
        "name": {"type": "string", "description": "Location name (max 256 chars)"},
        "snippet": {"type": "string", "description": "One-sentence summary (max 200 chars)"},
        "description": {"type": "string", "description": "Longer description (max 1024 chars)"},
        "category": _nullable("string", "Short category such as Stage, Food, Vendor, Venue, Exhibit, Restroom, Parking, Info"),
        "website": _nullable("string", "URL if available"),
        "image_url": _nullable("string", "Absolute URL of an image of this location found in the sources"),
        "address": {"type": "string", "description": "Street address or empty string (max 512 chars)"},
        "latitude": _nullable("number", "Decimal latitude only if stated in the sources"),
        "longitude": _nullable("number", "Decimal longitude only if stated in the sources"),
        "tags": {"type": "array", "items": {"type": "string"},
                 "description": "2-6 short lower-case tags from tag_vocabulary: what it offers / its genre / "
                                "audience, e.g. food, bbq, drinks, live music, kid-friendly, free, accessible"},
        "context": _LOCATION_CONTEXT,
    },
    "required": ["existing_id", "name", "snippet", "description", "category", "website",
                 "image_url", "address", "latitude", "longitude", "tags", "context"],
    "additionalProperties": False,
}

_ITEM = {
    "type": "object",
    "properties": {
        "existing_id": _nullable("integer", "id of the matching CURRENT schedule item when refreshing; null if new"),
        "name": {"type": "string", "description": "Activity / session / performance name (max 256 chars)"},
        "description": {"type": "string", "description": "Description (max 1024 chars), may be empty"},
        "start_time": _nullable("string", "Local wall-clock time, ISO 8601 without offset, e.g. 2026-07-04T18:00:00; "
                                          "null when the sources give the day but no time"),
        "end_time": _nullable("string", "Local wall-clock end time, ISO 8601 without offset"),
        "day": _nullable("string", "YYYY-MM-DD: the item's day when the sources give a day but no time "
                                   "(start_time null); null otherwise"),
        "location_name": _nullable("string", "Exact name of the location (from locations[]) where it happens"),
        "tags": {"type": "array", "items": {"type": "string"},
                 "description": "2-6 short lower-case tags from tag_vocabulary: genre / category / audience, "
                                "e.g. live music, country, workshop, kid-friendly, free, food"},
        "context": _ITEM_CONTEXT,
    },
    "required": ["existing_id", "name", "description", "start_time", "end_time", "day", "location_name", "tags",
                 "context"],
    "additionalProperties": False,
}

_REMOVAL = {
    "type": "object",
    "properties": {
        "id": {"type": "integer"},
        "reason": {"type": "string", "description": "Evidence from the sources (e.g. 'listed as cancelled')"},
    },
    "required": ["id", "reason"],
    "additionalProperties": False,
}

_DAILY_HOURS = _object({
    "date": {"type": "string", "description": "YYYY-MM-DD"},
    "opens": {"type": "string", "description": "HH:MM (24 h) or empty"},
    "closes": {"type": "string", "description": "HH:MM (24 h) or empty; past midnight still the same day's closing"},
    "note": {"type": "string", "description": "e.g. 'Children's Area closes 19:30'; may be empty"},
})

_EDITION = _object({
    "year_shown": _nullable("integer", "Year of the edition whose dates, schedule and lineup the sources show"),
    "next_start_date": {"type": "string", "description": "YYYY-MM-DD first day of the NEXT edition when the sources "
                                                        "announce it (a header, 'save the date'); empty if not"},
    "next_end_date": {"type": "string", "description": "YYYY-MM-DD last day of the next edition; empty if not given"},
    "next_status": {"type": "string", "enum": ["announced", "paused", "cancelled", "unknown"],
                    "description": "What the sources say about the next edition"},
    "evidence": {"type": "string", "description": "Short quote from the sources for the next edition (max 200)"},
})

EVENT_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "Full event name (max 256 chars)"},
        "description": {"type": "string", "description": "Event description for attendees (max 2048 chars)"},
        "address": {"type": "string", "description": "Where attendees go: the venue, park or street area with its "
                                                    "street address, city and state (max 512 chars). Never the "
                                                    "organizer's office, a mailing address or a visitors bureau"},
        "latitude": _nullable("number", "Decimal latitude only if stated in the sources"),
        "longitude": _nullable("number", "Decimal longitude only if stated in the sources"),
        "timezone": _nullable("string", "IANA time zone of the event location, e.g. America/Chicago"),
        "start_time": _nullable("string", "Local wall-clock start, ISO 8601 without offset"),
        "end_time": _nullable("string", "Local wall-clock end (the last day's closing), ISO 8601 without offset"),
        "daily_hours": _rows(_DAILY_HOURS, "Opening hours per day of the edition shown, when the sources give them"),
        "edition": _EDITION,
        "context": _EVENT_CONTEXT,
        "locations": {"type": "array", "items": _LOCATION,
                      "description": "Venues, stages, booths, vendors and points of interest within the event"},
        "schedule": {"type": "array", "items": _ITEM,
                     "description": "Every scheduled activity, session or performance"},
        "removed_location_ids": {"type": "array", "items": _REMOVAL,
                                 "description": "CURRENT locations the sources say are gone or cancelled"},
        "removed_item_ids": {"type": "array", "items": _REMOVAL,
                             "description": "CURRENT schedule items the sources say are gone or cancelled"},
        "notes": {"type": "string", "description": "Short notes for the organizer about anything ambiguous; empty if none"},
        "tag_vocabulary": {"type": "array", "items": {"type": "string"},
                           "description": "The event's small controlled tag vocabulary (about 8-30 lower-case tags). "
                                          "Every tag on a location or schedule item comes from this list"},
    },
    "required": ["name", "description", "address", "latitude", "longitude", "timezone", "start_time",
                 "end_time", "daily_hours", "edition", "context", "locations", "schedule", "removed_location_ids",
                 "removed_item_ids", "notes", "tag_vocabulary"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = textwrap.dedent("""
    You turn event websites, flyers and notes into structured data for Attnd, an app attendees
    use at live events (festivals, fairs, conferences, markets, art walks, sports days).

    Extract:
    - The event itself: name, a helpful attendee-facing description, address, time zone, start and end,
      its daily opening hours, and which edition the sources show (and what they say about the next one).
    - Locations: EVERY place an attendee goes to is a location, not FAQ text: stages, venues, galleries,
      rooms, booths, vendors, food courts, exhibits, gates and entrances, ticket booths, info booths, first
      aid, restrooms, parking lots and garages, shuttle and transit stops, rideshare zones, start and finish
      lines. Include places named only in a schedule item, an FAQ, a parking or getting-there page or a map.
      Give each a category, a one-sentence snippet, a description and its own street address or cross
      streets when the sources give them (with the city). One place has one name: when two names in the
      sources are the same place (a stage page's "Jazz Stage" is the PDF's "Main Stage"), output it once.
    - Schedule: every activity with a day, linked to a location by its exact name when known.

    Rules:
    - Use only facts from the sources. Never invent times, addresses, coordinates or URLs.
    - Times are local wall-clock times at the event, ISO 8601 without a UTC offset. Use null when unknown.
      Never use today's date as an event date.
    - Dates: a printed range ("March 10-14, 2027", "Apr 29 - May 2") sets start_time on the first day and
      end_time on the last day. With daily opening hours, list them in daily_hours, start at the first day's
      opening and end at the last day's closing; use 00:00 only when no hour is given at all.
    - Edition: set edition.year_shown to the year of the edition the dates, schedule and lineup describe.
      When the sources announce the NEXT edition's dates, put them in next_start_date / next_end_date with
      next_status "announced" and a short quote; "paused" or "cancelled" when they say so.
    - A schedule item with a day but no time (a race on Sunday, a pre-party on Friday) is still an item:
      start_time null, day set. Keep a past edition's schedule as the sources show it (its own dates).
    - The event address is where attendees go. Never use the organizer's office, a mailing or P.O. box
      address, a visitors bureau or tourism office as the venue; when the sources name no venue, give the
      street area or the city.
    - Coordinates: null unless explicitly given in the sources.
    - Image URLs must be absolute and appear in the sources.
    - Keep within the stated max lengths. Write in the language of the sources.
    - Put anything ambiguous or conflicting in notes, briefly.
""").strip()

TAG_RULES = textwrap.dedent("""
    Tags (attendees filter and search by them):
    - First choose a small controlled vocabulary for the whole event (tag_vocabulary): lower-case, 1-3 words,
      singular unless the plural is the usual name ("live music", "country", "bbq", "tacos", "kid-friendly",
      "free", "food", "drinks", "workshop", "21+", "accessible").
    - Give every location and schedule item 2-6 tags from that vocabulary: genre, category, audience, cost.
      The same concept always gets the same tag. Tags may be inferred from names and descriptions (a
      "Brisket 101" demo is "bbq"), but never claim facts the sources contradict (only "free" when it is).
    - Don't repeat the event's name, a location's own name or its category word for word as a tag unless it
      helps filtering (a "Food" category location can still be tagged "food").
""").strip()

CONTEXT_RULES = textwrap.dedent("""
    Context (an assistant on attendees' phones answers questions from it offline):
    - Fill `context` on the event, each location and each schedule item with what the sources say beyond the
      description: the event's FAQ (parking, shuttles, bags, re-entry, rules, weather, tickets at the door, pets,
      smoking), amenities (restrooms, water, ATMs, first aid, charging, lockers, info, accessible entrances),
      accessibility, policies, getting there, rain/heat plan; menus and prices of food and drink places, opening
      hours, age limits; performers' and speakers' short bios and genres.
    - Only facts from the sources, written for attendees, concise. Don't repeat the description. Never include
      private details (organizer contacts not published for attendees, staff notes, internal prices).
    - Empty strings and empty lists when the sources say nothing. Links: absolute https URLs from the sources.
""").strip()

SYSTEM_PROMPT += "\n\n" + TAG_RULES + "\n\n" + CONTEXT_RULES

REFRESH_RULES = textwrap.dedent("""
    You are REFRESHING an event that already exists. CURRENT DATA (JSON) is provided below.
    - For every location / schedule item you output that corresponds to a CURRENT one, set existing_id
      to its id, even if its name changed slightly. Use null only for genuinely new things.
    - Output each location and schedule item as the sources describe it now (complete fields, not a diff).
    - You may omit CURRENT items the sources do not mention; omission means "no change", NOT removal.
    - Only list ids in removed_location_ids / removed_item_ids when the sources clearly show the thing was
      cancelled or removed. Give the evidence as the reason.
    - Reuse CURRENT DATA's tag_vocabulary and each thing's current tags unless the sources say otherwise;
      add a new tag only for a concept the vocabulary lacks.
    - Context: start from CURRENT DATA's context and change only what the sources change. Keep its wording when
      the sources still say the same. Leave a context field empty when these sources don't cover it (empty means
      "no change", never "remove").
""").strip()

def _page_text(html: str) -> str:
    """Visible text of a page on one line, JSON-LD kept (structured event data): the website watcher's fingerprint
    (scrape/watch.py) and prospect discovery (prospects/discover.py)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    jsonld_blocks = [tag.get_text() for tag in soup.find_all("script", type="application/ld+json")]
    for tag in soup(["script", "style", "noscript", "meta", "head"]):
        tag.decompose()
    visible = " ".join(soup.get_text(separator=" ").split())
    if jsonld_blocks:
        return visible + "\n\n[JSON-LD structured data]\n" + "\n".join(jsonld_blocks)
    return visible


MAX_CONTENT_CHARS = 200_000


def _extract(content: str, current: dict | None = None, attachments: list | None = None,
             instructions: str = "") -> dict:
    """
    Send source text (+ optional image/PDF attachments) to Claude and return the parsed dict.

    current      existing event data (for refreshes) — enables existing_id matching
    attachments  list of {"name", "mime", "data": bytes}
    Raises ValueError if the response cannot be used.
    """
    if len(content) > MAX_CONTENT_CHARS:
        logger.warning("Content truncated: %d → %d chars", len(content), MAX_CONTENT_CHARS)
    trimmed = content[:MAX_CONTENT_CHARS]

    system = SYSTEM_PROMPT
    if current is not None:
        system += "\n\n" + REFRESH_RULES

    parts = []
    if current is not None:
        parts.append({"type": "text", "text": "CURRENT DATA:\n" + json.dumps(current, ensure_ascii=False)})
    if instructions:
        parts.append({"type": "text", "text": "Organizer instructions:\n" + instructions[:4000]})
    if trimmed.strip():
        parts.append({"type": "text", "text": "SOURCES:\n\n" + trimmed})
    from attnd import claude
    for att in attachments or []:
        mime = att.get("mime") or "application/octet-stream"
        if mime.startswith("image/") and mime in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            parts.append(claude.image_block(att["data"], mime))
        elif mime == "application/pdf":
            parts.append(claude.document_block(att["data"], mime, att.get("name") or "flyer.pdf"))
    if not parts:
        raise ValueError("Nothing to read — add a URL, a file or some text.")

    model = claude.fast_model()
    logger.info("Sending %d chars + %d attachments to Claude (%s)", len(trimmed), len(attachments or []), model)
    try:
        data, cost = claude.structured(system=system, content=parts, schema=EVENT_SCHEMA, model=model,
                                       effort="medium", max_tokens=48000, timeout=600.0)
    except claude.ClaudeError as exc:
        raise ValueError(f"The AI couldn't read those sources ({exc}). Please try again.") from exc
    logger.info("Extraction cost $%s", cost)
    if not isinstance(data, dict) or not data.get("name"):
        raise ValueError("The AI could not find an event in those sources.")
    data = _normalize(data)
    from scrape.tags import canonicalize_extraction
    canonicalize_extraction(data, seed=(current or {}).get("tag_vocabulary") or [])
    logger.info("Extracted event %r: %d locations, %d schedule items",
                data.get("name"), len(data["locations"]), len(data["schedule"]))
    return data


def _normalize(data: dict) -> dict:
    """Fill defaults so downstream code can rely on every key. Accepts the legacy nested shape too."""
    data.setdefault("description", "")
    data.setdefault("address", "")
    for key in ("latitude", "longitude", "timezone", "start_time", "end_time"):
        data.setdefault(key, None)
    for key in ("locations", "schedule", "removed_location_ids", "removed_item_ids"):
        if not isinstance(data.get(key), list):
            data[key] = []
    data.setdefault("notes", "")
    if not isinstance(data.get("context"), dict):
        data["context"] = {}
    if not isinstance(data.get("tag_vocabulary"), list):
        data["tag_vocabulary"] = []
    data["daily_hours"] = [h for h in data.get("daily_hours") or [] if isinstance(h, dict) and h.get("date")]
    if not isinstance(data.get("edition"), dict):
        data["edition"] = {}
    # Treat (0, 0) as unknown
    if not data["latitude"] and not data["longitude"]:
        data["latitude"] = data["longitude"] = None
    for loc in data["locations"]:
        for key, default in (("existing_id", None), ("snippet", ""), ("description", ""),
                             ("category", None), ("website", None), ("image_url", None),
                             ("address", ""), ("latitude", None), ("longitude", None), ("tags", [])):
            loc.setdefault(key, default)
        if not isinstance(loc["tags"], list):
            loc["tags"] = []
        if not isinstance(loc.get("context"), dict):
            loc["context"] = {}
        if not loc["latitude"] and not loc["longitude"]:
            loc["latitude"] = loc["longitude"] = None
        # Legacy shape: items nested under locations
        for item in loc.pop("scheduled_items", []) or []:
            item.setdefault("location_name", loc.get("name"))
            data["schedule"].append(item)
    for item in data["schedule"]:
        for key, default in (("existing_id", None), ("description", ""), ("start_time", None),
                             ("end_time", None), ("day", None), ("location_name", None), ("tags", [])):
            item.setdefault(key, default)
        if item["start_time"] == "":
            item["start_time"] = None
        if not isinstance(item["tags"], list):
            item["tags"] = []
        if not isinstance(item.get("context"), dict):
            item["context"] = {}
    _hours_faq(data)
    return data


def _hours_faq(data: dict) -> None:
    """Daily opening hours the sources give become an FAQ answer too (the assistant answers "when does it open?"),
    unless the FAQ already has one."""
    rows = []
    for h in data.get("daily_hours") or []:
        try:
            day = datetime.strptime(str(h.get("date"))[:10], "%Y-%m-%d")
        except ValueError:  # Not logged: a malformed day from the model is skipped
            continue
        span = " to ".join(filter(None, [str(h.get("opens") or "").strip(), str(h.get("closes") or "").strip()]))
        if span:
            note = str(h.get("note") or "").strip()
            rows.append(f"{day:%A, %B} {day.day}: {span}" + (f" ({note})" if note else ""))
    if not rows:
        return
    ctx = data.setdefault("context", {})
    faq = ctx.get("faq") if isinstance(ctx.get("faq"), list) else []
    if any("hour" in str(q.get("q", "")).lower() or "open" in str(q.get("q", "")).lower()
           for q in faq if isinstance(q, dict)):
        return
    ctx["faq"] = [{"q": "What are the opening hours?", "a": "; ".join(rows)[:1000]}] + faq


def gather_sources(urls: list[str], crawl: bool = True, on_page=None, colors=None, extras=None, fetch=None,
                   report: dict | None = None, name: str = "", city: str = "", fallbacks=None) -> str:
    """Read the URLs (scrape.crawler: one shared budget, sitemap and detail pages, feeds, boilerplate dropped, most
    useful pages first). With crawl=False only the pages themselves (the website watcher re-reads just the pages that
    changed). `on_page(url)` is called for every page read (the task tray's step); `extras` (a list) receives the PDFs
    and schedule images found, for the model to read as documents / images; `report` (a dict) receives the fetch log
    (`fetch_log`: every page asked for, with its status, time, bytes and whether it was used), its `summary` and the
    event's own site when one was `followed` from a listing page. `name` / `city` / `fallbacks`: the event's name and
    city (to recognise its own site) and other URLs to try when the given ones give nothing."""
    from scrape.crawler import Crawl
    if not urls:
        return ""
    run = Crawl(fetch=fetch, on_page=on_page, colors=colors, name=name, city=city,
                fallbacks=fallbacks).run(list(dict.fromkeys(urls)), crawl=crawl)
    if extras is not None:
        extras.extend(run.attachments)
    if report is not None:
        report.update(fetch_log=run.log, summary=run.summary(), followed=run.followed,
                      fell_back=run.tried_fallbacks)
    return run.text()


def fetch_note(report: dict) -> str:
    """'2 refused (HTTP 403 ×2), 1 failed' for the job's step and the no-content message ('' when nothing went
    wrong)."""
    summary = (report or {}).get("summary") or {}
    parts = []
    refused = summary.get("refused") or {}
    if refused:
        n = sum(refused.values())
        parts.append(f"{n} refused (" + ", ".join(f"HTTP {k}" + (f" ×{v}" if v > 1 else "")
                                               for k, v in sorted(refused.items(), key=lambda kv: str(kv[0])))
                     + ")")
    if summary.get("errors"):
        parts.append(f"{summary['errors']} failed (no answer, TLS or DNS)")
    if summary.get("robots"):
        parts.append(f"{summary['robots']} skipped for robots.txt")
    if summary.get("skipped"):
        parts.append(f"{summary['skipped']} with nothing to read")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Google Places enrichment (event-creator round 1, Dec 4, 2026)
# ---------------------------------------------------------------------------
# Every query carries the event's city and state; a place pin counts only near the event (PLACE_KM); a far or failed
# address lookup retries a Places search near the event; the event pin falls back to the city, and moves to its
# places when they agree and it doesn't.

PLACE_KM = 3.0         # a place pin farther than this from the event pin is someone else's place
SEARCH_RADIUS_M = 5000  # the Places search bias around the event pin
STACKED_KM = 0.025      # a "match" on the event's own pin is the event's own listing, not the place
CITY_KM = 40.0          # the first pass: anything in the event's city area is a candidate
OFFICE = re.compile(r"(\b(suite|ste\.?|unit|p\.?\s*o\.?\s*box|office|floor|visitors? bureau|cvb|"
                    r"chamber of commerce|convention (and|&) visitors)\b|#\s*\d)", re.I)



def _geocode(query: str, api_key: str = "") -> tuple[float, float, str, None] | None:
    """
    Geocode a free-text address or place name (attnd/google.py: cached, counted, quota-safe).
    Returns (lat, lng, formatted_address, None) or None. The trailing None keeps the shape of _places_text_search.
    """
    from attnd import google
    found = google.geocode(query)
    if not found:
        logger.info("Geocode found nothing for %r", query[:80])
        return None
    return found["lat"], found["lng"], found.get("address", ""), None


def _places_text_search(
    query: str,
    api_key: str = "",
    bias_lat: float | None = None,
    bias_lng: float | None = None,
    radius: int = 50_000,
) -> tuple[float, float, str, str | None] | None:
    """
    Places Text Search for one place (attnd/google.py: cached, counted, quota-safe), biased around a point.
    Returns (lat, lng, formatted_address, None) or None. (No Google photos: their terms forbid storing them; place
    images come from events/place_images.py.)
    """
    from attnd import google
    near = (bias_lat, bias_lng) if bias_lat and bias_lng else None
    found = google.text_search(query, near=near, radius=radius, limit=1)
    if not found:
        return None
    return found[0]["lat"], found[0]["lng"], found[0].get("address", ""), None


def _km(lat1, lng1, lat2, lng2):
    from math import asin, cos, radians, sin, sqrt
    lat1, lng1, lat2, lng2 = map(radians, (float(lat1), float(lng1), float(lat2), float(lng2)))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def _far(lat, lng, ref_lat, ref_lng, limit_km=PLACE_KM):
    """A 'match' this far from the event is almost certainly a different place with the same name."""
    return _km(lat, lng, ref_lat, ref_lng) > limit_km


def area_of(address: str) -> str:
    """'Fort Worth, TX' from a formatted address ('3401 W Lancaster Ave, Fort Worth, TX 76107, USA'), else ''."""
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    if parts and parts[-1].upper() in ("USA", "US", "UNITED STATES"):
        parts = parts[:-1]
    for i in range(len(parts) - 1, 0, -1):
        m = re.match(r"^([A-Z]{2})(\s+\d{5}(-\d{4})?)?$", parts[i])
        if m:
            return f"{parts[i - 1]}, {m.group(1)}"
    return ""


def with_area(text: str, area: str) -> str:
    """The text with the event's city and state, unless it names the city already."""
    text = " ".join((text or "").split())
    city = (area or "").split(",")[0].strip().lower()
    if not area or (city and city in text.lower()):
        return text
    return f"{text}, {area}" if text else area


def looks_like_office(address: str) -> bool:
    """A suite, unit, P.O. box, office or visitors bureau: where an organizer works, not where attendees go."""
    return bool(OFFICE.search(address or ""))


def _median(values):
    values = sorted(values)
    n = len(values)
    return values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2


def _event_pin(data: dict, api_key: str, area: str, venue: str, notes: list) -> tuple:
    """(lat, lng, how, resolved address): the venue's address with the city, else the venue or event name searched in the city, else
    the city itself."""
    address = data.get("address", "") or ""
    if looks_like_office(address):
        notes.append(f"The address “{address[:80]}” looks like an office, not the venue: it isn't used as the "
                     "event's place.")
        logger.info("Event address looks like an office: %r", address[:80])
        data["address"] = address = ""
    tries = []
    if address:
        tries.append(("geocode", with_area(address, area)))
    if venue and venue.lower() not in address.lower():
        tries.append(("geocode", with_area(venue, area)))
    if not address and data.get("name") and area:
        tries.append(("places", with_area(data["name"], area)))
    if area:
        tries.append(("city", area))
    for how, query in tries:
        found = _geocode(query, api_key) if how != "places" else _places_text_search(query, api_key)
        if not found:
            continue
        lat, lng, resolved, _ = found
        if how == "places" and looks_like_office(resolved):
            continue  # the event's own listing at its office
        if how == "city" and not data.get("address"):
            data["address"] = area
            notes.append("No venue address in the sources: the event's pin is the city's.")
        elif not data.get("address") and not looks_like_office(resolved):
            data["address"] = resolved or query
        logger.info("Event geocoded (%s): %.5f, %.5f", how, lat, lng)
        return lat, lng, how, resolved
    logger.warning("Could not geocode event %r", (address or data.get("name") or "")[:80])
    return None, None, "", ""


def _enrich_with_places(data: dict, api_key: str, area: str = "", venue: str = "") -> dict:
    """
    Pins for the event and its places from Google (Geocoding / Places Text Search through attnd/google.py), only for
    those the sources gave none. `area` ('Fort Worth, TX') goes with every query; `venue` (Attnd's records) is tried
    after the address. Notes for the organizer go to data["geo_notes"].
    """
    notes = data.setdefault("geo_notes", [])
    event_lat, event_lng = data.get("latitude"), data.get("longitude")
    stated = event_lat is not None and event_lng is not None
    how, resolved = ("sources" if stated else ""), ""
    if not stated:
        event_lat, event_lng, how, resolved = _event_pin(data, api_key, area, venue, notes)
        if event_lat is not None:
            data["latitude"], data["longitude"] = event_lat, event_lng
    area = area or area_of(resolved) or area_of(data.get("address", ""))

    # ---- Places: candidates anywhere in the city area first ----
    candidates = []  # (loc, lat, lng, address, source)
    for loc in data.get("locations", []):
        if loc.get("existing_id") and not loc.get("_needs_geocode"):
            continue  # matched to an existing location; keep its stored pin
        if loc.get("latitude") is not None and loc.get("longitude") is not None:
            continue
        found = _place_pin(loc, data, api_key, area, event_lat, event_lng)
        if found:
            candidates.append((loc, *found))
        else:
            # Unknown pins stay null; the apps fall back to the event's pin rather than 0,0
            logger.warning("  Could not geocode location %r", loc.get("name", ""))

    # ---- The event pin against its places: GrapeFest's event pin was 4.6 km off its own Main Street ----
    if event_lat is not None and how != "sources" and len(candidates) >= 2:
        mid = (_median([c[1] for c in candidates]), _median([c[2] for c in candidates]))
        agree = sum(1 for c in candidates if _km(c[1], c[2], *mid) <= PLACE_KM / 2)
        if _km(event_lat, event_lng, *mid) > PLACE_KM and agree * 2 > len(candidates):
            notes.append(f"The event's pin was {_km(event_lat, event_lng, *mid):.1f} km from its places: it is now "
                         "where its places are.")
            event_lat, event_lng = mid
            data["latitude"], data["longitude"] = event_lat, event_lng

    far = 0
    for loc, lat, lng, address, source in candidates:
        if event_lat is not None and _far(lat, lng, event_lat, event_lng):
            logger.warning("  Ignoring geocode for %r: %.1f km from the event", loc.get("name", ""),
                           _km(lat, lng, event_lat, event_lng))
            far += 1
            continue
        if event_lat is not None and source == "places" and _km(lat, lng, event_lat, event_lng) < STACKED_KM \
                and how in ("places", "geocode"):
            continue  # the event's own listing, not the place: the apps show it at the event's pin anyway
        loc["latitude"], loc["longitude"] = lat, lng
        if address and not loc.get("address") and not looks_like_office(address):
            loc["address"] = address
    if far:
        notes.append(f"{far} place pin{'s' if far != 1 else ''} landed more than {PLACE_KM:g} km from the event and "
                     f"{'were' if far != 1 else 'was'} left unpinned (the apps show them at the event's pin).")
    return data


def _place_pin(loc: dict, data: dict, api_key: str, area: str, event_lat, event_lng):
    """(lat, lng, address, source) for one place, or None. Its own address (with the city) first; a far or failed
    answer retries a Places search for its name in the city, near the event."""
    name = loc.get("name", "") or ""
    own = loc.get("address", "") or ""
    tries = []
    if own and len(own) > 5 and own != data.get("address", ""):
        tries.append(("geocode", with_area(own, area)))
    tries.append(("places", with_area(name, area)))
    near = event_lat is not None
    best = None
    for how, query in tries:
        found = (_geocode(query, api_key) if how == "geocode" else
                 _places_text_search(query, api_key, event_lat, event_lng, SEARCH_RADIUS_M if near else 50_000))
        if not found:
            continue
        lat, lng, address, _ = found
        if near and _km(lat, lng, event_lat, event_lng) > CITY_KM:
            logger.info("  %r: %s answer %.0f km away, retrying", name[:60], how, _km(lat, lng, event_lat, event_lng))
            continue
        if near and _far(lat, lng, event_lat, event_lng) and best is None:
            best = (lat, lng, address, how)  # kept for the event-pin check; the next try may be nearer
            continue
        return lat, lng, address, how
    return best


def _n(n, word):
    return f'{n} {word}{"" if n == 1 else "s"}'


def scrape_event(url: str = "", google_api_key: str = "", *, urls: list | None = None, text: str = "",
                 attachments: list | None = None, current: dict | None = None,
                 instructions: str = "", enrich: bool = True, crawl: bool = True, progress=None,
                 details: bool = True, hints: dict | None = None) -> dict:
    """
    Read the sources and return a normalized extraction dict (see EVENT_SCHEMA).

    `hints` (a prospect's import): {name, city, venue, fallback_urls}: the event's name and city recognise its own
    site from a listing page and go with every geocoding query; fallback_urls are tried when the URLs give nothing.
    data["fetch"] is the crawl's report (fetch_log, summary, followed).
    Geocoding enrichment fills coordinates only for things that have none.
    Raises ValueError when nothing usable can be extracted. `progress(text, done=…)` (optional) starts a friendly
    step for the task tray (scrape.jobs.Steps); `progress.update(text)` changes the current one.
    """
    from urllib.parse import urlparse
    urls = list(urls or ([url] if url else []))
    say = progress or (lambda *a, **k: None)
    update = getattr(progress, 'update', None) or (lambda *a, **k: None)
    read = []

    def on_page(page_url):
        read.append(page_url)
        update(f'Reading web pages: {len(read)} so far ({urlparse(page_url).netloc or page_url})…',
               done=f'Read {len(read)} web page{"s" if len(read) != 1 else ""}')
    if urls:
        hosts = list(dict.fromkeys(urlparse(u).netloc or u for u in urls))
        say(f'Reading {", ".join(hosts[:2])}{" and more" if len(hosts) > 2 else ""}…',
            done='Couldn’t read any web pages')
    logger.info("scrape_event: %d urls, %d chars text, %d attachments, refresh=%s",
                len(urls), len(text), len(attachments or []), current is not None)
    from collections import Counter

    from attnd.colors import most_used_hex
    page_colors = Counter()
    user_files = bool(attachments)
    found = []  # PDFs and schedule images from the site (scrape.crawler)
    hints = hints or {}
    report = {}
    content = gather_sources(urls, crawl=crawl, on_page=on_page, colors=page_colors, extras=found, report=report,
                             name=hints.get("name", ""), city=hints.get("city", ""),
                             fallbacks=hints.get("fallback_urls")) if urls else ""
    trouble = fetch_note(report)
    if urls and report.get("summary"):
        from diagnostics import log
        summary = report["summary"]
        log.info("task.ingest.pages", f"Read {summary.get('used', 0)} of {len(report.get('fetch_log') or [])} pages"
                 + (f" ({trouble})" if trouble else ""), used=summary.get("used", 0),
                 refused={str(k): v for k, v in (summary.get("refused") or {}).items()},
                 errors=summary.get("errors", 0), robots=summary.get("robots", 0),
                 **({"followed": report["followed"][:200]} if report.get("followed") else {}))
    if urls and trouble:
        update(f'Reading web pages: {len(read)} so far ({trouble})…',
               done=f'Read {_n(len(read), "web page")} ({trouble})' if read else f'Couldn’t read any web pages ({trouble})')
    if report.get("followed"):
        say(f'Found the event’s own site: {urlparse(report["followed"]).netloc}',
            done=f'Read the event’s own site, {urlparse(report["followed"]).netloc}')
    if found:
        attachments = list(attachments or []) + found
    # Every web page that was read, so the website watcher can fingerprint them (scrape.watch).
    pages = list(dict.fromkeys(re.findall(r"^## Source: (https?://\S+)", content, flags=re.M)))
    if text:
        content = (content + "\n\n---\n\n## Source: organizer notes\n\n" + text).strip()
    if not content.strip() and not attachments:
        raise NoContent("No content could be retrieved from that URL" + (f" ({trouble})." if trouble else "."),
                        fetch=report)

    if found:
        say(f'Reading {_n(len(found), "file")} from the website (schedules, maps, menus)…',
            done=f'Read {_n(len(found), "file")} from the website')
    if text or user_files:
        what = ' and '.join(filter(None, ['your notes' if text else '', 'the file you attached' if user_files else '']))
        say(f'Reading {what}…', done=f'Read {what}')
    say('Finding the locations and the schedule…' if current is None else 'Looking for what changed…',
        done='Understood the event' if current is None else 'Read the latest information')
    data = _extract(content, current=current, attachments=attachments, instructions=instructions)
    if details and urls and crawl and content.strip():  # a crawl's text is the big one; notes and files are read whole
        # The detail-fill pass (batch 7 A1): items / places the extraction left without assistant details get a
        # focused second look with only the text that mentions them (scrape.detail_fill).
        from scrape import detail_fill
        if detail_fill.targets(data):
            say('Adding details for the schedule and places…', done='Added details')
            data["details_added"] = detail_fill.fill(data, content, progress)
            update(detail_fill.done_text(data["details_added"]), done=detail_fill.done_text(data["details_added"]))

    if google_api_key and enrich:
        say('Checking addresses on the map…', done='Checked addresses on the map')
        data = _enrich_with_places(data, google_api_key, area=hints.get("city", ""), venue=hints.get("venue", ""))
    data["source_pages"] = pages
    data["fetch"] = report
    data["page_colors"] = most_used_hex(page_colors)  # API-023: the event's theme starts from these
    return data


# ---------------------------------------------------------------------------
# Tags for existing content (API-010 backfill; no crawling)
# ---------------------------------------------------------------------------

_TAGGED = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["location", "item"]},
        "id": {"type": "integer"},
        "tags": {"type": "array", "items": {"type": "string"}, "description": "2-6 tags from tag_vocabulary"},
    },
    "required": ["kind", "id", "tags"],
    "additionalProperties": False,
}

TAGS_SCHEMA = {
    "type": "object",
    "properties": {
        "tag_vocabulary": EVENT_SCHEMA["properties"]["tag_vocabulary"],
        "tagged": {"type": "array", "items": _TAGGED, "description": "One entry per location and schedule item given"},
    },
    "required": ["tag_vocabulary", "tagged"],
    "additionalProperties": False,
}

TAGS_PROMPT = textwrap.dedent("""
    You tag the locations and schedule items of an event in Attnd, an app attendees use at live events.
    You get the event (name, description), its existing tag vocabulary, and the things to tag (kind + id,
    name, category, description, location). Return tags for every one of them, by kind and id.
""").strip() + "\n\n" + TAG_RULES + "\n- Reuse the existing vocabulary wherever it fits."


def suggest_tags(event_info: dict, entries: list[dict], vocabulary: list[str]) -> dict:
    """Ask the AI for tags. ``entries``: [{"kind": "location"|"item", "id", "name", ...}].

    Returns {"tag_vocabulary": [...], "tags": {("location"|"item", id): [tags]}} for the ids that were asked
    about (anything else the model returns is ignored). Raises ValueError on an unusable response."""
    from attnd import claude
    payload = {"event": event_info, "tag_vocabulary": vocabulary, "things_to_tag": entries}
    try:
        data, _cost = claude.structured(system=TAGS_PROMPT, content=json.dumps(payload, ensure_ascii=False),
                                        schema=TAGS_SCHEMA, effort="low", max_tokens=8000)
    except claude.ClaudeError as exc:
        raise ValueError(f"The AI returned no tags ({exc}).") from exc
    if not isinstance(data, dict):
        raise ValueError("The AI returned no tags.")
    wanted = {(e["kind"], e["id"]) for e in entries}
    tags = {}
    for row in data.get("tagged") or []:
        if not isinstance(row, dict):
            continue
        key = (row.get("kind"), row.get("id"))
        if key in wanted and isinstance(row.get("tags"), list):
            tags[key] = row["tags"]
    vocab = data.get("tag_vocabulary") if isinstance(data.get("tag_vocabulary"), list) else []
    return {"tag_vocabulary": vocab, "tags": tags}
