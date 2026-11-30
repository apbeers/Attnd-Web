/* The console's own logging (docs/shared/logging.md §3, the browser source): uncaught script errors, unhandled promise
   rejections and failed fetches (no answer, or a 5xx with its X-Request-Id) are batched and posted to
   POST /console/log/ (signed in only; the server adds the account, resolves the page to its URL name and keeps only
   the catalogue's fields). Never page text, form values or query strings: paths are sent as templates ({id}).
   window.attndLog.error(event, fields) / .warning(...) log a browser.* event by hand. */
(() => {
  'use strict';
  const script = document.currentScript;
  const url = script && script.dataset.logUrl;
  if (!url || !window.fetch || window.attndLog) return;
  const send = window.fetch.bind(window);  // our own posts never go through the wrapper below
  const MAX_PER_PAGE = 30, MAX_BATCH = 20, DELAY = 2000;
  const queue = [];
  let posted = 0, timer = 0;

  function session() {
    try {
      let id = sessionStorage.getItem('attnd.log.session');
      if (!/^[0-9a-f]{16}$/.test(id || '')) {
        const bytes = new Uint8Array(8);
        crypto.getRandomValues(bytes);
        id = [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');
        sessionStorage.setItem('attnd.log.session', id);
      }
      return id;
    } catch (e) { return ''; }
  }
  const tab = session();

  // A path as a template: numbers and long ids become {id}; never the query string or the host.
  function template(value) {
    let path = String(value || '');
    try { path = new URL(path, location.href).pathname; } catch (e) { path = path.split('?')[0]; }
    return path.split('/').map(p => (/^\d+$/.test(p) || /^[0-9a-f-]{16,}$/i.test(p) || /^D-[0-9A-Z]{5}$/.test(p))
      ? '{id}' : p).join('/').slice(0, 200);
  }
  function clean(text, limit) { return String(text || '').replace(/\?[^\s:)]*/g, '').slice(0, limit); }
  function csrf() {
    const field = document.querySelector('[name=csrfmiddlewaretoken]');
    if (field) return field.value;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function flush() {
    clearTimeout(timer);
    timer = 0;
    if (!queue.length) return;
    const entries = queue.splice(0, MAX_BATCH);
    send(url, { method: 'POST', credentials: 'same-origin', keepalive: true,
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                body: JSON.stringify({ entries }) }).catch(() => {});
    if (queue.length) timer = setTimeout(flush, DELAY);
  }

  function push(event, msg, f, stack) {
    if (posted >= MAX_PER_PAGE) return;
    posted += 1;
    const entry = { event, msg: clean(msg, 500), f: f || {}, page: location.pathname, session_id: tab };
    if (stack) entry.stack = String(stack).split('\n').slice(0, 20).map(line => clean(line.trim(), 200));
    queue.push(entry);
    if (queue.length >= MAX_BATCH) flush();
    else if (!timer) timer = setTimeout(flush, DELAY);
  }

  window.addEventListener('error', e => {
    if (!e || !e.message) return;  // resource load errors have no message
    push('browser.error', e.message, { message: clean(e.message, 300), source: template(e.filename),
                                       line: e.lineno || 0, col: e.colno || 0 }, e.error && e.error.stack);
  });
  window.addEventListener('unhandledrejection', e => {
    const reason = e && e.reason;
    const message = reason instanceof Error ? reason.message : (typeof reason === 'string' ? reason : 'rejected');
    push('browser.rejection', message, { message: clean(message, 300) }, reason instanceof Error && reason.stack);
  });

  window.fetch = function (input, init) {
    const started = performance.now();
    const target = typeof input === 'string' ? input : (input && input.url) || '';
    let sameOrigin = true;
    try { sameOrigin = new URL(target, location.href).origin === location.origin; } catch (e) { /* relative */ }
    return send(input, init).then(response => {
      if (sameOrigin && response.status >= 500) {
        push('browser.fetch_failed', `${response.status} from ${template(target)}`, {
          path: template(target), status: response.status, req_id: response.headers.get('X-Request-Id') || '',
          ms: Math.round(performance.now() - started) });
      }
      return response;
    }, error => {
      // A request the browser cancels because the page is going away fails like a network error (not an
      // AbortError): wait a moment and report only when the page is still here and the device is online.
      const ms = Math.round(performance.now() - started);
      if (sameOrigin && !(error && error.name === 'AbortError') && !leaving) {
        setTimeout(() => {
          if (leaving || navigator.onLine === false) return;
          push('browser.fetch_failed', `no answer from ${template(target)}`, { path: template(target), status: 0, ms });
        }, 1000);
      }
      throw error;
    });
  };

  let leaving = false;
  window.addEventListener('beforeunload', () => { leaving = true; });
  window.addEventListener('pageshow', () => { leaving = false; });

  window.addEventListener('pagehide', () => { leaving = true; flush(); });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flush(); });

  function byHand(level) {
    return (event, fields) => push(String(event || ''), (fields && fields.message) || level, fields || {});
  }
  window.attndLog = { error: byHand('error'), warning: byHand('warning') };
})();
