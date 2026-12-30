// PENDING_OFF_20261114: this site publishes no pending picks (owner decision, 14 Nov 2026). The page lists the most
// recently GRADED picks of established records (100 or more graded picks), read from the same free profile ledgers
// every profile already shows (data/p/<id>.json, 10 newest graded picks each). Nothing pending, no post text or links.
(function () {
  'use strict';
  var root = document.getElementById('picksRoot');
  if (!root) return;
  var MAX_ACCOUNTS = 40, DAYS_BACK = 2, CONC = 6;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var sgn = function (v, d) { return v == null ? 'n/a' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d); };
  var odds = function (o) { return o == null ? '' : (o > 0 ? '+' : '') + o; };
  function priced(g) { return g.u !== 0 && Number.isFinite(g.o) && g.o !== 0; }
  function gameDate(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    var t = Date.parse(value + 'T12:00:00Z');
    return Number.isFinite(t) && new Date(t).toISOString().slice(0, 10) === value;
  }
  var day = function (iso) { return new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric' }); };
  var head = '<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Latest graded picks</span></nav>' +
    '<div class="pagehead"><div><div class="eyebrow">Graded picks</div><h1>Latest graded picks</h1>' +
    '<p class="muted">The newest graded picks from established records (100 or more graded picks). These records use public post times. Watchdog may collect a post later. This sample covers up to 40 accounts and their 10 newest grades each. Dates are game dates in Pacific time.</p>' +
    '<p style="margin:14px 0 0;display:flex;flex-wrap:wrap;gap:8px"><a class="btn pro" data-offer="picks_board" href="betting-board.html">Open the betting board</a> <a class="btn ghost" data-offer="picks_pro" data-pro-entry href="pricing.html">Watchdog Pro ($49.99/mo)</a> <a class="btn ghost" href="research/today.html">Today on the board</a> <a class="btn ghost" href="cappers.html">Rankings</a></p></div></div>';
  root.innerHTML = head + '<div id="pkBody" class="muted" style="margin:24px 0">Loading graded picks&hellip;</div>';
  var body = function () { return document.getElementById('pkBody'); };
  var fail = function () { body().innerHTML = 'Graded picks could not be loaded right now. <a href="picks.html">Try again</a> or <a href="cappers.html">view rankings</a>.'; };

  var snapshot = '?v=' + Math.floor(Date.now() / 6e4);
  var controller = new AbortController(), deadline = setTimeout(function () { controller.abort(); }, 10000);
  fetch('data/index.json' + snapshot, { signal: controller.signal }).then(function (r) {
    if (!r.ok) throw Error('Index unavailable');
    return r.json();
  }).finally(function () { clearTimeout(deadline); }).then(function (d) {
    var est = (d.cappers || []).filter(function (r) { return r.profile && r.tier === 'established' && r.last_pick && r.units != null; });
    if (!est.length) { fail(); return; }
    var newest = est.reduce(function (m, r) { return r.last_pick > m ? r.last_pick : m; }, '');
    var cut = new Date(new Date(newest + 'T12:00:00Z') - DAYS_BACK * 864e5).toISOString().slice(0, 10);
    // last_pick is the newest post day; a game can fall a day or two after its post, so accounts are picked from a wider window
    var cutPost = new Date(new Date(cut + 'T12:00:00Z') - 2 * 864e5).toISOString().slice(0, 10);
    var pick = est.filter(function (r) { return r.last_pick >= cutPost; }).sort(function (a, b) { return b.last_pick.localeCompare(a.last_pick) || b.picks - a.picks; }).slice(0, MAX_ACCOUNTS);
    var rows = [], i = 0, live = 0, failed = 0;
    function read(id, retry) {
      var ctrl = new AbortController(), timer = setTimeout(function () { ctrl.abort(); }, 10000);
      return fetch('data/p/' + id + '.json' + snapshot, { signal: ctrl.signal }).then(function (r) {
        if (!r.ok) throw Error('Profile unavailable');
        return r.json();
      }).then(function (p) {
        if (!p || !p.summary || p.summary.id !== id || !Array.isArray(p.ledger) || !p.ledger.length || p.ledger.some(function (g) {
          return !g || !gameDate(g.d) || ['W','L','P'].indexOf(g.r) < 0 || !Number.isFinite(g.pl);
        })) throw Error('Incomplete profile');
        return p;
      }).finally(function () { clearTimeout(timer); }).catch(function (e) {
        if (!retry) throw e;
        return read(id, false);
      });
    }
    var next = function () {
      if (i >= pick.length) { if (!live) render(); return; }
      var r = pick[i++]; live++;
      read(r.id, true).then(function (p) {
        ((p && p.ledger) || []).forEach(function (g) { if (g.d && g.d >= cut && g.r) rows.push({ c: r, g: g }); });
      }).catch(function () { failed++; }).then(function () { live--; next(); });
    };
    var render = function () {
      if (!rows.length && failed) { fail(); return; }
      if (!rows.length) { body().textContent = 'No graded picks for these dates.'; return; }
      rows.sort(function (a, b) { return b.g.d.localeCompare(a.g.d) || (b.c.units - a.c.units) || a.c.id.localeCompare(b.c.id); });
      var w = 0, l = 0, p = 0, net = 0, count = 0;
      rows.forEach(function (x) { if (x.g.r === 'W') w++; else if (x.g.r === 'L') l++; else p++; if (priced(x.g)) { count++; net += x.g.pl; } });
      var units = count ? sgn(net, 2) + ' units at 1 unit each' : 'units unavailable';
      if (count && count < rows.length) units += ' across ' + count + ' priced picks';
      if (count < rows.length) units += '. Picks without odds count toward the record only';
      var ids = {}; rows.forEach(function (x) { ids[x.c.id] = 1; });
      var from = Object.keys(ids).length;
      var tr = rows.map(function (x) {
        var c = x.c, g = x.g, rc = g.r === 'W' ? 'up' : g.r === 'L' ? 'dn' : '';
        return '<tr><td class="l nowrap s2">' + esc(day(g.d)) + '</td><td class="l s3"><a href="handicappers/' + (c.u ? esc(c.u) + '/' : esc(c.id) + '.html') + '">' + esc(c.name || ('#' + c.id.slice(0, 6))) + '</a><small class="muted"> ' +
          esc(c.w + '-' + c.l + (c.p ? '-' + c.p : '')) + ', ' + sgn(c.units, 1) + 'u</small></td><td class="l hm s2">' + esc(g.sp) + '</td><td class="l s1"><b>' + esc(g.pk) + '</b>' + (g.mk ? ' <small>' + esc(g.mk) + '</small>' : '') +
          '<small class="muted"> ' + esc(g.m) + '</small></td><td class="s2">' + (priced(g) ? esc(odds(g.o)) : 'N/A') + '</td><td class="s5 ' + rc + '">' + esc({ W: 'Win', L: 'Loss', P: 'Push' }[g.r] || g.r) + '</td><td class="s2 s4' + (g.f ? '' : ' s0') + '" data-l="final">' + esc(g.f || '') +
          '</td><td class="s6 ' + (priced(g) ? rc : 'muted') + '">' + (priced(g) ? sgn(g.pl, 2) : 'N/A') + '</td></tr>';
      }).join('');
      body().className = '';
      body().innerHTML = '<p class="muted small">' + rows.length + ' graded picks from ' + from + ' established records with a game since ' + esc(day(cut)) +
        (failed ? '. Partial results. ' + failed + ' of ' + pick.length + ' profiles could not load. Combined totals withheld. <a href="picks.html">Retry</a>' :
          '. Together: ' + w + '-' + l + (p ? '-' + p : '') + ', ' + units + '.') + ' Records update every 30 minutes.</p>' +
        '<div class="panel"><div class="tw"><table class="mini stk pkt"><thead><tr><th class="l s2">Game day</th><th class="l s3">Handicapper</th><th class="l hm">Sport</th><th class="l s1">Pick</th><th class="s2">Odds</th><th class="s5">Result</th><th class="s2">Final</th><th class="s6">Units</th></tr></thead><tbody>' +
        tr + '</tbody></table></div></div>';
    };
    if (!pick.length) render();
    for (var k = 0; k < Math.min(CONC, pick.length); k++) next();
  }).catch(fail);
})();
