"""A browser's user agent in words, for people: the console's signed-in devices (console/user_sessions.py) and the
browser records of the unified log (diagnostics/views_logs.py); and what kind of client it is (the join pages, the
pitch pages and the visitor sessions count people, never bots).

    client_kind(ua)   'ios', 'android', 'desktop' or 'bot'
"""

BOTS = ('bot', 'crawler', 'spider', 'preview', 'facebookexternalhit', 'slackbot', 'whatsapp', 'telegram',
        'discord', 'embedly', 'skypeuripreview', 'headless')


def client_kind(user_agent):
    """'ios', 'android', 'desktop' or 'bot' from a User-Agent (good enough for routing and counting)."""
    ua = (user_agent or '').lower()
    if any(b in ua for b in BOTS):
        return 'bot'
    if 'iphone' in ua or 'ipad' in ua or 'ipod' in ua:
        return 'ios'
    if 'android' in ua:
        return 'android'
    return 'desktop'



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
