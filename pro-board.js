// Watchdog Pro board page (impl-pro-1205). Proof free, action paid: the graded board is readable by everyone, Pro adds the tools.
// Free visitors see the public ledger; Pro opens the sealed board file through HWD.board().
// Saved filters and alert rules live in this browser (localStorage). Follows are stored on the account.
(function () {
  'use strict';
  var L = window.ProLib, box = document.getElementById('hub');
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var sg = function (v, d) { return v == null ? '<span class="dim">not posted</span>' : '<span class="' + (v > 0 ? 'pos' : v < 0 ? 'neg' : '') + '">' + (v > 0 ? '+' : '') + (+v).toFixed(d == null ? 2 : d) + '</span>'; };
  var ls = { get: function (k, d) { try { var v = localStorage.getItem('hwd_pro_' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }, set: function (k, v) { try { localStorage.setItem('hwd_pro_' + k, JSON.stringify(v)); } catch (e) {} } };
  var S = { pro: false, index: null, board: [], today: '', follows: [], tab: 'caps', f: { roiWindow: 'all', recencyDays: '' }, sort: { k: 'date', d: 'desc' }, limit: 100, extraTabs: [] };
  window.HWDHub = { L: L, S: S, esc: esc, ls: ls, toggleFollow: function (id) { toggleFollow(id); }, addTab: function (id, label, render) { S.extraTabs.push({ id: id, label: label, render: render }); } };

  function download(name, text, type) { var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: type || 'text/csv;charset=utf-8' })); a.download = name; document.body.appendChild(a); a.click(); a.remove(); }
  function getJSON(u) { return fetch(u, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); }); }
  // Free visitors read one public file (last 10 graded picks per established account). Pro opens one sealed file with the
  // recent full ledgers. The preview harness reads its own local copy of the public file.
  function publicLedgers() { return getJSON(window.HWD_PREVIEW ? 'data/ledgers_preview.json' : 'data/ledgers_public.json'); }

  function load() {
    return Promise.all([getJSON('data/index.json'), HWD.ready, HWD.follows ? HWD.follows() : []]).then(function (x) {
      S.index = x[0]; S.pro = !!x[1].pro; S.follows = x[2] || []; S.partial = false; S.days = null;
      if (!S.pro || window.HWD_PREVIEW) return publicLedgers();
      return HWD.board().then(function (b) { S.days = b.days; return b.ledgers; }).catch(function () { S.partial = true; return publicLedgers(); });
    }).then(function (ledgers) {
      S.board = L.buildBoard(S.index, ledgers); S.cons = null;
      S.today = S.board.reduce(function (m, r) { return r.date && r.date > m ? r.date : m; }, '');
    });
  }
  function coverage() { return S.days ? 'Graded picks from the last ' + S.days + ' days, established accounts.' : 'Public ledger: the last 10 graded picks per established account.'; }

  // first visit: the last 3 board days; later visits: everything graded after the newest board day seen last time
  function lastVisit() { var v = ls.get('lastvisit', null); return v || new Date(Date.parse(S.today + 'T00:00:00Z') - 3 * 864e5).toISOString().slice(0, 10); }
  function consensus() { return S.cons || (S.cons = L.consensus(S.board, { minSample: 100, minAgree: 2 })); }
  function opts(list, key) { var s = {}; list.forEach(function (r) { if (r[key]) s[r[key]] = (s[r[key]] || 0) + 1; }); return Object.keys(s).sort(); }

  function day(d) { return new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }); }

  // ---------- chrome ----------
  function render() {
    var last = lastVisit(), sv = L.sinceVisit(S.board, S.follows, last);
    var latest = S.board.filter(function (r) { return r.date === S.today && r.sample >= 100; }), net = 0; latest.forEach(function (r) { net += r.pl || 0; });
    var h = '<div class="cards"><div class="card"><span>Board day</span><b>' + esc(day(S.today)) + '</b><span>' + latest.length + ' graded picks, 100+ pick accounts</span></div>' +
      '<div class="card"><span>Net of that day</span><b>' + sg(Math.round(net * 100) / 100) + 'u</b><span>graded results only</span></div>' +
      '<div class="card"><span>Consensus on finished games</span><b>' + consensus().length + '</b><span>2+ qualified accounts, same side</span></div>' +
      '<div class="card"><span>Since your last visit' + (last ? ' (' + esc(day(last)) + ')' : '') + '</span><b>' + (!S.pro ? 'Pro' : S.follows.length ? sv.picks + ' graded' : 'No follows') + '</b><span>' + (!S.pro ? 'followed accounts activity' : S.follows.length ? sv.w + '-' + sv.l + ', ' + (sv.net > 0 ? '+' : '') + sv.net + 'u from ' + S.follows.length + ' followed' : 'Star a handicapper to track new results') + '</span></div></div>';
    var feed = !!(S.index.meta && S.index.meta.pro && S.index.meta.pro.pending_feed);
    var tabs = [['caps', 'Handicappers']].concat(feed ? [['pending', 'Open picks']] : []).concat([['board', 'Graded board'], ['cons', 'Consensus'], ['follow', 'Follows and alerts'], ['digest', 'Daily digest']]).concat(S.extraTabs.map(function (t) { return [t.id, t.label]; }));
    h += '<div class="tabs" role="tablist" aria-label="Pro sections">' + tabs.map(function (t) { return '<button role="tab" data-t="' + t[0] + '" aria-selected="' + (S.tab === t[0]) + '">' + esc(t[1]) + '</button>'; }).join('') + '</div><div id="pane"></div>';
    if (S.partial) h = '<div class="bar notice" role="alert"><span>Your full Pro ledger could not load, so this shows the public sample.</span><button class="btn sm" id="retry">Try again</button></div>' + h;
    box.innerHTML = h;
    var rt = document.getElementById('retry'); if (rt) rt.onclick = start;
    box.querySelectorAll('[data-t]').forEach(function (b) { b.onclick = function () { S.tab = b.getAttribute('data-t'); render(); }; });
    var pane = document.getElementById('pane');
    if (S.tab === 'caps') window.HWDHub.desk(pane); else if (S.tab === 'pending' && feed) window.HWDHub.pending(pane); else if (S.tab === 'board') board(pane); else if (S.tab === 'cons') cons(pane); else if (S.tab === 'follow') follow(pane); else if (S.tab === 'digest') digest(pane);
    else S.extraTabs.forEach(function (t) { if (t.id === S.tab) t.render(pane, S); });
  }
  function lock(why) { return '<div class="pb center" style="padding:28px 16px"><span class="lock">Watchdog Pro</span><h2 style="margin:8px 0 4px;font-size:18px">' + esc(why) + '</h2><p class="muted small" style="margin:0 0 12px">The graded record above is free for everyone. Pro adds the tools to act on it.</p><a class="btn pro" href="pricing.html">See Watchdog Pro</a></div>'; }

  // ---------- board ----------
  function view() { return L.sortRows(L.filterRows(S.board, Object.assign({}, S.f, { today: S.today, follows: S.follows })), S.sort.k, S.sort.d); }
  function board(pane) {
    var rows = S.pro ? view() : L.sortRows(S.board.filter(function (r) { return r.date === S.today && r.sample >= 100; }), 'date', 'desc').slice(0, 25), f = S.f;
    var sel = function (id, label, vals, cur) { return '<label>' + label + '<select id="' + id + '"><option value="">All</option>' + vals.map(function (v) { return '<option' + (cur === v ? ' selected' : '') + '>' + esc(v) + '</option>'; }).join('') + '</select></label>'; };
    var cols = [['date', 'Date'], ['name', 'Handicapper'], ['tier', 'Tier'], ['sample', 'Picks'], ['sport', 'Sport'], ['game', 'Game'], ['market', 'Market'], ['pick', 'Pick'], ['odds', 'Odds'], ['result', 'Result'], ['pl', 'Units']];
    var h = '<section class="panel">';
    if (S.pro) {
      h += '<div class="fgrid">' + sel('f_sport', 'Sport', opts(S.board, 'sport'), (f.sports || [])[0]) + sel('f_market', 'Market', opts(S.board, 'market'), (f.markets || [])[0]) + sel('f_tier', 'Capper tier', ['established', 'developing', 'small'], (f.tiers || [])[0]) +
        '<label>Min graded picks<input type="number" id="f_min" min="0" value="' + esc(f.minSample || '') + '"></label>' +
        '<label>ROI window<select id="f_win">' + [['all', 'All time'], ['30d', 'Last 30 days'], ['7d', 'Last 7 days']].map(function (o) { return '<option value="' + o[0] + '"' + (f.roiWindow === o[0] ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select></label>' +
        '<label>Min ROI %<input type="number" id="f_roi" step="0.5" value="' + esc(f.minRoi == null ? '' : f.minRoi) + '"></label>' +
        '<label>Recency<select id="f_rec">' + [['', 'Any'], ['0', 'Board day'], ['2', 'Last 3 days'], ['6', 'Last 7 days']].map(function (o) { return '<option value="' + o[0] + '"' + (String(f.recencyDays) === o[0] ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select></label>' +
        sel('f_res', 'Result', ['W', 'L', 'P'], (f.results || [])[0]) + '<label>Search<input type="search" id="f_q" value="' + esc(f.q || '') + '" placeholder="name, team, pick"></label>' +
        '<label style="flex-direction:row;align-items:center;gap:6px;padding-top:16px"><input type="checkbox" id="f_fol"' + (f.followedOnly ? ' checked' : '') + '> Followed only</label></div>' +
        '<div class="bar"><input class="hubin" id="sv_name" placeholder="Name this view" aria-label="Saved filter name" maxlength="40"><button class="btn sm ghost" id="sv_save">Save filter</button>' +
        (ls.get('saved', []).map(function (s, i) { return '<span class="pill"><a href="#" data-ap="' + i + '">' + esc(s.name) + '</a> <a href="#" data-del="' + i + '" aria-label="Delete ' + esc(s.name) + '">x</a></span>'; }).join('')) +
        '<span style="flex:1"></span><button class="btn sm ghost" id="f_reset">Reset</button><button class="btn sm" id="csv_board">Export CSV</button></div>';
    } else h += '<div class="bar" style="border-top:0"><b>Latest graded day, free</b><span class="muted small">Showing ' + rows.length + ' of the finished picks on ' + esc(S.today) + '. Filters, saved views and exports are Pro.</span></div>';
    h += '<div class="bar muted small" style="border-top:0" id="cnt">' + rows.length + ' graded pick' + (rows.length === 1 ? '' : 's') + (S.pro ? ' match' : '') + '. ' + coverage() + '</div>';
    h += '<div class="tw"><table class="mini" id="bt"><thead><tr>' + (S.pro ? '<th></th>' : '') + cols.map(function (c) { return '<th class="l" data-k="' + c[0] + '"' + (S.sort.k === c[0] ? ' aria-sort="' + (S.sort.d === 'asc' ? 'ascending' : 'descending') + '"' : '') + '>' + c[1] + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.slice(0, S.limit).map(function (r) {
        return '<tr>' + (S.pro ? '<td><button class="star" data-f="' + r.id + '" aria-label="' + (S.follows.indexOf(r.id) >= 0 ? 'Unfollow ' : 'Follow ') + esc(r.name) + '">' + (S.follows.indexOf(r.id) >= 0 ? '★' : '☆') + '</button></td>' : '') +
          '<td class="l">' + esc(r.date) + '</td><td class="l"><a href="handicappers/' + r.id + '.html">' + esc(r.name) + '</a></td><td class="l">' + esc(r.tier || '') + '</td><td>' + esc(r.sample) + '</td><td class="l">' + esc(r.sport) + '</td><td class="l">' + esc(r.game) + '</td><td class="l">' + esc(r.market) + '</td><td class="l">' + esc(r.pick) + '</td>' +
          '<td>' + (r.odds == null ? '<span class="dim">not posted</span>' : (r.odds > 0 ? '+' : '') + r.odds) + '</td><td><b class="' + (r.result === 'W' ? 'pos' : r.result === 'L' ? 'neg' : '') + '">' + esc(r.result) + '</b></td><td>' + sg(r.pl) + '</td></tr>'; }).join('') + '</tbody></table></div>' +
      (rows.length > S.limit ? '<div class="bar"><button class="btn sm ghost" id="more">Show 100 more (' + (rows.length - S.limit) + ' hidden)</button></div>' : '') +
      (S.pro ? '' : lock('Filter, save and export the board with Watchdog Pro')) + '</section>';
    pane.innerHTML = h;
    pane.querySelectorAll('th[data-k]').forEach(function (th) { th.onclick = function () { var k = th.getAttribute('data-k'); S.sort = { k: k, d: S.sort.k === k && S.sort.d === 'desc' ? 'asc' : 'desc' }; render(); }; });
    var more = document.getElementById('more'); if (more) more.onclick = function () { S.limit += 100; render(); };
    if (!S.pro) return;
    var read = function () {
      var v = function (id) { var e = document.getElementById(id); return e ? e.value : ''; };
      S.f = { sports: v('f_sport') ? [v('f_sport')] : [], markets: v('f_market') ? [v('f_market')] : [], tiers: v('f_tier') ? [v('f_tier')] : [], minSample: +v('f_min') || 0, roiWindow: v('f_win'), minRoi: v('f_roi') === '' ? null : +v('f_roi'),
        recencyDays: v('f_rec'), results: v('f_res') ? [v('f_res')] : [], q: v('f_q'), followedOnly: document.getElementById('f_fol').checked }; S.limit = 100;
    };
    ['f_sport', 'f_market', 'f_tier', 'f_min', 'f_win', 'f_roi', 'f_rec', 'f_res', 'f_fol'].forEach(function (id) { document.getElementById(id).onchange = function () { read(); render(); }; });
    document.getElementById('f_q').onchange = function () { read(); render(); };
    document.getElementById('f_reset').onclick = function () { S.f = { roiWindow: 'all', recencyDays: '' }; render(); };
    document.getElementById('sv_save').onclick = function () { read(); var n = document.getElementById('sv_name').value.trim(); if (!n) return; var a = ls.get('saved', []).filter(function (s) { return s.name !== n; }); a.push({ name: n, f: S.f, sort: S.sort }); ls.set('saved', a); render(); };
    pane.querySelectorAll('[data-ap]').forEach(function (a) { a.onclick = function (e) { e.preventDefault(); var s = ls.get('saved', [])[+a.getAttribute('data-ap')]; S.f = s.f; S.sort = s.sort; render(); }; });
    pane.querySelectorAll('[data-del]').forEach(function (a) { a.onclick = function (e) { e.preventDefault(); var s = ls.get('saved', []); s.splice(+a.getAttribute('data-del'), 1); ls.set('saved', s); render(); }; });
    pane.querySelectorAll('[data-f]').forEach(function (b) { b.onclick = function () { toggleFollow(b.getAttribute('data-f')); render(); }; });
    document.getElementById('csv_board').onclick = function () { download('watchdog-board-' + S.today + '.csv', L.toCSV(L.BOARD_COLS, view())); };
  }
  function toggleFollow(id) { var i = S.follows.indexOf(id); if (i >= 0) S.follows.splice(i, 1); else S.follows.push(id); if (HWD.follow) HWD.follow(id, i < 0); }

  // ---------- consensus ----------
  function cons(pane) {
    if (!S.pro) { pane.innerHTML = '<section class="panel">' + lock('Consensus on finished games is part of Watchdog Pro') + '</section>'; return; }
    var min = +(S.cmin || 2), list = L.consensus(S.board, { minSample: +(S.csample || 100), minAgree: min });
    pane.innerHTML = '<section class="panel"><div class="fgrid"><label>Accounts agreeing<select id="c_min">' + [2, 3, 4, 5].map(function (n) { return '<option' + (n === min ? ' selected' : '') + '>' + n + '</option>'; }).join('') + '</select></label>' +
      '<label>Min graded picks per account<input type="number" id="c_s" value="' + (S.csample || 100) + '"></label></div><p class="muted small" style="margin:0;padding:0 16px 8px">Finished, graded games only. One pick per account per game side (moneyline and spread on one team count once). Live and upcoming games are never shown here.</p>' +
      '<div class="bar"><span class="muted small" id="ccount">' + list.length + ' games</span><span style="flex:1"></span><button class="btn sm" id="csv_cons">Export CSV</button></div>' +
      '<div class="tw"><table class="mini"><thead><tr><th class="l">Date</th><th class="l">Game</th><th class="l">Side</th><th>Agree</th><th>Against</th><th>Result</th><th>Net u</th><th class="l">Accounts</th></tr></thead><tbody>' +
      list.slice(0, 150).map(function (g) { return '<tr><td class="l">' + esc(g.date) + '</td><td class="l">' + esc(g.sport) + ' ' + esc(g.game) + (g.period !== 'G' ? ' (' + g.period + ')' : '') + '</td><td class="l">' + esc(g.side) + '</td><td>' + g.n_agree + '</td><td>' + (g.contested ? '<span class="neg">' + g.n_against + '</span>' : '0') + '</td><td><b class="' + (g.result === 'W' ? 'pos' : g.result === 'L' ? 'neg' : '') + '">' + esc(g.result) + '</b></td><td>' + sg(g.net) + '</td><td class="l small">' + g.agree.map(function (a) { return '<a href="handicappers/' + a.id + '.html">' + esc(a.name) + '</a>'; }).join(', ') + '</td></tr>'; }).join('') + '</tbody></table></div></section>';
    document.getElementById('c_min').onchange = function (e) { S.cmin = e.target.value; render(); };
    document.getElementById('c_s').onchange = function (e) { S.csample = e.target.value; render(); };
    document.getElementById('csv_cons').onclick = function () { download('watchdog-consensus-' + S.today + '.csv', L.toCSV(L.CONS_COLS, list)); };
  }

  // ---------- follows + per account alert prefs + dry run ----------
  function follow(pane) {
    if (!S.pro) { pane.innerHTML = '<section class="panel">' + lock('Follows and alert rules are part of Watchdog Pro') + '</section>'; return; }
    var by = {}; S.index.cappers.forEach(function (c) { by[c.id] = c; }); var prefs = ls.get('prefs', {});
    var h = '<section class="panel"><div class="bar" style="border-top:0"><input class="hubin" id="fa_q" placeholder="Follow by name or ID" aria-label="Follow an account"><button class="btn sm" id="fa_add">Follow</button><span class="muted small" id="fa_m"></span><span style="flex:1"></span>' +
      (S.follows.length > 1 ? '<a class="btn sm ghost" href="compare.html?ids=' + S.follows.slice(0, 4).join(',') + '">Compare first 4</a>' : '') + '</div>' +
      '<div class="tw"><table class="mini"><thead><tr><th class="l">Account</th><th>Record</th><th>30d ROI</th><th>Last pick</th><th>Graded pick</th><th>Consensus</th><th>Streak 3+</th><th>Channel</th><th></th></tr></thead><tbody>' +
      (S.follows.map(function (id) { var c = by[id]; if (!c) return ''; var p = prefs[id] || {};
        var cb = function (k) { return '<td><input type="checkbox" data-pk="' + k + '" data-id="' + id + '"' + (p[k] ? ' checked' : '') + ' aria-label="' + k + ' alert for ' + esc(c.name || id) + '"></td>'; };
        return '<tr><td class="l"><a href="handicappers/' + (c.u ? c.u + '/' : id + '.html') + '">' + esc(c.name || '#' + id.slice(0, 6).toUpperCase()) + '</a> <span class="pill">' + esc(c.tier) + '</span></td><td>' + c.w + '-' + c.l + '</td><td>' + (c.r30 ? sg(c.r30.roi, 1) + '%' : '<span class="dim">n/a</span>') + '</td><td>' + esc(c.last_pick || '') + '</td>' + cb('graded') + cb('consensus') + cb('streak') +
          '<td><select data-pk="channel" data-id="' + id + '"><option value="email"' + (p.channel !== 'push' ? ' selected' : '') + '>Email</option><option value="push"' + (p.channel === 'push' ? ' selected' : '') + '>Push</option></select></td><td><button class="star" data-f="' + id + '" aria-label="Unfollow">★</button></td></tr>'; }).join('') || '<tr><td class="l" colspan="9">You follow nobody yet. Use the stars on the board.</td></tr>') + '</tbody></table></div>' +
      '<div class="bar"><button class="btn sm" id="dry">Dry run alerts</button><span class="muted small">Dry run lists what would be sent. Alert delivery is not switched on yet, so nothing is sent. Your rules are saved in this browser.</span></div><div id="dryout"></div></section>';
    pane.innerHTML = h;
    pane.querySelectorAll('[data-pk]').forEach(function (e) { e.onchange = function () { var id = e.getAttribute('data-id'), k = e.getAttribute('data-pk'); prefs[id] = prefs[id] || {}; prefs[id][k] = k === 'channel' ? e.value : e.checked; ls.set('prefs', prefs); }; });
    pane.querySelectorAll('[data-f]').forEach(function (b) { b.onclick = function () { toggleFollow(b.getAttribute('data-f')); render(); }; });
    document.getElementById('fa_add').onclick = function () {
      var q = document.getElementById('fa_q').value.trim().toLowerCase().replace(/^[@#]|^u\//, ''), hit = null;
      S.index.cappers.some(function (c) { if (c.id === q || c.id.slice(0, 6) === q || (c.name && c.name.toLowerCase().replace(/^@|^u\//, '') === q)) { hit = c.id; return true; } return false; });
      if (!hit) { document.getElementById('fa_m').textContent = 'No tracked account matches that.'; return; } if (S.follows.indexOf(hit) < 0) toggleFollow(hit); render();
    };
    document.getElementById('dry').onclick = function () {
      var rules = L.rulesFromPrefs(prefs), since = lastVisit(), al = L.dispatch(rules, L.eventsFrom(S.board, S.index, consensus(), since), S.follows);
      document.getElementById('dryout').innerHTML = '<div class="pb"><b>' + al.length + ' alert' + (al.length === 1 ? '' : 's') + ' would be sent</b> <span class="muted small">(rules from the boxes above, events since ' + esc(since || 'the start of the sample') + ')</span>' +
        '<ul class="small" style="margin:8px 0">' + al.slice(0, 25).map(function (a) { return '<li>[' + esc(a.channel) + '] ' + esc(a.text) + '</li>'; }).join('') + '</ul><button class="btn sm ghost" id="dl_al">Download dry run JSON</button></div>';
      document.getElementById('dl_al').onclick = function () { download('alerts-dryrun.json', JSON.stringify({ note: 'DRY RUN: nothing was sent', rules: rules, alerts: al }, null, 1), 'application/json'); };
    };
  }

  // ---------- digest ----------
  function digest(pane) {
    if (!S.pro) { pane.innerHTML = '<section class="panel">' + lock('The daily digest is part of Watchdog Pro') + '</section>'; return; }
    var d = L.buildDigest({ board: S.board, follows: S.follows, today: S.today, consensus: consensus(), since: lastVisit() });
    pane.innerHTML = '<section class="panel"><div class="bar" style="border-top:0"><b>' + esc(d.subject) + '</b><span style="flex:1"></span><button class="btn sm ghost" id="dg_dl">Download HTML</button></div>' +
      '<p class="muted small" style="margin:0;padding:0 16px 8px">Built from your followed accounts and the graded ledger. Digest email is not switched on yet; download a copy here.</p><iframe title="Digest preview" id="dg" style="width:100%;height:520px;border:0;background:#0b1220" sandbox></iframe></section>';
    document.getElementById('dg').srcdoc = d.html; document.getElementById('dg_dl').onclick = function () { download('watchdog-digest-' + S.today + '.html', d.html, 'text/html'); };
  }

  function start() {
    box.innerHTML = '<p class="muted small">Loading the graded board...</p><div class="skel" style="max-width:300px"></div>';
    HWD.ready.then(load).then(function () {
      render();
      if (window.HWDHub.openFromLink) window.HWDHub.openFromLink();
      if (S.pro && !window.HWD_PREVIEW) ls.set('lastvisit', S.today);   // preview keeps the first visit view so it can be inspected
    }).catch(function () {
      box.innerHTML = '<div class="empty" role="alert">The board could not load. Check your connection and try again.<br><button class="btn sm" id="retry">Try again</button></div>';
      document.getElementById('retry').onclick = start;
    });
  }
  start();
})();
