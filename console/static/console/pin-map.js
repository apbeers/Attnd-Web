// The location form's map without Google (no key, no script of Google's): an OpenStreetMap map drawn from tiles
// (tile.openstreetmap.org), used by console pages and the website chat (console.js attndEnhance; maps.js draws
// Google's map instead when GOOGLE_MAPS_BROWSER_KEY is set and falls back to this) and by the MCP App cards in Claude
// (mcp_server/templates/mcp_server/event_overview_app.html inlines this file: its iframe has no console.js, no
// fetches and no Google key, and its CSP lists the tile host). docs/web/console.md → Maps and addresses.
(function () {
  'use strict';

  // Minimal OpenStreetMap map: pinPicker(el, latInput, lngInput, [lat, lng], zoom, others). Tap to place the pin;
  // others = [{name, lat, lng}] (the event's other locations) as small muted pins with their names, framed to fit.
  // opts.readonly: a map to look at (the event map): no pin to place; opts.onOther(point, element) when a pin is tapped.
  window.pinPicker = function (el, latInput, lngInput, center, zoom, others, opts) {
    others = others || [];
    opts = opts || {};
    if (!latInput) { latInput = document.createElement('input'); lngInput = document.createElement('input'); }
    const TILE = 256;
    const project = (lat, lng, z) => {
      const s = TILE * Math.pow(2, z), r = Math.sin(lat * Math.PI / 180);
      return [(lng + 180) / 360 * s, (0.5 - Math.log((1 + r) / (1 - r)) / (4 * Math.PI)) * s];
    };
    const unproject = (x, y, z) => {
      const s = TILE * Math.pow(2, z), n = Math.PI - 2 * Math.PI * y / s;
      return [180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))), x / s * 360 - 180];
    };
    el.textContent = '';
    el.classList.add('pin-map--osm');
    const pinned = () => !isNaN(parseFloat(latInput.value)) && !isNaN(parseFloat(lngInput.value));
    // Frame every pin: the zoom where they all fit, centred on their middle.
    const points = others.map((o) => [o.lat, o.lng]).concat(pinned() ? [[+latInput.value, +lngInput.value]] : []);
    if (points.length > 1) {
      const w = el.clientWidth || 480, h = el.clientHeight || 260;
      for (let z = 18; z >= 2; z--) {
        const xy = points.map(([a, b]) => project(a, b, z));
        const xs = xy.map((p) => p[0]), ys = xy.map((p) => p[1]);
        if (Math.max(...xs) - Math.min(...xs) < w - 48 && Math.max(...ys) - Math.min(...ys) < h - 48) {
          zoom = z;
          center = unproject((Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...ys) + Math.min(...ys)) / 2, z);
          break;
        }
      }
    }
    let [cx, cy] = project(center[0], center[1], zoom);
    const layer = document.createElement('div'); layer.className = 'tiles'; el.appendChild(layer);
    const dots = others.map((o) => {
      const d = document.createElement('button');
      d.type = 'button'; d.className = 'pin-map__other'; d.title = o.name; d.setAttribute('aria-label', o.name);
      const label = document.createElement('span'); label.className = 'pin-map__label'; label.textContent = o.name;
      d.appendChild(label);
      if (o.hidden) d.classList.add('is-hidden');
      d.addEventListener('click', (e) => { e.stopPropagation(); opts.onOther?.(o, d); });
      el.appendChild(d);
      return d;
    });
    const pin = document.createElement('div'); pin.className = 'pin'; pin.innerHTML = el.dataset.pinSvg || '●'; el.appendChild(pin);
    // Where the tiles can't load (a network or a chat app that blocks the tile host), the map says so instead of
    // standing empty: the pins and a tap still work, and the latitude / longitude fields above set the pin too.
    const blank = document.createElement('p'); blank.className = 'pin-map__blank'; blank.hidden = true;
    blank.textContent = 'The map didn’t load here. Tap to place the pin, or type the latitude and longitude.';
    el.appendChild(blank);
    let shown = 0;
    el.insertAdjacentHTML('beforeend', '<div class="zoom"><button type="button" data-z="1" aria-label="Zoom in">+</button><button type="button" data-z="-1" aria-label="Zoom out">−</button></div><div class="credit">© OpenStreetMap contributors</div>');

    function render() {
      const w = el.clientWidth, h = el.clientHeight, max = Math.pow(2, zoom);
      const x0 = cx - w / 2, y0 = cy - h / 2;
      layer.innerHTML = '';
      for (let tx = Math.floor(x0 / TILE); tx <= Math.floor((x0 + w) / TILE); tx++) {
        for (let ty = Math.floor(y0 / TILE); ty <= Math.floor((y0 + h) / TILE); ty++) {
          if (ty < 0 || ty >= max) continue;
          const img = new Image(); img.className = 'tile'; img.alt = ''; img.onerror = () => { img.remove(); if (!shown) blank.hidden = false; };
          img.onload = () => { shown++; blank.hidden = true; };
          img.src = `https://tile.openstreetmap.org/${zoom}/${((tx % max) + max) % max}/${ty}.png`;
          img.style.left = (tx * TILE - x0) + 'px'; img.style.top = (ty * TILE - y0) + 'px';
          layer.appendChild(img);
        }
      }
      others.forEach((o, i) => {
        const [px, py] = project(o.lat, o.lng, zoom);
        dots[i].style.left = (px - x0) + 'px'; dots[i].style.top = (py - y0) + 'px';
      });
      if (pinned()) {
        const [px, py] = project(+latInput.value, +lngInput.value, zoom);
        pin.style.display = ''; pin.style.left = (px - x0) + 'px'; pin.style.top = (py - y0) + 'px';
      } else pin.style.display = 'none';
    }

    let drag = null;
    el.addEventListener('pointerdown', e => {
      if (e.target.closest('.zoom, .pin-map__other, .map-popup')) return;
      drag = {x: e.clientX, y: e.clientY, cx, cy, moved: false}; el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', e => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
      if (drag.moved) { cx = drag.cx - dx; cy = drag.cy - dy; render(); }
    });
    const setPin = (lat, lng) => {
      latInput.value = lat.toFixed(6); lngInput.value = lng.toFixed(6);
      [latInput, lngInput].forEach((i) => i.dispatchEvent(new Event('change', { bubbles: true })));
      el.dispatchEvent(new CustomEvent('attnd:pinned', { bubbles: true }));
      render();
    };
    el.addEventListener('pointerup', e => {
      if (drag && !drag.moved && !opts.readonly) {
        const box = el.getBoundingClientRect();
        const [lat, lng] = unproject(cx - box.width / 2 + (e.clientX - box.left), cy - box.height / 2 + (e.clientY - box.top), zoom);
        setPin(lat, lng);
      }
      drag = null;
    });
    el.querySelector('.zoom').addEventListener('click', e => {
      const dz = +e.target.dataset.z; if (!dz) return;
      const nz = Math.min(19, Math.max(2, zoom + dz));
      const [lat, lng] = unproject(cx, cy, zoom); zoom = nz; [cx, cy] = project(lat, lng, zoom); render();
    });
    [latInput, lngInput].forEach(i => i.addEventListener('change', render));
    (el.closest('form') || document).addEventListener('attnd:place', (e) => {
      zoom = Math.max(zoom, 16); [cx, cy] = project(e.detail.lat, e.detail.lng, zoom); render();
    });
    new ResizeObserver(() => render()).observe(el);
    render();
  };


  // A form's map block ([data-pin-map], components/_form_blocks.html pin_map) wired to its latitude / longitude
  // fields: this place as the main pin, the event's other locations as small pins, framed to fit; a tap sets the
  // fields (the form saves them as usual). `draw` (el, lat, lng, center, zoom, others) draws another map (maps.js);
  // the default is pinPicker. Safe to call again: a map is drawn once. Returns whether it drew one.
  function input(form, name) { return form.querySelector(`[name="${name}"], [name$="-${name}"]`); }
  function json(el, key, fallback) {
    try { return JSON.parse(el.dataset[key] || ''); } catch (e) { return fallback; }  // Not logged: a malformed attribute draws the default
  }
  window.attndPinMap = function (form, draw) {
    const el = form && form.querySelector('[data-pin-map]');
    const lat = el && input(form, 'latitude'), lng = el && input(form, 'longitude');
    if (!el || !lat || !lng || el.dataset.pinReady) return false;
    el.dataset.pinReady = '1';
    const center = json(el, 'center', [39.8, -98.6]), zoom = +el.dataset.zoom || 4, others = json(el, 'others', []);
    const empty = form.querySelector('[data-pin-empty]');
    el.addEventListener('attnd:pinned', () => { if (empty) empty.remove(); });
    (draw || window.pinPicker)(el, lat, lng, center, zoom, others);
    return true;
  };
})();
