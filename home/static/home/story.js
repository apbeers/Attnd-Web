/* See it work (/see-it-work/, Dec 2, 2026): the track switch, the phone frame for the visitor's own phone, the scroll
   steps (stage, progress rail, highlight ring), the day in 20 seconds, "Watch us build yours" and the remote control.
   Without it the page is a plain numbered list with working forms; with reduced motion nothing moves by itself.
   home.js does the composer, Open in Attnd links and the data-metric taps. */
(function () {
  const root = document.querySelector('[data-story]');
  if (!root) return;
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const METRIC_URL = root.dataset.metricUrl || '/home/m/';
  const count = (name, detail) => {
    try {
      const body = JSON.stringify({ name, detail: detail || '' });
      if (!(navigator.sendBeacon && navigator.sendBeacon(METRIC_URL, new Blob([body], { type: 'application/json' })))) {
        fetch(METRIC_URL, { method: 'POST', body, keepalive: true, headers: { 'Content-Type': 'application/json' } });
      }
    } catch (e) { /* counts never get in the way */ }
  };
  const csrf = () => (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || '';

  // The visitor's own phone decides the frame (an OS capability: which phone they hold); others see an iPhone with
  // "Also on Android".
  const ua = navigator.userAgent || '';
  const android = /Android/.test(ua);
  const iphone = /iPhone|iPod/.test(ua);
  const switcher = document.querySelector('[data-platform-switch]');
  const setPlatform = (p) => {
    root.dataset.platform = p;
    if (switcher) switcher.textContent = p === 'android' ? 'Also on iPhone' : 'Also on Android';
  };
  setPlatform(android ? 'android' : 'ios');
  if (switcher) {
    switcher.hidden = false;
    switcher.addEventListener('click', () => setPlatform(root.dataset.platform === 'android' ? 'ios' : 'android'));
  }

  // Two tracks: phones start on "Going", wider screens on "Running"; the address's #going / #running wins.
  const options = document.querySelectorAll('[data-track-switch]');
  const setTrack = (track, user) => {
    root.dataset.track = track;
    options.forEach((o) => {
      const on = o.dataset.trackSwitch === track;
      o.classList.toggle('is-on', on);
      o.setAttribute('aria-pressed', String(on));
    });
    if (user) count('story_track', track);
  };
  const fromHash = ['#going', '#running'].includes(location.hash) ? location.hash.slice(1) : '';
  setTrack(fromHash || (window.attndScreen && window.attndScreen.is('phone') ? 'going' : 'running'));
  options.forEach((o) => o.addEventListener('click', (e) => {
    e.preventDefault();
    setTrack(o.dataset.trackSwitch, true);
    const panel = document.getElementById(o.dataset.trackSwitch);
    panel?.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' });
    history.replaceState(null, '', '#' + o.dataset.trackSwitch);
  }));

  // Scroll steps: the step in the middle of the screen drives the stage (screens cross-fade, the ring and the tap
  // ripple sit where the manifest says), the rail fills. Each step is counted once per visit.
  const seen = new Set();
  document.querySelectorAll('[data-steps]').forEach((block) => {
    const track = block.dataset.steps;
    const steps = [...block.querySelectorAll('.story-step')];
    const stage = block.querySelector('.story-stage');
    const rail = block.querySelector('.story-rail span');
    const activate = (i) => {
      steps.forEach((s, j) => s.classList.toggle('is-active', j === i));
      stage?.querySelectorAll('.story-screen').forEach((s) => s.classList.toggle('is-active', Number(s.dataset.screen) === i));
      stage?.classList.toggle('is-connect', steps[i]?.hasAttribute('data-connect'));
      if (rail) rail.parentElement.style.setProperty('--progress', `${steps.length > 1 ? (i / (steps.length - 1)) * 100 : 100}%`);
      const id = steps[i]?.dataset.id;
      if (id && !seen.has(track + id)) { seen.add(track + id); count('story_step', `${track}-${id}`); }
    };
    if (!('IntersectionObserver' in window)) return;
    const io = new IntersectionObserver((entries) => entries.forEach((en) => {
      if (en.isIntersecting) activate(steps.indexOf(en.target));
    }), { rootMargin: '-45% 0px -45% 0px' });
    steps.forEach((s) => io.observe(s));
  });

  // The day in 20 seconds: five frames, 4 s each, the clock counting the minutes between them. Plays while on screen
  // (never by itself with reduced motion); Pause stops it; a frame's label shows that frame.
  const day = document.querySelector('[data-day]');
  if (day) {
    const frames = [...day.querySelectorAll('.story-frame')];
    const labels = [...day.querySelectorAll('[data-frame-label]')];
    const clock = day.querySelector('[data-day-clock]');
    const play = day.querySelector('[data-day-play]');
    const minutes = (t) => { const [h, m] = (t || '0:0').split(':').map(Number); return h * 60 + (m || 0); };
    const label = (m) => { const h = Math.floor(m / 60) % 24; return `${h}:${String(m % 60).padStart(2, '0')}`; };
    const frameMs = Number(day.dataset.frameMs) || 4000;
    let at = 0, timer = null, tick = null, playing = false;
    const show = (i) => {
      at = (i + frames.length) % frames.length;
      frames.forEach((f, j) => f.classList.toggle('is-active', j === at));
      labels.forEach((l, j) => l.classList.toggle('is-active', j === at));
      if (clock) clock.textContent = frames[at].dataset.clock || '';
    };
    const run = () => {
      clearInterval(tick);
      const from = minutes(frames[at].dataset.clock), to = minutes(frames[(at + 1) % frames.length].dataset.clock);
      let step = 0;
      if (to > from) {
        tick = setInterval(() => { step += 1; if (clock) clock.textContent = label(Math.round(from + (to - from) * Math.min(1, step / (frameMs / 250)))); }, 200);
      }
      timer = setTimeout(() => { show(at + 1); if (playing) run(); }, frameMs);
    };
    const stop = () => { playing = false; clearTimeout(timer); clearInterval(tick); play.textContent = 'Play the day'; play.setAttribute('aria-pressed', 'false'); };
    const start = () => { playing = true; play.textContent = 'Pause'; play.setAttribute('aria-pressed', 'true'); show(at); run(); };
    if (play && frames.length > 1) {
      play.hidden = false;
      play.addEventListener('click', () => (playing ? stop() : start()));
      labels.forEach((l, j) => l.addEventListener('click', () => { stop(); show(j); }));
      if (!calm && 'IntersectionObserver' in window) {
        let user = false;
        play.addEventListener('click', () => { user = true; });
        new IntersectionObserver((entries) => entries.forEach((en) => {
          if (en.isIntersecting && !playing && !user) start();
          else if (!en.isIntersecting && playing) stop();
        }), { threshold: 0.5 }).observe(day);
      }
    }
  }

  // QR codes counted once when they come into view (anonymous): the demo's, the visitor's own import's.
  const viewed = new Set();
  const qrSeen = 'IntersectionObserver' in window ? new IntersectionObserver((entries) => entries.forEach((en) => {
    const d = en.target.dataset.detail;
    if (en.isIntersecting && en.target.offsetParent !== null && !viewed.has(d)) { viewed.add(d); count('story_qr', d); }
  }), { threshold: 0.6 }) : null;
  document.querySelectorAll('[data-metric-view=story_qr]').forEach((el) => qrSeen?.observe(el));

  // Watch us build yours: the visitor's own import, polled every 2 s until it ends.
  const build = document.querySelector('[data-build]');
  if (build) {
    const stepsEl = build.querySelector('[data-build-steps]');
    const found = build.querySelector('[data-build-found]');
    const head = build.querySelector('[data-build-head]');
    const err = build.querySelector('[data-build-error]');
    const end = build.querySelector('[data-build-end]');
    const poll = async () => {
      let d;
      try { d = await (await fetch(build.dataset.buildUrl, { headers: { Accept: 'application/json' } })).json(); }
      catch (e) { setTimeout(poll, 5000); return; }
      stepsEl.replaceChildren(...(d.steps || []).map((s) => { const li = document.createElement('li'); li.className = `is-${s.state}`; li.textContent = s.text; return li; }));
      if (d.found) {
        const names = d.found.names && d.found.names.length ? ` · ${d.found.names.join(', ')}…` : '';
        found.textContent = `Found ${d.found.places} places · ${d.found.sets} sets · ${d.found.pins} on your map${names}`;
      }
      head.textContent = d.done ? 'Done' : d.failed ? 'It stopped' : 'Building your event…';
      if (d.error) { err.textContent = d.error; err.hidden = false; }
      if (d.event) {
        build.querySelector('[data-build-name]').textContent = d.event.name;
        build.querySelector('[data-build-qr]').src = d.event.qr;
        const open = build.querySelector('[data-build-open]');
        open.href = d.event.open.fallback; open.dataset.openIos = d.event.open.ios; open.dataset.openAndroid = d.event.open.android;
        build.querySelector('[data-build-console]').href = d.event.console;
        end.hidden = false;
        qrSeen?.observe(build.querySelector('[data-build-qr]'));
      }
      if (!d.done && !d.failed) setTimeout(poll, 2000);
    };
    if (!end || end.hidden) poll();
  }

  // The remote control: make the visitor's copy, press the buttons, see when their phone has the change.
  const remote = document.querySelector('[data-remote]');
  if (!remote || !window.fetch) return;
  const live = remote.querySelector('[data-remote-live]');
  const startBox = remote.querySelector('[data-remote-start]');
  const statusEl = remote.querySelector('[data-remote-status]');
  const errEl = remote.querySelector('[data-remote-error]');
  const actionsEl = remote.querySelector('[data-remote-actions]');
  let lastVersion = 0, pollTimer = null, polling = false;
  const post = async (url, data) => {
    const body = new FormData();
    Object.entries(data || {}).forEach(([k, v]) => body.append(k, v));
    const resp = await fetch(url, { method: 'POST', body, headers: { Accept: 'application/json', 'X-CSRFToken': csrf() }, credentials: 'same-origin' });
    return { status: resp.status, data: await resp.json().catch(() => ({})) };
  };
  const drawButtons = (buttons) => {
    (buttons || []).forEach((b) => {
      const el = actionsEl.querySelector(`[data-remote-action="${b.key}"]`);
      if (!el) return;
      el.textContent = b.label;
      el.setAttribute('aria-pressed', String(b.pressed));
      el.classList.toggle('button--light', b.pressed);
      el.classList.toggle('button--outline', !b.pressed);
      el.disabled = !!b.disabled;
    });
  };
  const drawStatus = (s) => {
    if (!s) return;
    drawButtons(s.buttons);
    remote.querySelector('[data-remote-left]').textContent = s.minutes_left;
    let text = 'Waiting for your phone to join…';
    if (s.phones) text = s.up_to_date ? 'Your phone has the latest change ✓' : 'Sending it to your phone…';
    if (statusEl.textContent !== text) {
      statusEl.textContent = text;
      statusEl.classList.toggle('is-fresh', !!(s.phones && s.up_to_date && s.version > lastVersion && lastVersion));
    }
    lastVersion = Math.max(lastVersion, s.version || 0);
  };
  const poll = async () => {
    clearTimeout(pollTimer);
    try {
      const resp = await fetch(remote.dataset.stateUrl, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      if (resp.status === 404) { ended(); return; }
      drawStatus(await resp.json());
    } catch (e) { /* try again below */ }
    if (polling) pollTimer = setTimeout(poll, document.hidden ? 10000 : 2000);
  };
  const ended = () => {
    polling = false;
    live.hidden = true;
    startBox.hidden = false;
    startBox.querySelector('[data-remote-form]').hidden = false;
  };
  const begin = (d) => {
    remote.querySelector('[data-remote-qr]').innerHTML = d.qr_svg;  // our own SVG (server-made QR of the join link)
    const open = remote.querySelector('[data-remote-open]');
    open.href = d.open.fallback; open.dataset.openIos = d.open.ios; open.dataset.openAndroid = d.open.android;
    remote.querySelector('[data-remote-name]').textContent = d.name;
    startBox.hidden = true;
    live.hidden = false;
    drawStatus(d.status);
    qrSeen?.observe(remote.querySelector('[data-remote-qr]'));
    polling = true;
    poll();
  };
  const form = remote.querySelector('[data-remote-form]');
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = form.querySelector('button');
    button.setAttribute('aria-busy', 'true');
    button.disabled = true;
    try {
      const { data } = await post(remote.dataset.startUrl);
      if (!data.code && !data.refused) data.refused = 'error';  // a server error: DEMO's own QR instead
      if (data.refused) {
        form.hidden = true;
        remote.querySelector('[data-remote-fallback]').hidden = false;
        const note = document.createElement('p');
        note.className = 'notice notice--info small';
        note.textContent = data.refused === 'rate_limited' ? 'You’ve made a few demos already. Here’s our demo festival instead.'
          : 'The remote control is busy right now. Here’s our demo festival instead.';
        startBox.prepend(note);
        remote.querySelectorAll('[data-remote-fallback] [data-metric-view=story_qr]').forEach((el) => qrSeen?.observe(el));
      } else begin(data);
    } catch (err) { form.submit(); return; }
    button.removeAttribute('aria-busy');
    button.disabled = false;
  });
  actionsEl.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = e.target.querySelector('button');
    button.setAttribute('aria-busy', 'true');
    errEl.hidden = true;
    try {
      const { status, data } = await post(remote.dataset.actionUrl, { action: button.dataset.remoteAction });
      if (status === 404) { ended(); return; }
      if (data.error) { errEl.textContent = data.error; errEl.hidden = false; }
      if (data.status) { statusEl.textContent = 'Sending it to your phone…'; drawStatus(data.status); }
    } catch (err) { e.target.submit(); return; }
    button.removeAttribute('aria-busy');
    poll();
  });
  if (!live.hidden) { polling = true; poll(); }
})();
