"""The web journey's steps, in the order a real customer meets them (docs/system/journey.md → Steps):
public site → organizer sign-up and real AI import → join links → the claim path (staff + a second organizer) →
Stripe test payments → console edits checked through the attendees' bundle → health.

Each step is `with J.step(name) as facts:`; assertions are tolerant where an AI or Google answer decides the detail
(the event's name and today's dates, at least N places pinned near the venue, at least N timed items, no staff-only
text), exact where our own code decides it.
"""
import json
import math
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError

from lib import FINISHED, Blocked, Skip, chat_default_off, csrf_post, fresh_totp, sign_in, sign_up

TZ = ZoneInfo('America/Chicago')
EVENT_WORDS = 'Lantern Nights'
VENUE = (32.7539, -97.3318)  # Sundance Square Plaza (journey/site.py)
INTERNAL_MARKER = 'Bluebonnet-7731'  # journey/site.py: in an HTML comment and the prospect's staff notes
MIN_PINNED_NEAR = 3  # places pinned within 1 km of the venue
MIN_TIMED_ITEMS = 6
IMPORT_TIMEOUT = 15 * 60
PHONE = {'viewport': {'width': 390, 'height': 844}, 'device_scale_factor': 2, 'is_mobile': True, 'has_touch': True,
         'user_agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like '
                       'Gecko) Version/18.0 Mobile/15E148 Safari/604.1 attnd-ci'}
DESKTOP = {'viewport': {'width': 1440, 'height': 900},
           'user_agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) '
                         'Chrome/140.0 Safari/537.36 attnd-ci'}
ANDROID_UA = 'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Mobile ' \
             'Safari/537.36 attnd-ci'


def km(a, b):
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def today():
    return datetime.now(TZ).date()


def local_date(iso, tz='America/Chicago'):
    return datetime.fromisoformat(iso).astimezone(ZoneInfo(tz)).date()


def new_context(J, browser, kind=DESKTOP, scheme='light'):
    ctx = browser.new_context(**kind, color_scheme=scheme, locale='en-US', timezone_id='America/Chicago')
    ctx.set_default_timeout(30_000)
    J.contexts.append(ctx)
    page = ctx.new_page()
    page.on('dialog', lambda d: d.accept())
    return page


def confirm_click(page, locator):
    """Click a button; when the console's own confirm sheet opens (data-confirm), confirm it."""
    locator.click()
    yes = page.locator('[data-confirm-yes]')
    try:
        yes.wait_for(state='visible', timeout=2500)
        yes.click()
    except Exception:  # Not logged: no confirm sheet for this button
        pass
    page.wait_for_load_state()


def got_it(page):
    """Close a first-visit dialog the way an organizer would ("Got it" on Overview's website-sync notice)."""
    ok = page.locator('dialog[open] [data-action=ok]')
    try:
        ok.first.wait_for(state='visible', timeout=1500)
        ok.first.click()
    except Exception:  # Not logged: no dialog this time
        pass


def autosaved(page, timeout=20_000):
    """Wait for a form that saves as it changes (data-autosave / data-autosave-edit) to say Saved."""
    page.wait_for_timeout(1500)
    page.wait_for_function("""() => {
        const lines = [...document.querySelectorAll('[data-autosave-status], [data-autosave-edit-status]')];
        return lines.some((e) => /Saved/.test(e.textContent)) && !lines.some((e) => /Saving/.test(e.textContent));
    }""", timeout=timeout)


def messages(page):
    return ' '.join(page.locator('.messages, .message, [role=status], [role=alert]').all_inner_texts())[:400]


# ---------------------------------------------------------------------------
# 1. The public site
# ---------------------------------------------------------------------------

def public_site(J, browser):
    store = J.run.get('store') or {}
    for kind_name, kind in (('desktop', DESKTOP), ('phone', PHONE)):
        for scheme in ('light', 'dark'):
            with J.step(f'public.home.{kind_name}-{scheme}', group='public') as facts:
                page = J.page = new_context(J, browser, kind, scheme)
                errors = []
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                resp = page.goto(J.url('/'))
                assert resp.status == 200, f'home: HTTP {resp.status}'
                assert page.locator('form.composer textarea[name=text]').first.is_visible(), 'no composer'
                dark = page.evaluate('matchMedia("(prefers-color-scheme: dark)").matches')
                assert dark == (scheme == 'dark'), 'colour scheme not applied'
                cards = page.locator('img.event-card__qr')
                facts['cards_with_qr'] = cards.count()
                assert cards.count() >= 1, 'the gallery shows no event card with a QR code'
                qr = cards.first.get_attribute('src') or ''
                assert qr, 'a card QR has no image'
                hrefs = page.eval_on_selector_all('a[href]', 'els => els.map(e => e.href)')
                apple = [h for h in hrefs if 'apps.apple.com' in h]
                play = [h for h in hrefs if 'play.google.com' in h]
                assert apple and play, 'store badges missing'
                if store.get('ios'):
                    assert store['ios'] in apple, f'App Store badge {apple[0]} ≠ {store["ios"]}'
                if store.get('android'):
                    assert any(h.startswith(store['android']) for h in play), f'Play badge {play[0]}'
                assert not errors, f'script errors: {errors[:3]}'
                page.mouse.wheel(0, 900)
                page.wait_for_timeout(400)
    page = J.page = new_context(J, browser)
    for name, path, must in (('privacy', '/privacy/', 'Attnd, LLC'), ('bot', '/bot/', 'AttndBot'),
                             ('brand', '/brand/', 'Attnd')):
        with J.step(f'public.legal.{name}', group='public'):
            resp = page.goto(J.url(path))
            assert resp.status == 200, f'{path}: HTTP {resp.status}'
            assert must in page.locator('body').inner_text(), f'{path} doesn\'t mention {must}'
    with J.step('public.see_it_work', group='public') as facts:
        resp = page.goto(J.url('/see-it-work/'))
        if resp.status == 404:
            raise Skip('See it work is off on this server (SEE_IT_WORK)')
        assert resp.status == 200, f'HTTP {resp.status}'
        assert page.locator('form.composer').count() >= 1, 'no "Watch us build yours" composer'
        resp = page.goto(J.url('/see-it-work/try/'))
        facts['prototype'] = resp.status
        assert resp.status == 200, f'prototype: HTTP {resp.status}'


# ---------------------------------------------------------------------------
# 2. An organizer signs up from the home composer and imports the test site with real AI
# ---------------------------------------------------------------------------

def organizer_import(J, browser, *, skip_ai, password, meanwhile=None):
    """meanwhile(): what runs while the import does (the staff's own test event import starts then: the two AI
    imports run side by side on dev's runners, about 45 s saved)."""
    page = J.page = J.org_page = new_context(J, browser)
    email = J.run['emails']['org']
    J.state['org_email'] = email
    use_ai = not skip_ai and J.run['places']['enough']
    with J.step('org.composer', group='org') as facts:
        page.goto(J.url('/'))
        composer = page.locator('form.composer').first
        composer.locator('textarea[name=text]').fill(J.run['site_url'] if use_ai else 'Lantern Nights (by hand)')
        if not use_ai:
            page.goto(J.url('/console/signup/'))
            facts['mode'] = 'blank event (skip_ai or the Places quota)'
        else:
            composer.get_by_role('button', name=re.compile('build my event', re.I)).click()
            page.wait_for_load_state()
            assert '/console/signup/' in page.url, f'the composer went to {page.url}, not sign-up'
    with J.step('org.signup', group='org') as facts:
        sign_up(page, J.server, email, password)
        facts['landed'] = page.url.replace(J.server, '')
        if use_ai:
            m = re.search(r'/console/jobs/([0-9a-f-]{36})/', page.url)
            assert m, f'sign-up did not start the import (landed on {page.url})'
            J.state['job'] = m.group(1)
        J.state['org_signed_in'] = True
    with J.step('org.chat_default_off', group='org'):
        J.need('org_signed_in')
        chat_default_off(page, J.server)
    if use_ai and meanwhile:
        meanwhile()
        J.page = page
    if use_ai:
        with J.step('org.import', group='org') as facts:
            J.need('job')
            started = time.monotonic()
            status = {}
            while time.monotonic() - started < IMPORT_TIMEOUT:
                resp = page.request.get(J.url(f'/console/jobs/{J.state["job"]}/?format=json'))
                status = resp.json()
                if status.get('status') in ('done', 'failed', 'error'):
                    break
                time.sleep(5)
            facts['seconds'] = round(time.monotonic() - started)
            assert status.get('status') == 'done', f'import ended {status.get("status")}: {status.get("error")}'
            m = re.search(r'/console/events/(\d+)/', status.get('redirect', ''))
            assert m, f'no event in the job result: {status}'
            J.state['event_id'] = int(m.group(1))
            page.goto(J.url(f'/console/jobs/{J.state["job"]}/'))
    else:
        with J.step('org.blank_event', group='org'):
            J.need('org_signed_in')
            blank_event(J, page)
    with J.step('org.review', group='org') as facts:
        J.need('event_id')
        eid = J.state['event_id']
        page.goto(J.url(f'/console/events/{eid}/'))
        facts['status_line'] = page.locator('main').inner_text()[:160].replace('\n', ' ')
        page.goto(J.url(f'/console/events/{eid}/locations/'))
        facts['places_page'] = page.locator('main a[href*="/locations/"]').count()
        page.goto(J.url(f'/console/events/{eid}/schedule/'))
        info = event_facts(J, eid)
        facts.update(places=info['places'], items=info['items'], name=info['name'])
        J.state['event_code'] = info['code']
    with J.step('org.publish', group='org') as facts:
        J.need('event_id')
        eid = J.state['event_id']
        page.goto(J.url(f'/console/events/{eid}/'))
        if event_facts(J, eid)['status'] != 'published':
            resp = csrf_post(page, f'/console/events/{eid}/status/', {'action': 'publish'}, server=J.server)
            assert resp.status in (200, 302), f'publish: HTTP {resp.status}'
        publish_changes(J, page, eid)
        assert event_facts(J, eid)['status'] == 'published', 'the event is not published'
        described = J.api.call('POST', f'{J.token}/event/', {'code': J.state['event_code']})
        J.state['links'] = described['event']['links']
        facts['code'] = J.state['event_code']
    with J.step('org.import_result', group='org') as facts:
        J.need('event_id')
        if not use_ai:
            raise Skip('no AI import in this run')
        J.attendee.join(J.state['event_id'])
        b = J.attendee.bundle(J.state['event_id'])
        J.state['bundle_version'] = b['content_version']
        ev = b['event']
        tz = ev.get('timezone') or 'America/Chicago'
        facts.update(name=ev['name'], start=ev['start_time'], tz=tz)
        assert EVENT_WORDS.lower() in ev['name'].lower(), f'name {ev["name"]!r}'
        assert local_date(ev['start_time'], tz) == today(), f'starts {ev["start_time"]}, not today'
        near = [loc for loc in b['locations'] if loc.get('latitude') is not None and loc.get('longitude') is not None
                and km(VENUE, (loc['latitude'], loc['longitude'])) <= 1.0]
        timed = [i for i in b['schedule'] if i.get('start_time')]
        facts.update(places=len(b['locations']), pinned_near=len(near), timed_items=len(timed))
        assert len(near) >= MIN_PINNED_NEAR, f'only {len(near)} places pinned within 1 km of the venue'
        assert len(timed) >= MIN_TIMED_ITEMS, f'only {len(timed)} timed schedule items'
        text = str(b)
        assert INTERNAL_MARKER not in text, 'staff-only text reached the attendees'
        assert 'gate code' not in text.lower(), 'the HTML comment reached the attendees'


def event_facts(J, event_id):
    for e in J.api.call('GET', f'{J.token}/inspect/')['events']:
        if e['id'] == event_id:
            return e
    raise AssertionError(f'event {event_id} is not one of this run\'s')


def blank_event(J, page):
    """skip_ai / no Places quota: the event made by hand from New event (no AI, no Places searches)."""
    page.goto(J.url('/console/new/'))
    start = datetime.now(TZ).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    resp = csrf_post(page, '/console/new/', {'mode': 'blank', 'blank-name': 'Lantern Nights on Sundance Square',
                                             'blank-start_time': start.strftime('%Y-%m-%dT%H:%M'),
                                             'blank-timezone': 'America/Chicago',
                                             'blank-address': '420 Main St, Fort Worth, TX 76102'}, server=J.server)
    m = re.search(r'/console/events/(\d+)/', resp.headers.get('location', ''))
    assert m, f'blank event: HTTP {resp.status}'
    eid = J.state['event_id'] = int(m.group(1))
    for name, lat, lng in (('Main Stage', 32.7539, -97.3318), ('Bass Performance Hall', 32.7547, -97.3302),
                           ('Sid Richardson Museum', 32.7558, -97.3326)):
        r = csrf_post(page, f'/console/events/{eid}/locations/new/', {'name': name, 'latitude': lat, 'longitude': lng},
                      server=J.server)
        assert r.status in (200, 302), f'place {name}: HTTP {r.status}'
    for hours, title in ((1, 'Opening lantern lighting'), (2, 'Mariachi Los Toros'), (3, 'Lantern parade'),
                         (4, 'Lantern concert'), (5, 'The Prairie Lights'), (6, 'Midnight lantern release')):
        at = (start + timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M')
        r = csrf_post(page, f'/console/events/{eid}/schedule/new/', {'name': title, 'start_time': at}, server=J.server)
        assert r.status in (200, 302), f'item {title}: HTTP {r.status}'


def publish_changes(J, page, event_id):
    """Publish the draft (Draft and Publish): the bar's Publish, confirmed; the endpoint when the bar isn't there."""
    page.goto(J.url(f'/console/events/{event_id}/'))
    got_it(page)
    button = page.locator('.publish-bar').get_by_role('button', name=re.compile(r'^\s*Publish', re.I))
    try:
        button.first.wait_for(state='visible', timeout=6000)
        confirm_click(page, button.first)
        return 'bar'
    except Exception:  # Not logged: no bar on screen (nothing unpublished, or a layout change): the endpoint
        resp = csrf_post(page, f'/console/events/{event_id}/changes/publish/', {}, server=J.server)
        assert resp.status in (200, 302, 409), f'publish changes: HTTP {resp.status}'
        return 'endpoint'


# ---------------------------------------------------------------------------
# 3. Join links (what phases 2–3 open on the phones)
# ---------------------------------------------------------------------------

def join_links(J, browser):
    import urllib.request
    with J.step('join.links', group='join') as facts:
        J.need('links')
        links = J.state['links']
        universal = links['universal']
        assert f'/join/{J.state["event_code"]}/' in universal, universal
        assert links['scheme'] == f'attnd://join/{J.state["event_code"]}'
        # The link names dev's app-link origin; fetch it from the server under test (the same host on dev).
        here = J.url(urlsplit(universal).path)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)

        def head(ua):
            req = urllib.request.Request(here, headers={'User-Agent': ua})
            try:
                with opener.open(req, timeout=30) as r:
                    return r.status, r.headers.get('Location', ''), r.read(200_000).decode('utf-8', 'replace')
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers.get('Location', ''), ''
        # iPhone without the app: the page itself, with the App Clip card banner and the App Store link (no redirect).
        status, location, body = head(PHONE['user_agent'])
        facts['iphone'] = status
        assert status == 200 and 'apps.apple.com' in body, f'iPhone: {status} {location}'
        facts['app_clip_banner'] = 'app-clip-bundle-id' in body
        status, location, _ = head(ANDROID_UA)
        facts['android'] = f'{status} → {location[:60]}'
        assert status in (301, 302) and 'play.google.com' in location and J.state['event_code'] in location, \
            f'Android: {status} {location}'
        page = J.page = new_context(J, browser)
        resp = page.goto(here)
        assert resp.status == 200, f'desktop join page: HTTP {resp.status}'
        body = page.content()
        assert 'apps.apple.com' in body and 'play.google.com' in body, 'the join page lacks a store link'
        qr = page.request.get(links['qr_png'], headers={'X-Journey-Key': J.api.key})
        assert qr.status == 200 and qr.body()[:4] == b'\x89PNG', f'QR: HTTP {qr.status}'
        aasa = page.request.get(J.url('/.well-known/apple-app-site-association')).text()
        assert '/join/' in aasa and 'appclips' in aasa, 'AASA lacks /join/ or the App Clip'


# ---------------------------------------------------------------------------
# 4. The claim path: staff make a prospect's test event and pitch page, a second organizer claims it, staff approve
# ---------------------------------------------------------------------------

def claim_start(J, browser, *, staff, skip_ai):
    """The staff side up to the test event's import starting: sign-in, the prospect, Create test event."""
    J.state['claim_started'] = True
    if not (staff.get('email') and staff.get('password') and staff.get('totp')):
        with J.step('staff.signin', group='claim'):
            raise Blocked('the CI staff account secrets (JOURNEY_STAFF_EMAIL / _PASSWORD / _TOTP) are not set')
        return
    page = J.page = J.staff_page = new_context(J, browser)
    with J.step('staff.signin', group='claim'):
        sign_in(page, J.server, staff['email'], staff['password'], staff['totp'])
        chat_default_off(page, J.server)
        J.state['staff'] = True
    with J.step('staff.prospect', group='claim') as facts:
        J.need('staff')
        page.goto(J.url('/console/prospects/new/'))
        day = today()
        page.fill('input[name=name]', 'Lantern Nights on Sundance Square')
        page.fill('input[name=website]', J.run['site_url'])
        page.fill('input[name=organizer]', 'Sundance Square Lantern Committee')
        page.fill('input[name=city]', 'Fort Worth, TX')
        page.fill('input[name=venue]', 'Sundance Square Plaza')
        page.fill('input[name=start_date]', day.isoformat())
        page.fill('input[name=end_date]', (day + timedelta(days=1)).isoformat())
        page.fill('textarea[name=summary]', 'A free two-day lantern festival in downtown Fort Worth.')
        page.fill('textarea[name=notes]', f'Staff notes: gate code {INTERNAL_MARKER}; budget is tight, '
                                          'follow up after the holidays.')
        page.check('input[name=allow_duplicate]')
        page.get_by_role('button', name=re.compile('add prospect', re.I)).click()
        page.wait_for_load_state()
        m = re.search(r'/console/prospects/(\d+)/', page.url)
        assert m, f'no prospect page after Add prospect: {page.url} {messages(page)}'
        J.state['prospect'] = int(m.group(1))
        facts['prospect'] = J.state['prospect']
    with J.step('staff.test_event_start', group='claim'):
        J.need('prospect')
        if skip_ai or not J.run['places']['enough']:
            raise Skip('the test event is an AI import (skip_ai or the Places quota)')
        page.goto(J.url(f'/console/prospects/{J.state["prospect"]}/'))
        confirm_click(page, page.get_by_role('button', name=re.compile('create test event', re.I)))
        J.state['test_event_started'] = time.monotonic()


def claim_path(J, browser, *, staff, skip_ai, password):
    """The rest of the claim path: the test event ready, its pitch link, a second organizer claims it, staff approve."""
    if not J.state.get('claim_started'):
        claim_start(J, browser, staff=staff, skip_ai=skip_ai)
    if J.staff_page is None:
        return  # blocked: no CI staff account
    page = J.page = J.staff_page
    with J.step('staff.test_event', group='claim') as facts:
        J.need('test_event_started')
        started = J.state['test_event_started']
        event_id = None
        while time.monotonic() - started < IMPORT_TIMEOUT:
            prospect = next((p for p in J.api.call('GET', f'{J.token}/inspect/')['prospects']
                             if p['id'] == J.state['prospect']), None)
            if prospect and prospect.get('event_id'):
                event_id = prospect['event_id']
                break
            time.sleep(3)
        facts['seconds'] = round(time.monotonic() - started)
        assert event_id, 'the test event import did not finish in time'
        info = event_facts(J, event_id)
        J.state.update(test_event_id=event_id, test_event_code=info['code'])
        facts.update(code=info['code'], places=info['places'], items=info['items'])
        assert info['testing_only'], 'the test event is not testing-only'
        if info['status'] != 'published':
            raise AssertionError(f'the test event is {info["status"]}, so it can\'t be claimed')
    with J.step('staff.test_event_text', group='claim') as facts:
        J.need('test_event_id')
        b = J.attendee.bundle(J.state['test_event_id'])
        assert INTERNAL_MARKER not in str(b), 'the prospect\'s staff notes reached the attendees'
        facts['name'] = b['event']['name']
    with J.step('staff.pitch_link', group='claim') as facts:
        J.need('test_event_id')
        page.goto(J.url(f'/console/prospects/{J.state["prospect"]}/'))
        resp = csrf_post(page, f'/console/prospects/{J.state["prospect"]}/pitch-page/', {'action': 'create'},
                         server=J.server, accept_json=True)
        assert resp.status == 200, f'pitch link: HTTP {resp.status} {resp.text()[:200]}'
        url = resp.json()['url']
        J.state['pitch_url'] = url
        facts['link'] = url.split('/for/')[0] + '/for/…'
        page.reload()
    claimer = J.page = new_context(J, browser, PHONE)
    with J.step('claimer.pitch_page', group='claim') as facts:
        J.need('pitch_url')
        resp = claimer.goto(J.state['pitch_url'])
        assert resp.status == 200, f'pitch page: HTTP {resp.status}'
        text = claimer.locator('body').inner_text()
        assert 'what it costs' in text.lower() and '$' in text, 'no pricing on the pitch page'
        assert resp.headers.get('x-robots-tag', '').startswith('noindex'), 'the pitch page is indexable'
        facts['claim_link'] = claimer.locator('a[href*="/claim/"]').count()
        assert facts['claim_link'], 'no Claim it link'
    with J.step('claimer.signup_and_claim', group='claim') as facts:
        J.need('test_event_code')
        claimer.locator('a[href*="/claim/"]').first.click()
        claimer.wait_for_load_state()
        facts['claim_asks_sign_in'] = '/accounts/login/' in claimer.url or '/signup/' in claimer.url
        sign_up(claimer, J.server, J.run['emails']['claimer'], password)
        claimer.goto(J.url(f'/claim/{J.state["test_event_code"]}/'))
        claimer.fill('input[name=role]', 'Organizer')
        claimer.fill('textarea[name=note]', 'Customer journey CI: this is our festival.')
        claimer.locator('form').filter(has=claimer.locator('input[name=role]')).locator(
            'button:not([type=button]):not([type=reset]), input[type=submit]').first.click()
        claimer.wait_for_load_state()
        assert '/claim/' not in claimer.url, f'the claim form stayed open: {messages(claimer)}'
        info = event_facts(J, J.state['test_event_id'])
        assert any(c['status'] == 'pending' for c in info['claims']), 'no pending claim'
        J.state['claimed'] = True
    J.page = page
    with J.step('staff.approve_claim', group='claim') as facts:
        J.need('claimed')
        page.goto(J.url('/console/prospects/claims/'))
        row = page.locator('tr, li, article, .card').filter(has_text=J.run['emails']['claimer'])
        form = row.locator('form').filter(has=page.locator('input[name=action][value=approve], '
                                                           'button[value=approve]')).first
        if form.count():
            confirm_click(page, form.locator('button').first)
        else:
            claim_id = next(c['id'] for c in event_facts(J, J.state['test_event_id'])['claims'])
            resp = csrf_post(page, '/console/prospects/claims/', {'claim': claim_id, 'action': 'approve'},
                             server=J.server)
            assert resp.status in (200, 302), f'approve: HTTP {resp.status}'
            facts['via'] = 'form post'
        info = event_facts(J, J.state['test_event_id'])
        facts.update(owner_is_claimer=info['owner'] == J.run['emails']['claimer'], testing_only=info['testing_only'])
        assert info['owner'] == J.run['emails']['claimer'], f'owner is {info["owner"]!r}'
        assert not info['testing_only'], 'still testing-only after the approval'
        prospect = next(p for p in J.api.call('GET', f'{J.token}/inspect/')['prospects']
                        if p['id'] == J.state['prospect'])
        assert prospect['status'] == 'claimed', f'prospect status {prospect["status"]}'
    J.page = claimer
    with J.step('claimer.owns_event', group='claim'):
        J.need('claimed')
        claimer.goto(J.url(f'/console/events/{J.state["test_event_id"]}/'))
        assert claimer.url.rstrip('/').endswith(str(J.state['test_event_id'])) or 'event=' in claimer.url, \
            f'the claimer can\'t open the event: {claimer.url}'


# ---------------------------------------------------------------------------
# 5. Stripe (test mode)
# ---------------------------------------------------------------------------

CARD_OK, CARD_DECLINED, CARD_3DS = '4242424242424242', '4000000000000002', '4000002760003184'


def _fill_if(page, selector, value):
    field = page.locator(selector)
    if field.count() and field.first.is_visible():
        field.first.fill(value)
        return True
    return False


# Checkout's form: the page itself (the classic layout), or since Dec 2026 (Managed Payments sold through Link, journey
# #57) a "Secure embedded form frame" (js.stripe.com elements-inner-habanero) that holds the payment methods, the card
# fields and Pay. The selectors below cover both: the classic ids, Stripe Elements' `<prefix>-*Input` ids (`Field-`,
# `payment-`; journey #59 listed the embedded form's) and autocomplete.
SUBMIT = ('[data-testid=hosted-payment-submit-button], [data-testid=payment-form-submit-button], button.SubmitButton, '
          'button[type=submit]:has-text("Pay"), button:has-text("Pay"):not(:has-text("Apple")):not(:has-text("Google"))')
CARD_NUMBER = '#cardNumber, [id$="-numberInput"], input[name=cardnumber], input[autocomplete="cc-number"]'
CARD_EXPIRY = '#cardExpiry, [id$="-expiryInput"], input[name=exp-date], input[autocomplete="cc-exp"]'
CARD_CVC = '#cardCvc, [id$="-cvcInput"], input[name=cvc], input[autocomplete="cc-csc"]'


def _scopes(page):
    """The page first, then every frame in it (nested ones too)."""
    return [page.main_frame] + [f for f in page.frames if f != page.main_frame]


def _visible_in(scope, selector):
    try:
        loc = scope.locator(selector)
        return loc.count() and any(loc.nth(i).is_visible() for i in range(min(loc.count(), 4)))
    except PlaywrightError:  # Not logged: a frame that went away or isn't ready; the caller looks again
        return False


def _find(page, selector, timeout):
    """(frame, locator) of the first visible match in the page or any of its frames, waiting up to `timeout` s."""
    end = time.monotonic() + timeout
    while True:
        for scope in _scopes(page):
            if _visible_in(scope, selector):
                loc = scope.locator(selector)
                first = next(loc.nth(i) for i in range(min(loc.count(), 4)) if loc.nth(i).is_visible())
                return scope, first
        if time.monotonic() > end:
            raise AssertionError(f'Checkout: nothing visible for {selector[:80]} in the page or its frames')
        time.sleep(0.5)


def _open_card_form(page, scope):
    """Open Checkout's card form in `scope` (the frame with the form). In its accordion layout (with Link) the "Pay with
    card" button has no box of its own (Playwright says "outside of the viewport") and the card radio is a decorative
    span that button covers, so this tries, in turn: a real mouse click on the span (it lands on the button), the
    button's DOM click, focus + Space, the "Card" label and the card radio. Each is checked by a card number field
    appearing (in any frame: the Elements card fields can sit one frame deeper)."""
    title = scope.locator('#payment-method-accordion-item-title-card')
    button = scope.locator('[data-testid=card-accordion-item-button]')
    label = scope.get_by_text('Card', exact=True)
    radio = scope.locator('input[type=radio][value=card]')
    attempts = (  # (what it needs, the attempt): one whose element isn't on this layout is passed over at once
        (title, lambda: title.first.click(force=True, timeout=10_000)),
        (button, lambda: button.first.dispatch_event('click', timeout=10_000)),
        (button, lambda: (button.first.focus(timeout=10_000), page.keyboard.press('Space'))),
        (label, lambda: label.first.click(force=True, timeout=10_000)),
        (radio, lambda: radio.first.check(force=True, timeout=10_000)),
    )
    for needs, attempt in attempts:
        if any(_visible_in(f, CARD_NUMBER) for f in _scopes(page)):
            return
        try:
            if not needs.count():
                continue
            attempt()
            _find(page, CARD_NUMBER, 5)
        except (PlaywrightError, AssertionError):  # Not logged: this way didn't open the card form; the next may
            continue


# What Checkout shows, for a step that fails there (this repo's sandboxes can't open checkout.stripe.com): the visible
# fields (filled or not, never their values), validation messages, buttons and frames, and the start of the page text.
CHECKOUT_REPORT = """() => {
  const vis = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const label = (e) => ((e.labels && e.labels[0] && e.labels[0].innerText) || e.getAttribute('aria-label')
    || e.placeholder || '').trim().slice(0, 30);
  const fields = [...document.querySelectorAll('input, select, textarea')].filter(vis).map((e) =>
    `${e.id || e.name || e.type}[${label(e)}]${['checkbox', 'radio'].includes(e.type) ? (e.checked ? '=on' : '=off')
      : (e.value ? '=filled' : '=EMPTY')}${e.getAttribute('aria-invalid') === 'true' ? ' INVALID' : ''}`);
  const errors = [...document.querySelectorAll('[role=alert], .FieldError, [class*="Error"], [class*="error"]')]
    .filter(vis).map((e) => e.innerText.trim()).filter(Boolean);
  const buttons = [...document.querySelectorAll('button, [role=button]')].filter(vis).map((e) =>
    `${(e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 30)}${e.dataset.testid ? '#' + e.dataset.testid
      : ''}${e.disabled || e.getAttribute('aria-disabled') === 'true' ? ' DISABLED' : ''}`);
  const frames = [...document.querySelectorAll('iframe')].map((f) => `${vis(f) ? '' : '(hidden) '}${(f.title || f.name
    || '').slice(0, 30)} ${(f.src || '').split('?')[0].slice(0, 70)}`);
  const submit = document.querySelector('[data-testid=hosted-payment-submit-button]');
  return {url: location.href.split('?')[0].split('#')[0].slice(0, 90), fields, errors: [...new Set(errors)].slice(0, 12),
    buttons: buttons.slice(0, 20), frames, submit: submit ? `${submit.innerText.trim()} disabled=${submit.disabled} `
      + `class=${String(submit.className).slice(0, 120)}` : 'none',
    text: document.body.innerText.replace(/\\s+/g, ' ').slice(0, 700)};
}"""


def checkout_report(page, before=None):
    """A short text of what the page shows now (and, when given, what it showed just before Pay)."""
    try:
        now = page.evaluate(CHECKOUT_REPORT)
    except Exception as exc:  # Not logged: the report says why it is empty
        now = {'error': f'{type(exc).__name__}: {str(exc)[:200]}', 'url': page.url[:90]}
    now['all_frames'] = [f.url.split('?')[0][:70] for f in page.frames][:12]
    inner = {}
    for frame in page.frames[1:]:  # the embedded form's frame: what it shows (fields never with their values)
        try:
            got = frame.evaluate(CHECKOUT_REPORT)
        except Exception:  # Not logged: a frame we can't read (gone, or not a document) is left out
            continue
        if got.get('fields') or got.get('buttons'):
            inner[frame.url.split('?')[0][:70]] = {k: got.get(k) for k in ('fields', 'errors', 'buttons', 'submit')}
    if inner:
        now['inner_frames'] = inner
    out = {'now': now}
    if before:
        out['before_pay'] = before
    return json.dumps(out, ensure_ascii=False)


@contextmanager
def diagnosed(page, facts, J=None):
    """On a failure inside, put checkout_report() into the step's diagnostics (then fail as before)."""
    if J is not None:
        J.state.pop('checkout_before', None)  # an earlier step's form is not this one's
    try:
        yield
    except Exception:
        facts['diagnostics'] = checkout_report(page, (J.state.get('checkout_before') if J else None))
        raise


def stripe_checkout(page, card, email, J=None):
    """Fill Stripe's hosted Checkout (test mode) and press Pay. Tolerant of its layouts (accordion, Link, address).

    Checkout never goes network-idle (it keeps polling), so this waits for its Pay button instead. What the form
    showed just before Pay is kept in J.state['checkout_before'] for the step's diagnostics.
    """
    page.wait_for_url(re.compile(r'checkout\.stripe\.com'), timeout=60_000)
    page.wait_for_load_state('load')
    scope, submit = _find(page, SUBMIT, 60)  # the frame with Pay holds the form
    _fill_if(scope, '#email', email)
    _open_card_form(page, scope)
    card_scope, number = _find(page, CARD_NUMBER, 30)
    number.fill(card)
    _find(page, CARD_EXPIRY, 10)[1].fill('12 / 34')
    _find(page, CARD_CVC, 10)[1].fill('123')
    for where in dict.fromkeys((scope, card_scope)):
        _fill_if(where, '#billingName, [id$="-nameInput"], input[autocomplete="cc-name"]', 'Journey Tester')
        country = where.locator('#billingCountry, select[id$="-countryInput"], select[autocomplete="country"]')
        if country.count() and country.first.is_visible():
            country.first.select_option('US')
        line1 = '#billingAddressLine1, [id$="-addressLine1Input"], input[autocomplete="address-line1"]'
        if _fill_if(where, line1, '420 Main St'):
            # Checkout's address suggestions open under the field and cover the form below it (the Link box once
            # could not be clicked for 30 s): leaving the field closes them.
            where.locator(line1).first.press('Tab')
        _fill_if(where, '#billingLocality, [id$="-localityInput"], input[autocomplete="address-level2"]', 'Fort Worth')
        _fill_if(where, '#billingPostalCode, [id$="-postalCodeInput"], input[autocomplete="postal-code"]', '76102')
        state = where.locator('#billingAdministrativeArea, [id$="-administrativeAreaInput"], '
                              '[autocomplete="address-level1"]')
        if state.count() and state.first.is_visible():
            if state.first.evaluate('e => e.tagName') == 'SELECT':
                state.first.select_option('TX')
            else:
                state.first.fill('TX')
        # "Save my information with Link" asks for a mobile number: the classic box, or the embedded form's opt-in.
        phone_box = where.locator('#enableStripePass, input[name=enableStripePass], [id$="-linkOptInInput"]')
        if phone_box.count() and phone_box.first.is_checked():
            try:
                phone_box.first.uncheck(timeout=5000)
            except Exception as exc:  # something still covers it (a suggestion list): the box's own click
                print(f'  (Link box: {str(exc).splitlines()[0][:120]}; clicked in the page)', flush=True)
                phone_box.first.evaluate('box => { if (box.checked) box.click(); }')
                if phone_box.first.is_checked():
                    print('  (Link box still checked: Pay goes ahead and tells)', flush=True)
    # The address fills in the tax: Pay is busy until that has been worked out.
    page.wait_for_timeout(1500)
    if J is not None:
        J.state['checkout_before'] = json.loads(checkout_report(page))['now']
    submit.click()


def declined_message(page, timeout=60):
    """Checkout's "declined" message, in the page or in the embedded form's frame."""
    return _find(page, 'text=/declined/i', timeout)[1]


def three_d_secure(page, timeout=60):
    """Stripe's test 3-D Secure challenge: press Complete inside its frame."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for frame in page.frames:
            try:
                button = frame.locator('#test-source-authorize-3ds, button:has-text("Complete")')
                if button.count() and button.first.is_visible():
                    button.first.click()
                    return True
            except Exception:  # Not logged: a frame that went away while we looked
                continue
        if 'checkout.stripe.com' not in page.url:
            return False
        time.sleep(1)
    raise AssertionError('no 3-D Secure challenge appeared')


def wait_paid(J, event_id, plan, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        info = event_facts(J, event_id)
        if info['paid'] and any(i['plan'] == plan and i['status'] == 'paid' for i in info['invoices']):
            return info
        time.sleep(3)
    raise AssertionError(f'the {plan} invoice is not paid after {timeout} s: {event_facts(J, event_id)["invoices"]}')


def pay_button(page, plan):
    form = page.locator('form[action$="/billing/pay/"]')
    if plan:
        form = form.filter(has=page.locator(f'input[name=plan][value={plan}]'))
    if not form.count():
        form = page.locator('form[action$="/billing/pay/"]')
    if not form.count():
        raise AssertionError(f'no Pay now button on Billing: {page.locator("main").inner_text()[:300]}')
    return form.first.locator('button:not([type=button]):not([type=reset]), button').first


def payments(J, browser, *, skip_payments):
    page = J.page = J.org_page
    if skip_payments:
        with J.step('stripe.test_mode', group='stripe'):
            raise Skip('skip_payments')
        return
    with J.step('stripe.test_mode', group='stripe') as facts:
        facts['mode'] = J.run.get('stripe_mode')
        if J.run.get('stripe_mode') != 'test':
            raise Blocked(f'dev\'s Stripe key is not a test-mode key ({J.run.get("stripe_mode")}): payments stop here')
        J.need('event_id')
        J.state['stripe_ok'] = True
    eid = J.state.get('event_id')
    email = J.run['emails']['org']
    with J.step('stripe.declined', group='stripe') as facts:
        J.need('stripe_ok')
        page.goto(J.url(f'/console/events/{eid}/billing/'))
        pay_button(page, 'standard').click()
        with diagnosed(page, facts, J):
            stripe_checkout(page, CARD_DECLINED, email, J)
            facts['message'] = declined_message(page).inner_text()[:80]
        J.shot('stripe-declined-message', page)
        info = event_facts(J, eid)
        assert not info['paid'], 'a declined card marked the event paid'
        assert not any(i['status'] == 'paid' for i in info['invoices']), 'a declined card paid an invoice'
        page.goto(J.url(f'/console/events/{eid}/billing/'))
    with J.step('stripe.pay', group='stripe') as facts:
        J.need('stripe_ok')
        # The event's own price (set_event_price; the owner's live 50-cent test): Billing offers it, Checkout
        # charges it. The declined step's open invoice at the platform price becomes void.
        J.api.call('POST', f'{J.token}/price/', {'id': eid, 'plan': 'standard', 'price': '0.50'})
        page.goto(J.url(f'/console/events/{eid}/billing/'))
        button = pay_button(page, 'standard')
        assert '$0.50' in button.inner_text(), f'Pay now doesn\'t show the event price: {button.inner_text()!r}'
        button.click()
        with diagnosed(page, facts, J):
            stripe_checkout(page, CARD_OK, email, J)
            page.wait_for_url(re.compile(r'/billing/'), timeout=90_000)
        info = wait_paid(J, eid, 'standard')
        paid = [i for i in info['invoices'] if i['plan'] == 'standard' and i['status'] == 'paid']
        facts.update(plan=info['plan'], invoices=len(info['invoices']), amount=paid[0]['amount'],
                     total_paid=paid[0].get('total_paid'))
        assert paid[0]['amount'] == '0.50', f'the paid invoice is {paid[0]["amount"]}, not the event price 0.50'
        page.goto(J.url(f'/console/events/{eid}/billing/'))
        assert 'Paid' in page.locator('main').inner_text(), 'Billing doesn\'t say Paid'
        J.state['paid'] = True
    with J.step('stripe.three_d_secure', group='stripe') as facts:
        J.need('paid')
        page.goto(J.url(f'/console/events/{eid}/billing/'))
        pay_button(page, 'studio').click()
        with diagnosed(page, facts, J):
            stripe_checkout(page, CARD_3DS, email, J)
            facts['challenge'] = three_d_secure(page)
            page.wait_for_url(re.compile(r'/billing/'), timeout=90_000)
        info = wait_paid(J, eid, 'studio')
        facts['plan'] = info['plan']
    with J.step('stripe.portal', group='stripe') as facts:
        J.need('paid')
        page.goto(J.url(f'/console/events/{eid}/billing/'))
        form = page.locator('form[action$="/billing/portal/"]')
        assert form.count(), 'no customer portal button on Billing'
        form.first.locator('button').first.click()
        with diagnosed(page, facts):
            page.wait_for_url(re.compile(r'billing\.stripe\.com'), timeout=60_000)
        page.wait_for_load_state('load')  # not networkidle: Stripe's pages keep polling
        facts['portal'] = page.url.split('?')[0][:60]
    with J.step('stripe.emails', group='stripe') as facts:
        J.need('paid')
        rows = [r for r in J.api.call('GET', f'{J.token}/inspect/')['emails'] if r['to'] == email]
        kinds = sorted({r['kind'] for r in rows})
        facts['kinds'] = ', '.join(kinds)
        receipts = [r for r in rows if r['kind'] == 'receipt']
        assert len(receipts) >= 2, f'expected a receipt per payment in the Emails log, found {len(receipts)}'
        if getattr(J, 'staff_page', None) is not None and J.state.get('staff'):
            staff = J.page = J.staff_page
            staff.goto(J.url('/console/platform/emails/?q=' + email))
            facts['emails_page'] = email in staff.locator('main').inner_text()
            assert facts['emails_page'], 'the console Emails log doesn\'t list the organizer\'s receipts'
            J.page = page


# ---------------------------------------------------------------------------
# 6. Console edits, each checked through the attendees' bundle (as the phones will be)
# ---------------------------------------------------------------------------

def _loc(b, name):
    return next((loc for loc in b['locations'] if loc['name'] == name), None)


def _item(b, name):
    return next((i for i in b['schedule'] if i['name'] == name), None)


def console_edits(J, browser, *, skip_ai):
    page = J.page = J.org_page
    try:
        J.need('event_id')
    except Skip as exc:
        with J.step('console.edits', group='console'):
            raise exc
        return
    eid = J.state['event_id']
    att, preview = J.attendee, J.preview
    att.join(eid)
    stamp = datetime.now(TZ).strftime('%H%M%S')
    place, item = f'Journey info tent {stamp}', f'Journey test set {stamp}'

    def timed(what, check, timeout=90):
        seconds, b = att.wait_for(eid, check, what, timeout=timeout)
        return seconds

    # The phones (JOURNEY_APPS) join while the claim and payment steps run; the edits wait until they are in the
    # event, so each phone sees every change before the next one (the facts below name what to look for).
    if J.apps:
        apps_ready(J)

    with J.step('console.preview_join', group='console') as facts:
        token = (J.state.get('links') or {}).get('preview', '').split('?preview=')[-1]
        if not token:
            raise Skip('no preview link')
        from urllib.parse import unquote
        answer = preview.join(eid, unquote(token))
        facts['preview'] = answer.get('preview')
        assert answer.get('preview') is True, f'the preview join was not a preview: {answer}'
        J.state['preview'] = True
    with J.step('console.place_add_draft', group='console') as facts:
        facts['place'] = place
        page.goto(J.url(f'/console/events/{eid}/locations/new/'))
        page.fill('input[name=name]', place)
        page.fill('input[name=category]', 'Info')
        page.fill('input[name=latitude]', '32.75460')
        page.fill('input[name=longitude]', '-97.33120')
        page.locator('form[action$="/locations/new/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('^(Save|Add)', re.I)).first.click()
        page.wait_for_load_state()
        if J.state.get('preview'):
            seconds, _ = preview.wait_for(eid, lambda b: _loc(b, place), 'the draft on the preview phone', 60)
            facts['preview_seconds'] = seconds
        assert not _loc(att.bundle(eid), place), 'an unpublished place reached attendees'
        J.state['place'] = True
    with J.step('console.place_publish', group='console') as facts:
        J.need('place')
        facts['place'] = place
        facts['via'] = publish_changes(J, page, eid)
        facts['seconds'] = timed('the new place', lambda b: _loc(b, place))
    with J.step('console.place_edit_and_pin', group='console') as facts:
        J.need('place')
        facts.update(place=place, words='lantern kits')
        loc_id = _loc(att.bundle(eid), place)['id']
        page.goto(J.url(f'/console/events/{eid}/locations/{loc_id}/'))
        page.fill('textarea[name=description]', 'Maps, lost and found, and lantern kits.')
        page.fill('input[name=latitude]', '32.75510')
        page.fill('input[name=longitude]', '-97.33050')
        page.locator(f'form[action$="/locations/{loc_id}/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('^Save', re.I)).first.click()
        page.wait_for_load_state()
        publish_changes(J, page, eid)
        facts['seconds'] = timed('the edited place and its pin', lambda b: (
            (loc := _loc(b, place)) and 'lantern kits' in (loc.get('description') or '')
            and abs((loc.get('latitude') or 0) - 32.7551) < 1e-4))
    with J.step('console.place_hide', group='console') as facts:
        J.need('place')
        facts['place'] = place
        resp = csrf_post(page, f'/console/events/{eid}/locations/{_loc(att.bundle(eid), place)["id"]}/action/',
                         {'action': 'toggle_hidden'}, server=J.server)
        assert resp.status in (200, 302), f'hide: HTTP {resp.status}'
        publish_changes(J, page, eid)
        facts['seconds'] = timed('the hidden place gone', lambda b: not _loc(b, place))
        J.state['place_hidden_id'] = True
    with J.step('console.place_delete', group='console') as facts:
        J.need('place')
        facts['place'] = place
        page.goto(J.url(f'/console/events/{eid}/locations/'))
        row = page.locator('a', has_text=place)
        assert row.count(), 'the hidden place isn\'t listed in the console'
        href = row.first.get_attribute('href')
        loc_id = re.search(r'/locations/(\d+)/', href).group(1)
        resp = csrf_post(page, f'/console/events/{eid}/locations/{loc_id}/action/', {'action': 'delete'},
                         server=J.server)
        assert resp.status in (200, 302), f'delete: HTTP {resp.status}'
        publish_changes(J, page, eid)
        page.goto(J.url(f'/console/events/{eid}/locations/'))
        assert not page.locator('a', has_text=place).count(), 'the deleted place is still listed'
        facts['seconds'] = timed('the place gone', lambda b: not _loc(b, place))
    with J.step('console.item_add_edit', group='console') as facts:
        start = (datetime.now(TZ) + timedelta(hours=2)).replace(second=0, microsecond=0)
        facts['item'] = item
        page.goto(J.url(f'/console/events/{eid}/schedule/new/'))
        page.fill('input[name=name]', item)
        page.fill('input[name=start_time]', start.strftime('%Y-%m-%dT%H:%M'))
        page.locator('form[action$="/schedule/new/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('^(Save|Add)', re.I)).first.click()
        page.wait_for_load_state()
        publish_changes(J, page, eid)
        facts['add_seconds'] = timed('the new item', lambda b: _item(b, item))
        item_id = _item(att.bundle(eid), item)['id']
        moved = start + timedelta(minutes=45)
        facts['local_start'] = moved.strftime('%H:%M')  # event-local, what the phones show
        page.goto(J.url(f'/console/events/{eid}/schedule/{item_id}/'))
        page.fill('input[name=start_time]', moved.strftime('%Y-%m-%dT%H:%M'))
        page.fill('textarea[name=description]', 'Moved 45 minutes later by the journey.')
        page.locator(f'form[action$="/schedule/{item_id}/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('^Save', re.I)).first.click()
        page.wait_for_load_state()
        publish_changes(J, page, eid)
        want = moved.astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M')
        facts['time_seconds'] = timed('the item\'s new time', lambda b: (
            (i := _item(b, item)) and i['start_time'].startswith(want)))
        J.state['item_id'] = item_id
    with J.step('console.item_hide_delete', group='console') as facts:
        J.need('item_id')
        item_id = J.state['item_id']
        facts['item'] = item
        resp = csrf_post(page, f'/console/events/{eid}/schedule/{item_id}/action/', {'action': 'toggle_hidden'},
                         server=J.server)
        assert resp.status in (200, 302), f'hide: HTTP {resp.status}'
        publish_changes(J, page, eid)
        facts['hide_seconds'] = timed('the hidden item gone', lambda b: not _item(b, item))
        resp = csrf_post(page, f'/console/events/{eid}/schedule/{item_id}/action/', {'action': 'delete'},
                         server=J.server)
        assert resp.status in (200, 302), f'delete: HTTP {resp.status}'
        publish_changes(J, page, eid)
    with J.step('console.existing_item_time', group='console') as facts:
        b = att.bundle(eid)
        target = next((i for i in b['schedule'] if i.get('start_time')), None)
        if not target:
            raise Skip('no timed item to move')
        page.goto(J.url(f'/console/events/{eid}/schedule/{target["id"]}/'))
        field = page.locator('input[name=start_time]')
        old = datetime.fromisoformat(field.input_value())
        new = old + timedelta(minutes=15)
        facts.update(item=target['name'], local_start=new.strftime('%H:%M'))  # the field is event-local
        field.fill(new.strftime('%Y-%m-%dT%H:%M'))
        page.locator(f'form[action$="/schedule/{target["id"]}/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('^Save', re.I)).first.click()
        page.wait_for_load_state()
        publish_changes(J, page, eid)
        tz = ZoneInfo(b['event'].get('timezone') or 'America/Chicago')
        want = new.replace(tzinfo=tz).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M')
        facts['seconds'] = timed('the moved time', lambda bb: any(
            i['id'] == target['id'] and i['start_time'].startswith(want) for i in bb['schedule']))
    with J.step('console.theme', group='console') as facts:
        facts['primary'] = '#1B5E20'
        page.goto(J.url(f'/console/events/{eid}/theme/'))
        page.fill('input[name=light_primary]', '#1B5E20')
        page.fill('input[name=dark_primary]', '#81C784')
        page.locator('form[action$="/theme/"] button:not([type=button]):not([type=reset])').filter(
            has_text=re.compile('save colours', re.I)).first.click()
        page.wait_for_load_state()
        publish_changes(J, page, eid)
        facts['seconds'] = timed('the theme colour', lambda b: (
            ((b['event'].get('theme') or {}).get('light') or {}).get('primary', '').upper() == '#1B5E20'))
    with J.step('console.tabs', group='console') as facts:
        facts.update(hidden_tab='locations', default_tab='schedule')
        page.goto(J.url(f'/console/events/{eid}/display/'))
        form = page.locator('form[action$="/display/"]').first
        custom = form.locator('input[name=customize_tabs]')
        if not custom.is_checked():
            custom.check()
        for tab in ('map', 'schedule', 'notifications'):
            box = form.locator(f'input[name=tabs][value={tab}]').first
            if box.count() and not box.is_checked():
                box.check()
        box = form.locator('input[name=tabs][value=locations]').first
        if box.count() and box.is_checked():
            box.uncheck()
        form.locator('select[name=default_tab]').select_option('schedule')
        autosaved(page)  # the App layout form saves as it changes (no Save button)
        publish_changes(J, page, eid)
        facts['seconds'] = timed('the tabs', lambda b: (b['display'].get('default_tab') == 'schedule'
                                                        and 'locations' not in b['display'].get('tabs', [])))
    with J.step('console.ask_attnd', group='console') as facts:
        if skip_ai:
            raise Skip('skip_ai')
        b = att.bundle(eid)
        target = next((loc for loc in b['locations'] if loc['name'] != place), None)
        if not target:
            raise Skip('no place for the chat to edit')
        words = f'Lantern kits {stamp}'
        facts.update(place=target['name'], words=words)
        page.goto(J.url(f'/console/assistant/?event={eid}'))
        box = page.locator('textarea[name=goal]').first
        box.fill(f'Change the short description (snippet) of the place "{target["name"]}" to exactly: {words}. '
                 'Change nothing else.')
        box.press('Enter')
        started = time.monotonic()
        run = {}
        while time.monotonic() - started < 180:
            runs = page.request.get(J.url('/console/agent/runs/')).json().get('runs', [])
            run = runs[0] if runs else {}
            if run and not run.get('active') and run.get('status') not in ('running', 'queued'):
                break
            if run.get('status') == 'waiting_confirmation':
                confirm = page.locator('[data-confirm-yes], button:has-text("Confirm")')
                if confirm.count():
                    confirm.first.click()
            time.sleep(3)
        facts.update(status=run.get('status'), seconds=round(time.monotonic() - started))
        assert run.get('status') in ('done', 'finished', 'completed'), f'the chat run ended {run.get("status")}: ' \
                                                                        f'{run.get("summary", "")[:200]}'
        publish_changes(J, page, eid)
        facts['bundle_seconds'] = timed('the chat\'s edit', lambda bb: any(
            words.lower() in ((loc.get('snippet') or '') + (loc.get('description') or '')).lower()
            for loc in bb['locations']))
    note = f'Journey update {stamp}'
    with J.step('console.notify_now', group='console') as facts:
        facts['title'] = note
        page.goto(J.url(f'/console/events/{eid}/notifications/'))
        form = page.locator(f'form[action$="/events/{eid}/notifications/"]').first
        form.locator('input[name=title]').fill(note)
        form.locator('textarea[name=body]').fill('Lantern kits are at the info booth.')
        form.locator('input[name=when][value=now]').check()
        confirm_click(page, form.locator('button:not([type=button]):not([type=reset])').first)
        facts['seconds'] = timed('the sent update', lambda b: any(n['title'] == note for n in b['notifications']))
    with J.step('console.notify_scheduled', group='console') as facts:
        facts['title'] = note + ' (scheduled)'
        later = datetime.now(TZ).replace(second=0, microsecond=0) + timedelta(hours=3)
        later += timedelta(minutes=-later.minute % 10)  # the field's step is 10 minutes
        page.goto(J.url(f'/console/events/{eid}/notifications/'))
        form = page.locator(f'form[action$="/events/{eid}/notifications/"]').first
        form.locator('input[name=title]').fill(note + ' (scheduled)')
        form.locator('textarea[name=body]').fill('The closing parade starts at the courthouse steps.')
        form.locator('input[name=when][value=later]').check()
        form.locator('input[name=send_time]').fill(later.strftime('%Y-%m-%dT%H:%M'))
        confirm_click(page, form.locator('button:not([type=button]):not([type=reset])').first)
        errors = ' '.join(page.locator('.field__error, .errorlist').all_inner_texts())[:300]
        page.goto(J.url(f'/console/events/{eid}/notifications/'))
        assert (note + ' (scheduled)') in page.locator('main').inner_text(), \
            f'the scheduled update isn\'t listed {errors or messages(page)}'
        time.sleep(3)
        assert not any(n['title'].endswith('(scheduled)') for n in att.bundle(eid)['notifications']), \
            'a scheduled update reached attendees early'
    with J.step('console.notify_urgent', group='console') as facts:
        facts['title'] = note + ' (urgent)'
        page.goto(J.url(f'/console/events/{eid}/notifications/'))
        form = page.locator(f'form[action$="/events/{eid}/notifications/"]').first
        form.locator('input[name=title]').fill(note + ' (urgent)')
        form.locator('textarea[name=body]').fill('Gates moved to Main St at 3rd St.')
        form.locator('input[name=when][value=now]').check()
        form.locator('input[name=urgent]').check()
        confirm_click(page, form.locator('button:not([type=button]):not([type=reset])').first)
        facts['seconds'] = timed('the urgent update', lambda b: any(
            n['title'] == note + ' (urgent)' and n.get('priority') == 'urgent' for n in b['notifications']))


# ---------------------------------------------------------------------------
# 6b. During the event: live changes, a real urgent push, offline (phase 4)
# ---------------------------------------------------------------------------

def _save_item(J, page, eid, name, start, end=None, item_id=None, description=None):
    """Add (or edit) an item through the console form (event-local times), publish, return its id from the bundle."""
    path = f'/console/events/{eid}/schedule/{item_id}/' if item_id else f'/console/events/{eid}/schedule/new/'
    page.goto(J.url(path))
    page.fill('input[name=name]', name)
    page.fill('input[name=start_time]', start.strftime('%Y-%m-%dT%H:%M'))
    if end is not None:
        page.fill('input[name=end_time]', end.strftime('%Y-%m-%dT%H:%M'))
    if description is not None:
        page.fill('textarea[name=description]', description)
    action = f'/schedule/{item_id}/' if item_id else '/schedule/new/'
    page.locator(f'form[action$="{action}"] button:not([type=button]):not([type=reset])').filter(
        has_text=re.compile('^(Save|Add)', re.I)).first.click()
    page.wait_for_load_state()
    publish_changes(J, page, eid)


def send_now(J, page, eid, title, body, *, urgent=False):
    page.goto(J.url(f'/console/events/{eid}/notifications/'))
    form = page.locator(f'form[action$="/events/{eid}/notifications/"]').first
    form.locator('input[name=title]').fill(title)
    form.locator('textarea[name=body]').fill(body)
    form.locator('input[name=when][value=now]').check()
    if urgent:
        form.locator('input[name=urgent]').check()
    confirm_click(page, form.locator('button:not([type=button]):not([type=reset])').first)


def live_event(J, browser):
    """The event is live (its test site opens an hour before the run): an organizer changes it while attendees follow
    (docs/system/journey.md → During the event). Two items around now that each phone puts in My schedule (so the Live
    Update / Live Activity follows them and reminders are set), one moved, one cancelled, an urgent announcement (a
    real push to the phones on dev: events/push.py `journey_pushes`), then each phone goes offline, the organizer
    changes something meanwhile, and the phone catches up once back online."""
    page = J.org_page
    try:
        J.need('event_id')
    except Skip as exc:
        with J.step('live.setup', group='live'):
            raise exc
        return
    eid, att = J.state['event_id'], J.attendee
    attended = attended_join(J)
    stamp = datetime.now(TZ).strftime('%H%M%S')
    now_item, soon_item = f'Journey live set {stamp}', f'Journey next set {stamp}'
    timed = lambda what, check, timeout=90: att.wait_for(eid, check, what, timeout=timeout)[0]  # noqa: E731
    with J.step('live.setup', group='live') as facts:
        J.promote_ready()
        base = datetime.now(TZ).replace(second=0, microsecond=0)
        soon = base + timedelta(minutes=25)
        _save_item(J, page, eid, now_item, base - timedelta(minutes=10), base + timedelta(minutes=50))
        _save_item(J, page, eid, soon_item, soon, soon + timedelta(minutes=45))
        facts.update(now_item=now_item, soon_item=soon_item, local_start=soon.strftime('%H:%M'),
                     now_start=(base - timedelta(minutes=10)).strftime('%H:%M'))
        facts['seconds'] = timed('both live items', lambda b: _item(b, now_item) and _item(b, soon_item))
        b = att.bundle(eid)
        J.state['live'] = {'now': _item(b, now_item)['id'], 'soon': _item(b, soon_item)['id'], 'soon_start': soon}
    with J.step('live.item_move', group='live') as facts:
        J.need('live')
        live = J.state['live']
        moved = live['soon_start'] + timedelta(minutes=30)
        facts.update(item=soon_item, local_start=moved.strftime('%H:%M'))
        _save_item(J, page, eid, soon_item, moved, moved + timedelta(minutes=45), item_id=live['soon'],
                   description='Moved 30 minutes later during the event by the journey.')
        want = moved.astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M')
        facts['seconds'] = timed('the moved live item', lambda b: (
            (i := _item(b, soon_item)) and i['start_time'].startswith(want)))
    with J.step('live.item_cancel', group='live') as facts:
        J.need('live')
        facts['item'] = now_item
        resp = csrf_post(page, f'/console/events/{eid}/schedule/{J.state["live"]["now"]}/action/',
                         {'action': 'delete'}, server=J.server)
        assert resp.status in (200, 302), f'delete: HTTP {resp.status}'
        publish_changes(J, page, eid)
        facts['seconds'] = timed('the cancelled item gone', lambda b: not _item(b, now_item))
    note = f'Journey live {stamp}'
    with J.step('live.urgent', group='live') as facts:
        facts.update(title=note + ' (urgent)', urgent=True)
        send_now(J, page, eid, note + ' (urgent)', 'The lantern parade now starts at the courthouse steps.',
                 urgent=True)
        facts['seconds'] = timed('the urgent announcement', lambda b: any(
            n['title'] == note + ' (urgent)' and n.get('priority') == 'urgent' for n in b['notifications']))
        facts['devices'] = journey_devices(J)
        if attended:
            facts['owner_phone'] = device_wait(J, ('device.urgent', 'device.push'), 120)
    with J.step('live.offline', group='live') as facts:
        # Each phone goes offline and opens the event from what it stored (its `app.offline` mark); then the organizer
        # sends an update and renames an item; back online, each phone must catch up (its `live.offline` mark).
        if J.apps:
            got = J.wait_apps('app.offline', 240)
            facts.update({f'{app}_offline': status for app, status in got.items()})
        title = note + ' (while offline)'
        renamed = soon_item + ' (moved)'
        facts.update(title=title, item=renamed)
        send_now(J, page, eid, title, 'Sent while your phone was offline.')
        _save_item(J, page, eid, renamed, J.state.get('live', {}).get('soon_start', datetime.now(TZ))
                   + timedelta(minutes=30), item_id=J.state.get('live', {}).get('soon'))
        facts['seconds'] = timed('the offline edits', lambda b: _item(b, renamed) and any(
            n['title'] == title for n in b['notifications']))
    if attended:
        attended_marks(J)


ATTEND_TIMEOUT = int(os.getenv('JOURNEY_ATTEND_TIMEOUT') or 900)


def _device_marks(J):
    return {m['step']: m for m in J.api.call('GET', f'{J.token}/marks/')['marks'] if m['participant'] == 'device'}


def device_wait(J, steps, timeout):
    """Wait for the owner's phone to post one of `steps` (done); 'step: status' or 'not seen in N s'."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        got = _device_marks(J)
        for step in steps:
            if got.get(step, {}).get('status') in FINISHED:
                return f'{step}: {got[step]["status"]} after {round(time.monotonic() - started)} s'
        time.sleep(3)
    return f'not seen in {timeout} s'


def attended_join(J):
    """An attended run (workflow input `attended`): the owner scans the run's QR with their own phone (a dev,
    TestFlight or Play internal build) and the run waits for it (docs/system/journey.md → Attended runs). False when
    the run isn't attended or no phone joined in time."""
    run = J.api.get(J.token)
    if not (run.get('options') or {}).get('attended'):
        return False
    with J.step('attended.join', group='attended') as facts:
        links = run.get('attend') or {}
        facts.update(page=links.get('page', ''))
        print(f'  Attended run: open {links.get("page")} and scan its QR with your phone')
        got = device_wait(J, ('device.joined',), ATTEND_TIMEOUT)
        facts['joined'] = got
        if got.startswith('not seen'):
            raise Skip(f'no phone joined within {ATTEND_TIMEOUT} s: the run goes on without it')
        J.state['attended'] = True
    return bool(J.state.get('attended'))


def attended_marks(J):
    """What the owner's phone reported: it joined, got the urgent push and showed it on the Lock Screen follow."""
    with J.step('attended.marks', group='attended') as facts:
        got = _device_marks(J)
        facts.update({step: m['status'] for step, m in got.items()})
        missing = [s for s in ('device.joined', 'device.urgent') if got.get(s, {}).get('status') != 'done']
        assert not missing, f'the phone didn\'t report {", ".join(missing)} (it reported {", ".join(got) or "nothing"})'


def journey_devices(J):
    """The run's phones as the server has them (inspect → devices): 'android:token', 'ios:no token'…, for the facts."""
    try:
        rows = J.api.call('GET', f'{J.token}/inspect/').get('devices', [])
    except Exception as exc:  # informational
        return f'not read: {exc}'[:120]
    return ', '.join(f'{d["device"]}:{"token" if d["push_token"] else "no token"}'
                     f'{"+la" if d.get("live_activity_token") else ""}' for d in rows if d.get('event'))[:300]


# ---------------------------------------------------------------------------
# 7. Afterwards
# ---------------------------------------------------------------------------

def apps_ready(J):
    """Before the console edits: the first phone that has joined and walked the app (its `app.ready` mark). The edits
    go ahead with the ready phones; one still joining is `late`: the edits wait for it once it is ready, and it checks
    the ones made meanwhile as they are now (docs/system/journey.md → Participant protocol)."""
    timeout = int(os.getenv('JOURNEY_APP_READY_TIMEOUT') or 1800)
    with J.step('apps.ready', group='apps') as facts:
        got = J.wait_apps('app.ready', timeout, first=True)
        facts.update(got)
        ready = [app for app, status in got.items() if status in FINISHED]
        for app in ready:
            J.apps[app]['ready'] = True
        late = [app for app, status in got.items() if status == 'late']
        gone = {app: status for app, status in got.items() if status.startswith('no participant')}
        timed_out = [app for app, status in got.items() if status == 'timeout']
        for app in [*timed_out, *gone]:
            J.apps[app]['active'] = False
        if late:
            facts['late'] = ', '.join(late)
        if ready:
            if late or gone or timed_out:
                print(f'  (going ahead with {", ".join(ready)}; still joining: {", ".join(late) or "none"}; '
                      f'left behind: {", ".join([*timed_out, *gone]) or "none"})')
        else:
            # Skipped, not failed: no phone is ready; the edits go ahead and a phone that gets ready later catches up.
            raise Skip('; '.join([f'{app}: {why}' for app, why in gone.items()] +
                                 ([f'{", ".join(timed_out)} not ready within {timeout} s'] if timed_out else [])) +
                       ': the edits go ahead without them')


def apps_done(J):
    """Before the health step: every phone has finished (its `participant.done` mark), so the health window holds
    their requests too. A phone that joined late is still checking: it is waited for while its job runs (the whole run
    waits for that job anyway). Never fails the web job: each phone's job reports its own result."""
    timeout = int(os.getenv('JOURNEY_APP_DONE_TIMEOUT') or 1800)
    if not any(state['active'] for state in J.apps.values()):
        timeout = min(timeout, 120)  # the phones already fell behind: a short last look
    with J.step('apps.done', group='apps') as facts:
        got = J.wait_apps('participant.done', timeout, only_active=False)
        facts.update(got)
        late = [f'{app} not finished within {timeout} s' for app, status in got.items() if status == 'timeout'] + \
            [f'{app}: {status}' for app, status in got.items() if status.startswith('no participant')]
        if late:
            raise Skip('; '.join(late))


def health(J):
    with J.step('after.health', group='after') as facts:
        h = J.api.call('GET', f'{J.token}/health/')
        J.health = h
        facts.update(new_error_groups=len(h['new_error_groups']), failed_jobs=len(h['failed_jobs']),
                     crash_reports=len(h['crash_reports']), recurring=len(h['recurring_error_groups']))
        problems = [f'new error: {g["title"][:80]} ({g["where"]})' for g in h['new_error_groups']] + \
                   [f'failed job: {j["name"]} {j["detail"][:80]}' for j in h['failed_jobs']] + \
                   [f'crash report: {r["platform"]} {r["summary"][:60]}' for r in h['crash_reports']]
        assert not problems, '; '.join(problems)[:600]
