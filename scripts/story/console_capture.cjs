#!/usr/bin/env node
// "See it work" console captures (docs/web/see-it-work-story.md): the organizer track against a local story server
// (scripts/story/console_server.py: recorded AI, no AI calls).
//
//   uv run python scripts/story/console_server.py &       # port 8791
//   node scripts/story/console_capture.cjs <out dir>       # → <out>/web/<track>/<step>.png, .dark.png, .elements.json
//
// Steps (the story files' console.page): paste → import → review → (the event goes live: attendee/poster) → chat →
// publish → phones. Playwright (Chromium) at 1440×900, device scale 2, light, and each step again in dark
// (<step>.dark.png, the same page under prefers-color-scheme: dark; not the printed poster). No screen video:
// Chromium's recorder stalls screenshots once the chat has run; the organizer clip is made from these stills. Each PNG gets
// its element boxes ({id, x, y, w, h} in percent) from the selectors in ELEMENTS. Env: STORY_BASE (default
// http://127.0.0.1:8791), STORY_EMAIL / STORY_PASSWORD (the server's story account), PLAYWRIGHT_BROWSERS_PATH.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const BASE = process.env.STORY_BASE || 'http://127.0.0.1:8791';
const EMAIL = process.env.STORY_EMAIL || 'story@example.org';
const PASSWORD = process.env.STORY_PASSWORD || 'see-it-work-story';
const SITE = 'https://example.org/fort-worth-food-and-music-festival';
const ASK = 'Add Taco Row next to the main stage';
const VIEWPORT = { width: 1440, height: 900 };

const out = path.resolve(process.argv[2] || 'build/story');
const dirs = { organizer: path.join(out, 'web', 'organizer'), attendee: path.join(out, 'web', 'attendee') };
Object.values(dirs).forEach((d) => fs.mkdirSync(d, { recursive: true }));

// Element boxes per step: the story file's highlight element → a selector on that page.
const ELEMENTS = {
  poster: { 'poster.code': 'img[alt="QR code"]' },
  paste: { composer: 'form:has(textarea[name="ai-urls"])' },
  import: { 'import.steps': '.job, main .card, main section' },
  review: { 'review.changes': 'main' },
  chat: { 'chat.card': '#agent' },
  publish: { publish: 'form[action$="/changes/publish/"] button, button:has-text("Publish")' },
  phones: { 'phones.after': '[data-story="phones.after"]', 'phones.before': '[data-story="phones.before"]' },
};

async function boxes(page, step) {
  const found = [];
  for (const [id, selector] of Object.entries(ELEMENTS[step] || {})) {
    const box = await page.locator(selector).first().boundingBox().catch(() => null);
    if (!box || box.width < 2 || box.height < 2) continue;
    const vw = VIEWPORT.width, vh = VIEWPORT.height;
    const x = Math.max(0, box.x), y = Math.max(0, box.y);
    const w = Math.min(vw, box.x + box.width) - x, h = Math.min(vh, box.y + box.height) - y;
    if (w <= 1 || h <= 1) continue;
    const pct = (v, t) => Math.round((v / t) * 10000) / 100;
    found.push({ id, x: pct(x, vw), y: pct(y, vh), w: pct(w, vw), h: pct(h, vh) });
  }
  return found;
}

async function shot(page, step, { track = 'organizer', dark = true } = {}) {
  const dir = dirs[track];
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(dir, `${step}.png`), caret: 'hide', timeout: 90000 });
  fs.writeFileSync(path.join(dir, `${step}.elements.json`), JSON.stringify(await boxes(page, step), null, 2));
  if (dark) {
    // The same page in dark (the console follows prefers-color-scheme): the page shows it in dark mode.
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.waitForTimeout(500);
    await page.screenshot({ path: path.join(dir, `${step}.dark.png`), caret: 'hide', timeout: 90000 });
    await page.emulateMedia({ colorScheme: 'light' });
    await page.waitForTimeout(200);
  }
  console.log(`  ${track}/${step}.png${dark ? ' (+ dark)' : ''}`);
}

async function bundle(request, eventId) {
  const res = await request.get(`${BASE}/api/v2/events/${eventId}/bundle/`, {
    headers: { Authorization: `Bearer ${process.env.STORY_API_KEY || 'story-key'}` },
  });
  return res.ok() ? res.json() : null;
}

// The phone pair: the attendees' bundle before and after Publish, drawn as the app's Places list (our own HTML).
function phonesHtml(before, after) {
  const esc = (s) => String(s || '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const names = new Set(((before && before.locations) || []).map((l) => l.name));
  const phone = (b, label, key) => {
    const rows = ((b && b.locations) || []).slice().sort((a, c) => (names.has(a.name) ? 1 : 0) - (names.has(c.name) ? 1 : 0)
      || 0).slice(0, 9).map((l) => {
      const fresh = key === 'after' && !names.has(l.name);
      return `<li class="${fresh ? 'new' : ''}"><b>${esc(l.name)}</b><span>${esc(l.category)}${l.snippet ? ' · ' + esc(l.snippet) : ''}</span>${fresh ? '<em>New</em>' : ''}</li>`;
    }).join('');
    return `<figure data-story="phones.${key}"><div class="phone"><div class="bar">9:41</div><h2>${esc(b && b.event && b.event.name)}</h2>
      <h3>Places</h3><ul>${rows}</ul></div><figcaption>${label}</figcaption></figure>`;
  };
  return `<!doctype html><meta charset="utf-8"><style>
    body{margin:0;height:100vh;display:flex;gap:96px;align-items:center;justify-content:center;
      background:linear-gradient(160deg,#431F86,#7B4FD6);font:16px system-ui,-apple-system,sans-serif}
    figure{margin:0;text-align:center;color:#fff}figcaption{margin-top:18px;font-weight:600;font-size:20px}
    .phone{width:340px;height:700px;background:#fff;border-radius:44px;padding:18px 18px;box-sizing:border-box;
      box-shadow:0 30px 60px rgba(0,0,0,.35);text-align:left;color:#1b1530;overflow:hidden;border:10px solid #1b1530}
    .bar{font-weight:600;font-size:13px;padding:2px 10px 10px}h2{font-size:20px;margin:4px 8px}
    h3{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:#6b6585;margin:16px 8px 6px}
    ul{list-style:none;margin:0;padding:0}li{padding:10px;border-radius:14px;margin:2px 0;position:relative}
    li b{display:block;font-size:15px}li span{font-size:12.5px;color:#6b6585}
    li.new{background:#F3EDFF;outline:2px solid #7B4FD6}li em{position:absolute;right:10px;top:12px;font-style:normal;
      font-size:11px;font-weight:700;color:#fff;background:#7B4FD6;border-radius:99px;padding:2px 8px}
    @media (prefers-color-scheme: dark){body{background:linear-gradient(160deg,#160A2E,#2E1A5C)}
      .phone{background:#16121f;color:#ece8f6;border-color:#000}h3,li span{color:#a59fbd}li.new{background:#2a1f45}}
  </style>${phone(before, 'Before', 'before')}${phone(after, 'After Publish', 'after')}`;
}

async function main() {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: VIEWPORT, deviceScaleFactor: 2, colorScheme: 'light', locale: 'en-US', timezoneId: 'America/Chicago',
  });
  // The overview's one-time "stays in sync with your website" dialog counts as seen (a person would dismiss it).
  await context.addInitScript(() => {
    const get = Storage.prototype.getItem;
    Storage.prototype.getItem = function (key) { return String(key).startsWith('attnd.syncNotice.') ? '1' : get.call(this, key); };
  });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);

  await page.goto(`${BASE}/accounts/login/`);
  await page.fill('#id_username', EMAIL);
  await page.fill('#id_password', PASSWORD);
  await Promise.all([page.waitForNavigation(), page.click('form button')]);
  if (page.url().includes('/accounts/login')) throw new Error('sign-in failed (is the story server running?)');

  // 1. paste: the website in the new-event form.
  await page.goto(`${BASE}/console/new/`);
  await page.locator('textarea[name="ai-urls"]').pressSequentially(SITE, { delay: 25 });
  await shot(page, 'paste');

  // 2. import: the job page with its steps, mid-way.
  const [created] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/console/new/') && r.request().method() === 'POST'),
    page.getByRole('button', { name: /Create with AI/ }).click(),
  ]);
  const task = (await created.json().catch(() => ({}))).task || {};
  const jobId = task.id || (task.url || '').match(/jobs\/([0-9a-f-]+)/)?.[1];
  if (jobId) await page.goto(`${BASE}/console/jobs/${jobId}/`);
  await page.waitForTimeout(4800);
  if (/\/jobs\//.test(page.url())) await shot(page, 'import');

  // 3. review: the new event's page once the import is done (the job page moves on by itself).
  let eventId = null;
  for (let i = 0; i < 90 && !eventId; i++) {
    const status = jobId ? await page.request.get(`${BASE}/console/jobs/${jobId}/?format=json`).then((r) => r.json()).catch(() => ({})) : {};
    if (status.status === 'failed') throw new Error(`the import failed: ${status.error}`);
    eventId = (status.redirect || '').match(/events\/(\d+)\//)?.[1] || null;
    if (!eventId) await page.waitForTimeout(1000);
  }
  if (!eventId) throw new Error(`the import didn't finish (task ${JSON.stringify(task)})`);
  await page.goto(`${BASE}/console/events/${eventId}/`);
  await page.waitForLoadState('networkidle');
  await shot(page, 'review');
  if (!fs.existsSync(path.join(dirs.organizer, 'import.png'))) console.warn('  (the import finished before its capture)');

  // The event goes live first (attendees get the published copy; the chat's change waits for Publish).
  await publishEvent(page, eventId);
  const before = await bundle(page.request, eventId);

  // The attendee track's poster: the live event's printable poster (its QR code and event code); paper, so light only.
  await page.goto(`${BASE}/console/events/${eventId}/poster/`);
  await page.waitForLoadState('networkidle');
  await page.addStyleTag({ content: '.tools{display:none!important}' });  // the page's Print / paper links
  await shot(page, 'poster', { track: 'attendee', dark: false });

  // 4. chat: Ask Attnd adds Taco Loco (the scripted model calls the real add_location tool).
  await page.goto(`${BASE}/console/events/${eventId}/`);
  await openChat(page);
  const box = page.locator('#agent-input');
  await box.waitFor({ state: 'visible' });
  await box.focus();
  await box.pressSequentially(ASK, { delay: 30 });
  await page.keyboard.press('Enter');
  await page.getByText('Taco Row').last().waitFor({ timeout: 60000 }).catch(() => console.warn('  (no Taco Row in the chat)'));
  await page.waitForTimeout(2500);
  await shot(page, 'chat');

  // 5. publish: Publish the unpublished change.
  await page.goto(`${BASE}/console/events/${eventId}/`);
  await page.waitForLoadState('networkidle');
  const close = page.locator('[data-agent-close]').first();
  if (await close.isVisible().catch(() => false)) await close.click();
  const publish = page.locator('form[action$="/changes/publish/"] button').first();
  await publish.waitFor({ timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(600);
  await shot(page, 'publish');
  if (await publish.count()) {
    await publish.click();
    const confirm = page.locator('[data-confirm-yes]').first();
    await confirm.waitFor({ timeout: 5000 }).catch(() => {});
    if (await confirm.isVisible().catch(() => false)) await confirm.click();
    await page.waitForTimeout(2000);
  } else {
    console.warn('  (no Publish changes button; publishing through the page)');
  }
  const after = await bundle(page.request, eventId);

  // 6. phones: the attendees' bundle before and after.
  await page.setContent(phonesHtml(before, after));
  await page.waitForTimeout(800);
  await shot(page, 'phones');
  if (!(after && (after.locations || []).some((l) => l.name === 'Taco Row'))) console.warn('  (Taco Row is not in the published bundle)');

  await context.close();
  await browser.close();
  console.log(`Console captures in ${path.join(out, 'web')}`);
}

async function publishEvent(page, eventId) {
  // The console's own Publish (the event's status); a POST through the page keeps its CSRF token.
  const res = await page.evaluate(async (id) => {
    const token = document.querySelector('input[name=csrfmiddlewaretoken]')?.value
      || document.cookie.match(/csrftoken=([^;]+)/)?.[1] || '';
    const r = await fetch(`/console/events/${id}/status/`, {
      method: 'POST', headers: { 'X-CSRFToken': token }, body: new URLSearchParams({ csrfmiddlewaretoken: token, action: 'publish' }),
    });
    return r.status;
  }, eventId);
  if (res >= 400) console.warn(`  (publishing the event answered ${res})`);
}

async function openChat(page) {
  const button = page.getByRole('button', { name: /Ask Attnd/ }).last();
  if (await button.isVisible().catch(() => false)) await button.click();
  await page.waitForTimeout(800);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
