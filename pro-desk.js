// Watchdog Pro desk: sortable handicapper table, per handicapper analytics with charts, and pending picks.
// Every number shown is read from data/index.json, data/p/<id>.json or the sealed pending feed. Nothing is estimated here.
(function () {
  'use strict';
  var H = window.HWDHub; if (!H) return;
  var S = H.S, esc = H.esc, ls = H.ls;
  var D = { q: '', sport: '', win: 'all', min: 100, fol: false, k: 'units', d: -1, limit: 50, open: null, chart: 'units', pq: '', pl: '', ps: 'start' };
  var charts = [];
  var dim = '<span class="dim">n/a</span>';
  var sgn = function (v, d, suf) { if (v == null) return dim; var n = +v; return '<span class="' + (n > 0 ? 'pos' : n < 0 ? 'neg' : '') + '">' + (n > 0 ? '+' : '') + n.toFixed(d == null ? 2 : d) + (suf || '') + '</span>'; };
  var pct = function (v) { return v == null ? dim : (+v).toFixed(1) + '%'; };
  var odds = function (v) { return v == null ? dim : (v > 0 ? '+' : '') + v; };
  var rec = function (r) { return r.w + '-' + r.l + (r.p ? '-' + r.p : ''); };
  var day = function (iso) { return iso ? new Date(String(iso).length === 10 ? iso + 'T12:00:00Z' : iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : ''; };
  var when = function (iso) { var d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString('en-US', { timeZone: 'America/Los_Angeles', weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' PT'; };
  var streak = function (n) { return !n ? dim : '<span class="' + (n > 0 ? 'pos' : 'neg') + '">' + (n > 0 ? 'W' : 'L') + Math.abs(n) + '</span>'; };
  var nameOf = function (c) { return c.name || '#' + c.id.slice(0, 6).toUpperCase(); };

  function spark(a) {
    if (!a || a.length < 2) return '';
    var mn = Math.min.apply(null, a.concat(0)), mx = Math.max.apply(null, a.concat(0)), r = mx - mn || 1;
    var pts = a.map(function (v, i) { return (i * 80 / (a.length - 1)).toFixed(1) + ',' + (2 + (mx - v) * 22 / r).toFixed(1); }).join(' ');
    return '<svg class="spk" viewBox="0 0 80 26" width="80" height="26" aria-hidden="true"><polyline points="' + pts + '" fill="none" stroke="var(--' + (a[a.length - 1] >= 0 ? 'win' : 'loss') + ')" stroke-width="1.6"/></svg>';
  }

  // one row of the table for the chosen sport or window. null = nothing graded there.
  function slice(c) {
    if (D.sport) { var b = c.bs && c.bs[D.sport]; if (!b) return null; var m = /^(\d+)-(\d+)(?:-(\d+))?/.exec(b[4] || ''); return { picks: b[0], units: b[1], roi: b[2], win: b[3], w: m ? +m[1] : 0, l: m ? +m[2] : 0, p: m && m[3] ? +m[3] : 0 }; }
    if (D.win === 'all') return { picks: c.picks, units: c.units, roi: c.roi, win: c.win_pct, w: c.w, l: c.l, p: c.p };
    var r = c[D.win]; return r && r.picks ? { picks: r.picks, units: r.net, roi: r.roi, win: r.win_pct, w: r.w, l: r.l, p: r.p } : null;
  }
  function rows() {
    var q = D.q.toLowerCase();
    var out = S.index.cappers.filter(function (c) { return c.profile && !c.basic && c.picks >= D.min && (!q || nameOf(c).toLowerCase().indexOf(q) >= 0) && (!D.fol || S.follows.indexOf(c.id) >= 0); })
      .map(function (c) { return { c: c, s: slice(c) }; }).filter(function (x) { return x.s; });
    var val = function (x) { return D.k === 'name' ? nameOf(x.c).toLowerCase() : D.k === 'streak' ? x.c.streak : D.k === 'last' ? x.c.last_pick : D.k === 'rec' ? x.s.picks : x.s[D.k]; };
    return out.sort(function (a, b) { var x = val(a), y = val(b); if (x == null) return 1; if (y == null) return -1; return (x > y ? 1 : x < y ? -1 : 0) * D.d; });
  }

  function seg(attr, list, cur) { return '<div class="seg" role="group">' + list.map(function (o) { return '<button type="button" ' + attr + '="' + o[0] + '" aria-pressed="' + (String(cur) === String(o[0])) + '">' + o[1] + '</button>'; }).join('') + '</div>'; }

  function desk(pane) {
    var sports = {}; S.index.cappers.forEach(function (c) { Object.keys(c.bs || {}).forEach(function (k) { sports[k] = 1; }); });
    var all = rows(), list = all.slice(0, S.pro ? D.limit : 10);
    var cols = [['name', 'Handicapper', 'l'], ['rec', 'Record'], ['win', 'Win %'], ['units', 'Units'], ['roi', 'ROI'], ['streak', 'Streak'], [null, 'Trend'], ['last', 'Last pick']];
    var h = '<section class="panel desk">';
    if (S.pro) h += '<div class="dtools"><input type="search" id="d_q" class="hubin" placeholder="Search handicapper" aria-label="Search handicapper" value="' + esc(D.q) + '">' +
      '<select id="d_sport" class="hubin" aria-label="Sport"><option value="">All sports</option>' + Object.keys(sports).sort().map(function (s) { return '<option' + (D.sport === s ? ' selected' : '') + '>' + esc(s) + '</option>'; }).join('') + '</select>' +
      (D.sport ? '' : seg('data-win', [['all', 'All time'], ['r30', '30 days'], ['r7', '7 days']], D.win)) +
      seg('data-min', [[20, '20+ picks'], [100, '100+'], [250, '250+']], D.min) +
      '<select id="d_ms" class="hubin msort" aria-label="Sort by">' + [['units', 'Most units'], ['roi', 'Best ROI'], ['win', 'Best win rate'], ['rec', 'Most picks'], ['streak', 'Best streak'], ['last', 'Latest pick']].map(function (o) { return '<option value="' + o[0] + '"' + (D.k === o[0] ? ' selected' : '') + '>Sort: ' + o[1] + '</option>'; }).join('') + '</select>' +
      '<button type="button" class="btn sm ghost" id="d_fol" aria-pressed="' + D.fol + '">' + (D.fol ? '★' : '☆') + ' Followed</button><span class="grow"></span><button type="button" class="btn sm ghost" id="d_csv">Export CSV</button></div>';
    h += '<div class="dcount">' + (S.pro ? all.length + ' handicappers match' : 'Top 10 of ' + all.length + ' by units, free') + '. Tap a name for charts and splits.</div>';
    h += '<div class="tw"><table class="mini dt"><thead><tr>' + (S.pro ? '<th aria-label="Follow"></th>' : '') + cols.map(function (c) { return '<th class="' + (c[2] || '') + '"' + (c[0] && S.pro ? ' data-sort="' + c[0] + '"' : '') + (c[0] === D.k ? ' aria-sort="' + (D.d > 0 ? 'ascending' : 'descending') + '"' : '') + '>' + c[1] + '</th>'; }).join('') + '</tr></thead><tbody>' +
      list.map(function (x) {
        var c = x.c, s = x.s, f = S.follows.indexOf(c.id) >= 0;
        return '<tr data-open="' + c.id + '">' + (S.pro ? '<td class="c-star"><button type="button" class="star" data-star="' + c.id + '" aria-label="' + (f ? 'Unfollow ' : 'Follow ') + esc(nameOf(c)) + '">' + (f ? '★' : '☆') + '</button></td>' : '') +
          '<td class="l c-name"><button type="button" class="who">' + esc(nameOf(c)) + '</button><span class="src">' + esc(c.src || '') + '</span></td>' +
          '<td class="c-rec" data-l="Record">' + rec(s) + '</td><td data-l="Win %">' + pct(s.win) + '</td><td class="c-u" data-l="Units">' + sgn(s.units, 2, 'u') + '</td><td data-l="ROI">' + sgn(s.roi, 1, '%') + '</td><td data-l="Streak">' + streak(c.streak) + '</td><td class="c-spk">' + spark(c.spark) + '</td><td data-l="Last pick">' + day(c.last_pick) + '</td></tr>';
      }).join('') + (list.length ? '' : '<tr><td class="l" colspan="9">No handicapper matches those filters.</td></tr>') + '</tbody></table></div>';
    if (S.pro && all.length > D.limit) h += '<div class="bar"><button type="button" class="btn sm ghost" id="d_more">Show 50 more (' + (all.length - D.limit) + ' hidden)</button></div>';
    if (!S.pro) h += '<div class="bar"><span class="muted small">Filters, sorting, follows, alerts and exports are Watchdog Pro.</span><a class="btn sm pro" href="pricing.html">See Watchdog Pro</a></div>';
    pane.innerHTML = h + '</section>';

    var redraw = function () { desk(pane); };
    var on = function (id, ev, fn) { var e = pane.querySelector('#' + id); if (e) e['on' + ev] = fn; };
    on('d_q', 'input', function (e) { D.q = e.target.value; D.limit = 50; redraw(); var n = pane.querySelector('#d_q'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); });
    on('d_sport', 'change', function (e) { D.sport = e.target.value; redraw(); });
    on('d_ms', 'change', function (e) { D.k = e.target.value; D.d = -1; redraw(); });
    on('d_fol', 'click', function () { D.fol = !D.fol; redraw(); });
    on('d_more', 'click', function () { D.limit += 50; redraw(); });
    on('d_csv', 'click', function () {
      var cl = [['name', 'Handicapper'], ['src', 'Platform'], ['record', 'Record'], ['win', 'Win %'], ['units', 'Units'], ['roi', 'ROI %'], ['picks', 'Graded picks'], ['last', 'Last pick']];
      var data = rows().map(function (x) { return { name: nameOf(x.c), src: x.c.src, record: rec(x.s), win: x.s.win, units: x.s.units, roi: x.s.roi, picks: x.s.picks, last: x.c.last_pick }; });
      var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([H.L.toCSV(cl, data)], { type: 'text/csv' })); a.download = 'watchdog-handicappers.csv'; document.body.appendChild(a); a.click(); a.remove();
    });
    pane.querySelectorAll('[data-win]').forEach(function (b) { b.onclick = function () { D.win = b.getAttribute('data-win'); redraw(); }; });
    pane.querySelectorAll('[data-min]').forEach(function (b) { b.onclick = function () { D.min = +b.getAttribute('data-min'); D.limit = 50; redraw(); }; });
    pane.querySelectorAll('[data-sort]').forEach(function (th) { th.tabIndex = 0; th.onclick = function () { var k = th.getAttribute('data-sort'); D.d = D.k === k ? -D.d : k === 'name' ? 1 : -1; D.k = k; redraw(); }; });
    pane.querySelectorAll('[data-star]').forEach(function (b) { b.onclick = function (e) { e.stopPropagation(); H.toggleFollow(b.getAttribute('data-star')); redraw(); }; });
    pane.querySelectorAll('[data-open]').forEach(function (tr) { tr.onclick = function () { open(tr.getAttribute('data-open')); }; });
  }

  // ---------- analytics sheet ----------
  function chart(pts, dates, suf, label) {
    pts = pts || []; var k0 = 0; while (k0 < pts.length && pts[k0] == null) k0++; pts = pts.slice(k0); dates = (dates || []).slice(k0);
    if (pts.length < 2) return '<div class="empty small">Not enough graded picks to chart yet.</div>';
    var base = suf === '%win' ? 50 : 0, unit = suf === '%win' ? '%' : suf;
    var W = 900, Hh = 240, L = 48, R = 10, T = 12, B = 26;
    var mn = Math.min.apply(null, pts.concat(base)), mx = Math.max.apply(null, pts.concat(base)), pad = Math.max(1, (mx - mn) * 0.08); mn -= pad; mx += pad;
    var x = function (k) { return L + k * (W - L - R) / (pts.length - 1); }, y = function (v) { return T + (mx - v) * (Hh - T - B) / (mx - mn); };
    var ticks = [mx - pad, (mx + mn) / 2, mn + pad].map(Math.round).filter(function (v, k, a) { return a.indexOf(v) === k; });
    var d = pts.map(function (v, k) { return (k ? 'L' : 'M') + x(k).toFixed(1) + ' ' + y(v).toFixed(1); }).join('');
    var col = 'var(--' + (pts[pts.length - 1] >= base ? 'win' : 'loss') + ')';
    var i = charts.push({ pts: pts, dates: dates, unit: unit, signed: suf !== '%win' }) - 1;
    return '<div class="chart" data-c="' + i + '"><svg viewBox="0 0 ' + W + ' ' + Hh + '" preserveAspectRatio="none" role="img" aria-label="' + esc(label) + ', now ' + (+pts[pts.length - 1]).toFixed(1) + unit + '">' +
      ticks.map(function (v) { return '<line class="gl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(v) + '" y2="' + y(v) + '" vector-effect="non-scaling-stroke"/>'; }).join('') +
      '<line class="zl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(base) + '" y2="' + y(base) + '" vector-effect="non-scaling-stroke"/>' +
      '<path d="' + d + '" fill="none" stroke="' + col + '" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>' +
      '<line class="hx" x1="0" x2="0" y1="' + T + '" y2="' + (Hh - B) + '" stroke="var(--dim)" vector-effect="non-scaling-stroke" opacity="0"/></svg>' +
      ticks.map(function (v) { return '<span class="yl" style="top:' + (y(v) / Hh * 100).toFixed(2) + '%">' + (v > 0 && suf !== '%win' ? '+' : '') + v + unit + '</span>'; }).join('') +
      '<div class="xl"><span>' + day(dates[0]) + '</span><span>' + day(dates[dates.length - 1]) + '</span></div><div class="tip" hidden></div></div>';
  }
  function hook(root) {
    root.querySelectorAll('.chart[data-c]').forEach(function (c) {
      var m = charts[+c.getAttribute('data-c')], svg = c.querySelector('svg'), tip = c.querySelector('.tip'), hx = c.querySelector('.hx');
      var show = function (cx) {
        var b = svg.getBoundingClientRect(), n = m.pts.length;
        var k = Math.max(0, Math.min(n - 1, Math.round(((cx - b.left) / b.width * 900 - 48) / 842 * (n - 1)))), sx = 48 + k * 842 / (n - 1);
        hx.setAttribute('x1', sx); hx.setAttribute('x2', sx); hx.setAttribute('opacity', '.6');
        tip.hidden = false; tip.style.left = Math.max(46, Math.min(b.width - 46, sx / 900 * b.width)) + 'px'; tip.style.top = '40px';
        tip.innerHTML = (m.signed ? sgn(m.pts[k], 1, m.unit) : (+m.pts[k]).toFixed(1) + m.unit) + (m.dates[k] ? '<br><span class="dim small">' + day(m.dates[k]) + '</span>' : '');
      };
      c.onmousemove = function (e) { show(e.clientX); };
      c.ontouchmove = function (e) { if (e.touches[0]) show(e.touches[0].clientX); };
      c.onmouseleave = function () { tip.hidden = true; hx.setAttribute('opacity', '0'); };
    });
  }
  // split card: units bar plus record, ROI and sample for each row; under 10 picks is dimmed
  function split(title, list) {
    list = (list || []).filter(function (r) { return r && r.picks; });
    if (!list.length) return '';
    var peak = Math.max.apply(null, list.map(function (r) { return Math.abs(r.net); }).concat(0.01));
    return '<div class="panel dsplit"><div class="ph"><h3>' + title + '</h3></div><div class="pb"><div class="hbars" role="list">' + list.map(function (r) {
      var w = Math.max(1, Math.round(50 * Math.abs(r.net) / peak)), up = r.net >= 0;
      return '<div class="hbr' + (r.picks < 10 ? ' hsm' : '') + '" role="listitem"><span class="hbk">' + esc(String(r.key).replace('|', ' · ')) + '<span class="dim small">' + rec(r) + ', ROI ' + (r.roi == null ? 'n/a' : (r.roi > 0 ? '+' : '') + (+r.roi).toFixed(1) + '%') + '</span></span>' +
        '<span class="hbt" aria-hidden="true"><i class="' + (up ? 'up' : 'dn') + '" style="' + (up ? 'left' : 'right') + ':50%;width:' + w + '%"></i></span><b class="num">' + sgn(r.net, 1, 'u') + '</b></div>';
    }).join('') + '</div></div></div>';
  }
  function body(p, c) {
    charts = [];
    var o = p.overview || {}, adv = p.advanced || {}, st = (o.streaks || p.streaks || {});
    var k = [['Record', rec(c)], ['Units', sgn(c.units, 2, 'u')], ['ROI', sgn(c.roi, 1, '%')], ['Win %', pct(c.win_pct)], ['Avg odds', odds(o.avg_odds)], ['Max drawdown', sgn(adv.max_drawdown, 1, 'u')], ['Best win streak', st.longest_win == null ? dim : 'W' + st.longest_win], ['Current', streak(c.streak)]];
    var h = '<div class="kgrid">' + k.map(function (x) { return '<div><span>' + x[0] + '</span><b>' + x[1] + '</b></div>'; }).join('') + '</div>';
    var edge = [];
    var named = Object.keys(p.sport_detail || {}).map(function (n) { return Object.assign({ key: n }, p.sport_detail[n].overall); });
    // same rows as the split tables below, so the cards and the tables never disagree
    [[p.sports && p.sports.length ? p.sports : named, 'sport'], [p.markets, 'bet type']].forEach(function (x) {
      var ok = (x[0] || []).filter(function (r) { return r.picks >= 20 && r.roi != null; }).sort(function (a, b) { return b.roi - a.roi; });
      if (ok.length < 2) return;
      [[ok[0], 'Strongest '], [ok[ok.length - 1], 'Weakest ']].forEach(function (y) { var r = y[0]; edge.push('<div><span>' + y[1] + x[1] + ' (20+ picks)</span><b>' + esc(r.key) + '</b><span>' + rec(r) + ' · ' + sgn(r.net, 1, 'u') + ' · ROI ' + sgn(r.roi, 1, '%') + '</span></div>'); });
    });
    if (edge.length) h += '<div class="kgrid edges">' + edge.join('') + '</div>';
    var w = p.windows || {};
    h += '<div class="panel"><div class="ph"><h3>Recent form</h3></div><div class="tw"><table class="mini"><thead><tr><th class="l">Window</th><th>Record</th><th>Units</th><th>ROI</th></tr></thead><tbody>' +
      [['r7', 'Last 7 days'], ['r30', 'Last 30 days'], ['r90', 'Last 90 days']].filter(function (x) { return w[x[0]] && w[x[0]].picks; }).map(function (x) { var r = w[x[0]]; return '<tr><td class="l">' + x[1] + '</td><td>' + rec(r) + '</td><td>' + sgn(r.net, 2, 'u') + '</td><td>' + sgn(r.roi, 1, '%') + '</td></tr>'; }).join('') +
      '</tbody></table></div><div class="pb"><div class="dots" aria-label="Last ' + (p.last_results || []).length + ' results">' + (p.last_results || []).map(function (r) { return '<span class="d ' + (r === 'W' ? 'w' : r === 'L' ? 'l' : 'p') + '">' + r + '</span>'; }).join('') + '</div></div></div>';
    var ch = D.chart === 'roi' ? chart(p.roi_curve, p.curve_dates, '%', 'Lifetime ROI') : D.chart === 'win' ? chart(p.rolling_win, p.curve_dates, '%win', 'Rolling win rate') : chart(p.curve, p.curve_dates, 'u', 'Cumulative units');
    h += '<div class="panel"><div class="ph"><h3>Performance</h3>' + seg('data-chart', [['units', 'Units'], ['roi', 'ROI'], ['win', 'Win rate']], D.chart) + '</div><div class="pb">' + ch + (D.chart === 'win' ? '<p class="muted small">Win rate over the previous ' + (p.rolling_n || 50) + ' picks. The dashed line is 50%.</p>' : '') + '</div></div>';
    var order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    h += '<div class="splits">' + split('By sport', p.sports && p.sports.length ? p.sports : named) + split('By bet type', p.markets) + split('Sport and bet type', (p.market_detail || []).slice().sort(function (a, b) { return b.picks - a.picks; }).slice(0, 8)) + split('After the previous result', p.after) + split('Favorite or underdog', p.fav_dog) + split('Over or under', p.over_under) +
      split('Home or away', p.home_away) + split('By price', p.odds_buckets) + split('By day', (p.weekday || []).slice().sort(function (a, b) { return order.indexOf(a.key) - order.indexOf(b.key); })) +
      split('By month', (p.month || []).slice().sort(function (a, b) { return a.key < b.key ? -1 : 1; })) +
      split('Teams backed most', (p.teams_backing || []).slice().sort(function (a, b) { return b.picks - a.picks; }).slice(0, 8)) + split('Teams faded most', (p.teams_fading || []).slice().sort(function (a, b) { return b.picks - a.picks; }).slice(0, 8)) + '</div>';
    var led = (p.ledger || []).slice(0, 10);
    if (led.length) h += '<div class="panel"><div class="ph"><h3>Latest graded picks</h3></div><div class="tw"><table class="mini"><thead><tr><th class="l">Date</th><th class="l">Pick</th><th>Odds</th><th>Result</th><th>Units</th></tr></thead><tbody>' +
      led.map(function (r) { return '<tr><td class="l">' + day(r.d) + '</td><td class="l wrapok">' + esc(r.pk) + '<span class="dim small"> ' + esc(r.sp + ' · ' + r.m) + '</span></td><td>' + odds(r.o) + '</td><td><b class="' + (r.r === 'W' ? 'pos' : r.r === 'L' ? 'neg' : '') + '">' + esc(r.r) + '</b></td><td>' + sgn(r.pl, 2, 'u') + '</td></tr>'; }).join('') + '</tbody></table></div></div>';
    return h;
  }
  var lastFocus = null;
  function link(id) { if (history.replaceState) history.replaceState(null, '', location.pathname + location.search + (id ? '#c=' + id : '')); }
  function close() { if (D.open) link(null); var s = document.getElementById('sheet'); if (s) s.remove(); D.open = null; document.body.style.overflow = ''; if (lastFocus && lastFocus.isConnected) lastFocus.focus(); }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && D.open) close(); });
  function open(id) {
    var c = S.index.cappers.filter(function (x) { return x.id === id; })[0]; if (!c) return;
    close(); link(id); D.open = id; lastFocus = document.activeElement; document.body.style.overflow = 'hidden';
    var el = document.createElement('div'); el.id = 'sheet';
    el.innerHTML = '<div class="shade"></div><aside role="dialog" aria-modal="true" aria-label="' + esc(nameOf(c)) + ' analytics"><header><div><h2>' + esc(nameOf(c)) + '</h2><p class="muted small">' + esc(c.src || '') + ' · ' + c.picks + ' graded picks since ' + day(c.first_pick) + '</p></div>' +
      '<a class="btn sm ghost" href="handicappers/' + (c.u ? c.u + '/' : id + '.html') + '">Full profile</a><button type="button" class="x" aria-label="Close">×</button></header><div class="sbody"><div class="skel"></div></div></aside>';
    document.body.appendChild(el);
    el.querySelector('.shade').onclick = close; el.querySelector('.x').onclick = close; el.querySelector('.x').focus();
    var sb = el.querySelector('.sbody');
    var get = fetch('data/p/' + id + '.json', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
    get.then(function (p) { return S.pro && window.HWD && HWD.capper ? HWD.capper(id).then(function (d) { return Object.assign(p, d.deep || {}, { ledger: d.ledger || p.ledger }); }).catch(function () { return p; }) : p; })
      .then(function (p) {
        if (D.open !== id) return;
        var paint = function () { sb.innerHTML = body(p, c); hook(sb); sb.querySelectorAll('[data-chart]').forEach(function (b) { b.onclick = function () { D.chart = b.getAttribute('data-chart'); var top = sb.scrollTop; paint(); sb.scrollTop = top; }; }); };
        paint();
      }).catch(function () { sb.innerHTML = '<div class="empty">This record could not load. Close and try again.</div>'; });
  }

  // ---------- pending picks (Pro only, only when the build publishes a pending feed) ----------
  function pending(pane) {
    if (!S.pro) { pane.innerHTML = '<section class="panel"><div class="pb center"><span class="lock">Watchdog Pro</span><h2>Open picks are for Pro members</h2><p class="muted small">Graded records stay free for everyone.</p><a class="btn pro" href="pricing.html">See Watchdog Pro</a></div></section>'; return; }
    pane.innerHTML = '<div class="empty">Loading open picks...</div>';
    HWD.pending().then(function (feed) {
      if (S.tab !== 'pending') return;
      var now = Date.now(), open_ = (feed.picks || []).filter(function (p) { return Date.parse(p.start) > now; });
      var leagues = {}; open_.forEach(function (p) { leagues[p.league] = (leagues[p.league] || 0) + 1; });
      var list = open_.filter(function (p) { return (!D.pl || p.league === D.pl) && (!D.pq || (String(p.name) + ' ' + p.matchup + ' ' + p.selection).toLowerCase().indexOf(D.pq.toLowerCase()) >= 0); });
      list.sort(function (a, b) { return D.ps === 'start' ? Date.parse(a.start) - Date.parse(b.start) : (b[D.ps] == null ? -1e9 : b[D.ps]) - (a[D.ps] == null ? -1e9 : a[D.ps]); });
      var h = '<section class="panel desk"><div class="dtools"><input type="search" id="p_q" class="hubin" placeholder="Team or handicapper" aria-label="Search open picks" value="' + esc(D.pq) + '">' +
        seg('data-pl', [['', 'All ' + open_.length]].concat(Object.keys(leagues).sort().map(function (l) { return [l, l + ' ' + leagues[l]]; })), D.pl) + '<span class="grow"></span>' +
        seg('data-ps', [['start', 'Starting soon'], ['cu', 'Best units'], ['croi', 'Best ROI']], D.ps) + '</div>' +
        '<div class="dcount">' + list.length + ' open picks from games that have not started. Updated ' + when(feed.baked_at || feed.built_at) + '. Check the price at your book.</div></section>' +
        '<div class="pgridx">' + list.slice(0, 120).map(function (p) {
          return '<article class="pk"><div class="pkh"><span class="lg">' + esc(p.league) + '</span><span>' + when(p.start) + '</span></div>' +
            '<p class="sel">' + esc(p.selection) + (p.line != null && !/\d/.test(p.selection) ? ' ' + (p.line > 0 && !/total/i.test(p.bet_type) ? '+' : '') + p.line : '') + ' <em>' + (p.odds == null ? '' : (p.odds > 0 ? '+' : '') + p.odds) + '</em></p>' +
            '<p class="mu">' + esc(p.matchup) + ' · ' + esc(p.bet_type) + '</p>' +
            '<button type="button" class="pkw" data-open="' + p.id + '"><b>' + esc(p.name || '#' + String(p.id).slice(0, 6).toUpperCase()) + '</b><span>' + p.cw + '-' + p.cl + (p.cp ? '-' + p.cp : '') + ' · ' + sgn(p.cu, 1, 'u') + ' · ROI ' + sgn(p.croi, 1, '%') + '</span></button></article>';
        }).join('') + '</div>' + (list.length ? '' : '<div class="empty">No open picks match right now.</div>');
      pane.innerHTML = h;
      var again = function () { pending(pane); };
      var q = pane.querySelector('#p_q'); q.onchange = function () { D.pq = q.value; again(); };
      pane.querySelectorAll('[data-pl]').forEach(function (b) { b.onclick = function () { D.pl = b.getAttribute('data-pl'); again(); }; });
      pane.querySelectorAll('[data-ps]').forEach(function (b) { b.onclick = function () { D.ps = b.getAttribute('data-ps'); again(); }; });
      pane.querySelectorAll('[data-open]').forEach(function (b) { b.onclick = function () { open(b.getAttribute('data-open')); }; });
    }).catch(function () { pane.innerHTML = '<div class="empty">Open picks could not load. Refresh to try again.</div>'; });
  }

  // a link such as pro-board.html#c=<id> opens that record once the board has loaded
  H.openFromLink = function () { var m = /^#c=([0-9a-f]{10})$/.exec(location.hash); if (m && !D.open) open(m[1]); };
  H.desk = desk; H.pending = pending;
})();
