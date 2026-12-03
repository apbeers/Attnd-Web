/* A pitch page (/for/<token>/, Dec 3, 2026): the visitor's phone picks the frames (iPhone or Android) and the Open in
   Attnd link; the page's anonymous counts go to its own endpoint by sendBeacon: the QR shown (once a visit; Open in Attnd on a phone), a CTA
   clicked, each prototype tap (prototype.js fires "proto:tap"). No identifier is sent. Without it the page works:
   the QR, the join link and the CTAs are plain links. */
(function () {
  const root = document.querySelector('[data-pitch]');
  if (!root) return;
  const url = root.dataset.countUrl;
  const count = (what) => {
    if (!url) return;
    try {
      const body = JSON.stringify({ what });
      if (!(navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], { type: 'application/json' })))) {
        fetch(url, { method: 'POST', body, keepalive: true, headers: { 'Content-Type': 'application/json' } });
      }
    } catch (e) { /* counts never get in the way */ }
  };

  // The phone the visitor holds (an OS capability): its frames and its Open in Attnd link.
  const ua = navigator.userAgent || '';
  const android = /Android/.test(ua);
  const iphone = /iPhone|iPod/.test(ua);
  root.dataset.platform = android ? 'android' : 'ios';
  document.querySelectorAll('[data-pitch-open]').forEach((a) => {
    if (iphone && a.dataset.openIos) a.href = a.dataset.openIos;
    if (android && a.dataset.openAndroid) a.href = a.dataset.openAndroid;
  });

  const qr = document.querySelector('[data-pitch-view="qr"]');
  if (qr && 'IntersectionObserver' in window) {
    const seen = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting && qr.offsetParent !== null)) {
        count('qr');
        seen.disconnect();
      }
    }, { threshold: 0.6 });
    seen.observe(qr);
  }
  // On a phone the QR is hidden: its Open in Attnd button counts as the QR.
  document.querySelectorAll('[data-pitch-open]').forEach((a) => a.addEventListener('click', () => count('qr')));
  document.querySelectorAll('[data-pitch-cta]').forEach((a) => a.addEventListener('click', () => count('cta')));
  root.addEventListener('proto:tap', () => count('tap'));
})();
