(function () {
  'use strict';
  var box = document.getElementById('acct');
  var P = new URLSearchParams(location.search);
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var day = function (t) { return t ? new Date(t * 1000).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }) : 'n/a'; };
  var clean = function () { history.replaceState(null, '', location.pathname); };

  var NEXT_MAP = { pricing: 'pricing.html', board: 'betting-board.html', dashboard: 'dashboard.html' };
  function saveNext(n) { try { if (n && NEXT_MAP[n]) localStorage.setItem('hwd_next', JSON.stringify({ to: NEXT_MAP[n], at: Date.now() })); } catch (_) {} }
  function takeNext() {
    try {
      var r = JSON.parse(localStorage.getItem('hwd_next') || 'null');
      localStorage.removeItem('hwd_next');
      if (r && Date.now() - r.at < 36e5 && Object.values(NEXT_MAP).indexOf(r.to) >= 0) return r.to;
    } catch (_) {}
    return null;
  }
  saveNext(P.get('next'));

  function signedOut(msg) {
    box.innerHTML = '<div class="ph"><h1>Sign in</h1></div><div class="pb">' + (msg ? '<div class="notice">' + esc(msg) + '</div>' : '') +
      '<p class="muted" style="margin:0 0 14px">Enter the email you used for Watchdog Pro or the free weekly email and we will send you a sign in link. New here? Follow any account from its profile for a free weekly results email, or <a href="pricing.html" style="text-decoration:underline">see Watchdog Pro</a>.</p>' +
      '<form id="lf" class="row"><input id="em" type="email" required placeholder="you@example.com" autocomplete="email" aria-label="Email"><button class="btn" type="submit">Email me a link</button></form><p class="muted small" id="lm" role="status"></p></div>';
    document.getElementById('lf').addEventListener('submit', function (e) {
      e.preventDefault();
      if (window.HWD && HWD.checkEmail && !HWD.checkEmail(document.getElementById('em'), document.getElementById('lm'))) return;
      var b = this.querySelector('button'); b.disabled = true;
      HWD.login(document.getElementById('em').value).then(function (d) {
        b.disabled = false;
        document.getElementById('lm').innerHTML = esc(d.message || d.error || 'Something went wrong.') + (d.dev_link ? ' <a href="' + esc(d.dev_link) + '" style="text-decoration:underline">Test link</a>' : '');
      }).catch(function () {
        b.disabled = false;
        document.getElementById('lm').textContent = 'We could not confirm delivery. Check your inbox or request another link.';
      });
    });
  }

  function nav(s) {
    var cta = document.querySelector('.top .btn.pro'), extra = cta && cta.previousElementSibling;
    if (extra && extra.classList.contains('ghost')) extra.textContent = s.signed_in ? 'Account' : 'Sign in';
    if (cta && s.pro) { cta.textContent = 'Dashboard'; cta.href = 'dashboard.html'; if (extra && extra.classList.contains('ghost')) extra.remove(); }
  }
  // Preview a1201: plain words for every Stripe status (was the raw code, e.g. "Not active (past_due)"), and a short
  // first-steps list so a new account knows what to do next. Each step reads state the account page already has.
  var STATUS_WORDS = { past_due: 'Payment overdue, Stripe is retrying', unpaid: 'Ended, payment did not go through', canceled: 'Ended',
    incomplete: 'Checkout not finished', incomplete_expired: 'Checkout expired', trialing: 'Trial', paused: 'Paused' };
  function steps(s) {
    var n = s.follows || 0, list = [
      [n >= 3, n >= 3 ? 'You follow ' + n + ' accounts.' : 'Follow 3 accounts you read. Open any profile from the <a href="cappers.html" style="text-decoration:underline">rankings</a> and press Follow.' + (n ? ' (' + n + ' so far)' : '')],
      [!!s.digest, s.digest ? 'Weekly email is on.' : 'Turn on the free weekly email above. It lands every Monday with graded results only.'],
      s.pro ? [true, 'Pro is active: your <a href="dashboard.html" style="text-decoration:underline">dashboard</a> has the pending picks, your watchlist and its results.']
            : [false, 'Compare records before you pay anyone: <a href="compare.html" style="text-decoration:underline">compare two accounts</a>, then see what <a href="pricing.html" style="text-decoration:underline">Watchdog Pro</a> opens.']
    ];
    var done = list.filter(function (x) { return x[0]; }).length;
    if (done === list.length) return '';
    return '<div class="notice" style="margin-top:14px"><b>Getting started</b> <span class="muted small">' + done + ' of ' + list.length + ' done</span><ol style="margin:8px 0 0 18px;padding:0">' +
      list.map(function (x) { return '<li style="margin:4px 0' + (x[0] ? ';opacity:.6' : '') + '">' + (x[0] ? '&#10003; ' : '') + x[1] + '</li>'; }).join('') + '</ol></div>';
  }
  // Since your last visit: compares the public graded index now with a snapshot kept in this browser.
  // A new visit starts after 6 hours away, so reloading keeps showing the same changes. Graded results only.
  function metric(value) {
    if (typeof value === 'string' && value.trim()) value = Number(value);
    return Number.isFinite(value) ? value : null;
  }
  function since(ids, by, sg) {
    var K = 'hwd_since_v1', now = Date.now(), st = {};
    try { st = JSON.parse(localStorage.getItem(K) || '{}') || {}; } catch (e) { st = {}; }
    var snap = {}; ids.forEach(function (id) { var c = by[id]; if (c) snap[id] = [+c.w || 0, +c.l || 0, +c.p || 0, metric(c.units), true]; });
    if (!st.curAt || now - st.curAt > 216e5) { if (st.cur) { st.base = st.cur; st.baseAt = st.curAt; } st.cur = snap; st.curAt = now; }
    try { localStorage.setItem(K, JSON.stringify(st)); } catch (e) {}
    var head = '<h2 style="font-size:16px;margin:18px 0 8px">Since your last visit</h2>';
    if (!st.base) return head + '<p class="muted small">Come back after the next games are graded and this shows every new win, loss and unit change for the records you follow.</p>';
    var rows = ids.map(function (id) {
      var b = st.base[id], c = by[id]; if (!b || !c) return '';
      var dw = (+c.w || 0) - b[0], dl = (+c.l || 0) - b[1], dp = (+c.p || 0) - b[2], du = null;
      // Earlier snapshots stored unavailable units as zero. Only trust marked values or nonzero legacy values.
      if (metric(c.units) !== null && metric(b[3]) !== null && (b[4] || b[3] !== 0)) {
        du = Math.round((c.units - b[3]) * 100) / 100;
      }
      if (dw + dl + dp <= 0) return '';
      return '<li style="margin:4px 0"><b>' + esc(c.name || ('#' + String(c.id).slice(0, 6).toUpperCase())) + '</b>: ' + (dw + dl + dp) + ' newly graded (' +
        dw + '-' + dl + (dp ? '-' + dp : '') + '), ' + sg(du, 2, 'u') + '</li>';
    }).join('');
    var when = new Date(st.baseAt).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
    return head + (rows ? '<ul style="margin:0;padding-left:18px">' + rows + '</ul>' : '<p class="muted small">No newly graded picks from the records you follow.</p>') +
      '<p class="muted small" style="margin:6px 0 0">Compared with your visit on ' + esc(when) + '.</p>';
  }
  // Records you follow: ids from /api/follows, figures from the public graded index (graded picks only, never pending).
  function followed() {
    var fw = document.getElementById('fw'); if (!fw || !HWD.follows) return;
    fw.textContent = 'Loading followed records...';
    (HWD.followsNow ? HWD.followsNow() : HWD.follows()).then(function (ids) {
      if (!ids.length) { fw.textContent = ''; return; }
      return fetch('data/index.json?v=' + Math.floor(Date.now() / 6e4)).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (d) {
        var by = {}; (d.cappers || []).forEach(function (c) { by[c.id] = c; });
        var sg = function (v, dd, suf) { v = metric(v); if (v === null) return 'N/A'; return (v > 0 ? '+' : v < 0 ? '&minus;' : '') + Math.abs(v).toFixed(dd) + (suf || ''); };
        var cards = ids.map(function (id) { return by[id]; }).filter(Boolean).sort(function (a, b) { return String(b.last_pick || '').localeCompare(String(a.last_pick || '')); }).map(function (c) {
          var nm = esc(c.name || ('#' + String(c.id).slice(0, 6).toUpperCase()));
          var head = c.profile ? '<a href="handicappers/' + (c.u ? c.u + '/' : encodeURIComponent(c.id) + '.html') + '"><b>' + nm + '</b></a>' : '<b>' + nm + '</b>';
          return '<div style="border:1px solid var(--line,#e3e6eb);border-radius:10px;padding:12px">' + head +
            '<div style="font-size:18px;font-weight:700;margin:4px 0">' + sg(c.units, 2, 'u') + '</div><span class="muted small">' +
            esc(c.w + '-' + c.l + (c.p ? '-' + c.p : '')) + ', ' + (+c.picks || 0).toLocaleString() + ' graded picks, ROI ' + sg(c.roi, 1, '%') +
            (c.last_pick ? ', last graded ' + esc(c.last_pick) : '') + '</span></div>';
        });
        if (!cards.length) throw new Error('No matching records');
        fw.innerHTML = since(ids, by, sg) + '<h2 style="font-size:16px;margin:18px 0 8px">Records you follow</h2><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">' +
          cards.join('') + '</div><p class="muted small" style="margin:8px 0 0">Graded results only. Updated about every 30 minutes.</p>';
      });
    }).catch(function () {
      fw.innerHTML = '<p role="status">Followed records could not load. <button type="button" class="btn sm ghost">Retry</button></p>';
      fw.querySelector('button').onclick = followed;
    });
  }
  // One optional question. The confirm button never waits for an answer.
  var EXIT = [['seller_picks', 'Expected a specific seller’s paid picks'], ['missing_features', 'Couldn’t find a feature'], ['technical', 'Technical or login issue'],
    ['too_expensive', 'Price'], ['testing', 'Just testing'], ['other', 'Other']];
  function cancellationControl(s) {
    var area = document.createElement('div');
    area.style.marginTop = '16px';
    box.querySelector('.pb').appendChild(area);
    area.innerHTML = '<button class="btn ghost" type="button" aria-expanded="false" aria-controls="stopForm">Cancel subscription</button>' +
      '<form id="stopForm" class="notice" hidden novalidate>' +
      '<p>Turn off automatic renewal? You keep access through ' + day(s.period_end) + '.</p>' +
      (s.feedback_recorded ? '' : '<fieldset class="exitAsk"><legend>What is the main reason? (optional, one tap)</legend><div class="exitChips">' + EXIT.map(function (x) {
        return '<label><input type="radio" name="exitReason" value="' + x[0] + '"><span>' + x[1] + '</span></label>'; }).join('') + '</div></fieldset>' +
      '<div id="exitOther" hidden><label for="exitNote">Anything we should know? (optional)</label><textarea style="width:100%;box-sizing:border-box" id="exitNote" maxlength="500"></textarea></div>') +
      '<p class="small">You can cancel without answering.</p>' +
      '<div style="display:flex;flex-wrap:wrap;gap:10px"><button class="btn" type="submit">Confirm cancellation</button>' +
      '<button class="btn ghost" type="button">Keep subscription</button></div><p role="status"></p></form>';
    var open = area.querySelector('button'), form = area.querySelector('form'), asked = form.querySelector('.exitAsk');
    var submit = form.querySelector('[type=submit]'), keep = form.querySelector('[type=button]');
    var message = form.querySelector('[role=status]');
    function picked() { var r = form.querySelector('[name=exitReason]:checked'); return r ? r.value : ''; }
    function showNote() { form.querySelector('#exitOther').hidden = !picked(); }
    if (asked) asked.onchange = showNote;
    open.onclick = function () { open.hidden = true; form.hidden = false; open.setAttribute('aria-expanded', 'true'); submit.focus(); };
    keep.onclick = function () {
      form.reset(); if (asked) showNote();
      form.hidden = true; open.hidden = false; open.setAttribute('aria-expanded', 'false'); open.focus();
    };
    form.onsubmit = function (e) {
      e.preventDefault();
      if (submit.disabled) return;
      submit.disabled = keep.disabled = true;
      message.textContent = 'Turning off renewal...';
      var reason = asked ? picked() : '';
      fetch(HWD.api + '/api/cancel', { method: 'POST', credentials: 'include',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ reason: reason, comment: reason ? form.querySelector('#exitNote').value : '' })
      }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
        if (!d || !d.ok) throw Error();
        signedIn(Object.assign({}, s, { cancel_at_period_end: true, period_end: d.period_end || s.period_end }));
      }).catch(function () {
        submit.disabled = keep.disabled = false;
        message.textContent = 'We could not confirm cancellation. Check Manage billing above to verify or cancel there.';
      });
    };
  }

  function signedIn(s, msg) {
    nav(s);
    var status = s.lifetime ? 'Active, paid once, no renewal' : s.pro ? (s.cancel_at_period_end ? 'Active, ends ' + day(s.period_end) : s.payment_failed ? 'Payment failed, Stripe is retrying' : 'Active, renews ' + day(s.period_end)) :
      (s.status && s.status !== 'none' ? (STATUS_WORDS[s.status] || 'Not active') : 'No subscription');
    box.innerHTML = '<div class="ph"><h1>Your account</h1><span class="lock">' + (s.pro ? 'Watchdog Pro' : 'Free') + '</span></div><div class="pb">' +
      (msg ? '<div class="notice ok">' + esc(msg) + '</div>' : '') +
      (s.pro ? '<div class="row" style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px"><a class="btn pro" href="betting-board.html">Open the betting board</a><a class="btn ghost" href="dashboard.html">Open your dashboard</a></div>' : '') +
      '<ul class="facts"><li><span>Email</span><b>' + esc(s.email) + '</b></li><li><span>Plan</span><b>' + (s.plan === 'lifetime' ? 'Lifetime, $499 once' : s.plan === 'annual' ? '$499 a year' : s.plan === 'monthly' ? '$49.99 a month' : 'None') + '</b></li>' +
      '<li><span>Status</span><b>' + status + '</b></li><li><span>Following</span><b>' + (s.follows || 0) + ' accounts</b></li></ul>' +
      '<div class="notice" style="margin-top:14px"><label style="display:flex;gap:10px;align-items:flex-start"><input type="checkbox" id="dg"' + (s.digest ? ' checked' : '') + '><span><b>Free weekly email</b><br><span class="muted small">Every Monday: graded results of the accounts you follow, plus the best and worst records of the week. Never picks before a game.</span></span></label>' +
      '<label style="display:flex;gap:10px;align-items:flex-start;margin-top:8px"><input type="checkbox" id="dgr"' + (s.digest_reviews ? ' checked' : '') + '><span>Include new review pages on pick sellers</span></label><p class="muted small" id="dgmsg" style="margin:6px 0 0"></p></div>' +
      '<form id="ef" class="row" style="display:flex;flex-wrap:wrap;gap:10px;margin-top:14px"><input id="ne" type="email" required placeholder="New email address" autocomplete="email" aria-label="New email address"><button class="btn ghost" type="submit">Change email</button><p class="muted small" id="emsg" style="flex-basis:100%;margin:0"></p></form>' +
      '<div id="gs">' + steps(s) + '</div>' +
      '<div id="fw"></div>' +
      '<p class="muted small" id="tmrnote" style="margin:14px 0 0"><b>Handicapper Watchdog and TrustMyRecord</b> have the same operator. This account and plan cover Handicapper Watchdog. To keep a graded record of your own picks, use <a href="https://trustmyrecord.com/">TrustMyRecord</a>, which has its own sign in and billing.</p>' +
      (s.pro && s.cancel_at_period_end ? '<div class="notice">Renewal is off and you will not be charged again. Pro stays open until ' + day(s.period_end) + '. To keep it after that, turn renewal back on in Manage billing.</div>' : '') +
      (s.payment_failed ? '<div class="notice">Your last payment did not go through. Update your card in billing to keep Pro.</div>' : '') +
      '<div class="row" style="display:flex;flex-wrap:wrap;gap:10px;margin-top:16px">' + (s.pro ? '' : '<a class="btn pro" data-offer="account_cta" href="pricing.html">' + (s.status && s.status !== 'none' ? 'Reactivate Watchdog Pro' : 'Get Watchdog Pro') + '</a>') +
      '<a class="btn ghost" href="cappers.html">Open rankings</a>' + (s.pro || s.status && s.status !== 'none' ? '<button class="btn ghost" id="bill" type="button">Manage billing</button>' : '') + '<button class="btn ghost" id="out" type="button">Sign out</button></div></div>';
    if (s.can_cancel && !s.cancel_at_period_end) cancellationControl(s);
    followed();
    var al = document.getElementById('alrt');
    if (al) al.onchange = function () { al.disabled = true; var m = document.getElementById('alrtmsg');
      fetch(HWD.api + '/api/alerts', { method: 'POST', credentials: 'include', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ on: al.checked }) })
        .then(function (r) { return r.json(); }).then(function (d) { al.disabled = false; if (d.error) { al.checked = !al.checked; m.textContent = d.error; } else { m.textContent = d.alerts ? 'Alerts on.' : 'Alerts off.'; if (window.gtag) gtag('event', d.alerts ? 'alerts_on' : 'alerts_off'); } })
        .catch(function () { al.disabled = false; al.checked = !al.checked; m.textContent = 'Could not save. Try again.'; }); };
    var dg = document.getElementById('dg'), dgr = document.getElementById('dgr');
    var saveDg = function () {
      dg.disabled = dgr.disabled = true;
      var m = document.getElementById('dgmsg');
      m.textContent = 'Saving...';
      function restore(message) {
        dg.disabled = dgr.disabled = false;
        dg.checked = !!s.digest;
        dgr.checked = !!s.digest_reviews;
        m.textContent = message || 'Could not confirm the change. Please try again.';
      }
      HWD.digest(dg.checked, dgr.checked).then(function (d) {
        if (d.error || typeof d.digest !== 'boolean') { restore(d.error); return; }
        dg.disabled = dgr.disabled = false;
        dg.checked = s.digest = d.digest;
        dgr.checked = s.digest_reviews = !!d.digest_reviews;
        var gs = document.getElementById('gs');
        if (gs) gs.innerHTML = steps(s);
        m.textContent = d.digest ? 'Weekly email on.' : 'Weekly email off.';
      }).catch(function () { restore(); });
    };
    if (dg) { dg.onchange = saveDg; dgr.onchange = saveDg; }
    var ef = document.getElementById('ef');
    ef.onsubmit = function (e) {
      e.preventDefault();
      var ne = document.getElementById('ne'), m = document.getElementById('emsg');
      if (HWD.checkEmail && !HWD.checkEmail(ne, m)) return;
      HWD.changeEmail(ne.value).then(function (d) {
        m.innerHTML = esc(d.message || d.error || 'Something went wrong.') + (d.dev_link ? ' <a href="' + esc(d.dev_link) + '" style="text-decoration:underline">Test link</a>' : '');
      }).catch(function () { m.textContent = 'Could not send. Try again.'; });
    };
    var bill = document.getElementById('bill');
    if (bill) bill.onclick = function () { bill.disabled = true; HWD.portal().then(function (d) { if (!d.url) { bill.disabled = false; alertBox(d.error); } }).catch(function () {
      bill.disabled = false;
      alertBox('Billing could not open. Please try again. You can still use the cancellation option here if available.');
    }); };
    document.getElementById('out').onclick = function () { HWD.logout(); };
  }
  function alertBox(m) { var n = document.createElement('div'); n.className = 'notice'; n.setAttribute('role','alert'); n.textContent = m || 'Billing is not available right now.'; box.querySelector('.pb').prepend(n); }

  HWD.ready.then(function (s) {
    if (!s.api && !P.get('session_id')) { box.innerHTML = '<div class="ph"><h1>Watchdog Pro accounts</h1></div><div class="pb"><p class="muted" style="margin:0">Accounts are not available right now. Please try again shortly.</p></div>'; return; }
    var sid = P.get('session_id'), tok = P.get('login'), conf = P.get('confirm'), change = P.get('newemail'), next = P.get('next');
    var backBar = function () {
      var to = HWD.returnTo(); if (!to) return;
      var el = document.createElement('p'); el.className = 'muted small'; el.style.margin = '12px 0 0';
      el.innerHTML = '<a class="btn pro" href="' + to.replace(/"/g, '') + '">Continue where you left off</a>';
      el.querySelector('a').addEventListener('click', function () { HWD.clearReturn(); });
      box.appendChild(el);
    };
    if (sid) {
      function recover() {
        clean();
        HWD.stage && HWD.stage('activation_help');
        box.innerHTML = '<div class="ph"><h1>Check your Pro access</h1></div><div class="pb" role="status"><p>We could not confirm access in this browser. Please do not pay again.</p><p>Try opening your dashboard. If you are signed out, request a sign-in link using your checkout email.</p><p><a class="btn pro" href="dashboard.html?welcome=1">Check dashboard</a> <a class="btn ghost" href="account.html">Sign in by email</a></p><a href="contact.html">Get billing help</a></div>';
      }
      box.innerHTML = '<div class="ph"><h1>Confirming your purchase</h1></div><div class="pb"><p class="muted" style="margin:0">One moment.</p></div>';
      return HWD.complete(sid).then(function (d) {
        clean();
        if (d._status !== 200 || !d.pro) return recover();
        if (!d.duplicate) HWD.stage && HWD.stage('activation_ok');
        try { if (window.gtag && !d.duplicate) { var life = d.plan === 'lifetime', annual = /annual/.test(d.plan || ''); gtag('event', 'purchase', { transaction_id: sid, currency: 'USD', value: annual || life ? 499 : 49.99, items: [{ item_id: 'watchdog_pro_' + (life ? 'lifetime' : annual ? 'annual' : 'monthly'), item_name: 'Watchdog Pro', quantity: 1 }] }); }
        } catch (_) {}
        if (!d.duplicate) {   // straight to the product; the short wait lets the purchase event leave the page
          box.innerHTML = '<div class="ph"><h1>You have Watchdog Pro</h1></div><div class="pb"><p class="muted">Opening the betting board.</p><p style="margin:0"><a class="btn pro" href="betting-board.html?welcome=1">Open the betting board</a></p></div>';
          return setTimeout(function () { location.replace('betting-board.html?welcome=1'); }, 900);
        }
        return fetch(HWD.api + '/api/me', { credentials: 'include' }).then(function (r) { return r.json(); }).then(function (me) { setTimeout(backBar, 0); signedIn(me, 'You already had Watchdog Pro. The extra checkout was canceled.'); });
      }).catch(recover);
    }
    if (conf) {
      return HWD.confirm(conf).then(function (d) {
        clean();
        if (d._status !== 200) return s.signed_in ? signedIn(s, d.error) : signedOut(d.error);
        if (window.gtag) gtag('event', 'alerts_confirm');
        return fetch(HWD.api + '/api/me', { credentials: 'include' }).then(function (r) { return r.json(); }).then(function (me) { setTimeout(backBar, 0); signedIn(me, 'Confirmed. Your free weekly email starts next Monday. Follow more accounts from any profile.'); });
      });
    }
    if (change) {
      return HWD.confirmEmail(change).then(function (d) {
        clean();
        if (d._status !== 200) return s.signed_in ? signedIn(s, d.error) : signedOut(d.error);
        return fetch(HWD.api + '/api/me', { credentials: 'include' }).then(function (r) { return r.json(); }).then(function (me) { signedIn(me, 'Your email is now ' + me.email + '. Other devices were signed out.'); });
      });
    }
    if (tok) {
      clean();
      return HWD.verify(tok).then(function (d) {
        if (d._status !== 200) return s.signed_in ? signedIn(s, d.error) : signedOut(d.error);
        var savedNext = (next && NEXT_MAP[next]) || takeNext();
        if (savedNext === 'pricing.html' && !d.pro) return location.replace('pricing.html');
        if ((savedNext === 'betting-board.html' || savedNext === 'dashboard.html') && d.pro) return location.replace(savedNext === 'dashboard.html' ? 'betting-board.html?welcome=1' : 'betting-board.html');
        if (d.pro && !HWD.returnTo()) return location.replace('betting-board.html');
        return HWD.refreshSession().then(function (me) { setTimeout(backBar, 0); signedIn(me, 'You are signed in.'); });
      }).catch(function () {
        var msg = 'We could not verify this sign-in. Refresh to check your session or request a new link.';
        if (s.signed_in) signedIn(s, msg); else signedOut(msg);
      });
    }
    return s.signed_in ? signedIn(s) : signedOut();
  });
})();
