(function () {
  'use strict';
  var note = document.getElementById('notice'), btns = document.querySelectorAll('[data-plan]');
  function show(msg) { note.hidden = false; note.textContent = msg; }
  var T = function (e) { if (window.HWDT) HWDT.ev(e); else document.addEventListener('DOMContentLoaded', function () { if (window.HWDT) HWDT.ev(e); }); };
  T(/canceled=1/.test(location.search) ? 'cancel' : 'pricing');
  if (/canceled=1/.test(location.search)) { show('Checkout was canceled. You have not been charged.'); if (window.gtag) gtag('event', 'checkout_canceled', { items: [{ item_id: 'watchdog_pro' }] }); }
  if (window.gtag) gtag('event', 'view_item', { currency: 'USD', value: 49.99, items: [{ item_id: 'watchdog_pro', item_name: 'Watchdog Pro' }] });
  HWD.ready.then(function (s) {
    if (s.pro) {
      btns.forEach(function (b) { b.textContent = 'You have Watchdog Pro'; b.disabled = true; });
      show('Your account already has Watchdog Pro. Open your dashboard from the menu. Billing is on your account page.');
      return;
    }
    if (!s.api || !s.billing) {
      btns.forEach(function (b) { b.textContent = 'Unavailable right now'; b.disabled = true; });
      document.getElementById('planNote').textContent = 'Checkout is unavailable right now. Please try again in a few minutes.';
      return;
    }
    var label = { annual: 'Subscribe yearly, $499', monthly: 'Subscribe monthly, $49.99' };
    btns.forEach(function (b) { b.disabled = false; b.textContent = label[b.getAttribute('data-plan')] || 'Subscribe'; });
    document.getElementById('planNote').textContent = 'Secure checkout by Stripe.';
    var box = document.getElementById('buyerBox'), email = document.getElementById('buyerEmail');
    if (box && !s.signed_in) box.style.display = 'block';
    btns.forEach(function (b) {
      b.addEventListener('click', function () {
        var addr = email && box && box.style.display !== 'none' ? email.value.trim() : '';
        if (box && box.style.display !== 'none' && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(addr)) { show('Enter your email to open secure checkout.'); email && email.focus(); return; }
        if (box && box.style.display !== 'none' && HWD.checkEmail && !HWD.checkEmail(email, note)) { note.hidden = false; return; }
        btns.forEach(function (x) { x.disabled = true; });
        b.textContent = 'Opening secure checkout';
        var plan = b.getAttribute('data-plan'), val = plan === 'annual' ? 499 : 49.99;
        if (window.gtag) gtag('event', 'begin_checkout', { currency: 'USD', value: val, items: [{ item_id: 'watchdog_pro_' + plan, item_name: 'Watchdog Pro ' + plan, price: val, quantity: 1 }] });
        T('checkout');
        HWD.checkout(b.getAttribute('data-plan'), addr, window.HWDT ? HWDT.attr() : undefined).then(function (d) {
          if (!d.url) { show(d.error || 'Checkout is not available right now.'); btns.forEach(function (x) { x.disabled = false; }); b.textContent = 'Try again'; }
        });
      });
    });
  });
})();
(function () {
  'use strict';
  // Pricing preview (30 Nov 2026): a real tracked account, graded picks only (never pending), showing what Pro opens.
  var box = document.getElementById('pvBody');
  if (!box || !window.fetch) return;
  var esc = function (v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var sgn = function (v, d, suf) { if (v == null || isNaN(v)) return 'n/a'; v = +v; return (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + (suf || ''); };
  var odds = function (o) { return o == null ? '<span class="dim">n/a</span>' : (o > 0 ? '+' : '−') + Math.abs(o); };
  var lead = function (m) { if (m == null) return 'n/a'; if (m < 60) return m + 'm'; if (m < 2880) return Math.floor(m / 60) + 'h ' + (m % 60) + 'm'; return Math.floor(m / 1440) + 'd'; };
  var res = { W: '<b class="pos">Won</b>', L: '<b class="neg">Lost</b>', P: 'Push' };
  var fmt = function (n) { return (+n || 0).toLocaleString('en-US'); };
  var head = '<thead><tr><th class="l">Date</th><th class="l hm">Sport</th><th class="l">Game</th><th class="l">Pick</th><th>Odds</th><th>Result</th><th>Units</th><th class="hm">Posted early</th></tr></thead>';
  var row = function (x) {
    return '<tr><td class="l">' + esc(x.d) + '</td><td class="l hm">' + esc(x.sp) + '</td><td class="l" style="white-space:normal;min-width:150px">' + esc(x.m) + '</td><td class="l" style="white-space:normal;min-width:110px">' + esc(x.pk) + '</td><td>' + odds(x.o) +
      '</td><td>' + (res[x.r] || esc(x.r)) + '</td><td>' + (x.u ? sgn(x.pl, 2) : '<span class="dim">0</span>') + '</td><td class="hm">' + lead(x.lead) + '</td></tr>';
  };
  var blurRow = '<tr aria-hidden="true"><td class="l"><span class="blur">2026-00-00</span></td><td class="l hm"><span class="blur">NFL</span></td><td class="l"><span class="blur">Team at Team</span></td><td class="l"><span class="blur">Team -3</span></td><td><span class="blur">-110</span></td><td><span class="blur">Won</span></td><td><span class="blur">+0.91</span></td><td class="hm"><span class="blur">2h</span></td></tr>';
  fetch('data/sample.json').then(function (r) { return r.json(); }).then(function (p) {
    var s = p.summary || {}, led = (p.ledger || []).filter(function (x) { return x && x.r; });
    if (!led.length || !s.picks) return;
    var who = s.name || ('tracked account #' + String(s.id || '').slice(0, 6).toUpperCase());
    var rec = s.w + '-' + s.l + (s.p ? '-' + s.p : '');
    var more = Math.max(0, s.picks - 4);
    var sports = (p.sports || []).slice().sort(function (a, b) { return b.picks - a.picks; });
    var sp = sports[0], spRows = sp ? led.filter(function (x) { return x.sp === sp.key; }).slice(0, 3) : [];
    var html = '<p class="muted">A real example: ' + esc(who) + ', ' + fmt(s.picks) + ' graded picks, ' + esc(rec) + ', ' + sgn(s.units, 2, 'u') + ', ' + sgn(s.roi, 1, '%') +
      ' ROI. This example is graded history from a tracked account. Past results, not predictions.</p>' +
      '<h3 style="font-size:14px;margin:16px 0 8px">1. The complete graded pick log</h3>' +
      '<p class="small muted">Free profiles show the latest ' + led.length + '. Pro opens every one of the ' + fmt(s.picks) + ', with the price, the final score and how long before the start it was posted.</p>' +
      '<div class="tw"><table class="mini pvt">' + head + '<tbody>' + led.slice(0, window.HWD_PV_ROWS || 4).map(row).join('') + blurRow + blurRow +
      '<tr><td class="l" colspan="8"><span class="lock">Watchdog Pro</span> ' + fmt(more) + ' more graded picks in this log</td></tr></tbody></table></div>';
    if (sp && spRows.length) {
      html += '<h3 style="font-size:14px;margin:18px 0 8px">2. The picks behind any stat</h3>' +
        '<p class="small muted">Every profile shows rows like this for free. In Pro, clicking the row lists the exact graded picks that make it up.</p>' +
        '<div class="tw"><table class="mini"><thead><tr><th class="l">Sport</th><th>Picks</th><th>Record</th><th>Units</th><th>ROI</th></tr></thead><tbody><tr><td class="l"><b>' + esc(sp.key) + '</b></td><td>' + fmt(sp.picks) +
        '</td><td>' + esc(sp.w + '-' + sp.l + (sp.p ? '-' + sp.p : '')) + '</td><td>' + sgn(sp.net, 2) + '</td><td>' + sgn(sp.roi, 1, '%') + '</td></tr></tbody></table></div>' +
        '<p class="small" style="margin:8px 0 6px">Opens to:</p><div class="tw"><table class="mini pvt">' + head + '<tbody>' + spRows.map(row).join('') + blurRow +
        '<tr><td class="l" colspan="8"><span class="lock">Watchdog Pro</span> all ' + fmt(sp.picks) + ' ' + esc(sp.key) + ' picks</td></tr></tbody></table></div>';
    }
    html += '<h3 style="font-size:14px;margin:18px 0 8px">3. Filters and compare</h3><ul class="small">' +
      '<li>Filter any record by sport, bet type, price range and date to see where the units really came from.</li>' +
      '<li>Put up to four records side by side: record, units, ROI, sample size and form.</li></ul>' +
      '<h3 style="font-size:14px;margin:18px 0 8px">4. Open contest picks and your dashboard</h3><ul class="small">' +
      '<li>Open picks from the top 100 of each sport&rsquo;s public Covers King of Covers leaderboard, and how many agree on each side.</li>' +
      '<li>New graded results from the accounts you follow, saved views, and an optional daily email.</li></ul>' +
      '<p class="small muted">Contestants are separate from the accounts we grade. Pro shows the information and does not tell you what to bet.</p>';
    box.innerHTML = html;
  }).catch(function () {});
})();
