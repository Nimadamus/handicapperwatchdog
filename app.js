(function () {
  'use strict';
  var page = document.body.getAttribute('data-page');
  var DOWN = '<tr class="downrow"><td colspan="4">Below this line: down money</td><td class="hm" colspan="6"></td></tr>';
  // Paint a long table without freezing the page: the first screen now, the rest in one pass (a table re-measures
  // every row on each insert, so one insert is the cheapest) when the reader scrolls near the end of what is drawn,
  // or a few seconds later while the browser is idle. Every row still ends up in the page.
  function paint(tb, rows, empty) {
    var id = tb._p = (tb._p || 0) + 1, FIRST = 30;
    if (tb._io) { tb._io.disconnect(); tb._io = null; }
    tb.innerHTML = rows.length ? rows.slice(0, FIRST).join('') : empty;
    if (rows.length <= FIRST) return;
    // Rows past the cap are hidden by CSS on this page (home board): do not build rows nobody can see.
    if (tb.getClientRects().length && !tb.lastElementChild.getClientRects().length) return;
    function rest() {
      if (tb._io) { tb._io.disconnect(); tb._io = null; }
      if (tb._p !== id) return;
      tb._p++;
      tb.insertAdjacentHTML('beforeend', rows.slice(FIRST).join(''));
    }
    if ('IntersectionObserver' in window) {
      tb._io = new IntersectionObserver(function (en) { if (en.some(function (e) { return e.isIntersecting; })) rest(); }, { rootMargin: '500px' });
      tb._io.observe(tb.lastElementChild);
    }
    setTimeout(function () { if (tb._p === id) (window.requestIdleCallback || setTimeout)(rest, { timeout: 2000 }); }, 6000);
  }
  var PRO = './#pro';
  var $ = function (id) { return document.getElementById(id); };
  var fmt = function (n) { return n == null ? 'n/a' : Number(n).toLocaleString('en-US'); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var sgn = function (v, d, suf) { if (v == null) return '<span class="dim">n/a</span>'; var n = +v; return '<span class="' + (n > 0 ? 'pos' : n < 0 ? 'neg' : '') + '">' + (n > 0 ? '+' : '') + n.toFixed(d) + (suf || '') + '</span>'; };
  var pct = function (v) { return v == null ? '<span class="dim">n/a</span>' : (+v).toFixed(1) + '%'; };
  var strk = function (s) { return s > 0 ? '<span class="st pos">W' + s + '</span>' : s < 0 ? '<span class="st neg">L' + (-s) + '</span>' : '<span class="dim">0</span>'; };
  var code = function (id) { return id.slice(0, 6).toUpperCase(); };
  var who = function (r) { return r.name || '#' + code(r.id); };  // public name, or the Watchdog ID while the name is not on file
  var bare = function (s) { return String(s || '').toLowerCase().replace(/^@|^u\//, ''); };
  var ini = function (r) { var w = bare(r.name).replace(/[^a-z0-9]/g, ''); return (w.slice(0, 2) || code(r.id).slice(0, 2)).toUpperCase(); };
  var TIER = { established: ['est', 'Established'], developing: ['dev', 'Developing'], small: ['sm', 'Small sample'] };
  var DAY = 864e5;

  function spark(pts, W, H) {
    if (!pts || pts.length < 2) return '<span class="dim small">building</span>';
    W = W || 84; H = H || 24; var mn = Math.min.apply(null, pts.concat(0)), mx = Math.max.apply(null, pts.concat(0)), sp = (mx - mn) || 1;
    var d = pts.map(function (v, i) { return (i ? 'L' : 'M') + (i * W / (pts.length - 1)).toFixed(1) + ' ' + (2 + (mx - v) * (H - 4) / sp).toFixed(1); }).join('');
    var c = pts[pts.length - 1] >= 0 ? 'var(--win)' : 'var(--loss)', z = (2 + mx * (H - 4) / sp).toFixed(1);
    return '<svg class="spark" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true"><line x1="0" x2="' + W + '" y1="' + z + '" y2="' + z + '" stroke="var(--line2)" stroke-dasharray="2 3"/><path d="' + d + '" fill="none" stroke="' + c + '" stroke-width="1.6"/></svg>';
  }

  function area(pts, label) {
    if (!pts || pts.length < 2) return '';
    var W = 420, H = 150, mn = Math.min.apply(null, pts.concat(0)), mx = Math.max.apply(null, pts.concat(0)), sp = (mx - mn) || 1;
    var y = function (v) { return 6 + (mx - v) * (H - 12) / sp; }, x = function (i) { return i * W / (pts.length - 1); };
    var d = pts.map(function (v, i) { return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1); }).join('');
    var c = pts[pts.length - 1] >= 0 ? 'var(--win)' : 'var(--loss)';
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="' + esc(label) + ', now ' + (+pts[pts.length - 1]).toFixed(1) + '">' +
      '<line x1="0" x2="' + W + '" y1="' + y(0) + '" y2="' + y(0) + '" stroke="var(--line2)" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>' +
      '<path d="' + d + '" fill="none" stroke="' + c + '" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>';
  }

  // buyer tools: every figure computed from the published index, nothing typed in
  function buyerTools(all, est, M) {
    var act = M.nets || [];
    var med = function (a) { var s = a.slice().sort(function (x, y) { return x - y; }); return s.length ? s[Math.floor(s.length / 2)] : null; };
    var nets = act, mid = med(nets), price = 100, unit = 50, out = $('calcOut');
    function calc() {
      if (!out || !act.length) return;
      var need = price / unit, n = nets.filter(function (v) { return v >= need; }).length, p = Math.round(100 * n / act.length);
      out.innerHTML = '<div class="cneed"><b>+' + need.toFixed(1) + ' units</b><span>needed in a month to cover $' + price + ' at $' + unit + ' a pick</span></div>' +
        '<div class="cbig">' + fmt(n) + ' <small>of ' + fmt(act.length) + '</small></div><p class="cdesc">active accounts made that much in the last 30 days.</p>' +
        '<div class="cbar" role="img" aria-label="' + p + ' percent of active accounts"><i style="width:' + p + '%"></i></div>' +
        '<p class="cnote">The median active account finished at ' + (mid > 0 ? '+' : '') + mid.toFixed(2) + ' units. Active means 20 or more graded picks in 30 days. Knowing which accounts will do it next month is the hard part.</p>' +
        '<a class="herolink" href="cappers.html?t=r30&amp;min=20">See last 30 days <span aria-hidden="true">&rarr;</span></a>';
    }
    document.querySelectorAll('.pchip').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.hasAttribute('data-price') ? 'price' : 'unit';
        if (k === 'price') price = +b.getAttribute('data-price'); else unit = +b.getAttribute('data-unit');
        document.querySelectorAll('.pchip[data-' + k + ']').forEach(function (c) { c.classList.toggle('on', c === b); c.setAttribute('aria-pressed', c === b ? 'true' : 'false'); });
        calc();
      });
    });
    calc();
    var hv = M.halves || [], hot = hv.filter(function (x) { return x[0] > 0; }), kept = hot.filter(function (x) { return x[1] > 0; }).length;
    var f = function (v) { return (v > 0 ? '+' : '') + v.toFixed(1) + '%'; }, upE = est.filter(function (r) { return r.units > 0; }).length;
    var card = function (q, big, line, href, cta) { return '<article><p class="cq">' + q + '</p><div class="cs">' + big + '</div><p>' + line + '</p><a href="' + href + '">' + cta + '</a></article>'; };
    set2('claims', (hot.length ? card('&ldquo;On a heater right now.&rdquo;', Math.round(100 * kept / hot.length) + '%', 'of established accounts that were up in their first half stayed up in their second. Median ROI went from ' + f(med(hot.map(function (x) { return x[0]; }))) + ' to ' + f(med(hot.map(function (x) { return x[1]; }))) + '.', 'research/do-hot-handicappers-stay-hot.html', 'Do hot handicappers stay hot?') : '') +
      card('&ldquo;Proven long term winner.&rdquo;', fmt(upE) + ' of ' + fmt(est.length), 'accounts with 100 or more graded picks are up money. Being up so far does not mean being up next week.', 'the-board.html', 'See the full board') +
      (act.length ? card('&ldquo;We crush it every month.&rdquo;', (mid > 0 ? '+' : '') + mid.toFixed(2) + 'u', 'was the median result for active accounts in the last 30 days, across ' + fmt(act.length) + ' accounts.', 'cappers.html?t=r30&amp;min=20', 'See last 30 days') : ''));
    function set2(id, html) { var el = $(id); if (el) el.innerHTML = html; }
  }

  // sample profile: one real account's published file, rendered tab by tab
  function pt(value) {
    if (!value || !Number.isFinite(Date.parse(value))) return 'unavailable';
    return new Date(value).toLocaleString('en-US', {timeZone:'America/Los_Angeles',year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}) + ' PT';
  }
  function trackerSummary(L) {
    var age = Date.now() - Date.parse(L.generated_at);
    return (age > 3600000 ? 'Tracker snapshot over an hour old · ' : 'Tracker snapshot ') + pt(L.generated_at) + '. ' + fmt(L.accounts_discovered) + ' discovered, ' +
      fmt(L.accounts_monitored) + ' monitored, ' +
      (Number.isInteger(L.accounts_with_verified_pick) ? fmt(L.accounts_with_verified_pick) + ' accounts with a verified pick, ' : '') +
      (Number.isInteger(L.with_record) ? fmt(L.with_record) + ' with a graded record. ' : '') +
      'Last capture ' + pt(L.last_capture_at) + '. Last grade ' + pt(L.last_graded_at) + '.';
  }
  function boardSummary(M) {
    return 'Published board built ' + pt(M.built_at) + ' · ' + fmt(M.graded_picks) + ' grades across ' + fmt(M.tracked) +
      ' records · ' + fmt(M.monitored) + ' listed accounts including those without grades. Snapshot times can differ.';
  }

  function sampleProfile(r) {
    var box = $('sdash');
    if (!box || !r) return;
    if ('IntersectionObserver' in window && !sampleProfile.go) {
      var io = new IntersectionObserver(function (en) { if (en.some(function (e) { return e.isIntersecting; })) { io.disconnect(); sampleProfile.go = 1; sampleProfile(r); } }, { rootMargin: '700px' });
      io.observe(box); if ($('pro')) io.observe($('pro')); return;
    }
    fetch('data/sample.json', {cache:'no-cache'}).then(function (x) { return x.json(); }).then(function (p) {
      if (!p.summary || !/^[a-f0-9]{10}$/.test(p.summary.id) || !p.examples || p.examples.length !== 4) {
        box.textContent = 'No verified example is available for this snapshot.';
        return;
      }
      r = Object.assign({},p.summary,{profile:true});
      var preview = $('proSample'), results = { W: 'Win', L: 'Loss', P: 'Push' };
      if (preview) {
        $('sampleRows').innerHTML = p.examples.map(function (g) {
          return '<tr><td class="l">' + esc(pt(g.game_at)) + '<br>' + esc(g.m) + '</td><td class="l">' +
            esc(g.pk) + '<br>Posted ' + (g.o > 0 ? '+' : '') + esc(g.o) + '</td><td>' + results[g.r] + '<br>' + esc(g.f) + '</td></tr>';
        }).join('');
        $('sampleSource').innerHTML = '<a href="handicappers/' + (r.u ? r.u + '/' : encodeURIComponent(r.id) + '.html') +
          '">' + esc(who(r)) + ' · ' + esc(r.src) + ' · View record</a><br>Last four grades from one established account with posted odds and both outcomes. Chosen because it has the most graded units of the accounts that qualify, so it is not typical. Sample only. Built ' + esc(pt(p.built_at)) + '.';
        preview.hidden = false;
      }
      var o = p.overview || {}, a = p.advanced || {}, st = p.streaks || {}, z = a.z || {}, be = a.break_even || {}, W = p.windows || {}, c = code(r.id);
      var name = function (k) { return esc(String(k).replace('|', ' · ')); };
      var tbl = function (head, rows, n) {
        return '<div class="st"><h4>' + head + '</h4><table><thead><tr><th class="l"></th><th>Picks</th><th>Record</th><th>Win %</th><th>Units</th><th>ROI</th></tr></thead><tbody>' +
          (rows || []).slice(0, n || 8).map(function (x) { return '<tr><td class="l">' + name(x.key) + '</td><td>' + fmt(x.picks) + '</td><td>' + recTxt(x) + '</td><td>' + pct(x.win_pct) + '</td><td>' + sgn(x.net, 2) + '</td><td>' + sgn(x.roi, 1, '%') + '</td></tr>'; }).join('') + '</tbody></table></div>';
      };
      var byPicks = function (l) { return (l || []).slice().sort(function (x, y) { return y.picks - x.picks || y.net - x.net; }); };
      var fact = function (l, v) { return '<div><b>' + v + '</b><span>' + l + '</span></div>'; };
      var pts = p.curve || [], chart = '';
      if (pts.length > 1) {
        var mn = Math.min.apply(null, pts.concat(0)), mx = Math.max.apply(null, pts.concat(0)), sp = (mx - mn) || 1, w = 900, h = 220;
        var y = function (v) { return 8 + (mx - v) * (h - 16) / sp; };
        chart = '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" role="img" aria-label="Cumulative units for #' + c + '"><line x1="0" x2="' + w + '" y1="' + y(0) + '" y2="' + y(0) + '" stroke="var(--line2)" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/><path d="' +
          pts.map(function (v, i) { return (i ? 'L' : 'M') + (i * w / (pts.length - 1)).toFixed(1) + ' ' + y(v).toFixed(1); }).join('') + '" fill="none" stroke="' + (pts[pts.length - 1] >= 0 ? 'var(--win)' : 'var(--loss)') + '" stroke-width="2.2" vector-effect="non-scaling-stroke"/></svg>';
      }
      var wins = ['r7', 'r30', 'r90', 'all'].map(function (k) { return W[k]; }).filter(function (x) { return x && x.picks; });
      var tabs = [
        ['Overview', '<div class="schart">' + chart + '</div>' + tbl('Performance by period', wins)],
        ['Sports', tbl('Record by sport', p.sports) + tbl('Record by season', p.season)],
        ['Bet types', tbl('Market', p.markets) + tbl('Sport and market', p.market_detail, 8)],
        ['Prices and sides', tbl('Favorites and underdogs', p.fav_dog) + tbl('Odds ranges', p.odds_buckets) + tbl('Overs and unders', p.over_under) + tbl('Home and away', p.home_away)],
        ['Teams', tbl('Most backed teams', byPicks(p.teams_backing), 6) + tbl('Most faded teams', byPicks(p.teams_fading), 6)],
        ['Advanced metrics', '<div class="sfacts">' +
          fact('Z score vs break even', z.z == null ? 'n/a' : sgn(z.z, 2)) + fact('Win % needed at their prices', be.needed_pct == null ? 'n/a' : pct(be.needed_pct)) + fact('Win % actually hit', be.actual_pct == null ? 'n/a' : pct(be.actual_pct)) +
          fact('Max drawdown', sgn(a.max_drawdown, 2, 'u')) + fact('Peak units', sgn(a.peak_units, 2, 'u')) + fact('Volatility', a.volatility == null ? 'n/a' : (+a.volatility).toFixed(2)) +
          fact('Longest win streak', fmt(st.longest_win)) + fact('Longest losing streak', fmt(st.longest_loss)) + fact('Picks per week', p.per_week == null ? 'n/a' : (+p.per_week).toFixed(1)) + '</div>' +
          tbl('After a win or a loss', p.after, 6) + tbl('By weekday', p.weekday, 7)],
        ['Pro only', '<div class="slock"><div><span class="lock">Watchdog Pro</span><h4>The picks behind every stat</h4><p>Click any row on a profile, like a sport, a price range or a weekday, to see the exact graded picks behind it.</p></div>' +
          '<div><span class="lock">Watchdog Pro</span><h4>The complete pick log</h4><p>All ' + fmt(o.picks || r.picks) + ' graded picks with game, pick, odds, result, units and time before game. Free profiles show the latest 10.</p><a class="btn pro" href="pricing.html">View Watchdog Pro</a></div></div>']];
      box.innerHTML = '<div class="shead"><div><span class="eyebrow">Sample profile</span><b class="sid">' + esc(who(r)) + '</b></div>' +
        '<div class="skpi">' + fact('Record', recTxt(o)) + fact('Units', sgn(o.net, 2)) + fact('ROI', sgn(o.roi, 1, '%')) + fact('Win rate', pct(o.win_pct)) + fact('Avg odds', o.avg_odds == null ? 'n/a' : (o.avg_odds > 0 ? '+' : '') + o.avg_odds) + '</div></div>' +
        '<div class="stabs" role="tablist" aria-label="Profile sections">' + tabs.map(function (t, i) { return '<button type="button" role="tab" id="st' + i + '" aria-selected="' + (i ? 'false' : 'true') + '" aria-controls="sp">' + t[0] + '</button>'; }).join('') + '</div>' +
        '<div class="spanel" id="sp" role="tabpanel">' + tabs[0][1] + '</div>' +
        '<a class="herolink sgo" href="' + link(r) + '">Open this entire profile <span aria-hidden="true">&rarr;</span></a>';
      box.querySelector('.stabs').addEventListener('click', function (e) {
        var b = e.target.closest('button'); if (!b) return;
        var i = +b.id.slice(2);
        [].forEach.call(this.children, function (x, k) { x.setAttribute('aria-selected', k === i ? 'true' : 'false'); });
        $('sp').innerHTML = tabs[i][1];
      });
    }).catch(function () { box.innerHTML = '<p class="muted">The sample profile did not load. <a href="cappers.html">Open the rankings</a>.</p>'; });
  }

  function capCell(r) {
    var t = TIER[r.tier] || TIER.small;
    return '<div class="cap"><span class="av">' + esc(ini(r)) + '</span><span class="nm"><b class="idc">' +
        (link(r) ? '<a href="' + esc(link(r)) + '">' + esc(who(r)) + '</a>' : esc(who(r))) + '</b>' +
      '<small><span class="badge ' + t[0] + '">' + t[1] + '</span>' + idle(r) + '</small></span></div>';
  }
  // No graded game in 60 days: say so beside the name, so an old record is not read as a current one.
  function idle(r) {
    var d = r.last_pick ? (Date.now() - new Date(String(r.last_pick).slice(0, 10) + 'T12:00:00Z').getTime()) / 864e5 : 0;
    return d > 60 ? ' <span class="badge sm" title="No graded game in the last 60 days">Inactive</span>' : '';
  }

  // metrics for a capper in a view: lifetime, a timeframe (r7/r30) or one sport
  function m(r, time, sport) {
    if (sport) {
      var b = r.bs && r.bs[sport]; if (!b) return null;
      var rec = String(b[4] || '').split('-').map(Number);
      return { picks: b[0], units: b[1], roi: b[2], win_pct: b[3], w: rec[0] || 0, l: rec[1] || 0, p: rec[2] || 0 };
    }
    if (time && time !== 'all') {
      var x = r[time]; if (!x) return null;
      return { picks: x.picks, units: x.net, roi: x.roi, win_pct: x.win_pct, w: x.w, l: x.l, p: x.p };
    }
    return { picks: r.picks, units: r.units, roi: r.roi, win_pct: r.win_pct, w: r.w, l: r.l, p: r.p };
  }
  var recTxt = function (x) { return x.w + '-' + x.l + (x.p ? '-' + x.p : ''); };
  var pacificDay = function (t) { return new Date(t).toLocaleDateString('sv-SE', { timeZone: 'America/Los_Angeles' }); };
  var todayPT = Date.parse(pacificDay(Date.now()));
  var ago = function (d) { if (!d) return 'n/a'; var n = Math.round((todayPT - Date.parse(d)) / DAY); return n <= 0 ? 'Today' : n === 1 ? 'Yesterday' : n + 'd ago'; };
  var link = function (r) { return r.profile ? 'handicappers/' + (r.u ? r.u + '/' : encodeURIComponent(r.id) + '.html') : ''; };

  document.addEventListener('click', function (e) {
    var tr = e.target.closest && e.target.closest('tr.go');
    if (tr && !e.target.closest('a')) location.href = tr.getAttribute('data-href');
  });

  function loadRecords() {
    var controls = document.querySelectorAll('.fbar input, .fbar select, .fbar button, #fbar2 select, #reset, #next, #prev, #boardSport');
    controls.forEach(function (c) { c.disabled = true; });
    fetch('data/' + (page === 'home' ? 'home' : 'index') + '.json?v=' + Math.floor(Date.now() / 6e4), {cache:'no-cache'})
      .then(function (r) { if (!r.ok) throw Error('Records unavailable'); return r.json(); })
      .then(function (d) {
        if (!d.meta || !Array.isArray(d.cappers)) throw Error('Incomplete snapshot');
        controls.forEach(function (c) { c.disabled = false; });
        if (page === 'home') home(d); else if (page === 'rank') rankings(d);
      }, function () {
        var t = $('boardRows') || $('rows');
        if (!t) return;
        t.innerHTML = '<tr><td colspan="10" class="empty" role="status">Records could not load. <button type="button" class="btn ghost sm">Try again</button></td></tr>';
        t.querySelector('button').onclick = function () {
          this.disabled = true;
          this.textContent = 'Loading…';
          loadRecords();
        };
      });
  }
  loadRecords();

  function sportsByDepth(all, min) {
    var c = {};
    all.forEach(function (r) { Object.keys(r.bs || {}).forEach(function (s) { if (r.bs[s][0] >= min) c[s] = (c[s] || 0) + 1; }); });
    return Object.keys(c).sort(function (a, b) { return c[b] - c[a]; });
  }
  function sportSlug(s) { return String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, ''); }
  function sportPages(all) {
    var c = {};
    all.forEach(function (r) { Object.keys(r.bs || {}).forEach(function (s) { if (r.bs[s][0] >= 30) c[s] = (c[s] || 0) + 1; }); });
    return Object.keys(c).filter(function (s) { return c[s] >= 5; }).sort(function (a, b) { return c[b] - c[a]; });
  }

  // ---------------- home ----------------
  function home(d) {
    var M = d.meta, all = d.cappers, L = M.live, built = new Date(M.built_at);
    M.nets = d.nets;
    var set = function (id, html) { var el = $(id); if (el) el.innerHTML = html; };
    // tracker panel: every figure read from the Watchdog stats endpoint at build time
    if (L && L.generated_at && Number.isFinite(Date.parse(L.generated_at))) {
      var kv = [[fmt(L.graded_picks), 'Picks graded', 'Every one checked against a final score. This is what a record is built from.'],
        [fmt(L.accounts_monitored), 'Accounts monitored', 'Public accounts the tracker is reading for picks.'],
        [fmt(L.posts_captured), 'Public posts scanned', 'Posts read to find picks, wins and losses alike.'],
        [fmt(L.accounts_discovered), 'Accounts discovered', 'Accounts found so far. Only those that post picks are monitored.'],
        [fmt(L.picks_captured_today), 'Picks captured today', 'Saved with their post time, in the tracker\'s current day.'],
        [fmt(L.pending_picks), 'Picks waiting on a result', 'Never counted in a record until graded.']];
      set('liveGrid', kv.map(function (k) { return '<div class="kv"><b>' + k[0] + '</b><span>' + k[1] + '</span><small>' + k[2] + '</small></div>'; }).join(''));
      var stamp = $('liveAt');
      if (stamp) stamp.textContent = 'External accounts, counted separately from TMR members and member pick makers. ' +
        trackerSummary(L) + ' ' + boardSummary(M);
      if ($('hwdMonitored') && L.accounts_monitored != null) $('hwdMonitored').textContent = fmt(L.accounts_monitored);
      if ($('hwdWithRecord')) $('hwdWithRecord').textContent = fmt(L.with_record != null ? L.with_record : M.tracked);
      if ($('hwdPostsCaptured') && L.posts_captured != null) $('hwdPostsCaptured').textContent = fmt(L.posts_captured);
      if ($('hwdUpcomingPicks') && L.pending_picks != null) $('hwdUpcomingPicks').textContent = fmt(L.pending_picks);
      if ($('hwdPlatforms') && L.platforms != null) $('hwdPlatforms').textContent = fmt(L.platforms);
      var estAll = all.filter(function (r) { return r.picks >= 100 && r.units != null; });
      var upAll = estAll.filter(function (r) { return r.units > 0; }).length;
      if ($('honestProofHeadline') && estAll.length) {
        var upPct = Math.round(100 * upAll / estAll.length);
        $('honestProofHeadline').textContent = 'Of ' + fmt(estAll.length) + ' established accounts with at least 100 graded picks, only ' + fmt(upAll) + ' (' + upPct + '%) are currently profitable.';
        if ($('honestProofSub')) $('honestProofSub').textContent = 'Snapshot ' + pt(L.generated_at || M.built_at) + '. Past results don\'t predict future outcomes. See the full standings, including losing records.';
      }
      var firsts = [M.first_pick].filter(Boolean);
      var sinceTxt = firsts[0] ? new Date(firsts[0] + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }) : '';
      if (sinceTxt) document.querySelectorAll('.tsince').forEach(function (el) { el.textContent = sinceTxt; });
      var tk = all.filter(function (r) { return r.picks >= 100 && r.units != null; }).sort(function (a, b) { return b.picks - a.picks; }).slice(0, 26).map(function (r) {
        return '<span><b>' + esc(who(r)) + '</b> ' + recTxt(r) + ' <i class="' + (r.units >= 0 ? 'lu' : 'ld') + '">' + (r.units > 0 ? '+' : '') + r.units.toFixed(2) + 'u</i></span>';
      }).join('');
      set('ticker', tk + tk);
      set('mFind', fmt(L.accounts_discovered) + ' accounts discovered and ' + fmt(L.accounts_monitored) + ' monitored for picks across ' + fmt(L.platforms) + ' platforms. If a public account posts picks there, the system goes after it.');
      set('heroProof', [[sinceTxt ? new Date(firsts[0] + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : 'n/a', 'Tracking since'], [fmt(L.graded_picks), 'Picks graded'], [fmt(L.accounts_monitored), 'Accounts monitored'], [fmt(L.posts_captured), 'Public posts scanned']].map(function (k) { return '<div><dt>' + k[1] + '</dt><dd>' + k[0] + '</dd></div>'; }).join(''));
      set('featPending', fmt(L.pending_picks) + ' tracked picks are waiting on a result at the last snapshot. A pick waiting on a result is never counted in a record.');
      set('stepDiscover', fmt(L.accounts_discovered) + ' accounts found so far, ' + fmt(L.accounts_monitored) + ' monitored for picks.');
      var mix = $('liveMix'), sources = (L.sources || []).filter(function (s) { return s && s.label && s.graded_picks > 0; })
        .slice().sort(function (a, b) { return b.graded_picks - a.graded_picks; });
      if (mix && sources.length) {
        var peak = sources[0].graded_picks;
        mix.hidden = false;
        mix.innerHTML = '<p class="mixlabel">Graded picks by source</p>' + sources.map(function (s) {
          var w = Math.max(4, Math.round(100 * s.graded_picks / peak));
          return '<div class="mixrow" title="' + esc(s.label) + ': ' + fmt(s.graded_picks) + ' graded picks"><span>' + esc(s.label) + '</span><span class="mixbar" role="presentation"><i style="width:' + w + '%"></i></span><b>' + fmt(s.graded_picks) + '</b></div>';
        }).join('');
      }
    } else {
      if ($('liveAt')) $('liveAt').textContent = 'Tracker snapshot unavailable. ' + boardSummary(M);
      set('liveGrid', '<div class="kv"><b>' + fmt(M.tracked) + '</b><span>Handicappers with a record</span></div><div class="kv"><b>' + fmt(M.graded_picks) + '</b><span>Picks graded</span></div>');
    }

    // established records drive the anonymous ID card and the two worked examples
    var est = all.filter(function (r) { return r.picks >= 100 && r.units != null; }).sort(function (a, b) { return b.units - a.units; });
    var top = est[0], low = est.length > 1 ? est[est.length - 1] : null;
    var since = function (r) { var f = r.first_pick || r.monitored_since; return f ? new Date(f + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : 'n/a'; };
    buyerTools(all, est, M);
    sampleProfile(est.filter(function (r) { return !r.basic && r.profile; })[0]);
    if (top && $('idCode')) {
      $('idCode').textContent = who(top);
      set('idPicks', fmt(top.picks)); set('idRec', recTxt(top)); set('idUnits', sgn(top.units, 2)); set('idSince', since(top));
      if (link(top)) $('idLink').href = link(top);
    }

    function explain(r) {
      var s = 'Risking 1 unit on each of its ' + fmt(r.picks) + ' graded picks, this account is ' + (r.units >= 0 ? 'up ' : 'down ') + Math.abs(r.units).toFixed(2) +
        ' units' + (r.roi >= 0 ? ', a profit of ' : ', a loss of ') + Math.abs(+r.roi).toFixed(1) + ' cents per dollar risked.';
      if (r.units > 0 && r.win_pct != null && r.win_pct < 52.4) s += ' It won only ' + pct(r.win_pct) + ' of decided picks, so the profit came from plus money odds, not a high win rate.';
      else if (r.units < 0 && r.win_pct != null && r.win_pct >= 50) s += ' It won ' + pct(r.win_pct) + ' of decided picks and still lost money, because the odds it took cost more than those wins paid.';
      else if (r.units < 0) s += ' A loss this size over this many picks is hard to call bad luck.';
      else s += ' Over a sample this size, that is a record worth a closer look.';
      return s;
    }
    function exCard(r, label, cls) {
      var h = link(r);
      return '<article class="panel excard ' + cls + '"><div class="exhead"><span class="eyebrow">' + label + '</span><span class="badge est">Established</span></div>' +
        '<div class="exid"><span class="av">' + esc(ini(r)) + '</span><b class="idc">' + esc(who(r)) + '</b><span class="dim small">tracked since ' + since(r) + '</span></div>' +
        '<div class="exspark">' + spark(r.spark, 320, 64) + '</div>' +
        '<div class="exk"><div><b>' + recTxt(r) + '</b><span>Record</span></div><div><b>' + sgn(r.units, 2) + '</b><span>Units</span></div><div><b>' + sgn(r.roi, 1, '%') + '</b><span>ROI</span></div><div><b>' + pct(r.win_pct) + '</b><span>Win rate</span></div><div><b>' + strk(r.streak) + '</b><span>Streak</span></div></div>' +
        '<p class="exp">' + explain(r) + '</p>' + (h ? '<a class="btn sm ghost" href="' + h + '">Open the full profile</a>' : '') + '</article>';
    }
    var big = est.slice().sort(function (a, b) { return b.picks - a.picks; })[0];
    if (big) {
      set('heroCard', '<div class="vchead"><span class="eyebrow">A real record from the board</span><span class="badge est">Established</span></div>' +
        '<div class="vcid">#' + esc(code(big.id)) + '</div><p class="vcsub">Most graded picks of any account. Tracked since ' + since(big) + '.</p>' +
        '<div class="vcchart">' + area(big.spark, 'Cumulative units for #' + code(big.id)) + '</div>' +
        '<div class="vck"><div><b>' + recTxt(big) + '</b><span>Record</span></div><div><b>' + sgn(big.units, 2) + '</b><span>Units</span></div><div><b>' + sgn(big.roi, 1, '%') + '</b><span>ROI</span></div>' +
        '<div><b>' + pct(big.win_pct) + '</b><span>Win rate</span></div><div><b>' + fmt(big.picks) + '</b><span>Graded picks</span></div><div><b>' + strk(big.streak) + '</b><span>Streak</span></div></div>' +
        '<p class="vcnote">' + explain(big) + '</p><a class="vcgo" href="' + link(big) + '">Open the full record &rarr;</a>');
    }
    if (top) {
      set('exGrid', exCard(big, 'Most graded picks', big.units >= 0 ? 'up' : 'down') + (low && low.units < 0 ? exCard(low, 'Most units lost', 'down') : ''));
      set('gUnits', 'The most traded record above at ' + sgn(big.units, 2) + ' units ' + (big.units >= 0 ? 'won ' : 'lost ') + Math.abs(big.units).toFixed(1) + ' times its standard stake overall.');
      set('gRoi', 'Its ' + sgn(big.roi, 1, '%') + ' ROI means about ' + Math.abs(big.roi).toFixed(0) + ' cents of ' + (big.roi >= 0 ? 'profit' : 'loss') + ' per dollar risked.');
    }

    // featured: four fixed rules, each card links to its profile
    var weekCut = new Date(built - 7 * DAY).toISOString().slice(0, 10);
    var best = function (arr, f) { return arr.slice().sort(f)[0] || null; };
    var feat = [
      ['Best established performer', 'Most units won, 100 or more graded picks.', est[0], function (r) { return [sgn(r.units, 2), 'units']; }],
      ['Best recent ROI', 'Highest ROI in the last 30 days, 20 or more picks in that window.',
        best(all.filter(function (r) { return r.r30 && r.r30.picks >= 20 && r.r30.roi != null; }), function (a, b) { return b.r30.roi - a.r30.roi; }),
        function (r) { return [sgn(r.r30.roi, 1, '%'), 'ROI, last 30 days (' + recTxt(r.r30) + ')']; }],
      ['Longest active win streak', 'Longest current run of wins, 20 or more graded picks, a pick in the last 7 days.',
        best(all.filter(function (r) { return r.streak > 0 && r.picks >= 20 && r.last_pick && r.last_pick >= weekCut; }), function (a, b) { return b.streak - a.streak || b.picks - a.picks; }),
        function (r) { return ['W' + r.streak, 'straight wins right now']; }],
      ['Most consistent', 'Highest share of profitable months, 3 or more months, 100 or more picks, up overall.',
        best(all.filter(function (r) { return r.months >= 3 && r.picks >= 100 && r.units > 0; }), function (a, b) { return (b.months_up / b.months) - (a.months_up / a.months) || b.months - a.months || b.units - a.units; }),
        function (r) { return [r.months_up + ' of ' + r.months, 'months up money']; }]];
    set('featGrid', feat.map(function (f) {
      var r = f[2];
      if (!r) return '<article class="panel fcard"><span class="eyebrow">' + f[0] + '</span><p class="muted small">No account qualifies today. Rule: ' + f[1] + '</p></article>';
      var k = f[3](r), h = link(r), t = TIER[r.tier] || TIER.small;
      return '<a class="panel fcard" href="' + (h || 'cappers.html') + '"><span class="eyebrow">' + f[0] + '</span>' +
        '<div class="exid"><span class="av">' + esc(ini(r)) + '</span><b class="idc">' + esc(who(r)) + '</b><span class="badge ' + t[0] + '">' + t[1] + '</span></div>' +
        '<div class="fck"><b>' + k[0] + '</b><span>' + k[1] + '</span></div>' + spark(r.spark, 240, 44) +
        '<div class="fcrow"><span>' + recTxt(r) + '</span><span>' + sgn(r.units, 2, 'u') + '</span><span>' + sgn(r.roi, 1, '%') + ' ROI</span><span>' + fmt(r.picks) + ' picks</span></div>' +
        '<p class="dim small">' + f[1] + '</p><span class="fcgo">Open full profile &rarr;</span></a>';
    }).join(''));

    // explore the data: one real profile, fetched as is
    var showcase = $('exChart') ? est.filter(function (r) { return !r.basic && r.profile; })[0] : null;
    if (showcase) {
      set('exHead', '<p class="bigrec">' + recTxt(showcase) + '</p><div class="wk"><div><b>' + pct(showcase.win_pct) + '</b><span>Win %</span></div><div><b>' + sgn(showcase.units, 2) + '</b><span>Units</span></div><div><b>' + sgn(showcase.roi, 1, '%') + '</b><span>ROI</span></div></div>' +
        '<p class="nt">Wins, losses and pushes from ' + fmt(showcase.picks) + ' graded picks.</p>');
      var sp2 = Object.keys(showcase.bs || {}).map(function (k) { return [k, showcase.bs[k][1]]; }).filter(function (x) { return x[1] != null; })
        .sort(function (a, b) { return Math.abs(b[1]) - Math.abs(a[1]); }).slice(0, 6);
      var smax = Math.max.apply(null, sp2.map(function (x) { return Math.abs(x[1]); }).concat(1));
      set('exSports', sp2.map(function (x) {
        var w = Math.max(1, 50 * Math.abs(x[1]) / smax);
        return '<div class="sbar" title="' + esc(x[0]) + ': ' + (+x[1]).toFixed(2) + ' units"><span>' + esc(x[0]) + '</span><i><u style="' + (x[1] >= 0 ? 'left:50%' : 'right:50%') + ';width:' + w.toFixed(1) + '%;background:' + (x[1] >= 0 ? 'var(--win)' : 'var(--loss)') + '"></u></i><b>' + (x[1] > 0 ? '+' : '') + (+x[1]).toFixed(1) + '</b></div>';
      }).join(''));
    }
    if (showcase) {
      $('exploreLink').href = link(showcase);
      fetch('data/p/' + showcase.id + '.json').then(function (r) { return r.json(); }).then(function (p) {
        var c = code(showcase.id);
        set('exSub', 'Account #' + c + '.');
        set('exDots', '<div class="dots">' + (p.last_results || []).map(function (x) { return '<span class="' + esc(x) + '">' + esc(x) + '</span>'; }).join('') + '</div>');
        var pts = p.curve || [];
        if (pts.length > 1) {
          var mn = Math.min.apply(null, pts.concat(0)), mx = Math.max.apply(null, pts.concat(0)), sp = (mx - mn) || 1, W = 900, H = 250;
          var y = function (v) { return 8 + (mx - v) * (H - 16) / sp; };
          var d = pts.map(function (v, i) { return (i ? 'L' : 'M') + (i * W / (pts.length - 1)).toFixed(1) + ' ' + y(v).toFixed(1); }).join('');
          var col = pts[pts.length - 1] >= 0 ? 'var(--win)' : 'var(--loss)';
          set('exChart', '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="Cumulative units for #' + c + ', now ' + (+pts[pts.length - 1]).toFixed(2) + '">' +
            '<line x1="0" x2="' + W + '" y1="' + y(0) + '" y2="' + y(0) + '" stroke="var(--line2)" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>' +
            '<path d="' + d + '" fill="none" stroke="' + col + '" stroke-width="2.2" vector-effect="non-scaling-stroke"/></svg>' +
            '<p class="note" style="margin:8px 0 0">Now ' + sgn(pts[pts.length - 1], 2, ' units') + '. The profile adds ROI over time, rolling win rate, weekly activity, and units by sport and month.</p>');
          var cb = $('exChart'), tip = document.createElement('div');
          tip.className = 'ctip'; tip.hidden = true; cb.appendChild(tip);
          cb.addEventListener('mousemove', function (e) {
            var b = cb.getBoundingClientRect(), i = Math.max(0, Math.min(pts.length - 1, Math.round((e.clientX - b.left) / b.width * (pts.length - 1))));
            tip.hidden = false; tip.style.left = Math.max(40, Math.min(b.width - 40, e.clientX - b.left)) + 'px'; tip.textContent = (pts[i] > 0 ? '+' : '') + (+pts[i]).toFixed(2) + ' units';
          });
          cb.addEventListener('mouseleave', function () { tip.hidden = true; });
        }
        var W2 = p.windows || {};
        set('exPeriods', '<div class="tw"><table class="mini"><thead><tr><th class="l">Window</th><th>Picks</th><th>Record</th><th>Units</th><th>ROI</th></tr></thead><tbody>' +
          ['r7', 'r30', 'r90', 'all'].map(function (k) { var x = W2[k]; return x && x.picks ? '<tr><td class="l">' + esc(x.key) + '</td><td>' + fmt(x.picks) + '</td><td>' + recTxt(x) + '</td><td>' + sgn(x.net, 2) + '</td><td>' + sgn(x.roi, 1, '%') + '</td></tr>' : ''; }).join('') + '</tbody></table></div>');
        var res = { W: '<span class="st pos">W</span>', L: '<span class="st neg">L</span>', P: '<span class="dim">P</span>' };
        set('exLedger', '<div class="tw"><table class="mini"><thead><tr><th class="l">Date</th><th class="l">Pick</th><th>Result</th><th>Units</th></tr></thead><tbody>' +
          (p.ledger || []).slice(0, 4).map(function (x) { return '<tr><td class="l">' + esc(x.d ? new Date(x.d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '') + '</td><td class="l">' + esc(x.pk) + ' <span class="dim small">' + esc(x.sp) + '</span></td><td>' + (res[x.r] || '') + '</td><td>' + (x.u ? sgn(x.pl, 2) : '<span class="dim">0</span>') + '</td></tr>'; }).join('') + '</tbody></table></div>');
      }).catch(function () {});
    }

    // leaderboard tabs
    var cut = new Date(built - 21 * DAY).toISOString().slice(0, 10);
    var TABS = [
      ['overall', 'Established', 'all', function (r) { return r.picks >= 100 && r.units != null; }, 'units', 'Every established record (100 or more graded picks), most units won at the top, biggest losers at the bottom. Scroll the list or click any name for full analytics.'],
      ['r30', 'Last 30 days', 'r30', function (r) { return r.r30 && r.r30.picks >= 10; }, 'units', 'Last 30 days: units won in that window, with at least 10 graded picks in it. Recent form, not a career.'],
      ['r7', 'Last 7 days', 'r7', function (r) { return r.r7 && r.r7.picks >= 5; }, 'units', 'Last 7 days: units won in that window, with at least 5 graded picks in it. One long shot can top this list.'],
      ['roi', 'Best ROI', 'all', function (r) { return r.picks >= 50 && r.roi != null; }, 'roi', 'Best ROI: profit per unit risked, at least 50 graded picks.'],
      ['emerging', 'Emerging', 'all', function (r) { return r.first_pick && r.first_pick >= cut && r.picks >= 10 && r.units > 0; }, 'units', 'Emerging: first graded pick in the last 21 days, 10 or more picks, up money so far. Small samples: treat as early signals.'],
      ['active', 'Most active', 'r30', function (r) { return r.r30 && r.r30.picks > 0; }, 'picks', 'Most active: most graded picks in the last 30 days.']];
    var state = { tab: 0, sport: '' };
    $('boardTabs').innerHTML = TABS.map(function (t, i) { return '<button class="tab' + (i ? '' : ' on') + '" data-i="' + i + '">' + t[1] + '</button>'; }).join('');
    $('boardTabs').addEventListener('click', function (e) { var b = e.target.closest('.tab'); if (!b) return; state.tab = +b.getAttribute('data-i'); state.sport = ''; $('boardSport').value = ''; draw(); });
    $('boardSport').addEventListener('change', function () { state.sport = this.value; draw(); });
    $('boardHead').innerHTML = '<tr><th class="l">#</th><th class="l">Handicapper</th><th class="hm l">Trend</th><th class="hm"><span class="tip2" tabindex="0" data-tip="Graded picks in this view">Picks</span></th><th><span class="tip2" tabindex="0" data-tip="Wins, losses, pushes">Record</span></th><th class="hm"><span class="tip2" tabindex="0" data-tip="Wins divided by wins plus losses">Win %</span></th><th><span class="tip2" tabindex="0" data-tip="Profit risking 1 unit per pick">Units</span></th><th class="hm"><span class="tip2" tabindex="0" data-tip="Units won per unit risked">ROI</span></th><th class="hm"><span class="tip2" tabindex="0" data-tip="Current run of wins or losses">Streak</span></th><th class="hm">Last pick</th></tr>';

    function draw() {
      var t = TABS[state.tab], rows;
      document.querySelectorAll('#boardTabs .tab').forEach(function (b, i) { b.classList.toggle('on', !state.sport && i === state.tab); });
      if (state.sport) {
        rows = all.map(function (r) { return { r: r, x: m(r, null, state.sport) }; }).filter(function (o) { return o.x && o.x.picks >= 10 && o.x.units != null; });
        rows.sort(function (a, b) { return b.x.units - a.x.units; });
        $('boardNote').textContent = state.sport + ' only: units won on graded ' + state.sport + ' picks, 10 or more picks. The badge shows the lifetime sample.';
      } else {
        rows = all.filter(t[3]).map(function (r) { return { r: r, x: m(r, t[2]) }; }).filter(function (o) { return o.x; });
        rows.sort(function (a, b) { return (b.x[t[4]] == null ? -1e9 : b.x[t[4]]) - (a.x[t[4]] == null ? -1e9 : a.x[t[4]]); });
        $('boardNote').textContent = t[5];
      }
      if (state.sport || state.tab) rows = rows.slice(0, 25);
      var unitSort = !state.sport && t[4] === 'units' || !!state.sport;
      paint($('boardRows'), rows.map(function (o, i) {
        var r = o.r, x = o.x, h = link(r);
        return (unitSort && i && x.units < 0 && rows[i - 1].x.units >= 0 ? DOWN : '') + '<tr class="' + (i < 30 ? 'fade' : '') + (h ? ' go" data-href="' + h : '') + '"><td class="l rk">' + (i + 1) + '</td><td class="l">' + capCell(r) + '</td><td class="hm l">' + (!state.sport && t[2] === 'all' ? spark(r.spark) : '<span class="dim small">all sports only</span>') + '</td><td class="hm">' + fmt(x.picks) +
          '</td><td>' + recTxt(x) + '</td><td class="hm">' + pct(x.win_pct) + '</td><td>' + sgn(x.units, 2) + '</td><td class="hm">' + sgn(x.roi, 1, '%') + '</td><td class="hm">' + strk(r.streak) + '</td><td class="hm muted">' + ago(r.last_pick) + '</td></tr>';
      }), '<tr><td colspan="4" class="empty">No handicappers qualify for this view yet.</td><td class="hm" colspan="6"></td></tr>');
    }
    draw();

    // top performers by sport
    set('sportGrid', sportPages(all).slice(0, 6).map(function (s) {
      var lead = all.map(function (r) { return { r: r, x: m(r, null, s) }; }).filter(function (o) { return o.x && o.x.picks >= 30 && o.x.units > 0; })
        .sort(function (a, b) { return b.x.units - a.x.units; }).slice(0, 3);
      return !lead.length ? '' : '<div class="sc s-' + sportSlug(s) + '"><p class="sptitle"><span>' + esc(s) + '</span><a class="muted small" href="sports/' + sportSlug(s) + '.html">View all</a></p><ol>' + lead.map(function (o) {
        var h = link(o.r);
        return '<li><a ' + (h ? 'href="' + h + '"' : '') + '><span class="badge">#' + esc(code(o.r.id)) + '</span><span class="muted">' + recTxt(o.x) + '</span></a>' + sgn(o.x.units, 1, 'u') + '</li>';
      }).join('') + '</ol></div>';
    }).join(''));

    // reality check: shares computed from the same index the tables use
    var q = all.filter(function (r) { return r.picks >= 20 && r.units != null; }), e = est;
    var up = function (a) { return a.filter(function (r) { return r.units > 0; }).length; };
    var roiSorted = q.map(function (r) { return r.roi; }).filter(function (v) { return v != null; }).sort(function (a, b) { return a - b; });
    var med = roiSorted.length ? roiSorted[Math.floor(roiSorted.length / 2)] : null;
    var bars = (M.by_platform || []).map(function (s) {
      var p = s.n ? Math.round(100 * s.up / s.n) : 0;
      return '<div class="srcrow"><span>' + esc(s.name) + ' <span class="dim small">' + fmt(s.n) + '</span></span><span class="bar" style="width:90px"><i style="width:' + p + '%"></i></span><b class="num">' + p + '%</b></div>';
    }).join('');
    set('reality', '<div class="eyebrow">Established records, 100 or more picks</div><div class="big">' + (e.length ? Math.round(100 * up(e) / e.length) : 0) + '%</div>' +
      '<p class="muted small" style="margin:2px 0 14px">are up money: ' + fmt(up(e)) + ' of ' + fmt(e.length) + ' handicappers. With 20 or more picks it is ' + fmt(up(q)) + ' of ' + fmt(q.length) +
      ', and the median ROI is ' + (med == null ? 'n/a' : (med > 0 ? '+' : '') + med.toFixed(1) + '%') + '. Being up so far does not mean being up next week.</p>' +
      (bars ? '<div class="eyebrow" style="margin-bottom:4px">Up money by source, 20 or more picks</div>' + bars : ''));


  }

  // ---------------- rankings ----------------
  function rankings(d) {
    var M = d.meta, all = d.cappers, PER = 400, pageNo = 1, view = [];
    var P = new URLSearchParams(location.search);
    $('fresh').textContent = fmt(M.tracked) + ' handicappers with graded picks' + (M.monitored > M.tracked ? ', ' + fmt(M.monitored - M.tracked) + ' more listed with none graded yet' : '') + '. Updated ' + new Date(M.built_at).toLocaleString('en-US', { timeZone: 'America/Los_Angeles', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' PT.';
    if (M.live && $('pendNote')) $('pendNote').textContent = fmt(M.live.pending_picks) + ' tracked picks are waiting on a result at the last snapshot.';
    sportsByDepth(all, 30).forEach(function (s) { $('fSport').insertAdjacentHTML('beforeend', '<option>' + esc(s) + '</option>'); });
    var map = { q: 'q', sport: 'fSport', t: 'fTime', sort: 'fSort', min: 'fMin', roi: 'fRoi', win: 'fWin', u: 'fUnits', act: 'fAct' };
    // Refreshes and profile returns must match the URL, including explicit minimums.
    var manualMin = false, blocked = false;
    function savedThreshold(key, value) {
      if (key === 'min' && /^\d{1,6}$/.test(value)) return value + '+';
      if (key === 'act' && /^[1-9]\d{0,2}$/.test(value)) return 'Pick in last ' + value + ' days';
      if (!/^(?:\d{1,6})(?:\.\d{1,2})?$/.test(value)) return '';
      if (key === 'win' && +value <= 100) return value + '%+';
      if (key === 'roi' || key === 'u') {
        if (+value === 0) return 'Positive';
        return key === 'roi' ? value + '%+' : '+' + value;
      }
      return '';
    }
    Object.keys(map).forEach(function (k) {
      var input = $(map[k]), value = P.get(k);
      if (input.tagName !== 'SELECT') { input.value = value || ''; return; }
      if (k === 'sport' && value) {
        var match = Array.from(input.options).find(function (o) { return o.value.toLowerCase() === value.trim().toLowerCase(); });
        if (match) value = match.value;
      }
      var valid = value !== null && Array.from(input.options).some(function (o) { return o.value === value; });
      if (value && !valid) {
        // A retired bookmark must never present an unrelated default ranking.
        var label = savedThreshold(k, value);
        var option = new Option(label || 'Unavailable', value);
        if (!label) { option.disabled = true; option.dataset.unavailable = '1'; }
        input.add(option);
        valid = true;
      }
      if (k === 'min') manualMin = valid;
      input.value = valid ? value : (input.querySelector('[selected]') || input.options[0]).value;
    });
    var ascending = P.get('dir') === 'asc' || $('fSort').value === 'worst';
    var initialPage = Number(P.get('page'));
    function syncLocation() {
      var qs = new URLSearchParams(location.search);
      Object.keys(map).forEach(function (k) {
        var v = $(map[k]).value;
        if (!v || (k === 'min' && !manualMin) || (k === 't' && v === 'all') || (k === 'sort' && v === 'units')) qs.delete(k);
        else qs.set(k, v);
      });
      if (ascending && $('fSort').value !== 'worst') qs.set('dir', 'asc'); else qs.delete('dir');
      if (pageNo > 1) qs.set('page', pageNo); else qs.delete('page');
      history.replaceState(history.state, '', location.pathname + (qs.size ? '?' + qs : '') + location.hash);
    }
    var cols = [['l', '#', ''], ['l', 'Handicapper', ''], ['hm l', 'Trend', ''], ['', 'Picks', 'picks'], ['', 'Record', 'w'], ['hm', 'Win %', 'win_pct'], ['', 'Units', 'units'], ['', 'ROI', 'roi'], ['hm', 'Streak', 'streak'], ['hm', 'Last pick', 'last_pick']];

    var scopeNote = document.createElement('p');
    scopeNote.className = 'muted small';
    scopeNote.id = 'rankScope';
    scopeNote.setAttribute('aria-live', 'polite');
    $('head').closest('.tw').before(scopeNote);
    function currentKey() { return $('fSort').value === 'worst' ? 'units' : $('fSort').value; }
    function head() {
      var key = currentKey(), arrow = ascending ? ' ↑' : ' ↓';
      if ($('rankDir')) {
        $('rankDir').textContent = arrow;
        $('rankDir').setAttribute('aria-label', ascending ? 'Sort descending' : 'Sort ascending');
      }
      $('head').innerHTML = '<tr>' + cols.map(function (c) {
        var active = c[2] === key;
        var attrs = active ? ' aria-sort="' + (ascending ? 'ascending' : 'descending') + '"' : '';
        var content = c[2] ? '<button type="button"' + (c[2] === 'w' ? ' title="Sort record by wins"' : '') + ' data-k="' + c[2] + '">' + c[1] + (active ? arrow : '') + '</button>' : c[1];
        return '<th class="' + c[0] + (c[2] ? ' sortable' : '') + (active ? ' sorted' : '') + '"' + attrs + '>' + content + '</th>';
      }).join('') + '</tr>';
    }
    function changeOrder(key) {
      ascending = key === currentKey() && !ascending;
      $('fSort').value = key === 'units' && ascending ? 'worst' : key;
      apply();
    }
    $('head').addEventListener('click', function (e) {
      var th = e.target.closest('th.sortable');
      if (!th) return;
      var button = th.querySelector('button');
      changeOrder(button.dataset.k);
      $('head').querySelector('.sorted button').focus({preventScroll:true});
    });
    if ($('rankDir')) $('rankDir').onclick = function () { changeOrder(currentKey()); };
    function choice(text, action) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn sm ghost';
      btn.textContent = text;
      btn.addEventListener('click', action);
      scopeNote.append(' ', btn);
    }

    function apply() {
      var q = $('q').value.trim().toLowerCase().replace(/^#/, ''), sp = $('fSport').value, t = $('fTime').value;
      var invalid = Object.values(map).map($).filter(function (field) {
        return field.selectedOptions && field.selectedOptions[0] && field.selectedOptions[0].dataset.unavailable;
      });
      blocked = invalid.length > 0 || (!!sp && t !== 'all');
      $('fTime').disabled = !!sp && !blocked;
      if (!manualMin) $('fMin').value = sp ? '0' : t === 'r7' ? '5' : t === 'r30' ? '10' : '100';
      document.querySelector('label[for=fMin]').textContent = sp ? 'Minimum account picks' : 'Minimum picks';
      var advanced = Array.from(document.querySelectorAll('#fbar2 select')).filter(function (sel) {
        return sel.id === 'fMin' ? manualMin : !!sel.value;
      }).length;
      $('morefil').dataset.activeCount = advanced ? ' (' + advanced + ')' : '';
      $('morefil').textContent = $('morefil').getAttribute('aria-expanded') === 'true' ? 'Fewer filters' : 'More filters' + $('morefil').dataset.activeCount;
      var scoped = sp || t !== 'all';
      cols[8][1] = scoped ? 'Overall streak' : 'Streak';
      cols[9][1] = scoped ? 'Last account pick' : 'Last pick';
      var heading = document.querySelector('.pagehead h1');
      if (blocked) {
        view = [];
        pageNo = 1;
        initialPage = 1;
        if (heading) heading.textContent = 'Handicapper rankings';
        if (invalid.length) {
          var labels = invalid.map(function (field) { return field.labels[0].textContent.toLowerCase(); });
          scopeNote.textContent = 'Unavailable in the current rankings: ' + labels.join(', ') + '.';
          choice('Clear unavailable filters', function () {
            invalid.forEach(function (field) {
              if (field === $('fMin')) manualMin = false;
              if (field === $('fSort')) ascending = false;
              field.selectedOptions[0].remove();
              field.value = (field.querySelector('[selected]') || field.options[0]).value;
            });
            apply();
          });
        } else {
          scopeNote.textContent = 'Public rankings show sport totals or recent results across all sports.';
          choice('All periods for ' + sp, function () { $('fTime').value = 'all'; apply(); });
          choice('All sports · ' + $('fTime').selectedOptions[0].text, function () { $('fSport').value = ''; apply(); });
          var proLink = document.createElement('a');
          proLink.href = 'dashboard.html#rankings';
          proLink.textContent = 'Combine filters in Pro';
          scopeNote.append(' ', proLink);
        }
        head(); draw(); return;
      }
      if (heading) heading.textContent = sp ? sp + ' leaders' :
        t === 'all' && $('fMin').value === '100' ? 'Established handicappers' : 'Handicapper rankings';
      scopeNote.textContent = sp ? 'Filters apply to the top 25 ' + sp + ' records by net units with at least 30 graded picks in this sport. The minimum account filter counts all sports. ' : '';
      if (t !== 'all') scopeNote.textContent = 'Minimum ' + $('fMin').value + ' picks in this period. ';
      if (scoped) scopeNote.textContent += 'Activity and current streak cover the entire account.';
      if (sp) {
        var desk = document.createElement('a');
        desk.href = 'dashboard.html#rankings';
        desk.textContent = 'Filter by sport and timeframe in Pro';
        scopeNote.append(' ', desk);
      }
      var act = +$('fAct').value || 0, actCut = act ? new Date(Date.parse(pacificDay(M.built_at)) - (act - 1) * DAY).toISOString().slice(0, 10) : '';
      var min = $('fMin').value === '' ? 1 : +$('fMin').value, roi = $('fRoi').value, win = $('fWin').value, un = $('fUnits').value, sort = $('fSort').value;
      view = [];
      all.forEach(function (r) {
        if (q && !(r.id.indexOf(q) === 0 || code(r.id).toLowerCase() === q || r.id.slice(0, 4) === q || (r.name && bare(r.name).indexOf(bare(q)) >= 0) ||
          (r.sports || []).some(function (s) { return s.toLowerCase().indexOf(q) >= 0; }))) return;
        if (actCut && !(r.last_pick && r.last_pick >= actCut)) return;
        var x = m(r, t, sp); if (!x) return;
        if (sp) { if (r.picks < min || x.picks < 30) return; }
        else if (x.picks < min) return;
        if (roi !== '' && !(x.roi != null && x.roi >= +roi && (+roi > 0 || x.roi > 0))) return;
        if (win !== '' && !(x.win_pct != null && x.win_pct >= +win)) return;
        if (un !== '' && !(x.units != null && x.units >= +un && (+un > 0 || x.units > 0))) return;
        view.push({ r: r, x: x });
      });
      if (q && !view.length) {
        var exact = all.find(function (r) { return r.profile && (r.id === q || code(r.id).toLowerCase() === q || (r.name && bare(r.name) === bare(q))); });
        if (exact) {
          var profile = document.createElement('a');
          profile.href = link(exact);
          profile.textContent = 'View profile for ' + (exact.name || code(exact.id));
          scopeNote.append(' Outside the current filters. ', profile);
        }
      }
      var key = sort === 'worst' ? 'units' : sort, dir = ascending ? 1 : -1;
      var val = function (o) { return key === 'streak' ? o.r.streak : key === 'last_pick' ? (o.r.last_pick || null) : key === 'active' ? (o.r.r30 ? o.r.r30.picks : 0) : o.x[key]; };
      view.sort(function (a, b) { var x = val(a), y = val(b); if (x == null) return y == null ? 0 : 1; if (y == null) return -1; return (x < y ? -1 : x > y ? 1 : 0) * dir; });
      pageNo = Number.isSafeInteger(initialPage) && initialPage > 0 ? Math.min(initialPage, Math.max(1, Math.ceil(view.length / PER))) : 1;
      initialPage = 1;
      head(); draw();
    }

    function draw() {
      syncLocation();
      var start = (pageNo - 1) * PER, rows = view.slice(start, start + PER), lifetime = !$('fSport').value && $('fTime').value === 'all', byU = $('fSort').value === 'units';
      paint($('rows'), rows.map(function (o, i) {
        var r = o.r, x = o.x, h = link(r), prev = i ? rows[i - 1] : start ? view[start - 1] : null;
        return (byU && prev && x.units < 0 && prev.x.units >= 0 ? DOWN : '') + '<tr' + (h ? ' class="go" data-href="' + h + '"' : '') + '><td class="l rk">' + (start + i + 1) + '</td><td class="l">' + capCell(r) + '</td><td class="hm l">' + (lifetime ? spark(r.spark) : '<span class="dim small">all sports only</span>') + '</td><td>' + fmt(x.picks) +
          '</td><td>' + recTxt(x) + '</td><td class="hm">' + pct(x.win_pct) + '</td><td>' + sgn(x.units, 2) + '</td><td>' + sgn(x.roi, 1, '%') + '</td><td class="hm">' + strk(r.streak) + '</td><td class="hm muted">' + ago(r.last_pick) + '</td></tr>';
      }), blocked ? '<tr><td colspan="10" class="empty">Choose a supported view above to see rankings.</td></tr>' : '<tr><td colspan="4" class="empty">No handicappers match these filters. Try a smaller minimum or another timeframe.</td><td class="hm" colspan="6"></td></tr>');
      var pages = Math.max(1, Math.ceil(view.length / PER));
      $('count').textContent = blocked ? 'View unavailable' : fmt(view.length) + (view.length === 1 ? ' handicapper' : ' handicappers') + ($('fSport').value ? ' · ' + $('fSport').value + ' records only' : $('fTime').value !== 'all' ? ' · ' + $('fTime').selectedOptions[0].text : '');
      $('pg').textContent = pageNo + ' / ' + pages;
      $('prev').disabled = pageNo <= 1; $('next').disabled = pageNo >= pages;
      document.querySelector('.pager').hidden = pages < 2;
    }

    $('fSport').addEventListener('change', function () {
      if (this.value && !blocked) $('fTime').value = 'all';
    });
    $('fMin').addEventListener('change', function () { manualMin = true; });
    $('fSort').addEventListener('change', function () { ascending = this.value === 'worst'; });
    ['fSport', 'fTime', 'fSort', 'fMin', 'fRoi', 'fWin', 'fUnits', 'fAct'].forEach(function (id) { $(id).addEventListener('change', apply); });
    var tmr; $('q').addEventListener('input', function () { clearTimeout(tmr); tmr = setTimeout(apply, 150); });
    $('reset').onclick = function () { ascending = manualMin = false; ['q', 'fSport', 'fRoi', 'fWin', 'fUnits', 'fAct'].forEach(function (id) { $(id).value = ''; }); $('fTime').value = 'all'; $('fSort').value = 'units'; $('fMin').value = '100'; apply(); };
    $('prev').onclick = function () { if (pageNo > 1) { pageNo--; draw(); scrollTo({ top: 0, behavior: 'smooth' }); } };
    $('next').onclick = function () { if (pageNo * PER < view.length) { pageNo++; draw(); scrollTo({ top: 0, behavior: 'smooth' }); } };
    apply();
  }
})();
// Rankings on a phone: the second row of filters folds behind one button so the table starts a screen sooner.
(function () {
  var b = document.getElementById('morefil'), box = document.getElementById('fbar2'); if (!b || !box) return;
  b.addEventListener('click', function () {
    var open = !box.classList.contains('open'); box.classList.toggle('open', open);
    b.setAttribute('aria-expanded', open ? 'true' : 'false'); b.textContent = open ? 'Fewer filters' : 'More filters' + (b.dataset.activeCount || '');
  });
})();

(function () {
  var box = document.querySelector('[data-sample="rankings"]');
  if (!box) return;
  HWD.ready.then(function (s) { if (s.pro) {
    box.hidden = true;
    var link = document.querySelector('[data-offer="rankings_main"]');
    if (link) { link.href = 'dashboard.html#watchlist'; link.textContent = 'My watchlist'; }
  }});
  var rows, loading, out = box.querySelector('.sampleRows');
  function draw() {
    var key = box.querySelector('[aria-pressed="true"]').dataset.window;
    out.textContent = '';
    rows.forEach(function (c) {
      var row = document.createElement('div'), label = document.createElement('span'), stats = document.createElement('strong'), d = c[key];
      label.textContent = c.name;
      stats.textContent = d.w + '–' + d.l + ' · ' + Number(d.net).toFixed(2) + 'u';
      row.append(label, stats); out.append(row);
    });
  }
  box.addEventListener('toggle', function () {
    if (!box.open || rows || loading) return;
    loading = true; out.textContent = 'Loading sample…';
    fetch('data/index.json').then(function (r) { return r.json(); }).then(function (d) {
      var hits = d.cappers.filter(function (c) { return c.name && c.r7 && c.r30 && c.r7.picks && c.r30.picks && c.r7.net != null && c.r30.net != null; }).slice(0,3);
      if (!hits.length) throw Error();
      rows = hits; draw();
    }).catch(function () { loading = false; out.textContent = 'Sample unavailable. Reopen to retry.'; });
  });
  box.addEventListener('click', function (e) {
    var b = e.target.closest('[data-window]'); if (!b) return;
    box.querySelectorAll('[data-window]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
    if (rows) draw();
  });
})();
