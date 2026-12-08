/* Watchdog Pro offer analytics. GA4 events when GA is present, plus first party aggregate counters (event, traffic source
   host, landing path, offer slot) sent to our own API. No personal data, no cookies, no identifiers. */
(function () {
  var API = /^(www\.)?handicapperwatchdog\.com$/.test(location.hostname) ? 'https://api.handicapperwatchdog.com' : '';
  var page = (location.pathname.replace(/\.html$/, '').replace(/\/$/, '/index') || '/index');
  function store(kind) { try { return window[kind]; } catch (e) { return null; } }
  function get(kind, k) { try { var s = store(kind); return s ? JSON.parse(s.getItem(k) || 'null') : null; } catch (e) { return null; } }
  function put(kind, k, v) { try { var s = store(kind); if (s) s.setItem(k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } }
  function source() {
    var q = new URLSearchParams(location.search), u = q.get('utm_source') || q.get('src') || q.get('ref');
    if (u) return u;
    var r = '';
    try { r = document.referrer ? new URL(document.referrer).hostname.replace(/^www\./, '') : ''; } catch (e) { r = ''; }
    return !r ? 'direct' : /handicapperwatchdog\.com$/.test(r) ? 'internal' : r;
  }
  // Owner/internal exclusion: open any page once with ?hwd_internal=1 on a device to mark it internal (?hwd_internal=0 clears it).
  // The flag lives in localStorage on that device only; visits from it are counted as 'internal' and never as human traffic.
  try {
    var iq = new URLSearchParams(location.search).get('hwd_internal');
    if (iq === '1') put('localStorage', 'hwd_internal', 1);
    else if (iq === '0') { var ls = store('localStorage'); if (ls) ls.removeItem('hwd_internal'); }
  } catch (e) { /* storage blocked */ }
  // The not found page records nothing. It only keeps the outside source, so the first real page still gets the credit.
  if (window.HWD_404) {
    if (!get('sessionStorage', 'hwd_v') && source() !== 'internal') put('sessionStorage', 'hwd_s404', source());
    window.HWDT = { ev: function () {}, attr: function () { return get('localStorage', 'hwd_ft') || {}; } };
    return;
  }
  var BASE = ((document.currentScript && document.currentScript.src) || '').replace(/[^/]*$/, '');
  var INTERNAL = get('localStorage', 'hwd_internal') === 1;
  var visit = get('sessionStorage', 'hwd_v');
  if (!visit) {   // first page of this visit: where it came from and where it landed
    var src = source();
    visit = { s: src === 'internal' ? get('sessionStorage', 'hwd_s404') || src : src, l: page };
    put('sessionStorage', 'hwd_v', visit);
    if (!get('localStorage', 'hwd_ft')) put('localStorage', 'hwd_ft', visit);
    send('land', { s: visit.s, l: visit.l });
  }
  function send(e, extra) {
    if (!API) return;
    var b = JSON.stringify(Object.assign({ e: e }, extra || {}, INTERNAL ? { x: 1 } : {}));
    try { if (navigator.sendBeacon && navigator.sendBeacon(API + '/api/ev', b)) return; } catch (x) { /* fall through */ }
    try { fetch(API + '/api/ev', { method: 'POST', body: b, keepalive: true, credentials: 'omit' }); } catch (x) { /* never block the page */ }
  }
  // what checkout records with the order: the first visit's source and landing page, and the offer that was clicked last
  function attr() {
    var ft = get('localStorage', 'hwd_ft') || visit, slot = get('sessionStorage', 'hwd_slot');
    return { s: ft.s, l: ft.l, slot: slot || 'none' };
  }
  // Human signal: one 'engaged' beacon per visit on the first real interaction, or after 2 s of the tab actually visible.
  // Bots that never run JS send nothing; headless runs that load but never interact stay 'unengaged' on the server.
  if (!get('sessionStorage', 'hwd_eng')) {
    var engaged = false, shown = 0, timer = null;
    var fire = function () {
      if (engaged) return; engaged = true; clearInterval(timer);
      ['pointerdown', 'keydown', 'scroll', 'touchstart', 'mousemove'].forEach(function (t) { removeEventListener(t, fire, true); });
      put('sessionStorage', 'hwd_eng', 1);
      send('engaged', { s: visit.s, l: visit.l });
    };
    ['pointerdown', 'keydown', 'scroll', 'touchstart', 'mousemove'].forEach(function (t) { addEventListener(t, fire, { capture: true, passive: true }); });
    timer = setInterval(function () { if (document.visibilityState === 'visible' && ++shown >= 2) fire(); }, 1000);
  }
  // conversion preview, off unless this device opted in with ?conv=1 (?conv=0 clears); never loaded for ordinary visitors
  try {
    var cq = /[?&]conv=(\d)/.exec(location.search), cl = store('localStorage');
    if (cq && cl) { cq[1] === '1' ? cl.setItem('hwd_conv', '1') : cl.removeItem('hwd_conv'); }
    if (cl && cl.getItem('hwd_conv') === '1') { var cs = document.createElement('script'); cs.src = BASE + 'conv.js'; document.head.appendChild(cs); }
  } catch (e) { /* storage blocked */ }
  window.HWDT = { ev: function (e) { var v = get('sessionStorage', 'hwd_v') || visit; send(e, { s: v.s, l: v.l }); }, attr: attr };

  function slot(el) {
    var s = el.closest('section,[id],.unl,.lockfoot,.ctaband');
    var name = s ? (s.id || String(s.className || '').split(' ')[0] || s.tagName.toLowerCase()) : 'page';
    return page + '|' + name;
  }
  function isOffer(a) { return a && /pricing\.html/.test(a.getAttribute('href') || '') && !a.closest('header,footer,.navlinks,nav'); }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a');
    if (!isOffer(a)) return;
    var k = slot(a);
    put('sessionStorage', 'hwd_slot', k);
    send('offer_click', { s: visit.s, l: visit.l, slot: k });
    if (window.gtag) gtag('event', 'select_promotion', { promotion_id: 'watchdog_pro', promotion_name: 'Watchdog Pro', creative_slot: k });
  }, true);
  if (!window.gtag || !('IntersectionObserver' in window)) return;
  var seen = {};
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (x) {
      if (!x.isIntersecting) return;
      io.unobserve(x.target);
      var k = slot(x.target);
      if (seen[k]) return;
      seen[k] = 1;
      gtag('event', 'view_promotion', { promotion_id: 'watchdog_pro', promotion_name: 'Watchdog Pro', creative_slot: k });
    });
  }, { threshold: 0.6 });
  var watched = [];
  function scan() {
    document.querySelectorAll('a[href*="pricing.html"]').forEach(function (a) {
      if (isOffer(a) && watched.indexOf(a) < 0) { watched.push(a); io.observe(a); }
    });
  }
  scan(); setTimeout(scan, 2500); setTimeout(scan, 6000);
})();
