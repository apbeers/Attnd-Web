"""A browser's user agent in words, for people: the console's signed-in devices (console/user_sessions.py) and the
browser records of the unified log (diagnostics/views_logs.py)."""


def describe(user_agent):
    """'Safari on iPhone', 'Chrome on Windows', 'Firefox on Linux'… ('Unknown browser' without one)."""
    ua = user_agent or ''
    browser = next((name for needle, name in (
        ('Edg/', 'Edge'), ('OPR/', 'Opera'), ('SamsungBrowser', 'Samsung Internet'), ('Firefox/', 'Firefox'),
        ('FxiOS', 'Firefox'), ('CriOS', 'Chrome'), ('Chrome/', 'Chrome'), ('Safari/', 'Safari')) if needle in ua), '')
    system = next((name for needle, name in (
        ('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Android', 'Android'), ('CrOS', 'ChromeOS'), ('Windows', 'Windows'),
        ('Macintosh', 'Mac'), ('Linux', 'Linux')) if needle in ua), '')
    if browser and system:
        return f'{browser} on {system}'
    return browser or system or 'Unknown browser'
