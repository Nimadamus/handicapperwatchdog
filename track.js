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
    var q0 = new URLSearchParams(location.search);
    visit = {
      s: src === 'internal' ? get('sessionStorage', 'hwd_s404') || src : src,
      l: page,
      um: (q0.get('utm_medium') || '').slice(0, 40),
      uc: (q0.get('utm_campaign') || '').slice(0, 60)
    };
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
  var referral = new URLSearchParams(location.search).get('utm_source');
  if (/^tmr_(rank|web|split|nba|nfl|mlb)_b$/.test(referral)) {
    put('sessionStorage','hwd_referral',{tag:referral,at:Date.now()});
    put('sessionStorage','hwd_slot',null);
    put('sessionStorage','hwd_review',null);
  }
  // Preserve originating profile/placement attribution even when pricing.html opens in a new tab.
  try {
    var pq = new URLSearchParams(location.search);
    var pFrom = pq.get('from') || pq.get('src') || '';
    var pProf = pq.get('profile') || '';
    if (/^\/pricing(?:\.html)?\/?$/.test(location.pathname) && !get('sessionStorage', 'hwd_slot')) {
      if (/^[a-f0-9]{10}$/.test(pProf)) {
        put('sessionStorage', 'hwd_slot', '/handicappers/' + pProf + '|' + (/^[a-z0-9_-]{2,32}$/i.test(pFrom) ? pFrom : 'profile_history'));
      } else if (/^[a-z0-9_-]{2,32}$/i.test(pFrom)) {
        put('sessionStorage', 'hwd_slot', 'pricing|' + pFrom);
      }
    }
  } catch (e) { /* ignore */ }
  function attr() {
    var ft = get('localStorage', 'hwd_ft') || visit, slot = get('sessionStorage', 'hwd_slot');
    var ref = get('sessionStorage','hwd_referral'), review = get('sessionStorage','hwd_review');
    var parts = [];
    if (ref && Date.now()-ref.at < 86400000) parts.push(ref.tag);
    if (review && Date.now()-review.at < 86400000) parts.push('r_'+review.slug);
    parts.push(slot || 'none');
    var out = { s: ft.s, l: ft.l, slot: parts.join('|').slice(0,60) };
    if (ft.um) out.um = ft.um;
    if (ft.uc) out.uc = ft.uc;
    return out;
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

  // One observation per tab visit per milestone. No account, email or checkout identifiers.
  window.HWDT.stage = function (event) {
    // Same-tab time from confirmed Pro access to the first live matchup opened.
    // Send only a duration bucket through the existing anonymous journey channel.
    if (event === 'board_game_live') {
      var start = get('sessionStorage', 'hwd_activation_at');
      if (typeof start !== 'number') return;
      put('sessionStorage', 'hwd_activation_at', null);
      var elapsed = Date.now() - start;
      if (!(elapsed >= 0 && elapsed < 86400000)) return;
      event = elapsed < 60000 ? 'board_first_lt1m' : elapsed < 300000 ? 'board_first_1to5m' : 'board_first_5mto24h';
    }
    var key = 'hwd_step_' + event;
    if (get('sessionStorage', key)) return;
    put('sessionStorage', key, 1);
    if (event === 'activation_ok') put('sessionStorage', 'hwd_activation_at', Date.now());
    var v = get('sessionStorage', 'hwd_v') || visit;
    var s = get('sessionStorage', 'hwd_slot') || 'none';
    send(event, { s: v.s, l: v.l, slot: s });
    if (window.gtag && /^(board_|plan_|checkout_)/.test(event)) {
      try { gtag('event', event, { creative_slot: s, traffic_source: v.s }); } catch (_) {}
    }
  };
  document.addEventListener('toggle', function (e) {
    if (e.target.open && e.target.dataset.sample) {
      var key = 'hwd_preview_' + e.target.dataset.sample;
      if (get('sessionStorage', key)) return;
      put('sessionStorage', key, 1);
      send('preview_open', { s: visit.s, l: visit.l, slot: page + '|' + e.target.dataset.sample });
    }
  }, true);
  // Keep existing click and checkout labels for the same placement's impressions.
  function slot(el) {
    if (el.dataset.offer === 'period') return 'period|' + page.split('/').pop();
    if (el.dataset.offer === 'review_fee') return 'review_fee';
    if (el.dataset.offer) return page + '|' + el.dataset.offer;
    if (el.closest('footer')) return 'footer|pro';
    if (el.closest('header,nav,.navlinks')) {
      if (el.classList.contains('pro')) return 'nav|header_pro';
      return el.closest('.navlinks,nav') ? 'nav|pricing' : 'nav|header_link';
    }
    var s = el.closest('section,[id],.unl,.lockfoot,.ctaband');
    var name = s ? (s.id || String(s.className || '').split(' ')[0] || s.tagName.toLowerCase()) : 'page';
    return page + '|' + name;
  }
  // True the first time a key is seen in this browser session, so one visitor counts once per placement and page.
  function once(key) {
    if (get('sessionStorage', key)) return false;
    put('sessionStorage', key, 1);
    return true;
  }
  function isPricingLink(a) { return a && /pricing\.html/.test(a.getAttribute('href') || ''); }
  // Impressions stay scoped to in-body offers so header/footer links do not inflate impression totals.
  function isOffer(a) { return isPricingLink(a) && !a.closest('header,footer,.navlinks,nav'); }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a');
    if (a && a.closest('#researchCost') && /^\/reviews\/[a-z0-9-]+$/.test(page))
      put('sessionStorage','hwd_review',{slug:page.split('/')[2],at:Date.now()});
    if (!isPricingLink(a)) return;
    var k = slot(a);
    put('sessionStorage', 'hwd_slot', k);
    HWDT.stage('offer_visit');
    if (once('hwd_clk_' + k)) send('offer_click', { s: visit.s, l: visit.l, slot: k });
    if (window.gtag) gtag('event', 'select_promotion', { promotion_id: 'watchdog_pro', promotion_name: 'Watchdog Pro', creative_slot: k, transport_type: 'beacon' });
  }, true);
  HWDT.stage('journey_visit');
  if (/^\/pricing(?:\.html)?\/?$/.test(location.pathname)) HWDT.stage('pricing_visit');
  if (/^\/handicappers\/[^/]+/.test(location.pathname)) HWDT.stage('profile_view');
  if (/^\/reviews\/[^/]+/.test(location.pathname)) HWDT.stage('review_engaged');
  if (/^\/sportsbooks\/[^/]+/.test(location.pathname)) HWDT.stage('sportsbook_engaged');
  if (/^\/compare(?:\.html)?\/?$/.test(location.pathname)) HWDT.stage('compare_used');
  // Free Monday email box: one quiet block above the footer on content pages, for visitors who are not signed in. No popup.
  // Pages with their own follow or account controls (profiles, pricing, account, dashboard, legal) do not get it.
  if (/^\/(index|cappers)$|^\/(reviews|learn|research|sports)\//.test(page)) (function () {
    function build() {
      window.dispatchEvent(new Event('hwd-account-ready'));
      window.HWD.ready.then(function (s) {
        var foot = document.querySelector('footer.foot');   // looked up late: a page may run this file in its head
        if (!foot || !s.api || s.signed_in || document.getElementById('fmail') || document.querySelector('.hwdsu')) return;   // review pages carry their own
        var box = document.createElement('section'); box.id = 'fmail'; box.className = 'wrap'; box.setAttribute('aria-labelledby', 'fmail-h');
        box.innerHTML = '<div class="panel" style="margin:26px 0"><div class="pb">' +
          '<h2 id="fmail-h" style="font-size:18px;margin:0 0 4px">Free Monday email</h2>' +
          '<p class="muted small" style="margin:0 0 10px">The best and worst graded records of the week, and new review pages on pick sellers. Never picks before a game. Stop any time.</p>' +
          '<form class="row" novalidate style="display:flex;flex-wrap:wrap;gap:8px"><input type="email" required placeholder="you@example.com" autocomplete="email" aria-label="Email" style="flex:1 1 220px;max-width:320px;min-height:40px;padding:0 12px;border-radius:9px;border:1px solid var(--line);background:var(--s2);color:inherit">' +
          '<input name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true"><button class="btn sm" type="submit">Email me</button></form>' +
          '<p class="small" role="status" aria-live="polite" style="margin:8px 0 0"></p>' +
          '<p class="muted small" style="margin:6px 0 0">Free: rankings, profile charts and reviews. <a href="/pricing.html" style="text-decoration:underline">Watchdog Pro</a> adds complete pick logs, open contest picks and a daily dashboard.</p></div></div>';
        foot.parentNode.insertBefore(box, foot);
        var f = box.querySelector('form'), input = f.querySelector('input[type=email]'), note = box.querySelector('[role=status]'), btn = f.querySelector('button');
        f.addEventListener('submit', function (e) {
          e.preventDefault();
          if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input.value.trim())) { note.textContent = 'Enter a valid email.'; input.focus(); return; }
          if (!window.HWD.checkEmail(input, note)) return;
          btn.disabled = true;
          window.HWD.signup(input.value.trim(), null, true, f.website.value).then(function (d) {
            note.textContent = d.message || d.error || 'Something went wrong. Try again.'; btn.disabled = !!d.ok;
            if (d.ok && window.gtag) gtag('event', 'alerts_signup', { slot: page });
          }).catch(function () { btn.disabled = false; note.textContent = 'Could not send. Try again.'; });
        });
      });
    }
    // track.js is deferred or last on the page; pro.js is either already here or is added now in its quiet mode
    function start() {
      if (window.HWD) return build();
      window.HWD_LITE = 1;
      var s = document.createElement('script'); s.src = BASE + 'pro.js'; s.onload = build; document.head.appendChild(s);
    }
    if (document.readyState === 'complete') start(); else addEventListener('load', start);
  })();

  if (!('IntersectionObserver' in window)) return;
  var seen = {};
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (x) {
      if (!x.isIntersecting || x.intersectionRatio < 0.6 || !x.target.isConnected || !isOffer(x.target)) return;
      io.unobserve(x.target);
      var k = slot(x.target);
      if (seen[k]) return;
      seen[k] = 1;
      // One impression per slot and page in a browser session, for our own counter.
      if (once('hwd_imp_' + k)) send('offer_impression', { s: visit.s, l: visit.l, slot: k });
      if (window.gtag) gtag('event', 'view_promotion', { promotion_id: 'watchdog_pro', promotion_name: 'Watchdog Pro', creative_slot: k });
    });
  }, { threshold: 0.6 });
  // Results, profiles and subscriber controls can render well after page load.
  function watch(a) {
    if (isOffer(a) && !seen[slot(a)]) io.observe(a);
    else io.unobserve(a);
  }
  function scan(node, visitLink) {
    if (node.nodeType !== 1) return;
    if (node.matches('a[href*="pricing.html"]')) visitLink(node);
    node.querySelectorAll('a[href*="pricing.html"]').forEach(visitLink);
  }
  scan(document.body, watch);
  if (window.MutationObserver) {
    new MutationObserver(function (changes) {
      changes.forEach(function (change) {
        if (change.type === 'attributes') {
          if (change.target.matches('a')) watch(change.target);
          return;
        }
        change.removedNodes.forEach(function (n) { scan(n, function (a) { io.unobserve(a); }); });
        change.addedNodes.forEach(function (n) { scan(n, watch); });
      });
    }).observe(document.body, {subtree:true, childList:true, attributes:true, attributeFilter:['href']});
  }
  // Track clicks on Watchdog marketing CTAs (hero, selling-point pillars, demo links) without sending personal data or duplicating pricing clicks.
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest && e.target.closest('[data-track-click]');
    if (!a || isPricingLink(a)) return;
    var k = String(a.getAttribute('data-track-click') || '').slice(0, 48);
    if (!k) return;
    put('sessionStorage', 'hwd_slot', page + '|' + k);
    if (once('hwd_pclk_' + k)) send('promo_click', { s: visit.s, l: visit.l, slot: k });
    if (window.gtag) {
      try { gtag('event', 'select_promotion', { promotion_id: 'watchdog_marketing', promotion_name: 'Handicapper Watchdog', creative_slot: k, originating_site: 'handicapperwatchdog.com', transport_type: 'beacon' }); } catch (_) {}
    }
  });
  var pillarsEl = document.querySelector('.hwd-pillars, .pitch, .shortcuts');
  if (pillarsEl && 'IntersectionObserver' in window) {
    var pio = new IntersectionObserver(function (es) {
      es.forEach(function (x) {
        if (!x.isIntersecting) return;
        pio.unobserve(pillarsEl);
        if (once('hwd_imp_home_pillars')) send('offer_impression', { s: visit.s, l: visit.l, slot: 'home_pillars' });
        if (window.gtag) { try { gtag('event', 'view_promotion', { promotion_id: 'watchdog_marketing', promotion_name: 'Handicapper Watchdog', creative_slot: 'home_pillars', originating_site: 'handicapperwatchdog.com' }); } catch (_) {} }
      });
    }, { threshold: 0.35 });
    pio.observe(pillarsEl);
  }
  // Structured, PII-free leaderboard filter tracking (never records raw search text)
  document.addEventListener('change', function (e) {
    var el = e.target;
    if (el && el.matches && el.matches('#sport, #period, #sort, #minp, select[data-filter]')) {
      HWDT.stage('leaderboard_filter');
    }
  }, true);
})();
