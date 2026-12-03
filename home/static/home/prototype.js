/* The clickable prototype (/see-it-work/try/ and pitch pages, Dec 3, 2026): the real screenshots of the latest screens
   capture in a phone frame. Tapping a glowing box goes to the screen it opens, the tab row switches tabs, Back goes
   back, the list jumps to any screen. Real buttons, so it works with a keyboard; with reduced motion nothing pulses.
   Without this script the page shows the plain gallery. Data: the apps as JSON (json_script) in
   home/_prototype.html (home/prototype.py). Each tap fires a "proto:tap" event on the prototype (pitch.js counts it;
   on /see-it-work/try/ it is counted here as try_tap). */
(function () {
  document.querySelectorAll('[data-proto]').forEach((root) => {
    const source = root.querySelector('script[type="application/json"]');
    if (!source) return;
    let data;
    try { data = JSON.parse(source.textContent); } catch (e) { return; }
    const apps = {};
    (Array.isArray(data) ? data : []).forEach((a) => { apps[a.id] = a; });
    if (!Object.keys(apps).length) return;
    const $ = (sel) => root.querySelector(sel);
    const live = $('[data-proto-live]');
    const gallery = $('[data-proto-gallery]');
    const screenEl = $('[data-proto-screen]');
    const img = $('[data-proto-img]');
    const tapsEl = $('[data-proto-taps]');
    const blank = $('[data-proto-blank]');
    const blankTitle = $('[data-proto-blank-title]');
    const title = $('[data-proto-title]');
    const list = $('[data-proto-list]');
    const tabs = $('[data-proto-tabs]');
    const back = $('[data-proto-back]');
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const metricUrl = root.dataset.metricUrl || '';

    const count = (target) => {
      root.dispatchEvent(new CustomEvent('proto:tap', { bubbles: true, detail: { target } }));
      if (!metricUrl) return;
      try {
        const body = JSON.stringify({ name: 'try_tap', detail: target || '' });
        if (!(navigator.sendBeacon && navigator.sendBeacon(metricUrl, new Blob([body], { type: 'application/json' })))) {
          fetch(metricUrl, { method: 'POST', body, keepalive: true, headers: { 'Content-Type': 'application/json' } });
        }
      } catch (e) { /* counts never get in the way */ }
    };

    // The phone the visitor holds decides the first frame (an OS capability); the switch shows the other one.
    const ua = navigator.userAgent || '';
    let app = (/Android/.test(ua) && apps.android) ? apps.android : (apps.ios || apps.android);
    let current = '';
    let history = [];

    const button = (text, cls) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = cls;
      b.textContent = text;
      return b;
    };
    const screenOf = (id) => app.screens.find((s) => s.id === id);
    const targetTitle = (id) => (app.targets.find((t) => t.id === id) || {}).title || id;

    const draw = (id, focus) => {
      const shot = screenOf(id);
      current = id;
      tapsEl.replaceChildren();
      if (shot) {
        screenEl.style.setProperty('--proto-ratio', `${shot.width} / ${shot.height}`);
        if (!calm) screenEl.classList.add('is-changing');
        img.onload = () => screenEl.classList.remove('is-changing');
        img.src = shot.image;
        img.width = shot.width;
        img.height = shot.height;
        img.alt = `${app.label}: ${shot.title}`;
        img.hidden = false;
        blank.hidden = true;
        title.textContent = shot.title;
        shot.taps.forEach((t) => {
          const b = button('', 'proto__tap');
          b.setAttribute('aria-label', `Open ${t.label}`);
          b.dataset.target = t.target;
          ['x', 'y', 'w', 'h'].forEach((k) => b.style.setProperty(`--${k}`, t[k]));
          b.addEventListener('click', () => {
            b.classList.add('is-tapped');
            count(t.target);
            window.setTimeout(() => go(t.target, true), calm ? 0 : 220);
          });
          tapsEl.append(b);
        });
      } else {
        img.hidden = true;
        blank.hidden = false;
        blankTitle.textContent = targetTitle(id);
        title.textContent = targetTitle(id);
      }
      back.disabled = !history.length;
      list.querySelectorAll('button').forEach((b) => b.setAttribute('aria-current', String(b.dataset.screen === id)));
      tabs.querySelectorAll('button').forEach((b) => {
        const on = b.dataset.screen === id;
        b.classList.toggle('is-on', on);
        b.setAttribute('aria-pressed', String(on));
      });
      if (focus) title.focus({ preventScroll: true });
    };
    const go = (id, focus) => {
      if (!id || id === current) return;
      if (current) history.push(current);
      draw(id, focus);
    };

    const build = () => {
      root.dataset.platform = app.id;
      list.replaceChildren();
      app.screens.forEach((s) => {
        const li = document.createElement('li');
        const b = button(s.title, 'button button--ghost button--small');
        b.dataset.screen = s.id;
        b.addEventListener('click', () => go(s.id, true));
        li.append(b);
        list.append(li);
      });
      tabs.replaceChildren();
      tabs.hidden = !app.tabs.length;
      app.tabs.forEach((t) => {
        const b = button(t.title, 'segmented__option');
        b.dataset.screen = t.id;
        b.addEventListener('click', () => { count(t.id); go(t.id, true); });
        tabs.append(b);
      });
      root.querySelectorAll('[data-proto-platform]').forEach((b) => {
        b.hidden = !apps[b.dataset.protoPlatform];
        const on = b.dataset.protoPlatform === app.id;
        b.classList.toggle('is-on', on);
        b.setAttribute('aria-pressed', String(on));
      });
      history = [];
      const keep = current && screenOf(current) ? current : app.start;
      current = '';
      draw(keep, false);
    };

    root.querySelectorAll('[data-proto-platform]').forEach((b) => b.addEventListener('click', () => {
      const next = apps[b.dataset.protoPlatform];
      if (next && next !== app) { app = next; build(); }
    }));
    back.addEventListener('click', () => {
      const prev = history.pop();
      if (prev) draw(prev, true);
    });
    blank.querySelector('button')?.addEventListener('click', () => back.click());

    root.dataset.hints = 'on';
    live.hidden = false;
    if (gallery) gallery.hidden = true;
    build();
  });
})();
