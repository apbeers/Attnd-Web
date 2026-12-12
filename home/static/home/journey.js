/* The visitor's journey (platform_admin/journeys.py; docs/web/home-and-onboarding.md → Journeys): which sections of
   this page came into the middle of the screen, and taps on the buttons the page already counts (data-metric), once
   each per page, to POST /home/j/. Nothing for browsers that ask not to be tracked (Do Not Track, Global Privacy
   Control); the server checks the same headers. No text, no identifier of its own: the attnd_v cookie says who. */
(function () {
  if (navigator.globalPrivacyControl || navigator.doNotTrack === '1' || window.doNotTrack === '1') return;
  const url = '/home/j/';
  const sent = new Set();
  const send = (step, detail) => {
    const key = step + ':' + detail;
    if (!detail || sent.has(key)) return;
    sent.add(key);
    try {
      const body = JSON.stringify({ step, detail });
      if (!(navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], { type: 'application/json' })))) {
        fetch(url, { method: 'POST', body, keepalive: true, headers: { 'Content-Type': 'application/json' } });
      }
    } catch (e) { /* a journey never gets in the way */ }
  };
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((entries) => entries.forEach((en) => {
      if (en.isIntersecting) { send('section', en.target.id); io.unobserve(en.target); }
    }), { rootMargin: '-45% 0px -45% 0px' });
    document.querySelectorAll('main section[id], main header[id]').forEach((s) => io.observe(s));
  }
  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-metric]');
    if (el) send('cta', el.dataset.metric);
  });
})();
