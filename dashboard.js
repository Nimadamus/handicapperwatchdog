// Watchdog Pro dashboard: overview, watchlist, handicapper rankings, analytics, results and alerts.
// Every number comes from the published board and the Pro data files opened with the signed in account's key.
(function () {
  'use strict';
  var root = document.getElementById('dash');
  if (!root || !window.HWD || !window.ProLib) return;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var $ = function (id) { return document.getElementById(id); };
  var num = function (v) { return (+v || 0).toLocaleString('en-US'); };
  var sg = function (v, d, suf) { if (v == null || isNaN(v)) return 'n/a'; v = +(+v).toFixed(d); return (v > 0 ? '+' : v < 0 ? '&minus;' : '') + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + (suf || ''); };
  var cls = function (v) { return v > 0 ? 'pos' : v < 0 ? 'neg' : ''; };
  var units = function (v, d) { return '<span class="' + cls(v) + '">' + sg(v, d == null ? 2 : d, 'u') + '</span>'; };
  var pct = function (v) { return v == null || isNaN(v) ? 'n/a' : (+v).toFixed(1) + '%'; };
  var rec = function (w, l, p) { return num(w) + '-' + num(l) + (p ? '-' + num(p) : ''); };
  var roi = function (w, l, u, risked, picks) {
    if (u == null) return null;
    if (risked != null) {
      if (risked <= 0) return null;
      if (picks && risked < picks && (risked < 5 || risked * 2 < picks)) return null;
      return 100 * u / risked;
    }
    return w + l ? 100 * u / (w + l) : null;
  };   // unified priced-risk rule: units / priced units risked (matches TMR Watchdog)
  var odds = function (o) { return o == null ? '<span class="dim">n/a</span>' : (o > 0 ? '+' : '&minus;') + Math.abs(o); };
  var pday = function (ms) { return new Date(ms).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' }); };
  // first game date inside an n day window: the build's own boundary, so every view counts exactly the same games
  function asOfDay() { return pday(S.index && S.index.meta && S.index.meta.built_at || Date.now()); }
  var back = function (n) { return new Date(Date.parse(asOfDay()) - (n - 1) * 864e5).toISOString().slice(0, 10); };
  var nice = function (d) { return d ? new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : 'n/a'; };
  var month = function (k) { return new Date(k + '-15T12:00:00Z').toLocaleDateString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' }); };
  var ago = function (iso) { var m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000)); return m < 2 ? 'just now' : m < 90 ? m + ' minutes ago' : m < 2880 ? Math.round(m / 60) + ' hours ago' : Math.round(m / 1440) + ' days ago'; };
  var name = function (c) { return c.name || ('#' + String(c.id).slice(0, 6).toUpperCase()); };
  var avatar = function (c, big) {
    var n = name(c).replace(/^[#@]/, ''), w = n.split(/[^A-Za-z0-9]+/).filter(Boolean), t = (w.length > 1 ? w[0][0] + w[1][0] : n.slice(0, 2)).toUpperCase();
    var h = parseInt(String(c.id).slice(0, 4), 16) % 360;
    return '<span class="av' + (big ? ' lg' : '') + '" aria-hidden="true" style="background:hsl(' + h + ',38%,30%)">' + esc(t) + '</span>';
  };
  var profileUrl = function (c) { return 'handicappers/' + (c.u ? c.u + '/' : encodeURIComponent(c.id) + '.html'); };
  var who = function (c, sub) {
    return '<div class="who">' + avatar(c) + '<span>' + (c.profile === false ? '<a>' + esc(name(c)) + '</a>' : '<button type="button" class="nm" data-analyze="' + esc(c.id) + '" title="Open analytics for ' + esc(name(c)) + '">' + esc(name(c)) + '</button>') +
      '<small>' + (sub != null ? sub : esc(c.src || '')) + '</small></span></div>';
  };
  var formBars = function (s) {
    if (!s) return '<span class="dim">n/a</span>';
    var w = 0, l = 0; String(s).split('').forEach(function (x) { if (x === 'W') w++; if (x === 'L') l++; });
    return '<span class="form" role="img" aria-label="Last ' + s.length + ' picks: ' + w + ' won, ' + l + ' lost" title="Last ' + s.length + ' graded picks, oldest to newest: ' + s + '">' + String(s).split('').map(function (x) { return '<i class="' + x + '"></i>'; }).join('') + '</span>';
  };
  var ev = function (n, p) { if (window.gtag) gtag('event', n, p || {}); };
  var SPORTS = ['NFL', 'NCAAF', 'NBA', 'NCAAB', 'NHL', 'MLB'], PAGE = 25, WIN = { 0: 0, 90: 1, 30: 2, 7: 3 };
  var ICON = {
    overview: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    watchlist: '<path d="m12 3 2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 16.9 6.6 19.8l1.1-6.1L3.2 9.4l6.1-.8z"/>',
    rankings: '<path d="M4 20V11M10 20V4M16 20v-7M22 20H2"/>',
    analytics: '<path d="M3 17l5-6 4 3 6-8 3 3"/><path d="M3 21h18"/>',
    results: '<path d="M9 6h12M9 12h12M9 18h12"/><path d="M3 6l1 1 2-2M3 12l1 1 2-2M3 18l1 1 2-2"/>',
    alerts: '<path d="M18 9a6 6 0 1 0-12 0c0 6-2 7-2 7h16s-2-1-2-7"/><path d="M10 20a2 2 0 0 0 4 0"/>'
  };
  var VIEWS = [['overview', 'Overview', 'Home'], ['watchlist', 'My Watchlist', 'Watch'], ['rankings', 'Find Handicappers', 'Find'], ['analytics', 'Advanced Analytics', 'Stats'], ['results', 'Recent Results', 'Results'], ['alerts', 'Alerts and Preferences', 'Alerts']];
  var welcome = /[?&]welcome=1/.test(location.search);
  if (welcome) history.replaceState(null, '', location.pathname + location.hash);

  function gate(title, msg, btns) {
    root.innerHTML = '<div class="card gate"><div class="eyebrow">Watchdog Pro</div><h1>' + title + '</h1><p class="muted">' + msg + '</p><p>' + btns + '</p></div>';
  }
  HWD.ready.then(function (s) {
    if (welcome && (!s.api || !s.signed_in || !s.pro)) {
      HWD.stage && HWD.stage('activation_help');
      return gate('Let’s check your access', 'Your session may still be updating. Please do not pay again. Refresh access or sign in with your checkout email.', '<a class="btn pro" href="dashboard.html?welcome=1">Refresh access</a> <a class="btn ghost" href="account.html">Sign in</a> <a href="contact.html">Get help</a>');
    }
    if (!s.api) return gate('Your dashboard', 'Accounts are not available right now. Please try again shortly.', '<a class="btn" href="cappers.html">Open rankings</a>');
    if (!s.signed_in) return gate('Your dashboard', 'Sign in to open your dashboard.', '<a class="btn pro" href="account.html">Sign in</a> <a class="btn ghost" href="pricing.html">See Watchdog Pro</a>');
    if (!s.pro) return gate('Your dashboard', 'The dashboard is part of Watchdog Pro: rankings you can filter by sport and bet type, analytics for every handicapper, your watchlist and a daily summary.', '<a class="btn pro" href="pricing.html">See Watchdog Pro</a> <a class="btn ghost" href="account.html">Your account</a>');
    start(s);
  });

  var S = { prefs: null, index: null, by: {}, follows: [], data: null, net: [], netBy: {}, opened: {}, board: [], failed: 0, loading: 0, cons: null, sport: null,
    view: 'overview', perfDays: 30, netDays: 30, trendDays: 30,
    rk: { sp: '', mk: '', src: '', days: 0, min: 100, q: '', sort: 'units', dir: -1, page: 0, open: false, focus: '', minRoi: '', minUnits: '', minWin: '', maxDd: '', consist: '', active: '', up30: false, followed: false }, sel: [],
    an: { id: '', sp: '', p: null, err: false, q: '', picks: 15, range: 0, mk: '', pq: '', team: '' },
    f: { id: '', sp: '', mk: '', res: '', days: 30, q: '', open: false }, shown: PAGE };
  var charts = {}, me;

  // ---------- charts (inline SVG drawn at the container's width, with a hover readout) ----------
  function chart(id, spec) { charts[id] = spec; return '<div class="chart" data-chart="' + id + '" style="height:' + spec.h + 'px"></div>'; }
  function ticks(lo, hi) {
    var span = (hi - lo) || 1, step = Math.pow(10, Math.floor(Math.log(span / 3) / Math.LN10)), e = span / 3 / step;
    step *= e >= 5 ? 10 : e >= 2 ? 5 : e >= 1 ? 2 : 1;
    var out = []; for (var v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
    return out;
  }
  function draw() {
    Array.prototype.forEach.call(root.querySelectorAll('[data-chart]'), function (el) {
      var c = charts[el.getAttribute('data-chart')]; if (!c || !el.clientWidth) return;
      var W = el.clientWidth, H = c.h, L = 58, R = 12, T = 12, B = c.labels || c.dates ? 28 : 8, n = c.y.length;
      var ts = c.dates && n > 1 ? c.dates.map(function (d) { return Date.parse(d + 'T12:00:00Z'); }) : null;
      var zero = c.fmt ? [] : [0], lo = Math.min.apply(null, c.y.concat(zero)), hi = Math.max.apply(null, c.y.concat(zero));
      var fmt = c.fmt || function (v) { return (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toLocaleString('en-US') + 'u'; };
      if (hi === lo) hi = lo + 1;
      var Y = function (v) { return T + (H - T - B) * (hi - v) / (hi - lo); };
      var bw = (W - L - R) / (c.type === 'bar' ? n : Math.max(1, n - 1));
      var tx = function (t) { return L + (W - L - R) * (t - ts[0]) / ((ts[n - 1] - ts[0]) || 1); };
      var X = function (i) { return ts ? tx(ts[i]) : c.type === 'bar' ? L + bw * (i + .5) : n === 1 ? (L + W - R) / 2 : L + bw * i; };
      var g = ticks(lo, hi).map(function (v) {
        return '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="' + (v === 0 ? '#3a4d6c' : '#1b2940') + '"/><text x="' + (L - 9) + '" y="' + (Y(v) + 4.5) + '" text-anchor="end">' + fmt(v) + '</text>';
      }).join('');
      var body = '';
      if (c.type === 'bar') {
        var w = Math.max(2, Math.min(34, bw - 4));
        body = c.y.map(function (v, i) {
          var y0 = Y(0), y1 = Y(v), h = Math.max(1, Math.abs(y1 - y0)), r = Math.min(4, h, w / 2), x = X(i) - w / 2, up = v >= 0, e = up ? y0 - h : y0 + h;
          return '<path fill="' + (up ? '#3dcca0' : '#f07a7a') + '" d="M' + x + ',' + y0 + 'V' + (up ? e + r : e - r) + 'Q' + x + ',' + e + ' ' + (x + r) + ',' + e + 'H' + (x + w - r) + 'Q' + (x + w) + ',' + e + ' ' + (x + w) + ',' + (up ? e + r : e - r) + 'V' + y0 + 'Z"/>';
        }).join('');
      } else {
        var pts = c.y.map(function (v, i) { return X(i).toFixed(1) + ',' + Y(v).toFixed(1); }), col = c.color || '#e4c37a', gid = 'g_' + el.getAttribute('data-chart');
        body = '<defs><linearGradient id="' + gid + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + col + '" stop-opacity=".22"/><stop offset="1" stop-color="' + col + '" stop-opacity="0"/></linearGradient></defs>' +
          '<path fill="url(#' + gid + ')" d="M' + X(0) + ',' + Y(c.fmt ? lo : 0) + 'L' + pts.join('L') + 'L' + X(n - 1) + ',' + Y(c.fmt ? lo : 0) + 'Z"/><path fill="none" stroke="' + col + '" stroke-width="2" stroke-linejoin="round" d="M' + pts.join('L') + '"/>' +
          '<circle cx="' + X(n - 1) + '" cy="' + Y(c.y[n - 1]) + '" r="4" fill="' + col + '" stroke="#0f1725" stroke-width="2"/>';
      }
      var lab = '';
      if (ts) lab = dateTicks(ts, Math.max(2, Math.floor((W - L - R) / 92))).map(function (k) {
        var x = tx(k.t); return '<line x1="' + x + '" x2="' + x + '" y1="' + (H - B) + '" y2="' + (H - B + 5) + '" stroke="#3a4d6c"/><text x="' + x + '" y="' + (H - 5) + '" text-anchor="' + (x - L < 26 ? 'start' : W - R - x < 26 ? 'end' : 'middle') + '">' + k.label + '</text>';
      }).join('');
      else if (c.labels) {
        var every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((W - L) / 74))));
        lab = c.labels.map(function (t, i) {
          if (i % every) return '';
          var a = c.type === 'bar' ? 'middle' : i === 0 ? 'start' : i > n - 1 - every / 2 ? 'end' : 'middle';
          return '<text x="' + X(i) + '" y="' + (H - 4) + '" text-anchor="' + a + '">' + esc(t) + '</text>';
        }).join('');
      }
      el.innerHTML = '<svg height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(c.label) + '">' + g + body + lab + '<line class="cx" y1="' + T + '" y2="' + (H - B) + '" stroke="#8ea3b8" stroke-dasharray="3 3" visibility="hidden"/><circle class="pt" r="5.5" fill="' + (c.color || '#e4c37a') + '" stroke="#fff" stroke-width="2" visibility="hidden"/></svg><div class="tip" hidden></div>';
      var tip = el.lastChild, cx = el.querySelector('.cx'), pt = el.querySelector('.pt');
      var move = function (e) {
        var px = e.clientX - el.getBoundingClientRect().left;
        var i = Math.max(0, Math.min(n - 1, c.type === 'bar' ? Math.floor((px - L) / bw) : Math.round((px - L) / bw)));
        if (ts) { i = 0; for (var k = 1; k < n; k++) if (Math.abs(X(k) - px) < Math.abs(X(i) - px)) i = k; }
        tip.hidden = false; tip.innerHTML = c.tip(i);
        cx.setAttribute('x1', X(i)); cx.setAttribute('x2', X(i)); cx.setAttribute('visibility', 'visible');
        if (c.type !== 'bar') { pt.setAttribute('cx', X(i)); pt.setAttribute('cy', Y(c.y[i])); pt.setAttribute('visibility', 'visible'); }
        tip.style.left = Math.max(0, Math.min(W - tip.offsetWidth, X(i) + 10 > W - tip.offsetWidth ? X(i) - tip.offsetWidth - 10 : X(i) + 10)) + 'px';
        tip.style.top = '4px';
      };
      el.onpointermove = el.onpointerdown = move;
      el.onpointerleave = function () { tip.hidden = true; cx.setAttribute('visibility', 'hidden'); pt.setAttribute('visibility', 'hidden'); };
    });
  }
  // evenly spaced calendar ticks: days or weeks counted back from the latest date, or month starts for long histories
  function dateTicks(ts, max) {
    var day = 864e5, span = (ts[ts.length - 1] - ts[0]) / day, out = [], t, i;
    var md = function (v) { return new Date(v).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }); };
    var step = [1, 2, 7, 14, 28].filter(function (d) { return span / d < max; })[0];
    if (step) { for (t = ts[ts.length - 1]; t >= ts[0] - 1; t -= step * day) out.unshift({ t: t, label: md(t) }); return out; }
    var d = new Date(ts[0]), months = Math.max(1, Math.ceil(span / 30.4 / max));
    for (i = 1; ; i += months) { t = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + i, 1, 12); if (t > ts[ts.length - 1]) return out; out.push({ t: t, label: new Date(t).toLocaleDateString('en-US', { month: 'short', year: '2-digit', timeZone: 'UTC' }).replace(' ', " '") }); }
  }
  var rz; window.addEventListener('resize', function () { clearTimeout(rz); rz = setTimeout(draw, 120); });
  function spark(vals, w, h) {
    if (!vals || vals.length < 2) return '';
    var lo = Math.min.apply(null, vals.concat(0)), hi = Math.max.apply(null, vals.concat(0)), r = (hi - lo) || 1, up = vals[vals.length - 1] >= 0;
    var pts = vals.map(function (v, i) { return (i * (w - 2) / (vals.length - 1) + 1).toFixed(1) + ',' + (h - 2 - (v - lo) / r * (h - 4)).toFixed(1); });
    return '<svg class="spark" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" aria-hidden="true"><polyline fill="none" stroke="' + (up ? '#3dcca0' : '#f07a7a') + '" stroke-width="1.8" stroke-linejoin="round" points="' + pts.join(' ') + '"/></svg>';
  }
  function hbars(rows, label) {
    rows = rows.filter(function (r) { return r.picks; });
    if (!rows.length) return '<div class="empty2">No graded picks in this split.</div>';
    var peak = Math.max.apply(null, rows.map(function (r) { return Math.abs(r.net); }).concat(0.01));
    return '<div role="list" aria-label="' + esc(label) + '">' + rows.map(function (r) {
      var w = Math.max(1, Math.round(50 * Math.abs(r.net) / peak)), k = String(r.key).replace('|', ' · ');
      return '<div class="hbar" role="listitem"><span class="k"><b title="' + esc(k) + '">' + esc(k) + '</b><small>' + rec(r.w, r.l, r.p) + ' &middot; ROI ' + sg(r.roi != null ? r.roi : roi(r.w, r.l, r.net), 1, '%') + '</small></span><span class="t" aria-hidden="true"><i class="' + (r.net < 0 ? 'dn' : '') + '" style="width:' + w + '%"></i></span><b class="' + cls(r.net) + '">' + sg(r.net, 1, 'u') + '</b></div>';
    }).join('') + '</div>';
  }
  var card = function (title, sub, body, right) { return '<section class="card"><header><div><h2>' + title + '</h2>' + (sub ? '<p>' + sub + '</p>' : '') + '</div>' + (right || '') + '</header><div class="in">' + body + '</div></section>'; };
  var seg = function (attr, cur, opts, label) { return '<div class="seg" role="group" aria-label="' + label + '">' + opts.map(function (o) { return '<button type="button" ' + attr + '="' + o[0] + '" aria-pressed="' + (String(o[0]) === String(cur)) + '">' + o[1] + '</button>'; }).join('') + '</div>'; };
  var kpi = function (label, value, sub, extra, href, c) {
    var inner = '<span class="l">' + label + '</span><span class="v ' + (c || '') + '">' + value + '</span><span class="s">' + sub + '</span>' + (extra || '');
    return href ? '<a class="card kp" href="' + href + '">' + inner + '</a>' : '<div class="card kp">' + inner + '</div>';
  };

  // ---------- data helpers ----------
  function tally(rows) { var t = { w: 0, l: 0, p: 0, net: 0, n: 0, risked: 0 }; rows.forEach(function (r) { if (r.result === 'W') t.w++; else if (r.result === 'L') t.l++; else if (r.result === 'P') t.p++; else return; t.n++; t.net += r.pl || 0; t.risked += Number(r.stake != null ? r.stake : (r.u != null ? r.u : 0)) || 0; }); return t; }
  function since(rows, days) { var from = back(days), end = asOfDay(); return rows.filter(function (r) { return r.date && r.date >= from && r.date <= end; }); }
  function daily(rows) {   // running units by game date
    var by = {}; rows.forEach(function (r) { if (!r.date) return; var d = by[r.date] = by[r.date] || { net: 0, w: 0, l: 0, p: 0 }; d.net += r.pl || 0; d[r.result.toLowerCase()]++; });
    var run = 0; return Object.keys(by).sort().map(function (d) { run += by[d].net; return { d: d, day: by[d], run: +run.toFixed(2) }; });
  }
  // one account's totals in the cube for the chosen sport, bet type and timeframe
  function slice(id, sp, mk, days) {
    var c = S.data.cube[id]; if (!c) return null;
    var o = WIN[days] * 4, w = 0, l = 0, p = 0, u = 0;
    Object.keys(c.k).forEach(function (key) {
      var i = key.indexOf('|');
      if ((sp && key.slice(0, i) !== sp) || (mk && key.slice(i + 1) !== mk)) return;
      var a = c.k[key]; w += a[o]; l += a[o + 1]; p += a[o + 2]; u += a[o + 3];
    });
    return { w: w, l: l, p: p, n: w + l + p, units: +u.toFixed(2), roi: roi(w, l, u), form: c.f };
  }
  // one account's last n days: the same cube Rankings uses, or its pick log when it is too small for the cube
  function windowOf(c, days) {
    // the pick log first (unrounded, same rows as Overview and Results), the Rankings cube when no log is loaded
    var rows = logOf(c.id);
    if (rows) { var t = tally(since(rows.map(norm), days)); return { w: t.w, l: t.l, p: t.p, net: t.net, picks: t.n }; }
    var x = slice(c.id, '', '', days);
    return x ? { w: x.w, l: x.l, p: x.p, net: x.units, picks: x.n } : null;
  }
  // the screen itself lives in pro-lib.js so it can be tested on its own (DISCOVERY_20261210)
  function rankRows(f) { return ProLib.screen(S.index.cappers, S.data.cube, f, { follows: S.follows, today: pday(Date.now()) }); }
  var uniqKeys = function (part) { var o = {}; Object.keys(S.data.cube).forEach(function (id) { Object.keys(S.data.cube[id].k).forEach(function (k) { o[k.split('|')[part]] = (o[k.split('|')[part]] || 0) + S.data.cube[id].k[k][0] + S.data.cube[id].k[k][1]; }); }); return Object.keys(o).filter(function (k) { return k !== 'Other'; }).sort(function (a, b) { return o[b] - o[a]; }); };
  function logOf(id) { return S.opened[id] || S.netBy[id] || null; }
  function runOf(id, days) { var rows = logOf(id); if (!rows) return null; var d = daily(since(rows.map(norm), days)); return d.length ? [0].concat(d.map(function (x) { return x.run; })) : null; }
  function norm(r) { return r.result !== undefined ? r : { date: r.d, result: r.r, pl: +r.pl || 0, sport: r.sport || r.sp || 'Other' }; }
  // an account with graded picks whose breakdown is being rebuilt has no window figures: say so, never "none graded"
  var rebuilding = function (c) { return !!c.basic && c.picks > 0; };
  // followed accounts left out of windowed totals while their breakdown is rebuilt; never shown as zero
  var heldFollows = function () { return S.follows.map(function (id) { return S.by[id]; }).filter(function (c) { return c && rebuilding(c) && !windowOf(c, 30); }); };
  var heldNote = function (n) { return ' Totals leave out ' + n + (n === 1 ? ' account whose breakdown is updating.' : ' accounts whose breakdowns are updating.'); };
  var follows = function (id) { return S.follows.indexOf(id) >= 0; };
  var star = function (c) { var on = follows(c.id); return '<button type="button" class="star" data-' + (on ? 'unfollow' : 'follow') + '="' + esc(c.id) + '" aria-pressed="' + on + '" aria-label="' + (on ? 'Stop following ' : 'Follow ') + esc(name(c)) + '" title="' + (on ? 'On your watchlist' : 'Add to watchlist') + '">' + (on ? '&#9733;' : '&#9734;') + '</button>'; };

  // ---------- start ----------
  // the profile or board a new buyer was reading when they went to pay (read once, on the welcome visit only)
  var came = (function () {
    var to = welcome && HWD.returnTo(); if (!to || /dashboard/.test(to)) return null;
    HWD.clearReturn(); var m = /\/handicappers\/([0-9a-f]{10})\.html/.exec(to);
    var n = /\/handicappers\/([a-z0-9-]{1,80})\//.exec(to);
    return { to: to, id: m ? m[1] : null, slug: n ? n[1] : null };
  })();
  // a mistyped address means no sign in link or receipt ever arrives, so say it while the buyer is still signed in
  function typoNote(email) {
    var fix = email && HWD.emailTypo && HWD.emailTypo(email); if (!fix) return '';
    return '<div class="dalert" role="alert"><span>Check your email address: <b>' + esc(email) + '</b> looks like it should be <b>' + esc(fix) + '</b>. Sign in links and summaries cannot reach a mistyped address.</span><a href="contact.html">Ask us to correct it</a></div>';
  }
  function start(s) {
    me = s;
    var nav = VIEWS.map(function (v) { return '<a href="#' + v[0] + '" data-nav="' + v[0] + '"><svg viewBox="0 0 24 24" aria-hidden="true">' + ICON[v[0]] + '</svg><span class="long">' + v[1] + '</span><span class="short" aria-hidden="true">' + v[2] + '</span></a>'; }).join('');
    root.innerHTML = '<div class="dx"><aside class="dside"><div class="dplan">Watchdog Pro</div><nav class="dnav" aria-label="Dashboard">' + nav + '</nav>' +
      '<div class="foot2">Records are past results, not predictions. <a href="how-we-grade.html">How we grade</a><br><a href="account.html">Account and billing</a></div></aside>' +
      '<div class="dmain"><div class="dhead"><div><h1 id="dtitle">Overview</h1><p id="dsum">Loading your dashboard.</p></div><span class="fresh" id="fresh" hidden><i aria-hidden="true"></i><span></span></span></div>' +
      (me.payment_failed ? '<div class="dalert" role="alert"><span>Your last payment did not go through.</span><a href="account.html">Update your card to keep Pro</a></div>' : '') +
      typoNote(me.email) + '<div id="donb"></div><div id="dview"><div class="grid g4">' + '<div class="card kp"><div class="skel"></div></div>'.repeat(4) + '</div></div></div></div><p class="dmsg" id="dmsg" role="status" aria-live="polite"></p>';
    if (welcome) $('donb').innerHTML = '<div class="journeyNotice" role="status">Pro is active. Loading your records…</div>';
    load0();
  }
  function load0() {
    // a failed preferences call must never be followed by a save that would overwrite what is stored
    var prefs = HWD.savePrefs({ visit: 1 }).then(function (p) { if (p._status !== 200) throw 0; return p; }).catch(function () { return null; });
    var index = fetch('data/index.json?v=' + Math.floor(Date.now() / 6e4)).then(function (r) { if (!r.ok) throw 0; return r.json(); });
    var wait;
    var deadline = new Promise(function (_, reject) { wait = setTimeout(function () { reject(Error('Dashboard timeout')); }, 18000); });
    Promise.race([Promise.all([prefs, index, HWD.followsNow(), HWD.board()]), deadline]).then(function (x) {
      clearTimeout(wait);
      S.prefs = x[0]; S.index = x[1]; S.follows = x[2].slice(); S.data = x[3];
      S.data.cube = S.data.cube || {};
      // a build with contest open picks switched off hides every mention of them
      S.contest = !(S.index.meta && S.index.meta.pro && S.index.meta.pro.contest === false);
      (S.index.cappers || []).forEach(function (c) { S.by[c.id] = c; if (came && came.slug && c.u === came.slug) came.id = c.id; });
      S.net = ProLib.buildBoard(S.index, S.data.ledgers).filter(function (r) { return r.result === 'W' || r.result === 'L' || r.result === 'P'; });
      S.net.forEach(function (r) { (S.netBy[r.id] = S.netBy[r.id] || []).push(r); });
      var f = $('fresh'), built = S.index.meta && S.index.meta.built_at;
      f.hidden = !built;
      if (built) { f.classList.toggle('old', Date.now() - Date.parse(built) > 36 * 36e5); f.lastChild.textContent = 'Records updated ' + ago(built) + (S.data.through ? ', graded through ' + nice(S.data.through) : ''); }
      // the contest source can be down: keep checking so the card fills in without a reload
      var loadCons = function () {
        HWD.consensus().then(function (c) { S.cons = c; }).catch(function () { S.cons = false; }).then(function () {
          var down = !S.cons || !Object.keys(S.cons.sports || {}).length;
          // A successful response must not stop refreshes or leave old consensus on screen.
          setTimeout(function () {
            if (!me.pro || !me.signed_in || !S.contest) return;
            HWD._cons = null;
            loadCons();
          }, 300000);
          var slot = $('overviewContest');
          if (S.view === 'overview' && slot && !(down && loadCons.shown)) {
            var active = slot.contains(document.activeElement) && document.activeElement.getAttribute('data-sport');
            slot.innerHTML = contestCard();
            if (active) Array.prototype.forEach.call(slot.querySelectorAll('[data-sport]'), function (btn) {
              if (btn.getAttribute('data-sport') === active) btn.focus({preventScroll:true});
            });
          }
          loadCons.shown = down;
        });
      };
      if (S.contest) loadCons();
      var first = load();
      route(true);
      HWD.stage && HWD.stage('dashboard_ready');
      return first;
    }).catch(function () {
      clearTimeout(wait);
      HWD.stage && HWD.stage('dashboard_error');
      $('donb').innerHTML = '<div class="journeyNotice"><b>Your Pro access is active.</b> You can still open a record while we reconnect. <a class="btn sm pro" href="' + (came && came.slug ? 'handicappers/' + came.slug + '/#picks' : came && came.id ? 'handicappers/' + came.id + '.html#picks' : 'cappers.html') + '">' + (came && (came.id || came.slug) ? 'Open your record' : 'Browse records') + '</a></div>';
      $('dsum').textContent = 'Your records could not be loaded.';
      $('dview').innerHTML = '<div class="card empty2">The data did not arrive. Check your connection and try again.<br><button type="button" class="btn sm" data-reload>Try again</button></div>';
    });
  }

  // ---------- pick logs of followed accounts, most recently active first, a few at a time
  function verifiedLog(d, overview) {
    return !!d && ProLib.matchesLedger(d.ledger, overview);
  }
  var loadingLogs = null;
  function load() {
    // A follow during a refresh can add a new ID. Keep just one pool of five readers.
    if (loadingLogs) return loadingLogs.then(load);
    var ids = S.follows.filter(function (id) { return S.by[id] && !rebuilding(S.by[id]) && !S.opened[id] && S.by[id].picks; })
      .sort(function (a, b) { return String(S.by[b].last_pick || '').localeCompare(String(S.by[a].last_pick || '')); });
    S.loading = ids.length;
    var next = function () {
      var id = ids.shift(); if (!id) return Promise.resolve();
      return HWD.capper(id).then(function (d) { if (!verifiedLog(d,S.by[id])) { if (HWD._c) delete HWD._c[id]; throw Error('Incomplete record'); } S.opened[id] = d.ledger; }).catch(function () { S.opened[id] = false; }).then(next);
    };
    loadingLogs = Promise.all([next(), next(), next(), next(), next()]).then(function () {
      S.loading = 0;
      loadingLogs = null;
      rebuild();
      if (S.view !== 'rankings' && S.view !== 'analytics') render();
    });
    return loadingLogs;
  }
  function rebuild() {
    var led = {}; S.failed = 0;
    S.follows.forEach(function (id) { if (S.opened[id]) led[id] = S.opened[id]; else if (S.opened[id] === false) S.failed++; });
    S.board = ProLib.sortRows(ProLib.buildBoard(S.index, led), 'date', -1).filter(function (r) { return r.result === 'W' || r.result === 'L' || r.result === 'P'; });
  }

  // ---------- router ----------
  function route(initial) {
    if (!S.index) return;
    var h = location.hash.slice(1).split('?')[0].split('/'), v = VIEWS.some(function (x) { return x[0] === h[0]; }) ? h[0] : 'overview';
    var changed = v !== S.view;
    S.view = v;
    if (v === 'analytics') {
      var requested = h.slice(1).join('/').toLowerCase();
      var selected = requested || (S.by[S.an.id] && S.an.id) || defaultId();
      // Pin implicit selections so Back cannot reopen the most recently viewed record.
      if (!requested && selected) history.replaceState(history.state, '', '#analytics/' + selected);
      openAnalytics(selected);
    }
    else render();
    if (changed && !initial) { window.scrollTo(0, 0); ev('dashboard_view', { view: v }); }
  }
  window.addEventListener('hashchange', function () { route(false); });
  function render() {
    if (!S.index) return;
    var v = VIEWS.filter(function (x) { return x[0] === S.view; })[0];
    $('dtitle').textContent = v[1];
    Array.prototype.forEach.call(root.querySelectorAll('[data-nav]'), function (a) { if (a.getAttribute('data-nav') === S.view) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    charts = {};
    var a = document.activeElement, fid = a && root.contains(a) && a.id, pos = fid && a.selectionStart;
    ({ overview: vOverview, watchlist: vWatch, rankings: vRank, analytics: vAnalytics, results: vResults, alerts: vAlerts })[S.view]();
    onboarding();
    if (S.failed && !S.loading && ['watchlist','overview','results'].indexOf(S.view) >= 0) {
      $('dview').insertAdjacentHTML('afterbegin','<div class="journeyNotice" role="status">' + S.failed + (S.failed === 1 ? ' record could' : ' records could') + ' not be verified. Pick log totals and exports are paused. <button class="btn sm ghost" type="button" data-retrylogs>Retry records</button></div>');
    }
    if (fid && $(fid)) { $(fid).focus(); if (pos != null && $(fid).setSelectionRange) $(fid).setSelectionRange(pos, pos); }
    draw();
  }
  function summary(t) { $('dsum').innerHTML = t; }

  // ---------- onboarding: small, dismissible ----------
  var ONB = 'hwd_dash_onb';
  function dismissed() { try { return localStorage.getItem(ONB) === '1'; } catch (e) { return false; } }
  // Pending picks are what most members join for, so they lead the page. The count is the one baked with the sealed feed.
  function pendingCard() {
    var m = S.index.meta && S.index.meta.pro, n = m && m.pending_feed ? +m.pending_count || 0 : 0;
    if (!n) return '';
    return '<section class="journey pendlead" aria-label="Pending picks"><div class="eyebrow">Unlocked</div><h2>' + num(n) + (n === 1 ? ' pending pick' : ' pending picks') + ' at the last update</h2>' +
      '<p>From tracked accounts, on games that had not started. Side, price and stake are as posted.</p>' +
      '<div class="journeyActions"><a class="btn pro" href="betting-board.html">Open the betting board</a></div></section>';
  }
  // First visit checklist. A step ticks when the member does it; the list stays until all three are done or it is closed.
  var STEP = 'hwd_dash_step_';
  function stepDone(n) { try { return localStorage.getItem(STEP + n) === '1'; } catch (e) { return !!(S.steps && S.steps[n]); } }
  function markStep(n) { (S.steps = S.steps || {})[n] = 1; try { localStorage.setItem(STEP + n, '1'); } catch (e) { /* this page only */ } }
  function step(n, done, title, body) {
    return '<li class="' + (n === 1 ? 'pendlead' : '') + (done ? ' done' : '') + '"><i aria-hidden="true">' + (done ? '&#10003;' : n) + '</i><div><h3>' + title + (done ? ' <span class="stepOk">Done</span>' : '') + '</h3>' + body + '</div></li>';
  }
  function onboarding() {
    var el = $('donb'), p = S.prefs;
    if (S.view !== 'overview') { el.innerHTML = ''; return; }
    if (welcome) markStep(0);
    var followed = S.follows.filter(function (x) { return S.by[x]; }).length, watching = followed >= 3 && !!(p && p.daily);
    var all = stepDone(1) && stepDone(2) && watching;
    if (S.onbOff || (!welcome && (dismissed() || all || (S.follows.length && !stepDone(0))))) { el.innerHTML = pendingCard(); return; }
    var preferred = came && came.id && S.by[came.id];
    var c = preferred || S.by[defaultId()];
    if (!c || c.profile === false || !c.picks) c = S.index.cappers.find(function (x) { return x.profile !== false && x.picks; });
    var contestEntry = S.contest && came && /top-picks/.test(came.to);
    var saved = c && S.follows.indexOf(c.id) !== -1;
    var record = '';
    if (c && c.profile !== false && c.picks) {
      var trend = c.r30 && c.r30.picks && c.r30.roi != null && c.roi != null ?
        '<div class="journeyStats"><div>30-day ROI<b>' + sg(c.r30.roi,2,'%') + '</b><small>' + num(c.r30.picks) + ' picks</small></div>' +
        '<div>All-time ROI<b>' + sg(c.roi,2,'%') + '</b><small>' + num(c.picks) + ' picks</small></div></div>' : '';
      record = '<div class="journeyRecord"><div><b>' + esc(name(c)) + '</b><span>' + Number(c.picks).toLocaleString('en-US') + ' graded picks · ' + rec(c.w,c.l,c.p) + ' record</span></div>' + trend +
        '<div class="journeyActions"><button class="btn pro" type="button" data-analyze="' + esc(c.id) + '">Open the full log</button><a class="btn ghost" data-step="2" href="#rankings">Compare accounts</a></div></div>';
    }
    var m = S.index.meta && S.index.meta.pro, n = m && m.pending_feed ? +m.pending_count || 0 : 0;
    var picks = '<p>' + (n ? num(n) + (n === 1 ? ' pending pick' : ' pending picks') + ' from tracked accounts at the last update, on games that had not started. Side, price and stake are as posted.' :
      'No eligible picks were waiting at the last update. New ones appear here before their games start.') + '</p>' +
      '<div class="journeyActions"><a class="btn pro" data-step="1" href="betting-board.html">Open the betting board</a>' +
      (contestEntry ? '<a class="btn ghost" data-step="1" href="top-picks.html">Open the contest board</a>' : '') + '</div>';
    var ids = (c ? [c.id] : []).concat(rankRows({ sp: '', mk: '', src: '', days: 0, min: 100, q: '', sort: 'units', dir: -1 }).slice(0, 4).map(function (r) { return r.id; }));
    var three = ids.filter(function (x, i) { return S.by[x] && ids.indexOf(x) === i; }).slice(0, 3);
    var watch = '<p>' + Math.min(followed, 3) + ' of 3 followed. New graded results from these accounts collect in your watchlist.</p><ul class="stepFollow">' + three.map(function (x) {
      var r = S.by[x], on = S.follows.indexOf(x) !== -1;
      return '<li><b>' + esc(name(r)) + '</b><span>' + rec(r.w,r.l,r.p) + '</span>' + (on ? '<em>Following</em>' : '<button type="button" class="btn sm ghost" data-follow="' + esc(x) + '" aria-label="Follow ' + esc(name(r)) + '">Follow</button>') + '</li>';
    }).join('') + '</ul><p class="stepMail">' + (!p ? '' : p.daily ? 'Morning email is on.' : 'Morning email is off. <button type="button" data-daily>Turn on the morning email</button>') + '</p>';
    var intro = saved ? 'You’re following ' + name(c) + '. New graded results will appear in your watchlist.' :
      'Three quick steps to get value from your first visit.';
    el.innerHTML = '<section class="journey" aria-label="Getting started"><button type="button" class="journeyClose" data-onbx aria-label="Dismiss getting started">&times;</button>' +
      '<div class="eyebrow">Pro unlocked</div><h2>' + (saved ? 'Your watchlist is ready' : welcome ? 'Welcome to Watchdog Pro' : 'Finish setting up') + '</h2><p>' + esc(intro) + '</p>' +
      '<ol class="welSteps">' + step(1, stepDone(1), 'Open today’s live pending picks', picks) + step(2, stepDone(2), 'Explore a complete graded log', record) +
      step(3, watching, 'Follow your first 3 handicappers', watch) + '</ol>' +
      '<p class="stepNote">Pro covers public accounts we track and grade. It does not include any seller’s paid picks.</p>' +
      '<div class="journeyLinks"><a href="#rankings">Browse rankings</a>' + (saved ? '<a href="#watchlist">View watchlist</a>' : '') +
      (S.contest && !contestEntry && welcome ? '<a href="top-picks.html">Contest picks' + (S.cons === false ? ' · check availability' : '') + '</a>' : '') +
      (came && !came.id && !contestEntry ? '<a href="' + esc(came.to) + '">Return to previous page</a>' : '') + '</div></section>';
    if (welcome) HWD.stage && HWD.stage('welcome_seen');
  }

  // ---------- overview ----------
  function sinceFrom() { return S.prefs && S.prefs.prev ? pday(S.prefs.prev * 1000) : back(7); }
  function trending(days) {
    var rows = rankRows({ sp: '', mk: '', src: '', days: days, min: days === 7 ? 5 : days === 30 ? 20 : 40, q: '', sort: 'units', dir: -1 });
    return rows.filter(function (r) { return r.units > 0; });
  }
  var sect = function (title, sub, kind) { return '<div class="sect ' + kind + '"><h2>' + title + '</h2><p>' + sub + '</p></div>'; };
  var fact = function (label, value, c) { return '<div><span>' + label + '</span><b class="' + (c || '') + '">' + value + '</b></div>'; };
  var line30 = function (t) { return rec(t.w, t.l, t.p) + ' &middot; ROI ' + sg(roi(t.w, t.l, t.net, t.risked, t.n), 1, '%'); };
  // running units chart plus the period's own numbers underneath
  function perfBlock(id, rows, days, attr, title, sub) {
    var used = since(rows, days), series = daily(used), t = tally(used);
    var body = series.length > 1 ? chart(id, { h: 330, y: series.map(function (x) { return x.run; }), dates: series.map(function (x) { return x.d; }), label: title + ', running net units by game date',
      tip: function (i) { var x = series[i]; return '<span class="td">' + nice(x.d) + '</span><span class="big ' + cls(x.run) + '">' + sg(x.run, 2, 'u') + '</span>running total<br>That day: <b class="' + cls(x.day.net) + '">' + sg(x.day.net, 2, 'u') + '</b> (' + rec(x.day.w, x.day.l, x.day.p) + ')'; } })
      : '<div class="empty2">' + (S.loading ? 'Loading results.' : 'Not enough graded days in this period to draw a line.') + '</div>';
    var peak = 0, dd = 0, best = 0, worst = 0, won = 0;
    series.forEach(function (x) { peak = Math.max(peak, x.run); dd = Math.min(dd, x.run - peak); best = Math.max(best, x.day.net); worst = Math.min(worst, x.day.net); if (x.day.net > 0) won++; });
    var strip = series.length > 1 ? '<div class="facts">' + fact('Record', rec(t.w, t.l, t.p)) + fact('Winning days', won + ' of ' + series.length) + fact('Best day', sg(best, 2, 'u'), cls(best)) + fact('Worst day', sg(worst, 2, 'u'), cls(worst)) + fact('Max drawdown', sg(dd, 2, 'u'), cls(dd)) + '</div>' : '';
    return card(title, sub + ', last ' + days + ' days by game date', '<div class="headline"><b class="' + cls(t.net) + '">' + sg(t.net, 2, 'u') + '</b><span>ROI ' + sg(roi(t.w, t.l, t.net, t.risked, t.n), 1, '%') + '</span></div>' + body + strip,
      seg(attr, days, [[7, '7D'], [14, '14D'], [30, '30D'], [90, '90D']], 'Chart period'));
  }
  // every followed account at a glance: last 7, last 30, current form
  function boardCard() {
    var list = S.follows.map(function (id) { return S.by[id]; }).filter(Boolean).map(function (c) { return { c: c, a: windowOf(c, 7), b: windowOf(c, 30) }; })
      .sort(function (x, y) { return ((y.b || {}).net || 0) - ((x.b || {}).net || 0); });
    var cell = function (r, c) { return !r && rebuilding(c) ? '<b class="dim">n/a</b><small>updating</small>' : r && r.picks ? '<b class="' + cls(r.net) + '">' + sg(r.net, 1, 'u') + '</b><small>' + rec(r.w, r.l, r.p) + '</small>' : '<b class="dim">0</b><small>none graded</small>'; };
    var rows = list.slice(0, 6).map(function (x) {
      var st = +x.c.streak || 0, run = runOf(x.c.id, 30), q = windowOf(x.c, 90), by = {};
      since((logOf(x.c.id) || []).map(norm), 30).forEach(function (r) { (by[r.sport] = by[r.sport] || []).push(r); });
      var top = Object.keys(by).map(function (k) { return { k: k, t: tally(by[k]) }; }).sort(function (a, b) { return b.t.net - a.t.net; })[0];
      var more = rebuilding(x.c) && !x.b ? '<div class="sd">' + fact('All time', rec(x.c.w, x.c.l, x.c.p)) + fact('Net units', sg(x.c.units, 1, 'u'), cls(x.c.units)) + '</div>' : '<div class="sd">' + (run ? spark(run, 120, 34) : '') +
        (x.b && x.b.picks ? fact('ROI 30 days', sg(roi(x.b.w, x.b.l, x.b.net), 1, '%'), cls(x.b.net)) : '') +
        (q && q.picks ? fact('90 days', sg(q.net, 1, 'u'), cls(q.net)) : '') +
        (top ? fact('Top sport', esc(top.k) + ' ' + sg(top.t.net, 1, 'u'), cls(top.t.net)) : '') +
        '</div>';
      return '<div class="sb"><div class="n">' + who(x.c, (st ? (st > 0 ? 'Won ' : 'Lost ') + Math.abs(st) + ' straight' : '') ) + formBars((S.data.cube[x.c.id] || {}).f) + '</div><div class="v">' + cell(x.a, x.c) + '</div><div class="v">' + cell(x.b, x.c) + '</div>' + more + '</div>';
    }).join('');
    return card('Your handicappers', 'Sorted by last 30 days. Select a name for full analytics', '<div class="sb h"><div>Account and last 10</div><div class="v">7 days</div><div class="v">30 days</div></div>' + rows, '<a class="link" href="#watchlist">' + (list.length > 6 ? 'All ' + list.length : 'Manage') + '</a>');
  }
  function vOverview() {
    var mine = since(S.board, 30), mt = tally(mine), m7 = tally(since(S.board, 7)), m90 = tally(since(S.board, 90)), from = sinceFrom(), st = tally(S.board.filter(function (r) { return r.date >= from; }));
    var net30 = since(S.net, 30), nt = tally(net30), netIds = Object.keys(S.netBy).length;
    var active = rankRows({ sp: '', mk: '', src: '', days: 30, min: 20, q: '', sort: 'units', dir: -1 }), upn = active.filter(function (r) { return r.units > 0; }).length;
    var week = 0; Object.keys(S.data.cube).forEach(function (id) { var x = slice(id, '', '', 7); week += x.n; });
    var has = S.follows.some(function (id) { return S.by[id]; });
    var held = heldFollows().length, allHeld = held > 0 && held === S.follows.filter(function (id) { return S.by[id]; }).length;
    summary(!has ? 'Compare graded records and save accounts to monitor new results.' :
      allHeld ? 'Your followed accounts have updated grades. Their breakdowns are being rebuilt and their headline records are current.' :
      S.loading ? 'Loading your ' + S.follows.length + ' accounts.' : S.failed ? 'Waiting for complete watchlist results.' : st.n ? 'Your ' + S.follows.length + ' followed ' + (S.follows.length === 1 ? 'account is' : 'accounts are') + ' <b>' + rec(st.w, st.l, st.p) + '</b>, ' + units(st.net) + ' on games since ' + nice(from) + '.' + (held ? heldNote(held) : '') : 'No new graded results from your watchlist since ' + nice(from) + '.' + (held ? heldNote(held) : ''));
    var best = active[0], wait = S.loading ? '&hellip;' : null;

    var mineHtml = '';
    if (S.failed || S.loading) {
      mineHtml = sect('Your watchlist', S.loading ? 'Loading your records…' : 'Retry the missing records to restore totals and charts.', 'mine') + '<div class="grid">' + boardCard() + '</div>';
    } else if (allHeld) {
      mineHtml = sect('Your watchlist', 'Windowed totals and charts return once the breakdowns match these records', 'mine') + '<div class="grid">' + boardCard() + '</div>';
    } else if (has) {
      var run = daily(mine).map(function (x) { return x.run; });
      var hot = S.follows.map(function (id) { return S.by[id]; }).filter(Boolean).map(function (c) { return { c: c, r: windowOf(c, 7) }; }).filter(function (x) { return x.r && x.r.picks; }).sort(function (a, b) { return b.r.net - a.r.net; })[0];
      mineHtml = sect('Your watchlist', 'Only the ' + S.follows.length + (S.follows.length === 1 ? ' account' : ' accounts') + ' you follow.' + (held ? heldNote(held) : ''), 'mine') +
        '<div class="grid g4 mine">' +
        kpi('Last 7 days', wait || sg(m7.net, 2, 'u'), wait ? 'loading' : line30(m7), '', '#results', cls(m7.net)) +
        kpi('Last 30 days', wait || sg(mt.net, 2, 'u'), wait ? 'loading' : line30(mt), spark(run, 96, 40), '#watchlist', cls(mt.net)) +
        (S.prefs && S.prefs.prev ? kpi('Since your last visit', wait || sg(st.net, 2, 'u'), wait ? 'loading' : rec(st.w, st.l, st.p) + ' on games since ' + nice(from), '', '#results', cls(st.net))
          : kpi('Last 90 days', wait || sg(m90.net, 2, 'u'), wait ? 'loading' : line30(m90), '', '#watchlist', cls(m90.net))) +
        (hot ? kpi('Your best this week', sg(hot.r.net, 2, 'u'), esc(name(hot.c)) + ' &middot; ' + rec(hot.r.w, hot.r.l, hot.r.p), '', '#analytics/' + hot.c.id, cls(hot.r.net)) : kpi('Your best this week', 'n/a', 'nothing graded in 7 days')) +
        '</div><div class="grid g21">' + perfBlock('perf', S.board, S.perfDays, 'data-perfdays', 'Watchlist performance', 'Running net units') + boardCard() + '</div>';
      /* FORM_TABLE_20261210: every followed account, 7 and 30 days, from the same rows as the cards above */
      var form = S.loading ? [] : S.follows.map(function (id) { return S.by[id]; }).filter(Boolean).map(function (c) { return { c: c, d7: windowOf(c, 7), d30: windowOf(c, 30) }; })
        .sort(function (a, b) { return ((b.d30 && b.d30.net) || 0) - ((a.d30 && a.d30.net) || 0); }).slice(0, 25);
      var cell = function (x) { return x && x.picks ? '<td><b class="' + cls(x.net) + '">' + sg(x.net, 2, 'u') + '</b><br><span class="dim">' + rec(x.w, x.l, x.p) + '</span></td>' : '<td class="dim">none</td>'; };
      if (form.length > 1) mineHtml += '<div class="grid">' + card('How your handicappers are running', 'Last 7 and 30 days, most units over 30 days first',
        '<div class="tscroll"><table class="tbl runs"><thead><tr><th class="l">Account</th><th>7 days</th><th>30 days</th></tr></thead><tbody>' +
        form.map(function (r) { return '<tr><td class="l">' + who(r.c) + '</td>' + cell(r.d7) + cell(r.d30) + '</tr>'; }).join('') + '</tbody></table></div>') + '</div>';
      var recent = S.board.length ? card('Recent results', 'Latest graded picks from your watchlist', pickTable(S.board.slice(0, 8), true), '<a class="link" href="#results">All results</a>') : '';
      mineHtml += recent ? '<div class="grid">' + recent + '</div>' : '';
    }

    var tr = trending(S.trendDays).slice(0, 6);
    var trendCard = card('Trending handicappers', 'Most units won, ' + (S.trendDays === 7 ? 'last 7 days, 5 or more' : S.trendDays === 30 ? 'last 30 days, 20 or more' : 'last 90 days, 40 or more') + ' graded picks',
      tr.length ? '<div class="trend">' + tr.map(function (r) {
        return '<div class="tc"><div class="top2">' + who(r.c) + star(r.c) + '</div><div class="mid"><div><span class="u ' + cls(r.units) + '">' + sg(r.units, 2, 'u') + '</span><span class="s">' + rec(r.w, r.l, r.p) + ' &middot; ROI ' + sg(r.roi, 1, '%') + '</span></div>' + (runOf(r.id, S.trendDays) ? spark(runOf(r.id, S.trendDays), 104, 42) : '') + '</div><div class="bot">' + formBars(r.form) + '<button type="button" class="link" data-analyze="' + esc(r.id) + '">Full analytics &rarr;</button></div></div>';
      }).join('') + '</div>' : '<div class="empty2">No account is up in units over this period.</div>',
      seg('data-trend', S.trendDays, [[7, '7D'], [30, '30D'], [90, '90D']], 'Trending period'));

    var bySport = {}; net30.forEach(function (r) { var b = bySport[r.sport] = bySport[r.sport] || []; b.push(r); });
    var sports = Object.keys(bySport).map(function (s) { var t = tally(bySport[s]); return { key: s, picks: t.n, w: t.w, l: t.l, p: t.p, net: t.net }; }).sort(function (a, b) { return b.picks - a.picks; }).slice(0, 7);
    var sportCard = card('By sport, last 30 days', num(netIds) + ' accounts with 100 or more graded picks, combined', hbars(sports, 'Net units by sport'));

    var all = sect('Platform wide', 'Every tracked handicapper, not just the ones you follow', 'all') +
      '<div class="grid g4 all">' +
      kpi('Up in the last 30 days', num(upn) + ' <span class="of">of ' + num(active.length) + '</span>', 'accounts with 20 or more graded picks', '', '#rankings') +
      (best ? kpi('Best 30 day run', sg(best.units, 2, 'u'), esc(best.name) + ' &middot; ' + rec(best.w, best.l, best.p), '', '#analytics/' + best.id, cls(best.units)) : kpi('Best 30 day run', 'n/a', 'no account qualifies yet')) +
      kpi('Established accounts, 30 days', sg(nt.net, 1, 'u'), line30(nt), spark(daily(net30).map(function (x) { return x.run; }), 96, 40), '', cls(nt.net)) +
      kpi('Graded in the last 7 days', num(week), 'picks across every tracked account', '', '#rankings') + '</div>' +
      '<div class="grid">' + trendCard + '</div>' +
      (has ? '' : '<div class="grid">' + card('Build your watchlist', '100 or more graded picks, up all time, active this week', '<div class="ideas">' + ideas(6) + '</div>', '<a class="link" href="#rankings">All rankings</a>') + '</div>') +
      '<div class="grid g21">' + perfBlock('net', S.net, S.netDays, 'data-netdays', 'Established accounts performance', 'Running net units') + sportCard + '</div>' +
      (has ? '' : '<div class="grid">' + card('Recent results', 'Latest graded picks from established accounts', pickTable(ProLib.sortRows(S.net, 'date', -1).slice(0, 8), true), '<a class="link" href="#results">All results</a>') + '</div>');

    $('dview').innerHTML = mineHtml + all + (S.contest ? '<div id="overviewContest">' + contestCard() + '</div>' : '') +
      '<p class="dfoot">Records are past results, not predictions or a guarantee. Watchdog Pro does not tell you what to bet.</p>';
  }
  function ideas(n) {
    var list = (S.index.cappers || []).filter(function (c) { return c.name && c.picks >= 100 && c.units > 0 && (windowOf(c, 7) || {}).picks >= 3 && !follows(c.id); }).sort(function (a, b) { return b.units - a.units; }).slice(0, n);
    return list.map(function (c) { return '<div class="rule">' + who(c, rec(c.w, c.l, c.p) + ' &middot; ' + sg(c.units, 1, 'u')) + '<button type="button" class="btn sm ghost" data-follow="' + esc(c.id) + '">Follow</button></div>'; }).join('') || '<div class="empty2">No more suggestions right now.</div>';
  }
  function openSides(k, min) { return S.cons.sports[k].consensus.filter(function (e) { return e.n >= min && ProLib.contestOpen(e.d, pday(Date.now())); }); }
  // open contest picks: a Pro entitlement on builds that publish them, absent everywhere they are switched off
  function contestCard() {
    if (!S.contest) return '';
    var title = 'Open picks: where the top contest players agree', more = '<a class="link" href="top-picks.html">See every open pick</a>';
    var src = '<p class="dfoot">Source: the top 100 on each sport&rsquo;s public Covers King of Covers season leaderboard. These contest players are separate from the accounts Handicapper Watchdog tracks and grades. Shown by rank and record, without usernames. Each line or price is the most common one among the contestants on that side (NHL and MLB teams show the moneyline). Today&rsquo;s games may have started. Prior dates are excluded using Pacific time.</p>';
    if (S.cons == null) return '<div class="grid">' + card(title, '', '<div class="skel"></div>', more) + '</div>';
    var have = S.cons ? Object.keys(S.cons.sports) : [];
    if (!have.length) return '<div class="grid">' + card(title, '', '<div class="empty2">' + (S.index.meta && S.index.meta.pro && S.index.meta.pro.contest_source === 'maintenance' ? 'The Covers contest site is under scheduled maintenance, so there are no open contest picks to show. This card checks again on its own every 5 minutes and fills in when the contest site is back. Everything else in your Pro account works as usual.' : 'Open contest picks are temporarily unavailable. This card checks again on its own every 5 minutes. Everything else in your Pro account works as usual.') + '</div>' + src, more) + '</div>';
    var min = S.prefs ? S.prefs.min_agree : 5, mine = S.prefs ? S.prefs.sports : [];
    have.sort(function (a, b) { return (mine.indexOf(b) >= 0) - (mine.indexOf(a) >= 0); });
    if (!S.sport || have.indexOf(S.sport) < 0) S.sport = have[0];
    var d = S.cons.sports[S.sport], all = openSides(S.sport, min), rows = all.slice(0, 8);
    return '<div class="grid">' + card(title, 'Updated ' + ago(S.cons.fetched_at), '<div class="chips2" style="margin-bottom:8px">' + have.map(function (k) { return '<button type="button" class="chip2" aria-pressed="' + (k === S.sport) + '" data-sport="' + esc(k) + '">' + esc(k) + '</button>'; }).join('') + '</div>' +
      (rows.length ? rows.map(function (e) {
        var w = Math.round(100 * e.n / d.size), side = esc(e.side) + (e.line != null ? ' ' + (e.line > 0 && /^[A-Z]{2,5}$/.test(e.side) ? '+' : '') + e.line : '');
        return '<div class="ditem"><div><b>' + side + '</b><span class="muted small">' + esc(e.m) + ' &middot; ' + esc(e.d) + '</span></div><div class="dbar" aria-hidden="true"><i style="width:' + w + '%"></i></div><div class="dn"><b>' + e.n + '</b> of ' + d.size + '<span class="muted small">' + ProLib.contestAgainst(e, d.consensus) + ' on the other side</span></div></div>';
      }).join('') + (all.length > rows.length ? '<p class="small"><a href="top-picks.html">' + (all.length - rows.length) + ' more in ' + esc(S.sport) + '</a></p>' : '')
        : '<div class="empty2">No ' + esc(S.sport) + ' side has ' + min + ' or more of the top ' + d.size + ' on it right now.</div>') + src, more) + '</div>';
  }

  // ---------- graded pick table ----------
  function pickTable(rows, brief) {
    if (!rows.length) return '<div class="empty2">' + (S.loading ? 'Loading results.' : 'No graded picks match.') + '</div>';
    return '<div class="tscroll"><table class="tbl picks"><thead><tr><th class="l">Pick</th><th class="l">Account</th><th class="l">Game</th>' + (brief ? '' : '<th>Odds</th>') + '<th>Result</th><th>Units</th></tr></thead><tbody>' + rows.map(function (r) {
      var c = S.by[r.id] || r;
      return '<tr><td class="l wrap2 p1">' + esc(r.pick) + '</td><td class="l t p4"><button type="button" class="link" data-analyze="' + esc(r.id) + '">' + esc(name(c)) + '</button></td><td class="l wrap2 p3">' + nice(r.date) + ' &middot; ' + esc(r.sport) + ' &middot; ' + esc(r.game) + '</td>' + (brief ? '' : '<td class="p6">' + odds(r.odds) + '</td>') +
        '<td class="p2"><span class="badge ' + esc(r.result) + '">' + esc(r.result) + '</span></td><td class="p5 ' + cls(r.pl) + '">' + sg(r.pl, 2) + '</td></tr>';
    }).join('') + '</tbody></table></div>';
  }

  // ---------- watchlist ----------
  function vWatch() {
    var rows = S.follows.map(function (id) { return S.by[id]; }).filter(Boolean).sort(function (a, b) { return String(b.last_pick || '').localeCompare(String(a.last_pick || '')); });
    var gone = S.follows.length - rows.length;
    var held = rows.filter(function (c) { return rebuilding(c) && !windowOf(c, 30); }).length;
    summary(rows.length ? 'The ' + rows.length + (rows.length === 1 ? ' account' : ' accounts') + ' you follow. Windows count games by date, the same as Overview, Rankings and Results.' + (held ? ' The 7 and 30 day totals leave out ' + held + (held === 1 ? ' account' : ' accounts') + ' whose breakdown is updating.' : '') : 'Follow accounts to track their results here.');
    var sum = function (key) { var t = { w: 0, l: 0, p: 0, net: 0 }; rows.forEach(function (c) { var r = windowOf(c, key); if (r) { t.w += r.w || 0; t.l += r.l || 0; t.p += r.p || 0; t.net += r.net || 0; } }); return t; };
    var a = sum(7), b = sum(30), all = { w: 0, l: 0, p: 0, net: 0 };
    rows.forEach(function (c) { all.w += c.w || 0; all.l += c.l || 0; all.p += c.p || 0; all.net += c.units || 0; });
    var tile = function (label, t) {
      if (t !== all && (S.failed || S.loading)) {
        return kpi(label, 'n/a', S.loading ? 'loading records' : 'incomplete records');
      }
      if (t === all && rows.some(function (c) { return c.picks && c.units == null; })) {
        return kpi(label, 'n/a', rec(t.w, t.l, t.p) + ' &middot; units unavailable');
      }
      return kpi(label, sg(t.net, 2, 'u'), rec(t.w, t.l, t.p) + ' &middot; ROI ' + sg(roi(t.w, t.l, t.net, t.risked, t.n), 1, '%'), '', '', cls(t.net)); };
    var table = '<div class="tscroll"><table class="tbl cards"><thead><tr><th class="l">Account</th><th>Last 7 days</th><th>Last 30 days</th><th>All time</th><th>ROI</th><th>Last 10</th><th>Streak</th><th>30 day trend</th><th>Analytics</th><th>Follow</th></tr></thead><tbody>' + rows.map(function (c) {
      var win = function (r) { return r && r.picks ? rec(r.w, r.l, r.p) + ' ' + units(r.net) : '<span class="dim">' + (!r && rebuilding(c) ? 'updating' : 'none') + '</span>'; }, st = +c.streak || 0;
      return '<tr><td class="l head">' + who(c) + '</td><td data-l="Last 7 days">' + win(windowOf(c, 7)) + '</td><td data-l="Last 30 days">' + win(windowOf(c, 30)) + '</td><td data-l="All time">' + rec(c.w, c.l, c.p) + ' ' + units(c.units) + '</td><td data-l="ROI">' + sg(c.roi, 1, '%') + '</td><td data-l="Last 10">' + formBars((S.data.cube[c.id] || {}).f) + '</td><td data-l="Streak">' + (st ? (st > 0 ? 'W' : 'L') + Math.abs(st) : 'n/a') + '</td><td data-l="30 day trend">' + (spark(runOf(c.id, 30), 120, 32) || '<span class="dim">n/a</span>') + '</td><td data-l="Analytics"><button type="button" class="link" data-analyze="' + esc(c.id) + '">Open &rarr;</button></td><td class="act">' + star(c) + '</td></tr>';
    }).join('') + '</tbody></table></div>';
    $('dview').innerHTML = (rows.length ? '<div class="grid g3 tiles">' + (held === rows.length ? kpi('Last 7 days', 'n/a', 'breakdowns updating') + kpi('Last 30 days', 'n/a', 'breakdowns updating') : tile('Last 7 days', a) + tile('Last 30 days', b)) + tile('All time', all) + '</div>' : '') +
      '<div class="grid"><section class="card"><header><div><h2>Watchlist</h2><p>' + rows.length + ' followed</p></div><a class="btn sm ghost" href="#rankings">Add accounts</a></header>' +
      (rows.length ? '<div style="padding-top:8px">' + table + '</div>' : '<div class="empty2">Nobody on your watchlist yet.<br><a class="btn sm" href="#rankings">Open the rankings</a></div>') +
      (gone ? '<div class="in"><p class="muted small">' + gone + ' followed ' + (gone === 1 ? 'account is' : 'accounts are') + ' not on the board right now. <button type="button" class="btn sm ghost" data-gone="1">Remove ' + (gone === 1 ? 'it' : 'them') + '</button></p></div>' : '') + '</section></div>' +
      '<div class="grid">' + card('Suggestions', '100 or more graded picks, up all time and at least 3 graded in the last 7 days', ideas(6)) + '</div>';
  }

  // ---------- rankings ----------
  function field(id, label, attr, cur, opts) {
    return '<div class="fld"><label for="' + id + '">' + label + '</label><select id="' + id + '" ' + attr + '>' + opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(cur) ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') + '</select></div>';
  }
  var COLS = [['name', 'Handicapper'], ['w', 'Record'], ['win', 'Win %'], ['units', 'Units'], ['roi', 'ROI'], ['dd', 'Drawdown'], ['cons', 'Months up'], ['n', 'Picks'], ['last', 'Last pick'], ['formv', 'Last 10']];
  var SCREEN_KEYS = ['sp', 'mk', 'src', 'days', 'min', 'q', 'sort', 'dir', 'focus', 'minRoi', 'minUnits', 'minWin', 'maxDd', 'consist', 'active', 'up30', 'followed'];
  var SCREEN_BASE = { sp: '', mk: '', src: '', days: 0, min: 100, q: '', sort: 'units', dir: -1, focus: '', minRoi: '', minUnits: '', minWin: '', maxDd: '', consist: '', active: '', up30: false, followed: false };
  var PRESETS = [
    ['all', 'All established', {}],
    ['steady', 'Consistent winners', { min: 250, minRoi: '0', consist: '60', active: '30', sort: 'cons' }],
    ['hot', 'Hot this month', { days: 30, min: 20, minUnits: '0', active: '7' }],
    ['calm', 'Low drawdown', { min: 100, minUnits: '0', maxDd: '15', sort: 'dd', dir: 1 }],
    ['spec', 'Sport specialists', { focus: '80', minUnits: '0', sort: 'roi', needSport: true }]
  ];
  var LABELS = {
    minRoi: { '0': 'ROI 0% or better', '3': 'ROI 3% or better', '5': 'ROI 5% or better', '10': 'ROI 10% or better' },
    minUnits: { '0': 'Units 0 or better', '10': '+10u or better', '25': '+25u or better', '50': '+50u or better' },
    minWin: { '50': '50% winners or better', '53': '53% winners or better', '55': '55% winners or better', '60': '60% winners or better' },
    maxDd: { '10': 'Drawdown 10u or less', '15': 'Drawdown 15u or less', '25': 'Drawdown 25u or less', '50': 'Drawdown 50u or less' },
    consist: { '50': 'Half of months up', '60': '60% of months up', '75': '75% of months up' },
    active: { '3': 'Picked in last 3 days', '7': 'Picked in last 7 days', '30': 'Picked in last 30 days' },
    focus: { '50': 'Half or more in this specialty', '80': '80% or more in this specialty' }
  };
  var opts = function (k, none) { return [['', none]].concat(Object.keys(LABELS[k]).sort(function (a, b) { return a - b; }).map(function (v) { return [v, LABELS[k][v]]; })); };
  var snapshot = function () { var o = {}; SCREEN_KEYS.forEach(function (k) { o[k] = S.rk[k]; }); return o; };
  function applyScreen(v) {
    var keepSport = v.needSport ? S.rk.sp || uniqKeys(0)[0] || '' : null;
    SCREEN_KEYS.forEach(function (k) {
      var val = v[k] === undefined ? SCREEN_BASE[k] : v[k];
      if (k === 'days' || k === 'min' || k === 'dir') val = +val; else if (k === 'up30' || k === 'followed') val = val === true || val === 'true';
      S.rk[k] = val;
    });
    if (keepSport != null) S.rk.sp = keepSport;
    S.rk.page = 0;
  }
  var sameScreen = function (v) {
    return SCREEN_KEYS.every(function (k) { return k === 'sp' && v.needSport ? !!S.rk.sp : String(S.rk[k]) === String(v[k] === undefined ? SCREEN_BASE[k] : v[k]); });
  };
  // saved screens live on the account; a server that does not store them yet falls back to this browser
  var LOCAL_SCREENS = 'hwd_screens_v1';
  var onServer = function () { return !!(S.prefs && Array.isArray(S.prefs.screens)); };
  function screens() { if (!S.prefs) return []; if (onServer()) return S.prefs.screens; try { return JSON.parse(localStorage.getItem(LOCAL_SCREENS)) || []; } catch (e) { return []; } }
  function keepScreens(label, screen) {
    if (!S.prefs) return;
    var done = screen ? 'Screen saved.' : 'Screen deleted.';
    function changed(list) {
      var next = list.filter(function (v) { return v.n !== label; });
      if (screen && next.length >= 12) throw new Error('You can keep 12 saved screens. Delete one first.');
      if (screen) next.push(screen);
      return next;
    }
    if (onServer()) return save(function (prefs) {
      return { screens: changed(prefs.screens) };
    }, done).then(function (ok) {
      if (ok && screen) ev('screen_saved');
      renderSaved();
    });
    try {
      localStorage.setItem(LOCAL_SCREENS, JSON.stringify(changed(screens())));
      if (screen) ev('screen_saved');
      msg(done + ' Kept in this browser.');
      render();
    } catch (e) { msg(e.message || 'This browser would not keep the screen.'); }
  }
  function activeChips() {
    var f = S.rk, out = [];
    var add = function (k, t) { out.push('<button type="button" class="tag" data-clear="' + k + '" aria-label="Remove filter ' + esc(t) + '">' + esc(t) + ' <i aria-hidden="true">&times;</i></button>'); };
    if (f.sp) add('sp', f.sp);
    if (f.mk) add('mk', f.mk);
    if (f.src) add('src', f.src);
    if (+f.days) add('days', 'Last ' + f.days + ' days');
    if (f.q) add('q', '"' + f.q + '"');
    Object.keys(LABELS).forEach(function (k) { if (f[k] !== '' && LABELS[k][f[k]] && (k !== 'focus' || f.sp || f.mk)) add(k, LABELS[k][f[k]]); });
    if (f.up30) add('up30', 'Up over last 30 days');
    if (f.followed) add('followed', 'Watchlist only');
    return out.join('');
  }
  var shortDate = function (d) { return d ? nice(d) : 'n/a'; };
  function rankRow(r, i) {
    var picked = S.sel.indexOf(r.id) >= 0;
    return '<tr' + (picked ? ' class="picked"' : '') + '><td class="l head"><div class="who"><span class="dim num rk">' + (i + 1) + '</span>' + star(r.c) + who(r.c, esc(r.src) + (r.focus != null ? ' &middot; ' + r.focus.toFixed(0) + '% here' : '')) + '</div></td>' +
      '<td data-l="Record">' + rec(r.w, r.l, r.p) + '</td><td data-l="Win %">' + pct(r.win) + '</td><td data-l="Units">' + units(r.units) + '</td><td data-l="ROI" class="' + cls(r.roi) + '">' + sg(r.roi, 1, '%') + '</td>' +
      '<td data-l="Drawdown">' + (r.dd == null ? '<span class="dim">n/a</span>' : (r.dd ? '&minus;' : '') + r.dd.toFixed(1) + 'u') + '</td>' +
      '<td data-l="Months up">' + (r.cons == null ? '<span class="dim">n/a</span>' : r.months_up + ' of ' + r.months) + '</td><td data-l="Picks">' + num(r.n) + '</td><td data-l="Last pick">' + shortDate(r.last) + '</td><td data-l="Last 10">' + formBars(r.form) + '</td>' +
      '<td class="act"><label class="cmpbox"><input type="checkbox" data-sel="' + esc(r.id) + '"' + (picked ? ' checked' : '') + (!picked && S.sel.length >= 4 ? ' disabled' : '') + '> Compare</label><button type="button" class="link" data-analyze="' + esc(r.id) + '">Analytics</button></td></tr>';
  }
  function compareTray() {
    if (!S.sel.length) return '';
    return '<div class="tray" role="region" aria-label="Comparison"><span class="traynames">' + S.sel.map(function (id) { var c = S.by[id] || { id: id }; return '<button type="button" class="tag" data-unsel="' + esc(id) + '" aria-label="Remove ' + esc(name(c)) + ' from comparison">' + esc(name(c)) + ' <i aria-hidden="true">&times;</i></button>'; }).join('') + '</span>' +
      (S.sel.length > 1 ? '<a class="btn sm pro" href="compare.html?ids=' + S.sel.map(encodeURIComponent).join(',') + '">Compare ' + S.sel.length + '</a>' : '<span class="dim small">Pick at least one more</span>') + '</div>';
  }
  function vRank() {
    var f = S.rk, rows = rankRows(f), pages = Math.max(1, Math.ceil(rows.length / PAGE)); f.page = Math.max(0, Math.min(f.page, pages - 1));
    var pair = function (v) { return [v, v]; }, srcs = {}; S.index.cappers.forEach(function (c) { if (c.src) srcs[c.src] = 1; });
    summary('<b>' + num(rows.length) + '</b> handicappers match, with ' + num(f.min) + ' or more graded picks' + (+f.days ? ' in the last ' + f.days + ' days' : '') + '.');
    var head = COLS.map(function (c) { return '<th class="' + (c[0] === 'name' ? 'l' : '') + '"' + (f.sort === c[0] ? ' aria-sort="' + (f.dir < 0 ? 'descending' : 'ascending') + '"' : '') + '><button type="button" data-sort="' + c[0] + '">' + c[1] + '</button></th>'; }).join('') + '<th><span class="sr">Actions</span></th>';
    var body = rows.slice(f.page * PAGE, f.page * PAGE + PAGE).map(function (r, i) { return rankRow(r, f.page * PAGE + i); }).join('');
    var saved = screens(), chips = activeChips(), special = !!(f.sp || f.mk);
    var presets = '<div class="chips2" role="group" aria-label="Quick screens">' + PRESETS.map(function (p) { return '<button type="button" class="chip2" data-preset="' + p[0] + '" aria-pressed="' + sameScreen(p[2]) + '">' + p[1] + '</button>'; }).join('') + '</div>';
    var mine = !S.prefs ? '<div class="views" role="status">Saved screens could not load. <button type="button" class="btn sm ghost" data-reload>Reload dashboard</button></div>' : '<div class="views">' + saved.map(function (v, i) { return '<span class="v"><button type="button" data-screen="' + i + '">' + esc(v.n) + '</button><button type="button" data-delscreen="' + i + '" aria-label="Delete saved screen ' + esc(v.n) + '">&times;</button></span>'; }).join('') +
      '<form id="sform" class="savef"><label class="sr" for="sname">Name this screen</label><input class="inp" id="sname" maxlength="40" placeholder="Name this screen"><button class="btn sm ghost" type="submit">Save screen</button></form></div>';
    var sortOpts = COLS.map(function (c) { return [c[0], c[1]]; });
    var check = function (k, label) { return '<label class="chk"><input type="checkbox" data-rk="' + k + '"' + (f[k] ? ' checked' : '') + '> ' + label + '</label>'; };
    $('dview').innerHTML = '<div class="grid"><section class="card disc"><header><div><h2>Find your handicappers</h2><p>Screen every graded record by sport, bet type, form and risk. Windows count games by date. Months up and last pick cover all sports.</p></div><div class="hbtns"><button type="button" class="btn sm ghost ftoggle" data-ftoggle="rk" aria-expanded="' + f.open + '">Filters</button><button type="button" class="btn sm ghost" data-rkcsv>Download CSV</button></div></header>' +
      '<div class="in quick">' + presets + mine + '</div>' +
      '<div class="filters' + (f.open ? ' open' : '') + '">' +
      field('rk_sp', 'Sport', 'data-rk="sp"', f.sp, [['', 'All sports']].concat(uniqKeys(0).map(pair))) +
      field('rk_mk', 'Bet type', 'data-rk="mk"', f.mk, [['', 'All bet types']].concat(uniqKeys(1).map(pair))) +
      field('rk_focus', 'Specialization', 'data-rk="focus"' + (special ? '' : ' disabled title="Pick a sport or bet type first"'), f.focus, opts('focus', special ? 'Any share' : 'Pick a sport first')) +
      field('rk_days', 'Timeframe', 'data-rk="days"', f.days, [[0, 'All time'], [90, 'Last 90 days'], [30, 'Last 30 days'], [7, 'Last 7 days']]) +
      field('rk_min', 'Minimum picks', 'data-rk="min"', f.min, [[10, '10 picks'], [20, '20 picks'], [50, '50 picks'], [100, '100 picks'], [250, '250 picks'], [500, '500 picks']]) +
      field('rk_minRoi', 'ROI', 'data-rk="minRoi"', f.minRoi, opts('minRoi', 'Any ROI')) +
      field('rk_minUnits', 'Units', 'data-rk="minUnits"', f.minUnits, opts('minUnits', 'Any units')) +
      field('rk_minWin', 'Win %', 'data-rk="minWin"', f.minWin, opts('minWin', 'Any win %')) +
      field('rk_maxDd', 'Drawdown', 'data-rk="maxDd"' + (f.mk ? ' disabled title="Not published by bet type"' : ''), f.maxDd, opts('maxDd', f.mk ? 'Not by bet type' : 'Any drawdown')) +
      field('rk_consist', 'Consistency', 'data-rk="consist"', f.consist, opts('consist', 'Any')) +
      field('rk_active', 'Recent activity', 'data-rk="active"', f.active, opts('active', 'Any time')) +
      field('rk_src', 'Source', 'data-rk="src"', f.src, [['', 'All sources']].concat(Object.keys(srcs).sort().map(pair))) +
      field('rk_sort', 'Sort by', 'data-rk="sort"', f.sort, sortOpts) +
      '<div class="fld"><label for="rk_q">Name</label><input id="rk_q" data-rk="q" value="' + esc(f.q) + '" maxlength="60" placeholder="Search"></div>' +
      '<div class="fld checks">' + check('up30', 'Up over last 30 days') + check('followed', 'Watchlist only') + '</div></div>' +
      (chips ? '<div class="in tags">' + chips + '<button type="button" class="link" data-rkreset>Clear all</button></div>' : '') +
      (rows.length ? '<div class="tscroll"><table class="tbl cards"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div><div class="pager"><span>' + (f.page * PAGE + 1) + ' to ' + Math.min(rows.length, (f.page + 1) * PAGE) + ' of ' + num(rows.length) + '</span><span><button type="button" class="btn sm ghost" data-page="-1"' + (f.page ? '' : ' disabled') + '>Previous</button> <button type="button" class="btn sm ghost" data-page="1"' + (f.page < pages - 1 ? '' : ' disabled') + '>Next</button></span></div>'
        : '<div class="empty2">' + (f.followed && !S.follows.length ? 'Your watchlist is empty. Turn off Watchlist only, then star the handicappers you want to track.' : 'Nobody clears every filter. Remove one above, lower the minimum picks or widen the timeframe.') + '<br><button type="button" class="btn sm ghost" data-rkreset>Reset filters</button></div>') + compareTray() + '</section></div>';
  }

  // ---------- analytics ----------
  function defaultId() {
    var mine = S.follows.filter(function (id) { return S.by[id] && S.by[id].picks && S.by[id].profile !== false; });
    if (mine.length) return mine[0];
    var top = rankRows({ sp: '', mk: '', src: '', days: 0, min: 100, q: '', sort: 'units', dir: -1 })[0];
    return top ? top.id : (S.index.cappers[0] || {}).id;
  }
  function applyAnalyticsFilters() {
    var a = S.an, params = new URLSearchParams();
    if (a.range) params.set('days', a.range);
    if (a.sp) params.set('sport', a.sp);
    if (a.mk) params.set('market', a.mk);
    var query = params.toString();
    history.replaceState(history.state, '', '#analytics/' + a.id + (query ? '?' + query : ''));
    a.picks = 15;
    a.team = '';
    render();
  }
  function openAnalytics(id) {
    HWD.stage && HWD.stage('history_open');
    var a = S.an, ticket = a.ticket = (a.ticket || 0) + 1;
    if (!/^[0-9a-f]{10}$/.test(id || '') || !S.by[id]) {
      a.id = ''; a.p = null; a.err = false;
      return render();
    }
    var params = new URLSearchParams(location.hash.split('?')[1] || '');
    var reuse = a.id === id && a.p && a.p.full;
    a.id = id; a.err = false; a.sp = params.get('sport') || ''; a.q = ''; a.picks = 15;
    a.range = Number(params.get('days')); a.mk = params.get('market') || ''; a.pq = ''; a.team = '';
    if (reuse) return render();
    a.p = null; render();
    var base = fetch('data/p/' + id + '.json', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw 0; return r.json(); });
    Promise.all([base, HWD.capper(id).catch(function () { return null; })]).then(function (x) {
      if (a.ticket !== ticket) return;
      var p = x[0], d = x[1];
      if (verifiedLog(d, p.overview) && verifiedLog(d, S.by[id])) {
        Object.assign(p, d.deep || {}); p.ledger = d.ledger; p.full = true;
      } else if (HWD._c) delete HWD._c[id];
      if (a.id === id) { a.p = p; if (S.view === 'analytics') { render(); if (p.full) HWD.stage && HWD.stage('history_ready'); } }
    }).catch(function () { if (a.ticket === ticket && a.id === id) { HWD.stage && HWD.stage('history_error'); a.err = true; if (S.view === 'analytics') render(); } });
  }
  /* PERIOD_FILTER_20261210: one period selector drives the whole page. A chosen period is recomputed from the full graded
     pick log with the same formulas as the profile, in the shape the all time sport detail already uses. */
  var AN_PERIODS = [[7, '7D'], [30, '30D'], [90, '90D'], [365, '1Y'], [0, 'All time']];
  function sliceDetail(ledger) {
    var asc = HWDA.asc(ledger), x = HWDA.analyze(asc), s = x.summary, st = x.streaks;
    s.max_drawdown = x.eq.max_drawdown; s.peak_units = x.eq.peak;
    s.streaks = { current: st.current_label || 'none' };
    return { overall: s, curve: x.eq.pts, curve_dates: x.eq.dates, month: x.periods, sports: x.sport, markets: x.market, fav_dog: x.side, odds: x.odds,
      over_under: x.overunder, weekday: x.weekday };
  }
  /* ANALYTICS_DEPTH_20261210: consistency, rolling form and teams from the full graded log. Sample floors are HWDA.MIN. */
  function consistency(asc, months) {
    var x = HWDA.streaks(asc), eq = HWDA.equity(asc), s = HWDA.summarize(asc);
    var recent = [10, 25, 50, 100].filter(function (n) { return asc.length >= n; }).map(function (n) {
      var t = HWDA.summarize(asc.slice(-n));
      return kpi('Last ' + n + ' picks', sg(t.net, 2, 'u'), rec(t.w, t.l, t.p) + ' &middot; ROI ' + sg(t.roi, 1, '%'), '', '', cls(t.net));
    }).join('');
    var cells = [];
    if (x.decided >= HWDA.MIN.streak) {
      cells.push(kpi('Best run', x.best ? 'W' + x.best : 'none', 'most wins in a row', '', '', x.best ? 'pos' : ''));
      cells.push(kpi('Worst run', x.worst ? 'L' + (-x.worst) : 'none', 'most losses in a row', '', '', x.worst ? 'neg' : ''));
    }
    if (asc.length >= HWDA.MIN.drawdown) {
      var below = +(eq.final - eq.peak).toFixed(2);
      cells.push(kpi('Below peak now', sg(below, 2, 'u'), below < 0 ? 'from a high of ' + sg(eq.peak, 1, 'u') : 'at the high point', '', '', cls(below)));
      cells.push(kpi('Longest slide', num(eq.longest_underwater_picks) + ' picks', 'longest stretch below a prior high'));
    }
    if (asc.length >= HWDA.MIN.profit_factor && s.profit_factor != null) cells.push(kpi('Profit factor', s.profit_factor.toFixed(2), 'units won for each unit lost', '', '', s.profit_factor >= 1 ? 'pos' : 'neg'));
    if (months.length > 1) {
      var up = months.filter(function (m) { return m.net > 0; }).length, by = months.slice().sort(function (a, b) { return b.net - a.net; });
      cells.push(kpi('Winning months', up + ' of ' + months.length, 'months that finished ahead'));
      cells.push(kpi('Best month', sg(by[0].net, 2, 'u'), month(by[0].key), '', '', cls(by[0].net)));
      cells.push(kpi('Worst month', sg(by[by.length - 1].net, 2, 'u'), month(by[by.length - 1].key), '', '', cls(by[by.length - 1].net)));
    }
    if (!recent && !cells.length) return '';
    return (recent ? '<div class="grid g4 anstats">' + recent + '</div>' : '') + (cells.length ? '<div class="grid g4 anstats">' + cells.join('') + '</div>' : '');
  }
  // Single-day sensitivity. Remove a whole date, including every correlated pick.
  function dayImpact(rows) {
    var by = Object.create(null), n = 0;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.count === 0) continue;
      if (!Number.isInteger(r.count) || r.count < 1 || !/^\d{4}-\d{2}-\d{2}$/.test(r.date) || !Number.isFinite(r.net)) return null;
      by[r.date] = (by[r.date] || 0) + r.net;
      n += r.count;
    }
    var dates = Object.keys(by).sort();
    if (dates.length < 3) return null;
    var best = dates[0], worst = dates[0], total = 0, positive = 0;
    dates.forEach(function (d) {
      total += by[d];
      if (by[d] > by[best]) best = d;
      if (by[d] < by[worst]) worst = d;
      if (by[d] > 0) positive++;
    });
    function round(x) { return Math.round(x * 100) / 100; }
    return { n: n, days: dates.length, first: dates[0], last: dates[dates.length - 1], positive: positive,
      best: best, worst: worst, gain: round(by[best]), low: round(by[worst]), total: round(total),
      withoutBest: round(total - by[best]), withoutWorst: round(total - by[worst]) };
  }
  function impactCard(rows) {
    var x = dayImpact(rows.map(function (r) {
      return { date: r.d, count: 1, net: r.pl == null || r.pl === '' ? null : Number(r.pl) };
    }));
    if (!x) return '';
    var note = x.total > 0 && x.withoutBest <= 0 ? 'The record loses its profit without the best day. ' : '';
    var tiles = kpi('Selected record', sg(x.total, 2, 'u'), x.n + ' graded picks') +
      kpi('Profitable days', x.positive + ' of ' + x.days, 'Days with graded picks') +
      kpi('Without best day', sg(x.withoutBest, 2, 'u'), x.best + ' removed (' + sg(x.gain, 2, 'u') + ')') +
      kpi('Without worst day', sg(x.withoutWorst, 2, 'u'), x.worst + ' removed (' + sg(x.low, 2, 'u') + ')');
    return '<div class="grid">' + card('How much did one day matter?', x.first + ' through ' + x.last + ' · Pacific game dates',
      '<div class="grid g4">' + tiles + '</div><p class="muted small">' + note +
      'Each comparison leaves out one entire day. Ties use the earliest date. This does not predict future results.</p>') + '</div>';
  }
  function rollingCard(asc) {
    var dec = asc.filter(function (r) { return r.r !== 'P'; }).length, n = dec >= 150 ? 50 : dec >= 60 ? 25 : 0;
    if (!n) return '';
    var r = HWDA.rolling(asc, n), y = r.pts, ds = r.dates.every(Boolean) ? r.dates : null;
    return '<div class="grid">' + card('Rolling win rate', 'Win rate over each run of ' + n + ' decided picks', chart('roll', { h: 240, y: y, dates: ds, label: 'Rolling win rate', fmt: function (v) { return v.toFixed(0) + '%'; },
      tip: function (i) { return '<span class="td">' + (ds ? nice(ds[i]) : 'Pick ' + (i + n)) + '</span><span class="big">' + y[i].toFixed(1) + '%</span>last ' + n + ' decided'; } })) + '</div>';
  }
  function teamsCard(asc, sel) {
    var list = HWDA.teamList(asc).filter(function (t) { return t.picks >= HWDA.MIN.team; });
    if (!list.length) return '';
    var rows = list.slice(0, 12).map(function (t) { var d = HWDA.teamDrill(asc, t.team); return d; });
    var body = '<div class="tscroll"><table class="tbl"><thead><tr><th class="l">Team backed</th><th>Record</th><th>Units</th><th>ROI</th></tr></thead><tbody>' + rows.map(function (d) {
      var open = d.key === sel;
      return '<tr><td class="l"><button type="button" class="link" data-anteam="' + esc(d.key) + '" aria-expanded="' + open + '">' + esc(d.key) + '</button></td><td>' + rec(d.w, d.l, d.p) + '</td><td>' + units(d.net) + '</td><td class="' + cls(d.roi) + '">' + sg(d.roi, 1, '%') + '</td></tr>' +
        (open ? d.by_market.map(function (m) { return '<tr><td class="l t">' + esc(m.key) + '</td><td>' + rec(m.w, m.l, m.p) + '</td><td>' + units(m.net) + '</td><td class="' + cls(m.roi) + '">' + sg(m.roi, 1, '%') + '</td></tr>'; }).join('') : '');
    }).join('') + '</tbody></table></div>';
    return '<div class="grid">' + card('Teams backed', 'Picks on a named side, ' + HWDA.MIN.team + ' or more. Select a team for its bet types.', body) + '</div>';
  }
  function vAnalytics() {
    var a = S.an, c = S.by[a.id];
    summary('Performance history, splits, monthly results and drawdowns for any tracked handicapper.');
    if (!c) { $('dview').innerHTML = '<div class="card empty2">This record is unavailable. <a class="btn sm ghost" href="#rankings">Choose another handicapper</a></div>'; return; }
    var mine = S.follows.map(function (id) { return S.by[id]; }).filter(function (x) { return x && x.profile !== false; }).slice(0, 8);
    var picker = '<div class="grid"><section class="card"><div class="anhead"><div class="who">' + avatar(c, true) + '<span><b>' + esc(name(c)) + '</b><small>' + esc(c.src || '') + (c.first_pick ? ' &middot; graded picks since ' + nice(String(c.first_pick).slice(0, 10)) : '') + '</small></span></div>' +
      '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' + star(c) + (c.profile === false ? '' : '<a class="btn sm ghost" href="' + profileUrl(c) + '">Full profile</a>') + '</div>' +
      '<div class="pick"><input class="inp" id="anq" data-anq value="' + esc(a.q) + '" placeholder="Switch handicapper: type a name" aria-label="Find a handicapper" autocomplete="off"><div id="sugg"></div></div></div>' +
      (mine.length ? '<div class="in" style="padding-top:0"><div class="chips2">' + mine.map(function (x) { return '<button type="button" class="chip2" aria-pressed="' + (x.id === a.id) + '" data-analyze="' + esc(x.id) + '">' + esc(name(x)) + '</button>'; }).join('') + '</div></div>' : '') + '</section></div>';
    var done = function (h) { $('dview').innerHTML = picker + h; suggest(); };
    if (a.err) return done('<div class="card empty2">This record could not load.<br><button type="button" class="btn sm" data-anretry>Try again</button></div>');
    var p = a.p;
    if (!p) return done('<div class="grid g4">' + '<div class="card kp"><div class="skel"></div></div>'.repeat(4) + '</div>');
    if (p.detail === false && c.picks) return done('<div class="card empty2"><b>' + rec(c.w, c.l, c.p) + ', ' + sg(c.units, 2, 'u') + '</b> from ' + num(c.picks) + ' graded picks.<br>The charts and splits for this account are updating and return once they match this record.</div>');
    var sports = Object.keys(p.sport_detail || {});
    var filteredLink = a.sp || a.mk || a.range !== 0;
    if (filteredLink && !p.full) {
      return done('<div class="card empty2">Full history is required for these filters. <button class="btn sm ghost" data-anretry>Retry history</button></div>');
    }
    if (AN_PERIODS.every(function (v) { return v[0] !== a.range; }) ||
        (a.sp && sports.indexOf(a.sp) < 0) ||
        (a.mk && !p.ledger.some(function (r) { return (!a.sp || a.sp === r.sp) && r.mk === a.mk; }))) {
      return done('<div class="card empty2">These filters are unavailable for this record. <button class="btn sm ghost" data-anreset>Clear filters</button></div>');
    }
    var sd = a.sp && p.sport_detail[a.sp];
    if (!p.full && c.picks) {
      picker += '<div class="journeyNotice" role="status">Only the public sample loaded. Your Pro access is active. <button class="btn sm ghost" type="button" data-analyze="' + esc(c.id) + '">Retry full history</button></div>';
      HWD.stage && HWD.stage('history_error');
    }
    var cut = p.full && a.range ? back(a.range) : null, endDay = asOfDay();
    var inScope = function (r) { return (r.r === 'W' || r.r === 'L' || r.r === 'P') && (!a.sp || r.sp === a.sp) && (!a.mk || r.mk === a.mk) && (!cut || (r.d && r.d >= cut && r.d <= endDay)); };
    var scoped = !!(cut || a.mk);
    if (scoped) sd = sliceDetail((p.ledger || []).filter(inScope));
    var o = sd ? sd.overall : p.overview || {}, adv = sd ? sd.overall : p.advanced || {};
    var periodBar = p.full ? '<div style="margin-bottom:12px">' + seg('data-anrange', a.range, AN_PERIODS, 'Time period') + '</div>' : '';
    if (!o.picks && !scoped) return done('<div class="card empty2">No graded picks to analyze yet. The record fills in with the first grade.</div>');
    var curve = (sd ? sd.curve : p.curve) || [], dates = sd ? sd.curve_dates || null : p.curve_dates;
    var peak = 0, dd = curve.map(function (v) { peak = Math.max(peak, v); return +(v - peak).toFixed(2); });
    var at = function (i) { return dates && dates[i] ? nice(dates[i]) : 'Point ' + (i + 1) + ' of ' + curve.length; };
    var months = ((sd ? sd.month : p.month) || []).slice().sort(function (x, y) { return x.key < y.key ? -1 : 1; });
    var mk = (sd ? sd.markets : p.markets) || [];
    var chips = sports.length > 1 || a.sp ? '<div class="chips2" style="margin-bottom:12px" role="group" aria-label="Sport"><button type="button" class="chip2" data-ansp="" aria-pressed="' + !a.sp + '">All sports</button>' + sports.map(function (s) { return '<button type="button" class="chip2" data-ansp="' + esc(s) + '" aria-pressed="' + (a.sp === s) + '">' + esc(s) + '</button>'; }).join('') + '</div>' : '';
    var kinds = p.full ? HWDA.group((p.ledger || []).filter(function (r) { return !a.sp || r.sp === a.sp; }), HWDA.KEYS.market).sort(function (x, y) { return y.picks - x.picks; }) : [];
    if (kinds.length > 1 || a.mk) chips += '<div class="chips2" style="margin-bottom:12px" role="group" aria-label="Bet type"><button type="button" class="chip2" data-anmk="" aria-pressed="' + !a.mk + '">All bet types</button>' + kinds.filter(function (g, i) { return i < 8 || g.key === a.mk; }).map(function (g) { return '<button type="button" class="chip2" data-anmk="' + esc(g.key) + '" aria-pressed="' + (a.mk === g.key) + '">' + esc(g.key) + ' <span class="dim">' + num(g.picks) + '</span></button>'; }).join('') + '</div>';
    var streak = scoped ? sd.overall.streaks : !sd && p.overview.streaks ? p.overview.streaks : null;
    // recent form: the same date cuts as everywhere else, from this account's pick log
    var log = (p.ledger || []).filter(function (r) { return (r.r === 'W' || r.r === 'L' || r.r === 'P') && (!a.sp || r.sp === a.sp) && (!a.mk || r.mk === a.mk); }).map(norm);
    var win = function (label, t, none) { return '<div class="win"><span>' + label + '</span>' + (t && (t.w + t.l + t.p) ? '<b class="' + cls(t.net) + '">' + sg(t.net, 2, 'u') + '</b><small>' + rec(t.w, t.l, t.p) + ' &middot; ROI ' + sg(roi(t.w, t.l, t.net, t.risked, t.n), 1, '%') + '</small>' : '<b class="dim">n/a</b><small>' + (!t && !p.full ? 'history unavailable' : none) + '</small>') + '</div>'; };
    // A public preview is not a complete date window.
    var recentTally = function (d) {
      if (p.full) return tally(since(log, d));
      if (a.sp || a.mk) return null;
      var saved = p.windows && p.windows['r' + d];
      return saved || windowOf(c, d);
    };
    var forms = '<div class="grid"><section class="card"><div class="wins">' + win('Last 7 days', recentTally(7), 'nothing graded') + win('Last 30 days', recentTally(30), 'nothing graded') + win('Last 90 days', recentTally(90), 'nothing graded') +
      '<div class="win"><span>Current form</span><b>' + (formBars((S.data.cube[a.id] || {}).f) || 'n/a') + '</b><small>' + (+c.streak ? (c.streak > 0 ? 'Won ' : 'Lost ') + Math.abs(c.streak) + ' straight, all sports' : 'last 10 graded picks') + '</small></div></div></section></div>';
    // where the units come from and where they go, only splits with a usable sample
    var pool = [].concat(a.sp ? [] : (sd ? sd.sports : p.sports) || [], mk, (sd ? sd.fav_dog : p.fav_dog) || [], (sd ? sd.odds : p.odds_buckets) || [], (sd ? sd.over_under : p.over_under) || [], sd ? [] : p.home_away || [], (sd ? sd.weekday : p.weekday) || [])
      .filter(function (r) { return r.picks >= 20; }).sort(function (x, y) { return y.net - x.net; });
    var edge = function (title, list) { return card(title, 'Splits with 20 or more graded picks', list.length ? hbars(list, title) : '<div class="empty2">No split with 20 or more picks here.</div>'); };
    var edges = '<div class="grid g2">' + edge('Strongest splits', pool.filter(function (r) { return r.net > 0; }).slice(0, 4)) + edge('Weakest splits', pool.filter(function (r) { return r.net < 0; }).reverse().slice(0, 4)) + '</div>';
    var dated = dates && dates.length === curve.length ? dates : null;
    var byDate = function (y, pickOf) {
      if (!dated) return { y: y, d: null };
      var out = [], d = [];
      y.forEach(function (v, i) { var n = d.length - 1; if (n >= 0 && d[n] === dated[i]) out[n] = pickOf(out[n], v); else { d.push(dated[i]); out.push(v); } });
      return { y: out, d: d };
    };
    var dayCurve = byDate(curve, function (x, v) { return v; }), dayDd = byDate(dd, Math.min);
    var shownCurve = dayCurve.y, shownDates = dayCurve.d;
    var stats = '<div class="grid g4 anstats">' + kpi('Record', rec(o.w, o.l, o.p), num(o.picks) + ' graded picks') + kpi('Net units', sg(o.net, 2, 'u'), 'peak ' + sg(adv.peak_units, 1, 'u'), spark(curve, 76, 30), '', cls(o.net)) +
      kpi('ROI', sg(o.roi, 1, '%'), 'win rate ' + pct(o.win_pct), '', '', cls(o.roi)) + kpi('Max drawdown', sg(adv.max_drawdown, 2, 'u'), 'average odds ' + odds(o.avg_odds) + (streak ? ' &middot; streak ' + esc(streak.current) : ''), '', '', adv.max_drawdown < 0 ? 'neg' : '') + '</div>';
    var line = function (id, y, label, color, fmt, ds) { return y.length > 1 ? chart(id, { h: id === 'dd' ? 220 : 360, y: y, color: color, dates: ds, label: label, tip: function (i) { return '<span class="td">' + (ds ? nice(ds[i]) : at(i)) + '</span><span class="big">' + sg(y[i], 2, 'u') + '</span>' + fmt; } }) : '<div class="empty2">Not enough picks to draw a line.</div>'; };
    var history = '<div class="grid">' + card('Performance history', 'Cumulative net units' + (a.sp ? ', ' + esc(a.sp) : '') + ', oldest to newest', line('curve', shownCurve, 'Cumulative net units', null, 'net units', shownDates)) + '</div>' +
      '<div class="grid g2">' + card('Drawdown', 'Units below the highest point so far', line('dd', dayDd.y, 'Drawdown from peak units', '#f07a7a', 'below peak', dayDd.d)) +
      card('Monthly results', 'Net units by month' + (months.length > 1 ? ' &middot; up in ' + months.filter(function (m) { return m.net > 0; }).length + ' of ' + months.length : ''), months.length ? chart('months', { h: 220, type: 'bar', y: months.map(function (m) { return m.net; }), labels: months.map(function (m) { return month(m.key); }), label: 'Net units by month', tip: function (i) { var m = months[i]; return month(m.key) + '<br>' + rec(m.w, m.l, m.p) + ', <b>' + sg(m.net, 2, 'u') + '</b>'; } }) : '<div class="empty2">No months yet.</div>') + '</div>';
    var mtable = months.length ? '<div class="grid">' + card('Month by month', '', '<div class="tscroll"><table class="tbl"><thead><tr><th class="l">Month</th><th>Picks</th><th>Record</th><th>Win %</th><th>Units</th><th>ROI</th></tr></thead><tbody>' + months.slice().reverse().map(function (m) { return '<tr><td class="l t">' + month(m.key) + '</td><td>' + m.picks + '</td><td>' + rec(m.w, m.l, m.p) + '</td><td>' + pct(m.win_pct) + '</td><td>' + units(m.net) + '</td><td class="' + cls(m.roi) + '">' + sg(m.roi, 1, '%') + '</td></tr>'; }).join('') + '</tbody></table></div>') + '</div>' : '';
    var split = function (title, list, sub) { return (list || []).some(function (r) { return r.picks; }) ? card(title, sub || '', hbars(list.slice().sort(function (x, y) { return y.picks - x.picks; }).slice(0, 8), title)) : ''; };
    var splits = [split('By sport', a.sp ? null : sd ? sd.sports : p.sports), split('By bet type', mk), split('Favorites and underdogs', sd ? sd.fav_dog : p.fav_dog), split('By odds range', sd ? sd.odds : p.odds_buckets),
      split('Totals: over and under', sd ? sd.over_under : p.over_under), split('Home and away', sd ? null : p.home_away), split('By weekday', sd ? sd.weekday : p.weekday), split('Teams backed most', sd ? null : p.teams_backing)].filter(Boolean).join('');
    var logRows = (p.ledger || []).filter(inScope)
      .map(function (r) { return { id: a.id, date: r.d, sport: r.sp, game: r.m, pick: r.pk, odds: r.o, result: r.r, pl: +r.pl }; });
    var find = a.pq.trim().toLowerCase(), hits = find ? logRows.filter(function (r) { return (r.pick + ' ' + r.game).toLowerCase().indexOf(find) >= 0; }) : logRows;
    var found = find && hits.length ? tally(hits) : null;
    var search = (p.full && logRows.length > 15) || find ? '<p><input class="inp" id="anpq" data-anpq value="' + esc(a.pq) + '" placeholder="Search picks by team or bet" aria-label="Search graded picks"></p>' : '';
    var picks = '<div class="grid">' + card('Recent graded picks', num(hits.length) + (find ? ' matching' : ' in the log') + (found ? ' &middot; ' + rec(found.w, found.l, found.p) + ', ' + sg(found.net, 2, 'u') : ''), search + pickTable(hits.slice(0, a.picks)) + (hits.length > a.picks ? '<p><button type="button" class="btn sm ghost" data-anmore>Show more</button></p>' : '')) + '</div>';
    var deep = p.full ? HWDA.asc((p.ledger || []).filter(inScope)) : [];
    if (!o.picks) return done(chips + periodBar + forms + '<div class="card empty2">No graded picks in this period.</div>');
    done(chips + periodBar + forms + stats + (p.full ? consistency(deep, months) + impactCard(deep) : '') + history + (p.full ? rollingCard(deep) : '') + edges + mtable + '<div class="grid g3">' + splits + '</div>' + (p.full ? teamsCard(deep, a.team) : '') + picks + '<p class="dfoot">Past results, graded from public posts. Small samples swing widely.</p>');
  }
  function suggest() {
    var box = $('sugg'), q = S.an.q.trim().toLowerCase(); if (!box) return;
    if (q.length < 2) { box.innerHTML = ''; return; }
    var hits = S.index.cappers.filter(function (c) { return c.profile !== false && c.picks && name(c).toLowerCase().indexOf(q) >= 0; }).sort(function (a, b) { return b.picks - a.picks; }).slice(0, 8);
    box.innerHTML = '<div class="sugg">' + (hits.length ? hits.map(function (c) { return '<button type="button" data-analyze="' + esc(c.id) + '"><span>' + esc(name(c)) + ' <small class="dim">' + esc(c.src || '') + '</small></span><span class="dim">' + num(c.picks) + ' picks</span></button>'; }).join('') : '<button type="button" disabled>No handicapper matches that name.</button>') + '</div>';
  }

  // ---------- results and saved views ----------
  function filtered() {
    // Use the published Pacific build day, just like Overview and Watchlist.
    var f = S.f, rows = f.days ? since(S.board, f.days) : S.board;
    return ProLib.filterRows(rows, { sports: f.sp ? [f.sp] : [], markets: f.mk ? [f.mk] : [], results: f.res ? [f.res] : [], q: f.q, followedOnly: !!f.id, follows: [f.id] });
  }
  function vResults() {
    var uniq = function (k) { var o = {}; S.board.forEach(function (r) { if (r[k]) o[r[k]] = 1; }); return Object.keys(o).sort(); };
    var f = S.f, rows = filtered(), t = tally(rows), pair = function (v) { return [v, v]; }, views = S.prefs ? S.prefs.views : [];
    var sel = function (k, label, opts) {
      if (f[k] && !opts.some(function (o) { return String(o[0]) === String(f[k]); })) opts.push([f[k], k === 'id' ? name(S.by[f[k]] || { id: f[k] }) : f[k]]);
      return field('f_' + k, label, 'data-f="' + k + '"', f[k], opts);
    };
    var from = sinceFrom(), sn = tally(S.board.filter(function (r) { return r.date >= from; }));
    var held = heldFollows().length, allHeld = held > 0 && held === S.follows.filter(function (id) { return S.by[id]; }).length;
    summary(S.loading ? 'Loading your pick logs.' : S.failed ? 'Showing verified picks only.' : allHeld ? 'Grades on your followed accounts changed. Their pick logs return once the breakdowns match.' : S.follows.length ? 'Graded results from your watchlist. ' + (sn.n ? 'Since ' + nice(from) + ': <b>' + rec(sn.w, sn.l, sn.p) + '</b>, ' + units(sn.net) + '.' : 'Nothing new since ' + nice(from) + '.') + (held ? heldNote(held) : '') : 'Follow accounts and their graded results collect here.');
    var run = daily(rows);
    $('dview').innerHTML = (S.follows.length && S.loading ? '<div class="grid g4">' + '<div class="card kp"><div class="skel"></div></div>'.repeat(4) + '</div>' : S.follows.length && !allHeld && !S.failed ? '<div class="grid g4">' + kpi('Record', rec(t.w, t.l, t.p), num(rows.length) + ' graded picks') + kpi('Net units', sg(t.net, 2, 'u'), 'for these filters', spark(run.map(function (x) { return x.run; }), 76, 30), '', cls(t.net)) + kpi('ROI', sg(roi(t.w, t.l, t.net, t.risked, t.n), 1, '%'), 'units over priced picks risked', '', '', cls(t.net)) + kpi('Win rate', pct(t.w + t.l ? 100 * t.w / (t.w + t.l) : null), 'pushes excluded') + '</div>' : '') +
      '<div class="grid"><section class="card"><header><div><h2>Results</h2><p>Games are listed by date</p></div><div style="display:flex;gap:8px"><button type="button" class="btn sm ghost ftoggle" data-ftoggle="f" aria-expanded="' + f.open + '">Filters</button><button type="button" class="btn sm ghost" data-csv' + (rows.length && !S.loading && !S.failed ? '' : ' disabled') + '>Download CSV</button></div></header>' +
      '<div class="filters' + (f.open ? ' open' : '') + '">' + sel('id', 'Account', [['', 'All followed']].concat(S.follows.filter(function (id) { return S.by[id]; }).map(function (id) { return [id, name(S.by[id])]; }))) + sel('sp', 'Sport', [['', 'All sports']].concat(uniq('sport').map(pair))) +
      sel('mk', 'Bet type', [['', 'All types']].concat(uniq('market').map(pair))) + sel('res', 'Result', [['', 'All results'], ['W', 'Won'], ['L', 'Lost'], ['P', 'Push']]) + sel('days', 'Period', [[7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days'], [365, 'Last year'], [0, 'All time']]) +
      '<div class="fld"><label for="f_q">Team or pick</label><input id="f_q" data-f="q" value="' + esc(f.q) + '" maxlength="60" placeholder="Search"></div></div>' +
      '<div class="in">' + (!S.prefs
        ? '<div class="views" role="status">Saved views could not load. <button class="btn sm ghost" type="button" data-reload>Reload dashboard</button></div>'
        : '<div class="views">' + (views.length ? views.map(function (v, i) { return '<span class="v"><button type="button" data-view="' + i + '">' + esc(v.n) + '</button><button type="button" data-delview="' + i + '" aria-label="Delete view ' + esc(v.n) + '">&times;</button></span>'; }).join('') : '<span class="muted small">Name a set of filters to reuse it on any device.</span>') + '</div>' +
      '<form class="dsave" id="vform"><input class="inp" id="vname" maxlength="40" placeholder="Name this view" aria-label="View name" required><button class="btn sm" type="submit">Save view</button></form>') +
      (S.loading ? '<div class="skel"></div>' : pickTable(rows.slice(0, S.shown))) + (rows.length > S.shown ? '<p><button type="button" class="btn sm ghost" data-more>Show more</button></p>' : '') +
      (S.failed && !S.loading ? '<p class="muted small">' + S.failed + ' followed ' + (S.failed === 1 ? 'account has' : 'accounts have') + ' no pick log open right now, so ' + (S.failed === 1 ? 'it is' : 'they are') + ' missing from these results.</p>' : '') + '</div></section></div>';
  }

  // ---------- alerts and preferences ----------
  function vAlerts() {
    var p = S.prefs;
    summary('Choose how Watchdog Pro emails you: pregame pick alerts when followed handicappers post and your once a day summary.');
    if (!p) { $('dview').innerHTML = '<div class="card empty2">Your settings could not be loaded.<br><button type="button" class="btn sm" data-reload>Try again</button></div>'; return; }
    var rows = S.follows.map(function (id) { return S.by[id]; }).filter(Boolean), opts = [3, 4, 5, 6, 7, 8, 9, 10], mins = [3, 5, 10, 15, 20, 30, 40, 50];
    if (mins.indexOf(p.min_agree) < 0) mins.push(p.min_agree);
    var pregame = '<label class="dswitch" style="margin-bottom:14px"><input type="checkbox" id="alrt"' + (me.alerts ? ' checked' : '') + '><span><b>Pregame pick alerts</b><br><span class="muted small">Email me when an account I follow posts a new eligible pending pick before the game starts (checked every 30 minutes, up to 8 emails a day). Requires following at least one account.</span></span></label>';
    var sw = pregame + '<label class="dswitch"><input type="checkbox" id="dd"' + (p.daily ? ' checked' : '') + '><span><b>Daily morning summary</b><br><span class="muted small">How many pending picks are live from the accounts you follow and from top profitable accounts, new graded results from your watchlist, the streak alerts you set' + (S.contest ? ', and open contest sides in the sports you choose' : '') + '. No email on a day with nothing new.</span></span></label>' +
      (S.contest ? '<p style="margin:16px 0 6px;font-weight:700">Open contest sides to include</p><div class="chips2">' + SPORTS.map(function (k) { return '<button type="button" class="chip2" aria-pressed="' + (p.sports.indexOf(k) >= 0) + '" data-dsport="' + k + '">' + k + '</button>'; }).join('') + '</div><div class="fld" style="max-width:320px;margin-top:12px"><label for="dmin">Show a side when at least</label><select id="dmin">' + mins.map(function (n) { return '<option value="' + n + '"' + (n === p.min_agree ? ' selected' : '') + '>' + n + ' of the top 100 are on it</option>'; }).join('') + '</select></div>' : '');
    var rules = rows.length ? rows.map(function (c) {
      var r = p.rules[c.id] || { results: true, streak: 0 };
      return '<div class="rule" data-id="' + esc(c.id) + '">' + who(c) + '<div class="ctl"><label><input type="checkbox" data-rule="results"' + (r.results ? ' checked' : '') + '> New results</label><select data-rule="streak" aria-label="Streak alert for ' + esc(name(c)) + '"><option value="0">No streak alert</option>' + opts.map(function (n) { return '<option value="' + n + '"' + (r.streak === n ? ' selected' : '') + '>Streak of ' + n + ' or more</option>'; }).join('') + '</select></div></div>';
    }).join('') : '<div class="empty2">Follow an account to set alerts for it.<br><a class="btn sm" href="#rankings">Open the rankings</a></div>';
    $('dview').innerHTML = '<div class="grid g2">' + card('Email alerts', (me.alerts ? 'Pregame on' : 'Pregame off') + ' &middot; ' + (p.daily ? 'Daily on' : 'Daily off'), sw) +
      card('Account', esc(me.email || ''), '<p class="muted small" style="margin-top:0">Billing, receipts, your card and cancellation are on the account page.</p><p><a class="btn sm ghost" href="betting-board.html">Open betting board</a> <a class="btn sm ghost" href="account.html">Account and billing</a> <a class="btn sm ghost" href="contact.html">Contact us</a></p>') + '</div>' +
      '<div class="grid">' + card('Alerts by account', 'Choose what each followed account adds to your summary', rules) + '</div>';
  }

  // ---------- actions ----------
  function msg(t) { var m = $('dmsg'); m.textContent = t || ''; clearTimeout(msg.t); if (t) msg.t = setTimeout(function () { m.textContent = ''; }, 3500); }
  // Each write returns the complete preferences document. Merge edits in input order.
  var saves = Promise.resolve(), pendingSaves = 0, saveError = '';
  function save(patch, done) {
    if (!S.prefs) { msg('Your settings could not be loaded, so nothing was saved. Reload the page and try again.'); return Promise.resolve(false); }
    pendingSaves++;
    msg('Saving…');
    saves = saves.then(function () {
      return HWD.savePrefs(typeof patch === 'function' ? patch(S.prefs) : patch);
    }).then(function (p) {
      if (!p || p._status !== 200) throw new Error(p && p.error || '');
      S.prefs = p;
      return true;
    }).catch(function (e) {
      saveError = e.message || 'Could not save. Try again.';
      return false;
    }).then(function (ok) {
      pendingSaves--;
      if (!pendingSaves) {
        msg(saveError || done || 'Saved.');
        saveError = '';
      }
      return ok;
    });
    return saves;
  }
  function renderSaved() {
    if (!pendingSaves) render();
  }
  function setFollow(id, on, btn) {
    if (btn) btn.disabled = true;
    return HWD.follow(id, on).then(function (d) {
      if (!d.ids) throw new Error(d.error || '');
      S.follows = d.ids.slice(); msg((on ? 'Following ' : 'Stopped following ') + name(S.by[id] || { id: id }) + '.');
      if (on) { HWD.stage && HWD.stage('watch_saved'); var q = load(); render(); return q; }
      rebuild(); render();
    }).catch(function (e) { if (btn) btn.disabled = false; msg(e.message || 'Could not save. Try again.'); });
  }
  function setPregameAlerts(on, el) {
    el.disabled = true;
    msg('Saving…');
    return fetch(HWD.api + '/api/alerts', {
      method: 'POST', credentials: 'include', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ on: !!on })
    }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { d._status = r.status; return d; }); })
      .then(function (d) {
        if (d._status !== 200 || typeof d.alerts !== 'boolean') throw new Error(d.error || 'Could not update pregame alerts.');
        me.alerts = d.alerts;
        if (HWD.state && HWD.state()) HWD.state().alerts = d.alerts;
        ev(d.alerts ? 'pregame_alerts_on' : 'pregame_alerts_off');
        msg(d.alerts ? 'Pregame pick alerts are on.' : 'Pregame pick alerts are off.');
      }).catch(function (e) {
        el.checked = !!me.alerts;
        msg(e.message || 'Could not update pregame alerts. Try again.');
      }).finally(function () {
        el.disabled = false;
        renderSaved();
      });
  }
  function setDaily(on, el) {
    el.disabled = true;
    return save(function (prefs) {
      var d = { daily: on };
      if (on && !prefs.sports.length && S.cons) d.sports = SPORTS.filter(function (k) { return S.cons.sports[k] && S.cons.sports[k].consensus.length; });
      return d;
    }, on ? 'Daily summary is on.' : 'Daily summary is off.').then(function (ok) { if (ok) ev(on ? 'daily_on' : 'daily_off'); renderSaved(); });
  }
  function download(file, text) {
    var u = URL.createObjectURL(new Blob(['﻿' + text], { type: 'text/csv' })), x = document.createElement('a');
    x.href = u; x.download = file; document.body.appendChild(x); x.click(); x.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 5000);
  }
  root.addEventListener('click', function (e) {
    var go = e.target.closest('a[data-step]'); if (go) markStep(+go.getAttribute('data-step'));
    var b = e.target.closest('button'); if (!b || b.disabled) return;
    var has = function (k) { return b.hasAttribute(k); }, a = function (k) { return b.getAttribute(k); };
    if (has('data-retrylogs')) { b.disabled = true; var retry = load(); render(); return retry; }
    if (has('data-reload')) return location.reload();
    if (has('data-analyze')) {
      markStep(2);
      var id = a('data-analyze');
      if (S.view === 'analytics' && S.an.id === id) return openAnalytics(id);
      location.hash = 'analytics/' + id;
      return;
    }
    if (has('data-anreset')) { S.an.range = 0; S.an.sp = ''; S.an.mk = ''; return applyAnalyticsFilters(); }
    if (has('data-follow')) return setFollow(a('data-follow'), true, b);
    if (has('data-unfollow')) return setFollow(a('data-unfollow'), false, b);
    if (has('data-onbx')) { S.onbOff = true; try { localStorage.setItem(ONB, '1'); } catch (err) {} return onboarding(); }
    if (has('data-daily')) { if (S.prefs) setDaily(true, b); return; }
    if (has('data-gone')) { b.disabled = true; return S.follows.filter(function (i) { return !S.by[i]; }).reduce(function (p, i) { return p.then(function () { return setFollow(i, false); }); }, Promise.resolve()); }
    if (has('data-netdays')) { S.netDays = +a('data-netdays'); return render(); }
    if (has('data-anrange')) { S.an.range = +a('data-anrange'); return applyAnalyticsFilters(); }
    if (has('data-perfdays')) { S.perfDays = +a('data-perfdays'); return render(); }
    if (has('data-trend')) { S.trendDays = +a('data-trend'); return render(); }
    if (has('data-ftoggle')) { var t = S[a('data-ftoggle')]; t.open = !t.open; return render(); }
    if (has('data-sort')) { var k = a('data-sort'); if (S.rk.sort === k) S.rk.dir = -S.rk.dir; else { S.rk.sort = k; S.rk.dir = k === 'name' || k === 'dd' ? 1 : -1; } S.rk.page = 0; return render(); }
    if (has('data-page')) { S.rk.page += +a('data-page'); render(); var top = $('dtitle'); if (top) top.scrollIntoView(); return; }
    if (has('data-rkreset')) { applyScreen({ min: 10 }); return render(); }
    if (has('data-preset')) { var pre = PRESETS.filter(function (p) { return p[0] === a('data-preset'); })[0]; applyScreen(pre[2]); ev('screen_preset', { name: pre[0] }); return render(); }
    if (has('data-screen')) {
      var screen = screens().find(function (item) { return item.n === b.textContent; });
      if (screen) applyScreen(screen);
      return render();
    }
    if (has('data-delscreen')) return keepScreens(b.previousElementSibling.textContent, null);
    if (has('data-clear')) { var key = a('data-clear'); S.rk[key] = SCREEN_BASE[key]; S.rk.page = 0; return render(); }
    if (has('data-unsel')) { S.sel = S.sel.filter(function (i) { return i !== a('data-unsel'); }); return render(); }
    if (has('data-rkcsv')) {
      var rows = rankRows(S.rk).map(function (r) { return { name: r.name, src: r.src, record: r.w + ' ' + r.l + ' ' + r.p, w: r.w, l: r.l, p: r.p, win: r.win == null ? '' : +r.win.toFixed(1), units: r.units, roi: r.roi == null ? '' : +r.roi.toFixed(2), n: r.n }; });
      ev('rankings_csv'); return download('watchdog-rankings-' + pday(Date.now()) + '.csv', ProLib.toCSV([['name', 'Handicapper'], ['src', 'Source'], ['w', 'Wins'], ['l', 'Losses'], ['p', 'Pushes'], ['win', 'Win %'], ['units', 'Units'], ['roi', 'ROI %'], ['n', 'Graded picks']], rows));
    }
    if (has('data-ansp')) { S.an.sp = a('data-ansp'); S.an.mk = ''; return applyAnalyticsFilters(); }
    if (has('data-anmk')) { S.an.mk = a('data-anmk'); return applyAnalyticsFilters(); }
    if (has('data-anteam')) { S.an.team = S.an.team === a('data-anteam') ? '' : a('data-anteam'); return render(); }
    if (has('data-anmore')) { S.an.picks += 30; return render(); }
    if (has('data-anretry')) { var cur = S.an.id; S.an.id = ''; return openAnalytics(cur); }
    if (has('data-sport')) { S.sport = a('data-sport'); return render(); }
    if (has('data-dsport')) {
      if (!S.prefs) return;
      var sport = a('data-dsport');
      return save(function (prefs) {
        var l = prefs.sports.slice(), i = l.indexOf(sport);
        if (i < 0) l.push(sport); else l.splice(i, 1);
        return { sports: l };
      }).then(renderSaved);
    }
    if (has('data-view')) { var v = S.prefs.views.find(function (item) { return item.n === b.textContent; }); if (!v) return render(); Object.assign(S.f, { id: v.id, sp: v.sp, mk: v.mk, res: v.res, days: v.days, q: v.q }); S.shown = PAGE; return render(); }
    if (has('data-delview')) {
      var label = b.previousElementSibling.textContent;
      return save(function (prefs) {
        return { views: prefs.views.filter(function (v) { return v.n !== label; }) };
      }, 'View deleted.').then(renderSaved);
    }
    if (has('data-more')) { S.shown += 50; return render(); }
    if (has('data-csv') && !S.failed && !S.loading) { ev('results_csv'); return download('watchlist-results-' + pday(Date.now()) + '.csv', ProLib.toCSV(ProLib.BOARD_COLS, filtered())); }
  });
  function saveRule(row) {
    var id = row.getAttribute('data-id');
    var rule = { results: row.querySelector('[data-rule=results]').checked, streak: +row.querySelector('[data-rule=streak]').value };
    save(function (prefs) {
      var rules = Object.assign({}, prefs.rules);
      Object.keys(rules).forEach(function (k) { if (!follows(k)) delete rules[k]; });
      rules[id] = rule;
      return { rules: rules };
    }, S.prefs && !S.prefs.daily ? 'Saved. Turn on the daily summary to receive it.' : 'Saved.').then(renderSaved);
  }
  root.addEventListener('change', function (e) {
    var t = e.target, k;
    if (t.getAttribute('data-rule')) return saveRule(t.closest('.rule'));
    if ((k = t.getAttribute('data-sel'))) {
      S.sel = S.sel.filter(function (i) { return i !== k; });
      if (t.checked && S.sel.length < 4) S.sel.push(k);
      return render();
    }
    if ((k = t.getAttribute('data-rk')) && k !== 'q') {
      S.rk[k] = t.type === 'checkbox' ? t.checked : k === 'days' || k === 'min' ? +t.value : t.value; S.rk.page = 0;
      if (k === 'sort') S.rk.dir = t.value === 'name' || t.value === 'dd' ? 1 : -1;
      if (k === 'mk' && S.rk.mk) S.rk.maxDd = '';
      if (!S.rk.sp && !S.rk.mk) S.rk.focus = '';
      // a short window or a single sport rarely holds 100 picks, so the sample floor follows it down
      if (k === 'days' && S.rk.days && S.rk.days < 90 && S.rk.min > 20) S.rk.min = S.rk.days === 7 ? 10 : 20;
      return render();
    }
    if ((k = t.getAttribute('data-f')) && k !== 'q') { S.f[k] = k === 'days' ? +t.value : t.value; S.shown = PAGE; return render(); }
    if (t.id === 'alrt') return setPregameAlerts(t.checked, t);
    if (t.id === 'dd') return setDaily(t.checked, t);
    if (t.id === 'dmin') return save({ min_agree: +t.value }).then(renderSaved);
  });
  var typing;
  root.addEventListener('input', function (e) {
    var t = e.target;
    if (t.getAttribute('data-anq') != null) { S.an.q = t.value; return suggest(); }
    if (t.getAttribute('data-anpq') != null) {
      S.an.pq = t.value; S.an.picks = 15; clearTimeout(typing);
      typing = setTimeout(function () { render(); var i = $('anpq'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }, 250); return;
    }
    var rk = t.getAttribute('data-rk') === 'q', f = t.getAttribute('data-f') === 'q';
    if (!rk && !f) return;
    if (rk) { S.rk.q = t.value; S.rk.page = 0; } else { S.f.q = t.value; S.shown = PAGE; }
    clearTimeout(typing); typing = setTimeout(render, 220);
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && S.an.q) { S.an.q = ''; var i = $('anq'); if (i) i.value = ''; suggest(); } });
  root.addEventListener('submit', function (e) {
    if (e.target.id === 'sform') {
      e.preventDefault();
      var label = $('sname').value.trim(); if (!label) return $('sname').focus();
      return keepScreens(label, Object.assign({ n: label }, snapshot()));
    }
    if (e.target.id !== 'vform') return; e.preventDefault();
    var n = $('vname').value.trim(); if (!n || !S.prefs) return;
    var f = S.f, view = { n: n, id: f.id, sp: f.sp, mk: f.mk, res: f.res, days: f.days, q: f.q };
    save(function (prefs) {
      var vs = prefs.views.filter(function (v) { return v.n !== n; });
      if (vs.length >= 12) throw new Error('You can keep 12 saved views. Delete one first.');
      return { views: vs.concat([view]) };
    }, 'View saved.').then(function (ok) { if (ok) { ev('view_saved'); renderSaved(); } });
  });
})();
