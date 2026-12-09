// Watchdog Pro dashboard: open contest picks, the accounts you follow, results since your last visit, saved views and the
// daily summary settings. Pro data is opened with the signed in account's key; preferences are kept on the server.
(function () {
  'use strict';
  var root = document.getElementById('dash');
  if (!root || !window.HWD || !window.ProLib) return;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var $ = function (id) { return document.getElementById(id); };
  var sg = function (v, d, suf) { if (v == null || isNaN(v)) return 'n/a'; v = +(+v).toFixed(d); return (v > 0 ? '+' : v < 0 ? '&minus;' : '') + Math.abs(v).toFixed(d) + (suf || ''); };
  var cls = function (v) { return v > 0 ? 'pos' : v < 0 ? 'neg' : ''; };
  var rec = function (w, l, p) { return (w || 0) + '-' + (l || 0) + (p ? '-' + p : ''); };
  var pday = function (ms) { return new Date(ms).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' }); };
  var nice = function (d) { return d ? new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : 'n/a'; };
  var ago = function (iso) { var m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000)); return m < 2 ? 'just now' : m < 90 ? m + ' minutes ago' : Math.round(m / 60) + ' hours ago'; };
  var name = function (c) { return c.name || ('#' + String(c.id).slice(0, 6).toUpperCase()); };
  var link = function (c) { return c.profile === false ? '<b>' + esc(name(c)) + '</b>' : '<a href="handicappers/' + encodeURIComponent(c.id) + '.html"><b>' + esc(name(c)) + '</b></a>'; };
  var ev = function (n, p) { if (window.gtag) gtag('event', n, p || {}); };
  var SPORTS = ['NFL', 'NCAAF', 'NBA', 'NCAAB', 'NHL', 'MLB'], LOAD = 40, PAGE = 25;
  var RES = { W: '<b class="pos">Won</b>', L: '<b class="neg">Lost</b>', P: 'Push' };
  var odds = function (o) { return o == null ? '<span class="dim">n/a</span>' : (o > 0 ? '+' : '&minus;') + Math.abs(o); };
  var welcome = /[?&]welcome=1/.test(location.search);
  if (welcome) history.replaceState(null, '', location.pathname);

  function gate(title, msg, btns) {
    root.innerHTML = '<div class="pagehead"><div><div class="eyebrow">Watchdog Pro</div><h1>' + title + '</h1><p class="muted">' + msg + '</p><p>' + btns + '</p></div></div>';
  }
  HWD.ready.then(function (s) {
    if (!s.api) return gate('Your dashboard', 'Accounts are not available right now. Please try again shortly.', '<a class="btn" href="cappers.html">Open rankings</a>');
    if (!s.signed_in) return gate('Your dashboard', 'Sign in to open your dashboard.', '<a class="btn pro" href="account.html">Sign in</a> <a class="btn ghost" href="pricing.html">See Watchdog Pro</a>');
    if (!s.pro) return gate('Your dashboard', 'The dashboard is part of Watchdog Pro: open contest picks, the accounts you follow, results since your last visit and a daily summary.', '<a class="btn pro" href="pricing.html">See Watchdog Pro</a> <a class="btn ghost" href="account.html">Your account</a>');
    start(s);
  });

  var S = { prefs: null, index: null, by: {}, follows: [], board: [], opened: {}, failed: 0, loading: 0, cons: null, sport: null, f: { id: '', sp: '', mk: '', res: '', days: 30, q: '' }, shown: PAGE };

  function start(me) {
    root.innerHTML = '<div class="pagehead"><div><div class="eyebrow">Watchdog Pro</div><h1>' + (welcome ? 'Welcome to Watchdog Pro' : 'Your dashboard') + '</h1><p class="muted" id="dsub">Loading your accounts.</p></div></div>' +
      (me.payment_failed ? '<div class="notice">Your last payment did not go through. <a href="account.html">Update your card</a> to keep Pro.</div>' : '') +
      typoNote(me.email) + '<p class="dmsg" id="dmsg" role="status" aria-live="polite"></p><div id="dwelcome"></div><div id="dstart"></div><div class="kpis k4" id="dkpi"></div>' +
      '<section class="panel" id="open"></section><section class="panel" id="since"></section><section class="panel" id="watch"></section>' +
      '<section class="panel" id="results"></section><section class="panel" id="daily"></section>' +
      '<p class="muted small dfoot">Records are past results, not predictions or a guarantee. Watchdog Pro does not tell you what to bet. <a href="account.html">Account and billing</a></p>';
    // a failed preferences call must never be followed by a save that would overwrite what is stored
    var prefs = HWD.savePrefs({ visit: 1 }).then(function (p) { if (p._status !== 200) throw 0; return p; }).catch(function () { return null; });
    var index = fetch('data/index.json?v=' + Math.floor(Date.now() / 6e4)).then(function (r) { if (!r.ok) throw 0; return r.json(); });
    HWD.consensus().then(function (c) { S.cons = c; }).catch(function () { S.cons = false; }).then(function () { paintOpen(); paintKpi(); });
    Promise.all([prefs, index, HWD.followsNow()]).then(function (x) {
      S.prefs = x[0]; S.index = x[1]; S.follows = x[2].slice();
      (S.index.cappers || []).forEach(function (c) { S.by[c.id] = c; });
      $('dsub').innerHTML = 'Open contest picks now, and every graded result from the accounts you follow.' + (S.index.meta && S.index.meta.built_at ? ' Records updated ' + ago(S.index.meta.built_at) + '.' : '');
      var first = load(LOAD);
      paintWelcome(); paintStart(); paintOpen(); paintWatch(); paintDaily(); paintSince(); paintResults(); paintKpi();
      return first;
    }).catch(function () { $('dsub').textContent = 'Your records could not be loaded. Reload the page to try again.'; });
  }
  // the profile or board a new buyer was reading when they went to pay (read once, on the welcome visit only)
  var came = (function () {
    var to = welcome && HWD.returnTo(); if (!to || /dashboard|top-picks/.test(to)) return null;
    HWD.clearReturn(); var m = /\/handicappers\/([0-9a-f]{10})\.html/.exec(to);
    return { to: to, id: m ? m[1] : null };
  })();
  // a mistyped address means no sign in link or receipt ever arrives, so say it while the buyer is still signed in
  function typoNote(email) {
    var fix = email && HWD.emailTypo && HWD.emailTypo(email); if (!fix) return '';
    return '<div class="dnudge warn" role="alert"><span>Check your email address: <b>' + esc(email) + '</b> looks like it should be <b>' + esc(fix) + '</b>. Sign in links and summaries cannot reach a mistyped address. <a href="contact.html" style="text-decoration:underline">Ask us to correct it</a>.</span></div>';
  }
  // first visit after paying: what was unlocked, in the order it is useful. Later visits keep only the daily summary line.
  function paintWelcome() {
    var el = $('dwelcome'), p = S.prefs;
    var daily = !p ? '' : p.daily ? (welcome ? '<b class="pos">Daily summary is on.</b>' : '')
      : '<button type="button" class="btn sm' + (welcome ? '' : ' ghost') + '" data-daily>Turn on the daily summary</button>';
    if (!welcome) {
      el.innerHTML = daily ? '<div class="dnudge"><span>Get new results from your watchlist and open contest sides by email, once a day. Included in Pro.</span>' + daily + '</div>' : '';
      return;
    }
    var step = function (t, d, act) { return '<li><div><b>' + t + '</b><span class="muted small">' + d + '</span></div><div>' + act + '</div></li>'; };
    var c = came && came.id && S.by[came.id], h = '';
    if (came) h += step(c ? 'The full pick log for ' + esc(name(c)) + ' is open' : 'The page you were reading is open', c ? 'Every graded pick, filters, and the picks behind each stat row.' : 'Go straight back to it.',
      '<a class="btn sm pro" href="' + esc(came.to) + (came.id ? '#picks' : '') + '">' + (c ? 'Open the full log' : 'Go back') + '</a>' +
      (c ? (S.follows.indexOf(came.id) < 0 ? ' <button type="button" class="btn sm ghost" data-follow="' + esc(came.id) + '">Follow</button>' : ' <span class="muted small">Following</span>') : ''));
    h += step('Follow the accounts you care about', 'Their results, units and ROI collect on this page.', '<a class="btn sm ghost" href="#watch" data-jump="dstart">Choose accounts</a>');
    h += step('See open contest picks', 'Where the top 100 contest players on each leaderboard agree today.', '<a class="btn sm ghost" href="#open" data-jump="open">Show open picks</a>');
    if (daily) h += step('Have it sent to you', 'One email a day. Turn it off any time.', daily);
    el.innerHTML = '<section class="panel"><div class="ph"><h2>What you just unlocked</h2></div><ol class="dsteps">' + h + '</ol></section>';
  }
  function msg(t) { $('dmsg').textContent = t || ''; }
  function save(patch, done) {
    if (!S.prefs) { msg('Your settings could not be loaded, so nothing was saved. Reload the page and try again.'); return Promise.resolve(false); }
    return HWD.savePrefs(patch).then(function (p) { if (p._status !== 200) throw new Error(p.error || ''); S.prefs = p; msg(done || 'Saved.'); return true; })
      .catch(function (e) { msg(e.message || 'Could not save. Try again.'); return false; });
  }

  // ---- pick logs of followed accounts, most recently active first, a few at a time
  function load(max) {
    var ids = S.follows.filter(function (id) { return S.by[id] && !S.opened[id] && S.by[id].picks; })
      .sort(function (a, b) { return String(S.by[b].last_pick || '').localeCompare(String(S.by[a].last_pick || '')); }).slice(0, max);
    S.loading = ids.length;
    var next = function () {
      var id = ids.shift(); if (!id) return Promise.resolve();
      return HWD.capper(id).then(function (d) { S.opened[id] = d.ledger || []; }).catch(function () { S.opened[id] = false; }).then(next);
    };
    return Promise.all([next(), next(), next(), next(), next()]).then(function () { S.loading = 0; rebuild(); });
  }
  function rebuild() {
    var led = {}; S.failed = 0;
    S.follows.forEach(function (id) { if (S.opened[id]) led[id] = S.opened[id]; else if (S.opened[id] === false) S.failed++; });
    S.board = ProLib.sortRows(ProLib.buildBoard(S.index, led), 'date', -1);
    paintSince(); paintResults(); paintKpi();
  }

  // ---- first steps
  function paintStart() {
    var n = S.follows.length;
    if (n >= 3 && !welcome) { $('dstart').innerHTML = ''; return; }
    var ideas = (S.index.cappers || []).filter(function (c) { return c.name && c.picks >= 100 && c.units > 0 && c.r7 && c.r7.picks >= 3 && S.follows.indexOf(c.id) < 0; })
      .sort(function (a, b) { return b.units - a.units; }).slice(0, 6);
    $('dstart').innerHTML = '<section class="panel"><div class="ph"><h2>' + (n ? 'Add accounts to your watchlist' : 'Start here: pick accounts to follow') + '</h2><span class="muted small">' + n + ' followed</span></div><div class="pb">' +
      '<p class="muted" style="margin-top:0">Following an account puts its results on this page. These have 100 or more graded picks, are up in units all time and had at least 3 picks graded in the last 7 days.</p>' +
      '<div class="dcards">' + ideas.map(function (c) {
        return '<div class="dcard">' + link(c) + '<span class="muted small">' + esc(c.src || '') + '</span><span><b class="' + cls(c.units) + '">' + sg(c.units, 2, 'u') + '</b> <span class="muted small">' + rec(c.w, c.l, c.p) + ', ROI ' + sg(c.roi, 1, '%') + '</span></span><button type="button" class="btn sm" data-follow="' + esc(c.id) + '">Follow</button></div>';
      }).join('') + '</div><p class="small" style="margin-bottom:0"><a href="cappers.html" style="text-decoration:underline">Browse all rankings</a> or <a href="#daily" style="text-decoration:underline">turn on the daily summary</a>.</p></div></section>';
  }
  function setFollow(id, on, btn) {
    if (btn) btn.disabled = true;
    return HWD.follow(id, on).then(function (d) {
      if (!d.ids) throw new Error(d.error || '');
      S.follows = d.ids.slice(); msg((on ? 'Following ' : 'Stopped following ') + name(S.by[id] || { id: id }) + '.');
      paintWelcome(); paintStart(); paintWatch();
      return on ? load(LOAD) : rebuild();
    }).catch(function (e) { if (btn) btn.disabled = false; msg(e.message || 'Could not save. Try again.'); });
  }

  function openSides(k, min) { return S.cons.sports[k].consensus.filter(function (e) { return e.n >= min && ProLib.contestOpen(e.d, pday(Date.now())); }); }

  // ---- numbers at the top
  function sinceRows() {
    var from = S.prefs && S.prefs.prev ? pday(S.prefs.prev * 1000) : pday(Date.now() - 7 * 864e5);
    return { from: from, rows: S.board.filter(function (r) { return r.date && r.date >= from && RES[r.result]; }) };
  }
  function tally(rows) { var t = { w: 0, l: 0, p: 0, net: 0 }; rows.forEach(function (r) { t[r.result.toLowerCase()]++; t.net += r.pl || 0; }); return t; }
  function paintKpi() {
    if (!S.index) return;
    var x = sinceRows(), t = tally(x.rows), min = S.prefs ? S.prefs.min_agree : 5, n = 0;
    if (S.cons) Object.keys(S.cons.sports).forEach(function (k) { n += openSides(k, min).length; });
    var k = function (v, l, c) { return '<div class="kpi"><b class="' + (c || '') + '">' + v + '</b><span>' + l + '</span></div>'; };
    $('dkpi').innerHTML = k(S.cons ? n : S.cons === false ? 'n/a' : '&hellip;', 'open sides with ' + min + ' or more top contestants') + k(S.follows.length, 'accounts followed') +
      k(S.loading ? '&hellip;' : rec(t.w, t.l, t.p), 'their results since ' + nice(x.from)) + k(S.loading ? '&hellip;' : sg(t.net, 2, 'u'), 'their units since ' + nice(x.from), cls(t.net));
  }

  // ---- open contest picks
  function paintOpen() {
    var el = $('open'), h = '<div class="ph"><h2>Open picks: where the top contest players agree</h2><a class="btn sm ghost" href="top-picks.html">See every open pick</a></div>';
    var src = '<p class="muted small">Source: the top 100 on each sport&rsquo;s public Covers King of Covers season leaderboard. These contest players are separate from the accounts Handicapper Watchdog tracks and grades. Shown by rank and record, without usernames. Each line or price is the most common one among the contestants on that side (NHL and MLB teams show the moneyline). A game stays listed until the contest grades it, so it may have started.</p>';
    if (S.cons == null) { el.innerHTML = h + '<div class="pb"><div class="skel"></div></div>'; return; }
    var have = S.cons ? Object.keys(S.cons.sports) : [];
    if (!have.length) { el.innerHTML = h + '<div class="pb"><p>Open contest picks are not available right now. They are checked again about every 30 minutes.</p>' + src + '</div>'; return; }
    var min = S.prefs ? S.prefs.min_agree : 5, mine = S.prefs ? S.prefs.sports : [];
    have.sort(function (a, b) { return (mine.indexOf(b) >= 0) - (mine.indexOf(a) >= 0); });
    if (!S.sport || have.indexOf(S.sport) < 0) S.sport = have[0];
    var d = S.cons.sports[S.sport], all = openSides(S.sport, min), rows = all.slice(0, 8);
    el.innerHTML = h + '<div class="pb"><div class="chips" style="margin:0 0 12px">' + have.map(function (k) { return '<button type="button" class="chip' + (k === S.sport ? ' on' : '') + '" aria-pressed="' + (k === S.sport) + '" data-sport="' + esc(k) + '">' + esc(k) + '</button>'; }).join('') + '</div>' +
      (rows.length ? '<div class="dlist">' + rows.map(function (e) {
        var pct = Math.round(100 * e.n / d.size), side = esc(e.side) + (e.line != null ? ' ' + (e.line > 0 && /^[A-Z]{2,5}$/.test(e.side) ? '+' : '') + e.line : '');
        return '<div class="ditem"><div><b>' + side + '</b><span class="muted small">' + esc(e.m) + ' &middot; ' + esc(e.d) + '</span></div><div class="dbar" aria-hidden="true"><i style="width:' + pct + '%"></i></div><div class="dn"><b>' + e.n + '</b> of ' + d.size + '<span class="muted small">' + ProLib.contestAgainst(e, d.consensus) + ' on the other side</span></div></div>';
      }).join('') + '</div>' + (all.length > rows.length ? '<p class="small"><a href="top-picks.html">' + (all.length - rows.length) + ' more in ' + esc(S.sport) + '</a></p>' : '')
        : '<p>No ' + esc(S.sport) + ' side has ' + min + ' or more of the top ' + d.size + ' on it right now. <a href="top-picks.html">See every open pick</a></p>') +
      '<p class="muted small">Updated ' + ago(S.cons.fetched_at) + '.</p>' + src + '</div>';
  }

  // ---- since your last visit
  var cells = function (r) {
    return '<tr><td class="l">' + nice(r.date) + '</td><td class="l">' + link(S.by[r.id] || r) + '</td><td class="l">' + esc(r.sport) + '</td><td class="l dwrap">' + esc(r.game) + '</td><td class="l dwrap">' + esc(r.pick) + '</td><td>' + odds(r.odds) + '</td><td>' + (RES[r.result] || esc(r.result)) + '</td><td class="' + cls(r.pl) + '">' + sg(r.pl, 2) + '</td></tr>';
  };
  var THEAD = '<thead><tr><th class="l">Date</th><th class="l">Account</th><th class="l">Sport</th><th class="l">Game</th><th class="l">Pick</th><th>Odds</th><th>Result</th><th>Units</th></tr></thead>';
  function paintSince() {
    var x = sinceRows(), first = !(S.prefs && S.prefs.prev), g = {};
    x.rows.forEach(function (r) { (g[r.id] = g[r.id] || []).push(r); });
    var list = Object.keys(g).map(function (id) { return { id: id, t: tally(g[id]), rows: g[id] }; }).sort(function (a, b) { return b.rows.length - a.rows.length; });
    $('since').innerHTML = '<div class="ph"><h2>' + (first ? 'Latest results from your watchlist' : 'Since your last visit') + '</h2><span class="muted small">games dated ' + nice(x.from) + ' or later</span></div><div class="pb">' +
      (S.loading ? '<div class="skel"></div>' : !S.follows.length ? '<p>Follow an account and its newly graded results show here.</p>' : !list.length ? '<p>No graded results from the accounts you follow in this period.</p>' :
        list.map(function (a) {
          return '<details class="dacc"><summary><b>' + esc(name(S.by[a.id])) + '</b><span>' + rec(a.t.w, a.t.l, a.t.p) + ' <b class="' + cls(a.t.net) + '">' + sg(a.t.net, 2, 'u') + '</b></span></summary><div class="tw"><table class="mini dres">' + THEAD + '<tbody>' + a.rows.slice(0, 50).map(cells).join('') + '</tbody></table></div>' + (a.rows.length > 50 ? '<p class="muted small">Latest 50 of ' + a.rows.length + ' shown.</p>' : '') + '</details>';
        }).join('')) + '</div>';
  }

  // ---- watchlist
  function paintWatch() {
    var el = $('watch'), rows = S.follows.map(function (id) { return S.by[id]; }).filter(Boolean).sort(function (a, b) { return String(b.last_pick || '').localeCompare(String(a.last_pick || '')); });
    var gone = S.follows.length - rows.length;
    var win = function (r) { return r && r.picks ? rec(r.w, r.l, r.p) + ' <span class="' + cls(r.net) + '">' + sg(r.net, 2, 'u') + '</span>' : '<span class="dim">none</span>'; };
    el.innerHTML = '<div class="ph"><h2>Your watchlist</h2><a class="btn sm ghost" href="cappers.html">Add accounts</a></div>' + (!rows.length ? '<div class="pb"><p>You do not follow any accounts yet. Press Follow on any profile, or pick from the list above.</p></div>' :
      '<div class="tw"><table class="mini dwat"><thead><tr><th class="l">Account</th><th>Last 7 days</th><th>Last 30 days</th><th>All time</th><th>ROI</th><th>Streak</th><th class="l">In your daily summary</th><th></th></tr></thead><tbody>' + rows.map(function (c) {
        var r = (S.prefs && S.prefs.rules[c.id]) || { results: true, streak: 0 }, st = c.streak || 0, opts = [3, 4, 5, 6, 7, 8, 9, 10];
        return '<tr data-id="' + esc(c.id) + '"><td class="l">' + link(c) + '<br><span class="muted small">' + esc(c.src || '') + '</span></td><td data-l="Last 7 days">' + win(c.r7) + '</td><td data-l="Last 30 days">' + win(c.r30) + '</td><td data-l="All time">' + rec(c.w, c.l, c.p) + ' <span class="' + cls(c.units) + '">' + sg(c.units, 2, 'u') + '</span></td><td data-l="ROI">' + sg(c.roi, 1, '%') + '</td><td data-l="Streak">' + (typeof st === 'number' ? (st ? (st > 0 ? 'W' : 'L') + Math.abs(st) : 'n/a') : esc(st)) + '</td>' +
          '<td class="l"><div class="drule"><label><input type="checkbox" data-rule="results"' + (r.results ? ' checked' : '') + '> Results</label><select data-rule="streak" aria-label="Streak alert for ' + esc(name(c)) + '"><option value="0">No streak alert</option>' + opts.map(function (n) { return '<option value="' + n + '"' + (r.streak === n ? ' selected' : '') + '>Streak of ' + n + '+</option>'; }).join('') + '</select></div></td>' +
          '<td><button type="button" class="btn sm ghost" data-unfollow="' + esc(c.id) + '" aria-label="Stop following ' + esc(name(c)) + '">Remove</button></td></tr>';
      }).join('') + '</tbody></table></div><p class="muted small" style="margin:0;padding:10px 16px">Last 7 and 30 days are counted to the hour, as on each profile. The results lists on this page go by game date, so their totals can differ slightly.</p>') + (gone ? '<div class="pb"><p class="muted small">' + gone + ' followed ' + (gone === 1 ? 'account is' : 'accounts are') + ' not on the board right now. <button type="button" class="btn sm ghost" data-gone="1">Remove ' + (gone === 1 ? 'it' : 'them') + '</button></p></div>' : '');
  }
  function saveRule(tr) {
    var id = tr.getAttribute('data-id'), rules = Object.assign({}, S.prefs && S.prefs.rules);
    Object.keys(rules).forEach(function (k) { if (S.follows.indexOf(k) < 0) delete rules[k]; });
    rules[id] = { results: tr.querySelector('[data-rule=results]').checked, streak: +tr.querySelector('[data-rule=streak]').value };
    save({ rules: rules }, 'Saved.' + (S.prefs && !S.prefs.daily ? ' Turn on the daily summary below to receive it.' : '')).then(function (ok) { if (!ok) paintWatch(); });
  }

  // ---- results explorer and saved views
  function filtered() {
    var f = S.f;
    return ProLib.filterRows(S.board, { sports: f.sp ? [f.sp] : [], markets: f.mk ? [f.mk] : [], results: f.res ? [f.res] : [], recencyDays: f.days || null, today: pday(Date.now()), q: f.q, followedOnly: !!f.id, follows: [f.id] }).filter(function (r) { return RES[r.result]; });
  }
  function paintResults() {
    var uniq = function (k) { var o = {}; S.board.forEach(function (r) { if (r[k]) o[r[k]] = 1; }); return Object.keys(o).sort(); };
    var sel = function (k, label, opts) {
      if (S.f[k] && !opts.some(function (o) { return String(o[0]) === String(S.f[k]); })) opts.push([S.f[k], k === 'id' ? name(S.by[S.f[k]] || { id: S.f[k] }) : S.f[k]]);
      return '<div class="fld"><label for="f_' + k + '">' + label + '</label><select id="f_' + k + '" data-f="' + k + '">' + opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(S.f[k]) ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') + '</select></div>';
    };
    var pair = function (v) { return [v, v]; }, views = S.prefs ? S.prefs.views : [];
    $('results').innerHTML = '<div class="ph"><h2>Graded results from your watchlist</h2><button type="button" class="btn sm ghost" id="csv">Download CSV</button></div><div class="pb">' +
      '<div class="dviews" id="dviews">' + (views.length ? views.map(function (v, i) { return '<span class="chip"><button type="button" data-view="' + i + '">' + esc(v.n) + '</button><button type="button" class="dx" data-delview="' + i + '" aria-label="Delete view ' + esc(v.n) + '">&times;</button></span>'; }).join('') : '<span class="muted small">Set filters, name them and save. Saved views follow your account to any device.</span>') + '</div>' +
      '<div class="dfil">' + sel('id', 'Account', [['', 'All followed']].concat(S.follows.filter(function (id) { return S.by[id]; }).map(function (id) { return [id, name(S.by[id])]; }))) + sel('sp', 'Sport', [['', 'All sports']].concat(uniq('sport').map(pair))) +
      sel('mk', 'Bet type', [['', 'All types']].concat(uniq('market').map(pair))) + sel('res', 'Result', [['', 'All'], ['W', 'Won'], ['L', 'Lost'], ['P', 'Push']]) + sel('days', 'Period', [[7, 'Last 7 days'], [30, 'Last 30 days'], [90, 'Last 90 days'], [365, 'Last year'], [0, 'All time']]) +
      '<div class="fld"><label for="f_q">Team or pick</label><input id="f_q" data-f="q" value="' + esc(S.f.q) + '" maxlength="60" placeholder="Search"></div></div>' +
      '<form class="dsave" id="vform"><input id="vname" maxlength="40" placeholder="Name this view" aria-label="View name" required><button class="btn sm" type="submit">Save view</button></form><div id="rbody"></div></div>';
    paintRows();
  }
  function paintRows() {
    var rows = filtered(), t = tally(rows), dec = t.w + t.l;   // the published rule: units / (wins + losses)
    var rest = S.follows.filter(function (id) { return S.by[id] && S.by[id].picks && !(id in S.opened); }).length;
    $('rbody').innerHTML = (S.loading ? '<div class="skel"></div>' : '<p class="dsum"><b>' + rec(t.w, t.l, t.p) + '</b> <b class="' + cls(t.net) + '">' + sg(t.net, 2, 'u') + '</b>' + (dec ? ' <span>ROI ' + sg(100 * t.net / dec, 1, '%') + '</span>' : '') + ' <span class="muted">' + rows.length.toLocaleString('en-US') + ' graded picks</span></p>' +
      (rows.length ? '<div class="tw"><table class="mini dres">' + THEAD + '<tbody>' + rows.slice(0, S.shown).map(cells).join('') + '</tbody></table></div>' + (rows.length > S.shown ? '<p><button type="button" class="btn sm ghost" id="more">Show more</button></p>' : '') : '<p>' + (S.follows.length ? 'Nothing matches these filters.' : 'Follow an account to fill this table.') + '</p>')) +
      (rest && !S.loading ? '<p class="small">' + rest + ' more followed accounts are not loaded yet. <button type="button" class="btn sm ghost" id="rest">Load them</button></p>' : '') +
      (S.failed && !S.loading ? '<p class="muted small">' + S.failed + ' followed ' + (S.failed === 1 ? 'account has' : 'accounts have') + ' no pick log open right now, so ' + (S.failed === 1 ? 'it is' : 'they are') + ' missing from these results. The watchlist still shows the full record.</p>' : '');
  }

  // ---- daily summary settings
  function paintDaily() {
    var p = S.prefs, el = $('daily');
    if (!p) { el.innerHTML = '<div class="ph"><h2>Daily summary</h2></div><div class="pb"><p>Your settings could not be loaded. Reload the page to try again.</p></div>'; return; }
    var mins = [3, 5, 10, 15, 20, 30, 40, 50]; if (mins.indexOf(p.min_agree) < 0) mins.push(p.min_agree);
    el.innerHTML = '<div class="ph"><h2>Daily summary email</h2><span class="lock">' + (p.daily ? 'On' : 'Off') + '</span></div><div class="pb">' +
      '<label class="dswitch"><input type="checkbox" id="dd"' + (p.daily ? ' checked' : '') + '><span><b>Email me once a day</b><br><span class="muted small">New graded results from your watchlist, the streak alerts you set, and open contest sides in the sports you choose. No email on a day with nothing new.</span></span></label>' +
      '<p class="dlab">Open contest sides to include</p><div class="chips" style="margin-top:6px">' + SPORTS.map(function (k) { var on = p.sports.indexOf(k) >= 0; return '<button type="button" class="chip' + (on ? ' on' : '') + '" aria-pressed="' + on + '" data-dsport="' + k + '">' + k + '</button>'; }).join('') + '</div>' +
      '<div class="fld" style="max-width:320px;margin-top:14px"><label for="dmin">Show a side when at least</label><select id="dmin">' + mins.map(function (n) { return '<option value="' + n + '"' + (n === p.min_agree ? ' selected' : '') + '>' + n + ' of the top 100 are on it</option>'; }).join('') + '</select></div></div>';
  }

  function setDaily(on, el) {
    el.disabled = true; var d = { daily: on };
    // switched on with no sport chosen: start with the sports that have open picks now, shown as chips below the switch
    if (on && !S.prefs.sports.length && S.cons) d.sports = SPORTS.filter(function (k) { return S.cons.sports[k] && S.cons.sports[k].consensus.length; });
    return save(d, on ? 'Daily summary is on.' : 'Daily summary is off.').then(function (ok) { paintDaily(); paintWelcome(); if (ok) ev(on ? 'daily_on' : 'daily_off'); else el.disabled = false; });
  }

  root.addEventListener('click', function (e) {
    var j = e.target.closest('a[data-jump]');
    if (j) { e.preventDefault(); var to = $(j.getAttribute('data-jump')); if (to) to.scrollIntoView({ behavior: 'smooth' }); return; }
    var b = e.target.closest('button'); if (!b) return;
    if (b.hasAttribute('data-daily')) { if (S.prefs) setDaily(true, b); return; }
    var a = function (k) { return b.getAttribute(k); };
    if (a('data-follow')) return setFollow(a('data-follow'), true, b);
    if (a('data-unfollow')) return setFollow(a('data-unfollow'), false, b);
    if (a('data-gone')) {
      b.disabled = true;
      return S.follows.filter(function (i) { return !S.by[i]; }).reduce(function (p, i) { return p.then(function () { return setFollow(i, false); }); }, Promise.resolve());
    }
    if (a('data-sport')) { S.sport = a('data-sport'); return paintOpen(); }
    if (a('data-dsport')) {
      if (!S.prefs) return;
      var k = a('data-dsport'), l = S.prefs.sports.slice(), i = l.indexOf(k); if (i < 0) l.push(k); else l.splice(i, 1);
      return save({ sports: l }).then(function () { paintDaily(); paintOpen(); });
    }
    if (a('data-view') != null) {
      var v = S.prefs.views[+a('data-view')];
      S.f = { id: v.id, sp: v.sp, mk: v.mk, res: v.res, days: v.days, q: v.q }; S.shown = PAGE; return paintResults();
    }
    if (a('data-delview') != null) { var vs = S.prefs.views.slice(); vs.splice(+a('data-delview'), 1); return save({ views: vs }, 'View deleted.').then(paintResults); }
    if (b.id === 'more') { S.shown += 50; return paintRows(); }
    if (b.id === 'rest') { var pr = load(LOAD); paintRows(); return pr; }
    if (b.id === 'csv') {
      var blob = new Blob(['﻿' + ProLib.toCSV(ProLib.BOARD_COLS, filtered())], { type: 'text/csv' }), u = URL.createObjectURL(blob), x = document.createElement('a');
      x.href = u; x.download = 'watchlist-results-' + pday(Date.now()) + '.csv'; document.body.appendChild(x); x.click(); x.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 5000);
    }
  });
  root.addEventListener('change', function (e) {
    var t = e.target;
    if (t.getAttribute('data-rule')) return saveRule(t.closest('tr'));
    if (t.getAttribute('data-f') && t.id !== 'f_q') { var k = t.getAttribute('data-f'); S.f[k] = k === 'days' ? +t.value : t.value; S.shown = PAGE; return paintRows(); }
    if (t.id === 'dd') return setDaily(t.checked, t);
    if (t.id === 'dmin') return save({ min_agree: +t.value }).then(function () { paintDaily(); paintOpen(); paintKpi(); });
  });
  root.addEventListener('input', function (e) { if (e.target.id === 'f_q') { S.f.q = e.target.value; S.shown = PAGE; paintRows(); } });
  root.addEventListener('submit', function (e) {
    if (e.target.id !== 'vform') return; e.preventDefault();
    var n = $('vname').value.trim(); if (!n || !S.prefs) return;
    var vs = S.prefs.views.filter(function (v) { return v.n !== n; });
    if (vs.length >= 12) return msg('You can keep 12 saved views. Delete one first.');
    save({ views: vs.concat([Object.assign({ n: n }, S.f)]) }, 'View saved.').then(function (ok) { if (ok) { ev('view_saved'); paintResults(); } });
  });
})();
