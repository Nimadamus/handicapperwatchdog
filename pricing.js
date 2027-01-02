(function () {
  'use strict';
  var note = document.getElementById('notice'), btns = document.querySelectorAll('[data-plan]');
  var label = { annual: 'Subscribe yearly, $499', monthly: 'Subscribe monthly, $49.99', lifetime: 'Get lifetime access, $499' };
  function show(msg) { note.hidden = false; note.textContent = msg; }
  var T = function (e) { if (window.HWDT) HWDT.ev(e); else document.addEventListener('DOMContentLoaded', function () { if (window.HWDT) HWDT.ev(e); }); };
  try {
    T(/canceled=1/.test(location.search) ? 'cancel' : 'pricing');
    if (/canceled=1/.test(location.search)) { show('Checkout was canceled. You have not been charged.'); if (window.gtag) gtag('event', 'checkout_canceled', { items: [{ item_id: 'watchdog_pro' }] }); }
    if (window.gtag) gtag('event', 'view_item', { currency: 'USD', value: 49.99, items: [{ item_id: 'watchdog_pro', item_name: 'Watchdog Pro' }] });
  } catch (_) { /* tracking is optional */ }

  // Queue a plan click that arrives before /api/me finishes so buttons never feel dead on first paint.
  var sessionState = null, queuedBtn = null, leavingForPayment = false;
  // A cached return from Stripe restores the disabled buttons too. Recheck membership first.
  window.addEventListener('pageshow', function (ev) {
    if (ev.persisted && leavingForPayment) window.location.reload();
  });
  btns.forEach(function (b) {
    b.addEventListener('click', function () {
      if (b.disabled || b.getAttribute('data-off') === '1') return;
      if (!sessionState) {
        if (queuedBtn) return;
        queuedBtn = b;
        btns.forEach(function (x) { x.disabled = true; });
        b.textContent = 'Opening secure checkout';
        return;
      }
      onPlanClick(b);
    });
  });

  var profile = '', startCheckout = function () {}, onPlanClick = function () {};

  HWD.ready.then(function (s) {
    sessionState = s;
    var afterPreview = document.getElementById('compareAfterPreview');
    if (afterPreview && (s.pro || !s.api || !s.billing)) afterPreview.hidden = true;
    if (s.pro) {
      btns.forEach(function (b) { b.textContent = 'You have Watchdog Pro'; b.disabled = true; });
      show('Your Watchdog Pro membership is active. ');
      var link = document.createElement('a');
      link.className = 'btn pro sm'; link.href = 'dashboard.html'; link.textContent = 'Open dashboard';
      var bb = document.createElement('a'); bb.className = 'btn sm'; bb.href = 'betting-board.html'; bb.textContent = 'Open the betting board';
      note.append(link, ' ', bb);
      return;
    }
    if (!s.api || !s.billing) {
      btns.forEach(function (b) { b.textContent = 'Unavailable right now'; b.disabled = true; });
      document.getElementById('planNote').textContent = 'Checkout is unavailable right now. Please try again in a few minutes.';
      return;
    }
    var guestNote = document.getElementById('guestNote');
    if (guestNote && !s.signed_in) guestNote.hidden = false;
    // Carry only the public profile ID and selected plan across a Stripe return.
    // This is display context only. The API controls membership and prices.
    var params = new URLSearchParams(location.search);
    var canceled = params.get('canceled') === '1';
    var previous = '';
    profile = params.get('profile');
    if (canceled) {
      try {
        var last = JSON.parse(sessionStorage.getItem('hwd_checkout_choice') || '{}');
        if (Date.now() - last.at < 1800000) { profile = last.profile; previous = last.plan; }
      } catch (_) {}
    }
    if (/^[a-f0-9]{10}$/.test(profile || '')) {
      fetch('data/p/' + profile + '.json').then(function (r) { return r.json(); }).then(function (p) {
        var count = Number(p.overview && p.overview.picks), name = p.summary && p.summary.name;
        var title = document.getElementById('proTitle');
        if (!title || !name) return;
        var pend = p.pend && p.pend.n > 0 && (Date.now() - Date.parse(p.pend.at)) < 54e5 ? (p.pend.t > 0 ? +p.pend.t : +p.pend.n) : 0;
        if (pend > 0 && Number.isSafeInteger(count) && count > 0) {
          title.textContent = 'Unlock ' + name + '\'s ' + pend.toLocaleString('en-US') + ' live pending pick' + (pend === 1 ? '' : 's') + ' & ' + count.toLocaleString('en-US') + ' graded picks';
        } else if (Number.isSafeInteger(count) && count > (p.ledger || []).length) {
          title.textContent = 'Explore all ' + count.toLocaleString('en-US') + ' graded picks from ' + name;
        }
      }).catch(function () {});
    } else profile = '';
    // Accurate live board availability right above the checkout plans.
    var liveBar = document.getElementById('liveAvailBar');
    if (liveBar && !s.pro) {
      var apiBase = (window.HWD && HWD.api) || '';
      var readCounts = function (u) { return fetch(u, { credentials: 'omit', cache: 'no-cache' }).then(function (r) { if (!r.ok) throw Error('counts'); return r.json(); }); };
      (apiBase ? readCounts(apiBase + '/api/public/board-preview').catch(function () { return readCounts('data/board-preview.json'); })
               : readCounts('data/board-preview.json'))
        .then(function (d) {
          var t = d && d.totals;
          if (!t) return;
          var picks = +t.picks || 0, games = +t.games || 0, accts = +t.accounts || 0;
          var lgs = Array.isArray(d.leagues) ? d.leagues.slice(0, 4).map(function (x) { return '<span>' + String(x[0]).replace(/[<>&"]/g, '') + ' (' + (+x[1] || 0) + ')</span>'; }).join('') : '';
          if (picks > 0) {
            liveBar.innerHTML = '<span class="statusdot"></span><b>Live right now:</b> ' + picks.toLocaleString('en-US') + ' eligible pending picks across ' + games.toLocaleString('en-US') + ' upcoming games (' + accts.toLocaleString('en-US') + ' tracked accounts).' + (lgs ? ' <span class="liveLeagues">' + lgs + '</span>' : '');
          } else {
            liveBar.innerHTML = '<span class="statusdot"></span><b>Available immediately:</b> Complete graded pick logs &amp; splits across tracked handicappers. Live pending picks appear automatically as upcoming games are posted.';
          }
          liveBar.hidden = false;
        }).catch(function () {});
    }
    // Phase 3: Recent settled board receipts right above #plans (wins & losses shown equally; zero live leaks).
    var proofStrip = document.getElementById('settledProofStrip');
    if (proofStrip && !s.pro) {
      fetch('data/settled-proof.json', { credentials: 'omit', cache: 'no-cache' })
        .then(function (r) { if (!r.ok) throw Error('proof'); return r.json(); })
        .then(function (d) {
          var recs = (d && Array.isArray(d.receipts) ? d.receipts : []).filter(function (x) { return x && (x.result === 'W' || x.result === 'L' || x.result === 'P'); }).slice(0, 4);
          var hasW = recs.some(function (x) { return x.result === 'W'; });
          var hasL = recs.some(function (x) { return x.result === 'L'; });
          if (!recs.length || !hasW || !hasL) return;
          var s7 = d.summary_7d || {};
          var hEsc = function (v) { return String(v == null ? '' : v).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
          var oFmt = function (v) { return v == null ? '' : ' (' + (Number(v) > 0 ? '+' : '') + Number(v) + ')'; };
          var cards = recs.map(function (x) {
            var cls = x.result === 'W' ? 'pos' : x.result === 'L' ? 'neg' : 'dim';
            var tag = x.result === 'W' ? 'WIN' : x.result === 'L' ? 'LOSS' : 'PUSH';
            return '<article class="settled-mini"><div class="settled-mini-top"><strong class="' + cls + '">' + tag + '</strong><span>' + hEsc(x.sport || '') + ' &middot; ' + hEsc(x.date || '') + '</span></div>'
              + '<div class="settled-mini-pick">' + hEsc(x.selection) + hEsc(oFmt(x.odds)) + '</div>'
              + '<div class="settled-mini-meta">' + hEsc(x.matchup) + '</div>'
              + '<div class="settled-mini-who">' + hEsc(x.name) + (x.capper_record ? ' &middot; ' + hEsc(x.capper_record) : '') + '</div></article>';
          }).join('');
          var sumLine = s7.graded_picks_7d > 0
            ? 'Last 7 days graded across established accounts: <b>' + Number(s7.graded_picks_7d).toLocaleString('en-US') + ' picks</b> (' + Number(s7.profitable_7d || 0) + ' of ' + Number(s7.active_7d || 0) + ' active accounts finished positive).'
            : 'Settled results from established tracked accounts, graded on final scores.';
          proofStrip.innerHTML = '<div class="settled-strip-head"><b>Recent settled board receipts</b><span>Wins &amp; losses shown equally &middot; zero live picks leaked</span></div>'
            + '<p class="small muted" style="margin:0 0 10px">' + sumLine + '</p>'
            + '<div class="settled-mini-grid">' + cards + '</div>'
            + '<p class="small muted" style="margin:8px 0 0">Past settled results only &mdash; not predictions or a guarantee of future profit.</p>';
          proofStrip.hidden = false;
        }).catch(function () {});
    }
    // Phase 4: Non-buyer 1-field free weekly graded recap capture (hidden for Pro members).
    var leadBox = document.getElementById('pricingLeadBox');
    if (leadBox && !s.pro && s.api) {
      var leadDone = false;
      try { leadDone = localStorage.getItem('hwd_free_recap_done') === '1'; } catch (_) {}
      if (!leadDone) {
        leadBox.innerHTML = '<div class="leadbox-h"><b>Not ready for Pro yet? Get the free Monday graded recap</b><p class="small muted">Best and worst verified 7-day records + new pick-seller reviews by email. Graded results only, never pending picks. Unsubscribe anytime.</p></div>'
          + '<form class="hwdsu leadbox-form" id="hwdPricingLeadForm" novalidate>'
          + '<input type="email" name="email" autocomplete="email" placeholder="you@example.com" aria-label="Email for free weekly graded recap" required>'
          + '<input type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px">'
          + '<button class="btn ghost" type="submit">Send free weekly recap</button>'
          + '</form><p class="small muted" id="hwdPricingLeadMsg" role="status" aria-live="polite" style="margin:8px 0 0"></p>';
        leadBox.hidden = false;
        var lf = document.getElementById('hwdPricingLeadForm'), lm = document.getElementById('hwdPricingLeadMsg');
        lf.addEventListener('submit', function (ev) {
          ev.preventDefault();
          var em = String(lf.elements.email.value || '').trim();
          if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(em)) { lm.textContent = 'Enter a valid email address.'; return; }
          var sb = lf.querySelector('button[type="submit"]'); sb.disabled = true; lm.textContent = 'Sending confirmation link...';
          fetch((window.HWD && HWD.api ? HWD.api : '') + '/api/signup', {
            method: 'POST', credentials: 'include', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ email: em, follow: profile || '', reviews: true, website: lf.elements.website.value || '' })
          }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, b: b }; }); })
            .then(function (res) {
              if (res.ok) {
                try { localStorage.setItem('hwd_free_recap_done', '1'); } catch (_) {}
                lf.hidden = true;
                lm.textContent = res.b.message || 'Check your inbox for a one-tap confirmation link.';
                try { if (window.gtag) gtag('event', 'hwd_lead_signup', { placement: 'pricing_recap', profile_id: profile || '' }); } catch (_) {}
              } else { sb.disabled = false; lm.textContent = res.b.error || 'Could not save your email. Try again in a moment.'; }
            }).catch(function () { sb.disabled = false; lm.textContent = 'Could not reach the server. Try again in a moment.'; });
        });
      }
    }
    // The lifetime button works only while the server offers it; otherwise it says so and the monthly plan stays open.
    btns.forEach(function (b) { if (b.getAttribute('data-plan') === 'lifetime' && !s.lifetime_offer) { b.setAttribute('data-off', '1'); } });
    btns.forEach(function (b) { var off = b.getAttribute('data-off') === '1'; b.disabled = off; b.textContent = off ? 'Unavailable right now' : (label[b.getAttribute('data-plan')] || 'Subscribe'); });
    document.getElementById('planNote').textContent = 'Secure checkout by Stripe.';

    startCheckout = function (b, addr) {
      var plan = b.getAttribute('data-plan'), val = plan === 'annual' || plan === 'lifetime' ? 499 : 49.99;
      btns.forEach(function (x) { x.disabled = true; });
      b.textContent = 'Opening secure checkout';
      function retry(message) {
        leavingForPayment = false;
        HWD.stage && HWD.stage('checkout_error');
        show(message);
        note.focus();
        btns.forEach(function (x) { x.disabled = x.getAttribute('data-off') === '1'; });
        b.textContent = label[plan];
      }
      try { sessionStorage.setItem('hwd_checkout_choice', JSON.stringify({ plan: plan, profile: profile, at: Date.now() })); } catch (_) {}
      HWD.stage && HWD.stage('plan_' + plan);
      // A blocked analytics script must never prevent checkout.
      var attr;
      try { if (window.HWDT) attr = HWDT.attr(); } catch (_) {}
      leavingForPayment = true;
      HWD.checkout(plan, addr || '', attr).then(function (d) {
        if (!d.url) retry(d.error || 'Checkout is not available right now. Please try again.');
      }).catch(function () { retry('Checkout did not open. Check your connection and try again.'); });
      try {
        T('checkout');
        if (window.gtag) gtag('event', 'begin_checkout', { currency: 'USD', value: val, creative_slot: (attr && attr.slot) || 'none', landing_page: (attr && attr.l) || '', profile_id: profile || '', transport_type: 'beacon', items: [{ item_id: 'watchdog_pro_' + plan, item_name: 'Watchdog Pro ' + plan, price: val, quantity: 1 }] });
      } catch (_) {}
    };

    // Go straight to Stripe Hosted Checkout (Stripe collects email & express wallets natively; signed-in sessions pre-fill server-side).
    onPlanClick = function (b) {
      if (b.disabled || b.getAttribute('data-off') === '1') return;
      startCheckout(b, '');
    };

    if (canceled && (previous === 'monthly' || previous === 'lifetime' || previous === 'annual')) {
      var chosen = document.querySelector('[data-plan="' + previous + '"]');
      if (chosen && !chosen.disabled) {
        var resume = document.createElement('button');
        resume.type = 'button'; resume.className = 'btn pro sm';
        resume.textContent = previous === 'monthly' ? 'Resume monthly checkout' : previous === 'lifetime' ? 'Resume lifetime checkout' : 'Resume annual checkout';
        resume.addEventListener('click', function () {
          if (chosen.disabled) return;
          onPlanClick(chosen);
        });
        note.appendChild(document.createTextNode(' ')); note.appendChild(resume);
        chosen.closest('.plan').classList.add('returnPlan');
      }
    }

    if (queuedBtn) {
      var pending = queuedBtn;
      queuedBtn = null;
      if (!pending.disabled && pending.getAttribute('data-off') !== '1') onPlanClick(pending);
      else {
        show('That plan is unavailable. Please choose another plan.');
        note.focus();
      }
    }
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
  var preview = document.getElementById('settledPreview');
  function unavailable() {
    if (preview) preview.textContent = 'No graded sample is available for this snapshot. Free profile records are still available.';
  }
  function stamp(iso) {
    return new Date(iso).toLocaleString('en-US', {timeZone:'America/Los_Angeles',year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}) + ' PT';
  }
  // Arriving from a profile shows that account. Its public file has no game start times, so those lines are left out.
  function chosen() {
    var q = new URLSearchParams(location.search), id = q.get('profile');
    if (q.get('canceled') === '1') {
      try {
        var last = JSON.parse(sessionStorage.getItem('hwd_checkout_choice') || '{}');
        if (Date.now() - last.at < 1800000) id = last.profile;
      } catch (_) {}
    }
    return /^[a-f0-9]{10}$/.test(id || '') ? id : null;
  }
  var picked = chosen();
  function example() {
    return fetch('data/sample.json', {cache:'no-cache'}).then(function (r) { return r.json(); }).then(function (p) { draw(p, false); });
  }
  if (!picked) example().catch(unavailable);
  else fetch('data/p/' + picked + '.json').then(function (r) {
    if (!r.ok) throw Error('No public profile');
    return r.json();
  }).then(function (p) {
    var s = p.summary || {}, led = p.ledger || [];
    if (s.id !== picked || !s.name || !s.src || !(s.picks > 0) || !led.length) throw Error('Incomplete profile');
    p.built_at = p.generated_at;
    p.examples = led.slice(0, 4);
    draw(p, true);
  }).catch(function () { example().catch(unavailable); });
  function draw(p, own) {
    var s = p.summary || {}, led = p.ledger || [], examples = p.examples;
    if (!own && (!s.src || !s.name || !/^[a-f0-9]{10}$/.test(s.id) || !Number.isFinite(Date.parse(p.built_at)) ||
        !Array.isArray(examples) || examples.length !== 4 || !['W','L'].every(function (v) { return examples.some(function (x) { return x.r === v; }); }) ||
        !examples.every(function (x,i) {
          var original = led[i];
          return original && ['W','L','P'].includes(x.r) && x.m && x.pk && x.f && Number.isInteger(x.o) &&
            Math.abs(x.o) >= 100 && (!x.game_at || Date.parse(x.game_at) <= Date.parse(p.built_at)) &&
            ['pk','m','d','o','f','r','lead'].every(function (key) { return original[key] === x[key]; });
        }))) return unavailable();
    var record = s.w + '-' + s.l + (s.p ? '-' + s.p : '');
    if (preview) {
      preview.innerHTML = '<p><a href="handicappers/' + s.id + '.html">' + esc(s.name) + ' · ' + esc(s.src) +
        '</a> · ' + fmt(s.picks) + ' graded picks</p><div class="settledRecord"><span><b>' + esc(record) + '</b>Record</span><span><b>' + sgn(s.units, 2) + '</b>Units</span><span><b>' + sgn(s.roi, 1, '%') +
        '</b>ROI</span></div><p class="small muted">' + (own ? 'Its latest graded picks' : 'Its latest four graded picks') + ', from the ' + esc(stamp(p.built_at)) + ' snapshot.</p>' +
        '<div class="settled-grid">' + examples.map(function (x) {
          return '<article><strong>' + (res[x.r] || esc(x.r)) + (x.f ? ' · Final ' + esc(x.f) : '') + '</strong><div>' + esc(x.sp) + ' · ' + esc(x.m) +
            '</div><b>' + esc(x.pk) + '</b><div>' + (x.o == null ? 'No price in the post' : 'Posted odds ' + odds(x.o)) + '</div><small>' +
            (x.game_at ? 'Game start ' + esc(stamp(x.game_at)) : esc(x.d)) + (x.lead == null ? '' : '<br>Posted ' + (x.lead === 0 ? 'under 1 minute' : lead(x.lead)) +
            ' before play') + '</small></article>';
        }).join('') + '</div><p class="small muted">' + (own ? 'This is the account you came from. ' :
          'This account has the most graded units among established accounts (100 or more grades) whose latest four picks have posted odds, final scores, and both a win and a loss. We show it because it is winning, so it is not a typical record. ') +
        'Past results do not predict future ones, and ' + (examples.length === 1 ? 'one pick' : 'a handful of picks') + ' cannot show a win rate.</p>' +
        (s.picks > led.length ? '<p>The free profile lists the latest ' + led.length + '. Pro opens all ' + fmt(s.picks) + ' graded picks from ' + esc(s.name) + ', with filters and the picks behind each split.</p>' :
          '<p>Every graded pick from this account is already free on its profile. Pro opens the full log of accounts with longer records.</p>');
    }
    var who = s.name || ('tracked account #' + String(s.id || '').slice(0, 6).toUpperCase());
    var rec = s.w + '-' + s.l + (s.p ? '-' + s.p : '');
    var showing = Math.min(led.length,Math.max(4, Math.floor(Number(window.HWD_PV_ROWS) || 4)));
    var more = Math.max(0, s.picks - led.length);
    var sports = (p.sports || []).slice().sort(function (a, b) { return b.picks - a.picks; });
    var sp = sports[0], spRows = sp ? led.filter(function (x) { return x.sp === sp.key; }).slice(0, 3) : [];
    var html = '<p class="muted">' + (own ? 'The account you came from: ' : 'A real example: ') + esc(who) + ', ' + fmt(s.picks) + ' graded picks, ' + esc(rec) + ', ' + sgn(s.units, 2, 'u') + ', ' + sgn(s.roi, 1, '%') +
      ' ROI. This example is graded history from a tracked account. Past results, not predictions.</p>' +
      '<h3 style="font-size:14px;margin:16px 0 8px">1. The complete graded pick log</h3>' +
      '<p class="small muted">Free profiles show the latest ' + led.length + '. Pro opens ' + (more ? 'every one of the ' + fmt(s.picks) : 'the complete log') + ', with the price, the final score and how long before the start it was posted.</p>' +
      '<div class="tw"><table class="mini pvt">' + head + '<tbody>' + led.slice(0, showing).map(row).join('') +
      (more ? '<tr><td class="l" colspan="8"><span class="lock">Watchdog Pro</span> ' + fmt(more) + ' grades beyond the free profile</td></tr>' : '') + '</tbody></table></div>';
    if (sp && spRows.length) {
      html += '<h3 style="font-size:14px;margin:18px 0 8px">2. The picks behind any stat</h3>' +
        '<p class="small muted">Pro opens these rows on every established profile. Click one to list the exact graded picks that make it up.</p>' +
        '<div class="tw"><table class="mini"><thead><tr><th class="l">Sport</th><th>Picks</th><th>Record</th><th>Units</th><th>ROI</th></tr></thead><tbody><tr><td class="l"><b>' + esc(sp.key) + '</b></td><td>' + fmt(sp.picks) +
        '</td><td>' + esc(sp.w + '-' + sp.l + (sp.p ? '-' + sp.p : '')) + '</td><td>' + sgn(sp.net, 2) + '</td><td>' + sgn(sp.roi, 1, '%') + '</td></tr></tbody></table></div>' +
        '<p class="small" style="margin:8px 0 6px">Opens to:</p><div class="tw"><table class="mini pvt">' + head + '<tbody>' + spRows.map(row).join('') +
        '<tr><td class="l" colspan="8"><span class="lock">Watchdog Pro</span> all ' + fmt(sp.picks) + ' ' + esc(sp.key) + ' picks</td></tr></tbody></table></div>';
    }
    html += '<h3 style="font-size:14px;margin:18px 0 8px">3. Filters and compare</h3><ul class="small">' +
      '<li>Filter any record by sport, bet type, price range and date to see where the units really came from.</li>' +
      '<li>Put up to four records side by side: record, units, ROI, sample size and form.</li></ul>' +
      '<h3 style="font-size:14px;margin:18px 0 8px">4. Pending picks and your dashboard</h3><ul class="small">' +
      '<li>Eligible pending picks from tracked accounts, before the scheduled start. What is listed varies by sport and time.</li>' +
      '<li>New graded results from the accounts you follow, saved views, and a daily morning email you can turn off.</li></ul>' +
      '<p class="small muted">Pro shows the information and does not tell you what to bet.</p>';
    box.innerHTML = html;
  }
})();
