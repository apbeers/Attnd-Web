#!/usr/bin/env node
// The platform graph's console screenshots (docs/system/platform-graph.md → Screens): each console page of the plan
// console_screens.py wrote, signed in as the story account, at 1440 px wide in light, from the top of the page (at most
// 2400 px of it; a first-visit explainer dialog closed), with the box of the first instance of every console component on it ({id: "component:<name>", x, y,
// w, h} in percent of the image).
//
//   uv run python scripts/story/console_screens.py build/screens/plan.json &   # port 8791
//   node scripts/story/console_screens.cjs build/screens/plan.json build/screens/web   # → <page>.png + .elements.json
//
// Env: STORY_BASE (default http://127.0.0.1:8791), STORY_EMAIL / STORY_PASSWORD, PLAYWRIGHT_BROWSERS_PATH.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const BASE = process.env.STORY_BASE || 'http://127.0.0.1:8791';
const EMAIL = process.env.STORY_EMAIL || 'story@example.org';
const PASSWORD = process.env.STORY_PASSWORD || 'see-it-work-story';
const WIDTH = 1440;
const MAX_HEIGHT = 2400;

const plan = JSON.parse(fs.readFileSync(process.argv[2] || 'build/screens/plan.json', 'utf8'));
const out = path.resolve(process.argv[3] || 'build/screens/web');
fs.mkdirSync(out, { recursive: true });

// Every console component on the page (class component--<name>), its first instance, in page coordinates.
function componentBoxes() {
  const seen = new Set();
  const found = [];
  for (const el of document.querySelectorAll('.component')) {
    const name = [...el.classList].find((c) => c.startsWith('component--'));
    if (!name || seen.has(name)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    seen.add(name);
    found.push({ id: 'component:' + name.slice('component--'.length), x: r.left + scrollX, y: r.top + scrollY,
      w: r.width, h: r.height });
  }
  return { found };
}

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: WIDTH, height: 900 }, deviceScaleFactor: 1,
    colorScheme: 'light', reducedMotion: 'reduce' });
  const page = await context.newPage();
  await page.goto(`${BASE}/accounts/login/`);
  await page.fill('#id_username', EMAIL);
  await page.fill('#id_password', PASSWORD);
  await Promise.all([page.waitForNavigation(), page.click('form button')]);
  if (page.url().includes('/accounts/login')) throw new Error('sign-in failed (is the screens server running?)');
  let failed = 0;
  for (const p of plan.pages) {
    try {
      const res = await page.goto(BASE + p.path, { waitUntil: 'networkidle', timeout: 60000 });
      if (!res || res.status() >= 400) throw new Error(`HTTP ${res ? res.status() : '?'}`);
      await page.waitForTimeout(400);
      // A first-visit explainer (a modal <dialog>) would cover the page: close it.
      await page.evaluate(() => document.querySelectorAll('dialog[open]').forEach((d) => d.close()));
      // The window as tall as the page (up to MAX_HEIGHT), so fixed parts sit where a reader sees them.
      const height = await page.evaluate(() => document.documentElement.scrollHeight);
      const h = Math.min(height, MAX_HEIGHT);
      await page.setViewportSize({ width: WIDTH, height: h });
      await page.waitForTimeout(300);
      const { found } = await page.evaluate(componentBoxes);
      await page.screenshot({ path: path.join(out, `${p.id}.png`), caret: 'hide', timeout: 90000 });
      await page.setViewportSize({ width: WIDTH, height: 900 });
      const pct = (v, t) => Math.round((v / t) * 10000) / 100;
      const boxes = found.filter((b) => b.y < h).map((b) => ({ id: b.id, x: pct(Math.max(0, b.x), WIDTH),
        y: pct(b.y, h), w: pct(Math.min(b.w, WIDTH - b.x), WIDTH), h: pct(Math.min(b.h, h - b.y), h) }));
      fs.writeFileSync(path.join(out, `${p.id}.elements.json`), JSON.stringify(boxes, null, 2));
      console.log(`  ${p.id}: ${p.path} (${boxes.length} components)`);
    } catch (e) {
      failed += 1;
      console.log(`  ${p.id}: ${p.path} failed: ${e.message}`);
    }
  }
  await browser.close();
  if (failed === plan.pages.length) process.exit(1);
})().catch((e) => { console.error(e); process.exit(1); });
