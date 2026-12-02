"""Time zones by name: every app shows times in the event's zone (never the server's or the device's)."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def tz_or_utc(name):
    """The zone of that IANA name, UTC for an empty or unknown one."""
    try:
        return ZoneInfo(name) if name else ZoneInfo('UTC')
    except (ZoneInfoNotFoundError, ValueError):  # Not logged: an unknown zone name falls back to UTC
        return ZoneInfo('UTC')
