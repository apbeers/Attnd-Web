"""CSV downloads (prospects, AI spend, billing, organizers, an event's export) share one guard."""


def csv_safe(value):
    """No spreadsheet formulas from web text (CSV injection)."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text
