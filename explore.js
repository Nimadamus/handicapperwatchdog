/* Handicapper Watchdog profile explorer: global date range, period selector, drawdown and rolling charts, streak history,
 * team drill-down, profit factor and friends, share link and share card. Everything is recomputed in the browser from the
 * graded pick ledger with analytics.js. The full ledger is Watchdog Pro only (sealed, decrypted by pro.js); free visitors see the
 * public part (stake not posted, badges, share) and a locked preview of the rest. capper.js announces the profile and the ledger
 * with the events hwd:profile and hwd:ledger. Preview only: ?demo=pro on localhost fills a labelled synthetic ledger.
 */
(function () {
  'use strict';
  var A = window.HWDA;
  if (!A) return;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var fmt = function (n) { return n == null ? 'n/a' : Number(n).toLocaleString('en-US'); };
  var NA = '<span class="dim">n/a</span>';
  var sgn = function (v, d, suf) { if (v == null) return NA; var n = +v; return '<span class="' + (n > 0 ? 'pos' : n < 0 ? 'neg' : '') + '">' + (n > 0 ? '+' : '') + n.toFixed(d) + (suf || '') + '</span>'; };
  var odds = function (v) { return v == null ? NA : (v > 0 ? '+' : '') + v; };
  var rec = function (r) { return r.w + '-' + r.l + (r.p ? '-' + r.p : ''); };
  var hidden = function (n) { return '<span class="dim" title="Fewer than ' + A.MIN.pct + ' picks: percentage hidden">n&lt;' + A.MIN.pct + '</span>'; };
  var pctCell = function (v, n) { return !A.pctOk(n) ? hidden(n) : v == null ? NA : v.toFixed(1) + '%'; };
  var roiCell = function (v, n) { return !A.pctOk(n) ? hidden(n) : sgn(v, 1, '%'); };
  var day = function (iso) { return iso ? new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' }) : 'n/a'; };
  var mlabel = function (k) { return /^\d{4}-\d{2}$/.test(k) ? new Date(k + '-15T12:00:00Z').toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', year: 'numeric' }) : k; };

  var S = { p: null, id: '', ledger: null, asc: [], from: '', to: '', period: 'M', roll: 50, team: '', demo: false, handle: null };
  var charts = [];
  var isLocal = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);

  // ---------- deterministic synthetic ledger (preview only, localhost + ?demo=pro) ----------
  function seeded(str) { var h = 2166136261; for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return function () { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; return ((h >>> 0) % 1e6) / 1e6; }; }
  function demoLedger(p, id) {
    var R = seeded(id), n = Math.max(12, Math.min(1500, (p.overview && p.overview.picks) || 40)), out = [];
    var sports = (p.sport_detail && Object.keys(p.sport_detail).length ? Object.keys(p.sport_detail) : ['NFL', 'NBA']).slice(0, 4);
    var mk = ['Spread', 'Total', 'Moneyline'], teams = ['Falcons', 'Giants', 'Bears', 'Jets', 'Lions', 'Saints', 'Colts', 'Rams'], t0 = Date.UTC(2026, 8, 14);
    for (var i = 0; i < n; i++) {
      var d = new Date(t0 + Math.floor(i * (80 * 864e5) / n)).toISOString().slice(0, 10), a = teams[Math.floor(R() * 8)], b = teams[Math.floor(R() * 8)];
      if (a === b) b = teams[(teams.indexOf(a) + 1) % 8];
      var m = mk[Math.floor(R() * 3)], o = [-110, -110, -105, -120, 120, 150, -180, 210, -250][Math.floor(R() * 9)], r = R();
      var res = r < 0.52 ? 'W' : r < 0.97 ? 'L' : 'P', pl = res === 'W' ? (o > 0 ? o / 100 : 100 / -o) : res === 'L' ? -1 : 0;
      out.push({ d: d, sp: sports[Math.floor(R() * sports.length)], m: a + ' @ ' + b, pk: m === 'Total' ? (R() < .5 ? 'Over 44.5' : 'Under 44.5') : (a + (m === 'Spread' ? ' -3.5' : ' ML')), mk: m, o: o, u: 1, r: res, pl: Math.round(pl * 1e4) / 1e4, f: null, lead: null });
    }
    return out.reverse();   // newest first, like the sealed ledger
  }

  // ---------- small renderers ----------
  function panel(title, body, right) { return '<div class="panel"><div class="ph"><h3>' + title + '</h3>' + (right || '') + '</div>' + body + '</div>'; }
  function facts(list) { return '<ul class="facts">' + list.map(function (f) { return '<li><span>' + f[0] + '</span><b class="num">' + f[1] + '</b></li>'; }).join('') + '</ul>'; }
  function kpis(list) { return '<div class="kpis ex-kpis">' + list.map(function (k) { return '<div class="kpi"><b>' + k[0] + '</b><span>' + k[1] + '</span></div>'; }).join('') + '</div>'; }
  function lineChart(pts, dates, o) {
    if (!pts || pts.length < 2) return '<div class="empty small">' + esc(o.empty || 'Not enough graded picks to chart yet.') + '</div>';
    var suf = o.suf || '', base = o.base == null ? 0 : o.base, W = 900, H = o.h || 220, L = 44, R = 10, T = 12, B = 26;
    var mn = Math.min.apply(null, pts.concat(base)), mx = Math.max.apply(null, pts.concat(base)); if (mx === mn) { mx += 1; mn -= 1; }
    var pad = (mx - mn) * 0.08; mn -= pad; mx += pad;
    var x = function (k) { return L + k * (W - L - R) / (pts.length - 1); }, y = function (v) { return T + (mx - v) * (H - T - B) / (mx - mn); };
    var d = pts.map(function (v, k) { return (k ? 'L' : 'M') + x(k).toFixed(1) + ' ' + y(v).toFixed(1); }).join('');
    var ticks = [mx - pad, (mx + mn) / 2, mn + pad].map(function (v) { return Math.round(v * (o.dg ? 10 : 1)) / (o.dg ? 10 : 1); }).filter(function (v, k, a) { return a.indexOf(v) === k; });
    var i = charts.push({ pts: pts, dates: dates || [], suf: suf, dg: o.dg == null ? 2 : o.dg, W: W, L: L, R: R }) - 1;
    var col = o.color || 'var(--win)', hex = o.hex || '#34d399', gid = 'ex' + i;
    return '<div class="chart" data-ex="' + i + '"><svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="' + esc(o.label + ', now ' + pts[pts.length - 1] + suf + ', ' + pts.length + ' points') + '">' +
      '<defs><linearGradient id="' + gid + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="' + hex + '" stop-opacity=".22"/><stop offset="1" stop-color="' + hex + '" stop-opacity="0"/></linearGradient></defs>' +
      ticks.map(function (v) { return '<line class="gl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(v).toFixed(1) + '" y2="' + y(v).toFixed(1) + '" vector-effect="non-scaling-stroke"/>'; }).join('') +
      '<line class="zl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(base).toFixed(1) + '" y2="' + y(base).toFixed(1) + '" vector-effect="non-scaling-stroke"/>' +
      '<path d="' + d + 'L' + x(pts.length - 1).toFixed(1) + ' ' + y(base).toFixed(1) + 'L' + L + ' ' + y(base).toFixed(1) + 'Z" fill="url(#' + gid + ')"/>' +
      '<path d="' + d + '" fill="none" stroke="' + col + '" stroke-width="2.2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>' +
      '<line class="hx" x1="0" x2="0" y1="' + T + '" y2="' + (H - B) + '" stroke="var(--dim)" stroke-width="1" vector-effect="non-scaling-stroke" opacity="0"/></svg>' +
      ticks.map(function (v) { return '<span class="yl" style="top:' + (y(v) / H * 100).toFixed(2) + '%">' + (v > 0 && o.signed ? '+' : '') + v + esc(suf) + '</span>'; }).join('') +
      '<div class="xl"><span>' + esc(dates && dates[0] ? day(dates[0]) : 'First pick') + '</span><span>' + esc(dates && dates[dates.length - 1] ? day(dates[dates.length - 1]) : 'Latest') + '</span></div><div class="tip" hidden></div></div>';
  }
  function hook(root) {
    root.querySelectorAll('.chart[data-ex]').forEach(function (c) {
      var m = charts[+c.getAttribute('data-ex')], svg = c.querySelector('svg'), tip = c.querySelector('.tip'), hx = c.querySelector('.hx');
      function show(cx) {
        var b = svg.getBoundingClientRect(), fx = (cx - b.left) / b.width, n = m.pts.length;
        var k = Math.max(0, Math.min(n - 1, Math.round((fx * m.W - m.L) / (m.W - m.L - m.R) * (n - 1)))), sx = m.L + k * (m.W - m.L - m.R) / (n - 1);
        hx.setAttribute('x1', sx); hx.setAttribute('x2', sx); hx.setAttribute('opacity', '.6');
        tip.hidden = false; tip.style.left = Math.max(40, Math.min(b.width - 40, sx / m.W * b.width)) + 'px'; tip.style.top = '40px';
        tip.innerHTML = (+m.pts[k]).toFixed(m.dg) + esc(m.suf) + (m.dates[k] ? '<br><span class="dim small">' + day(m.dates[k]) + '</span>' : '');
      }
      c.addEventListener('mousemove', function (e) { show(e.clientX); });
      c.addEventListener('touchmove', function (e) { if (e.touches[0]) show(e.touches[0].clientX); }, { passive: true });
      c.addEventListener('mouseleave', function () { tip.hidden = true; hx.setAttribute('opacity', '0'); });
    });
  }
  function tbl(rows, first, o) {
    o = o || {};
    if (!rows.length) return '<div class="empty small">No graded picks in this range.</div>';
    var anySmall = rows.some(function (r) { return !A.pctOk(r.picks); });
    return '<div class="tw"><table class="mini stk"><thead><tr><th class="l s1">' + first + '</th><th class="s2">Picks</th><th class="s2">Record</th><th class="hm s2">Win %</th><th class="s5">Units</th><th class="s6">ROI</th><th class="hm s2">Avg odds</th></tr></thead><tbody>' +
      rows.slice(0, o.limit || 99).map(function (r) {
        return '<tr' + (!A.pctOk(r.picks) ? ' style="opacity:.62"' : '') + '><td class="l s1">' + esc(o.label ? o.label(r.key) : r.key) + '</td><td class="s2" data-s="' + (r.picks === 1 ? 'pick' : 'picks') + '">' + fmt(r.picks) + '</td><td class="s2">' + rec(r) + '</td><td class="hm s2' + (A.pctOk(r.w + r.l) ? '' : ' s0') + '" data-s="won">' + pctCell(r.win_pct, r.w + r.l) + '</td><td class="s5">' + sgn(r.net, 2) + '</td><td class="s6">' + roiCell(r.roi, r.w + r.l) + '</td><td class="hm s2 s4" data-l="avg">' + odds(r.avg_odds) + '</td></tr>';
      }).join('') + '</tbody></table></div>' + (anySmall ? '<p class="note" style="padding:0 16px 10px;margin:0">Win % and ROI are hidden on rows under ' + A.MIN.pct + ' decided picks: too few to mean anything.</p>' : '');
  }

  // ---------- public block: stake note, badges, share ----------
  function badges(p) {
    var s = p.summary || {}, o = p.overview || {}, a = p.advanced || {}, clv = a.clv || {}, st = o.streaks || {}, out = [];
    var r90 = s.r90 || {};
    if ((o.picks || 0) >= 100) out.push(['100+ graded picks', 'A sample large enough to judge: ' + fmt(o.picks) + ' graded picks.']);
    if ((o.picks || 0) >= 100 && o.roi > 0) out.push(['Positive ROI over 100+ picks', 'ROI ' + o.roi.toFixed(1) + '% on ' + fmt(o.picks) + ' graded picks.']);
    if ((r90.picks || 0) >= 30 && r90.net > 0) out.push(['Profitable last 90 days', sgnText(r90.net) + ' units on ' + fmt(r90.picks) + ' picks.']);
    if ((st.longest_win || 0) >= 10) out.push(['10+ win streak', 'Longest run: ' + st.longest_win + ' wins in a row.']);
    if ((clv.n || 0) >= 30 && clv.avg_pts > 0 && clv.beat_pct > 50) out.push(['Beats the closing line', 'Beat the close on ' + clv.beat_pct + '% of ' + fmt(clv.n) + ' picks with a closing line.']);
    if ((s.months_up || 0) >= 3) out.push(['3+ profitable months', s.months_up + ' of ' + s.months + ' months in profit.']);
    return out;
  }
  function sgnText(v) { return (v > 0 ? '+' : '') + Number(v).toFixed(2); }
  function shareUrl() {
    var c = document.querySelector('link[rel="canonical"]'), base = (c && c.href) || (location.origin + location.pathname + (location.search || ''));
    return base.split('#')[0];
  }
  function shareState() {
    var q = []; if (S.from) q.push('from=' + S.from); if (S.to) q.push('to=' + S.to); if (S.period !== 'M') q.push('per=' + S.period); if (S.roll !== 50) q.push('roll=' + S.roll);
    return q.length ? '#explore?' + q.join('&') : '#explore';
  }
  function cardPng(p) {
    var s = p.summary || {}, o = p.overview || {}, cv = document.createElement('canvas'); cv.width = 1200; cv.height = 630;
    var g = cv.getContext('2d'); g.fillStyle = '#070d17'; g.fillRect(0, 0, 1200, 630); g.fillStyle = '#10243a'; g.fillRect(0, 0, 1200, 8);
    g.fillStyle = '#e8eef6'; g.font = '700 54px system-ui, sans-serif'; g.fillText(String(s.name || ('Handicapper #' + (s.id || '').slice(0, 6).toUpperCase())).slice(0, 28), 60, 130);
    g.fillStyle = '#8aa0b8'; g.font = '500 26px system-ui, sans-serif'; g.fillText('Independently graded record  |  tracked since ' + day(s.first_pick), 60, 178);
    var items = [[rec(o), 'Record'], [(o.net > 0 ? '+' : '') + Number(o.net || 0).toFixed(2) + 'u', 'Units'], [A.pctOk((o.w || 0) + (o.l || 0)) && o.roi != null ? (o.roi > 0 ? '+' : '') + o.roi.toFixed(1) + '%' : 'n/a', 'ROI'], [A.pctOk((o.w || 0) + (o.l || 0)) && o.win_pct != null ? o.win_pct.toFixed(1) + '%' : 'n/a', 'Win %']];
    items.forEach(function (it, i) { var x = 60 + i * 280; g.fillStyle = '#122338'; g.fillRect(x, 250, 250, 170); g.fillStyle = (i === 1 && o.net < 0) ? '#f87171' : (i === 1 ? '#34d399' : '#e8eef6'); g.font = '700 46px system-ui, sans-serif'; g.fillText(it[0], x + 20, 335); g.fillStyle = '#8aa0b8'; g.font = '500 24px system-ui, sans-serif'; g.fillText(it[1], x + 20, 385); });
    g.fillStyle = '#8aa0b8'; g.font = '500 24px system-ui, sans-serif'; g.fillText(fmt(o.picks) + ' graded picks  |  stake: not posted  |  ' + (A.tier(o.picks || 0) === 'small' ? 'small sample' : A.tier(o.picks || 0) + ' record'), 60, 480);
    g.fillStyle = '#e4c37a'; g.font = '700 30px system-ui, sans-serif'; g.fillText('Handicapper Watchdog', 60, 570); g.fillStyle = '#8aa0b8'; g.font = '500 22px system-ui, sans-serif'; g.fillText(shareUrl().replace(/^https?:\/\//, ''), 60, 600);
    return cv.toDataURL('image/png');
  }
  function publicBlock(p) {
    var a = p.advanced || {}, clv = a.clv || {}, o = p.overview || {}, bs = badges(p);
    var coverage = o.picks ? (clv.n ? clv.n + ' of ' + fmt(o.picks) + ' graded picks (' + (100 * clv.n / o.picks).toFixed(0) + '%) have a closing line' : 'Not shown: too few of these picks have a closing price') : 'n/a';
    var t = A.tier(o.picks || 0), tn = { established: 'Established: 100 or more graded picks.', developing: 'Developing: 20 to 99 graded picks, results can still swing a lot.', small: 'Small sample: under 20 graded picks, percentages are not shown below ' + A.MIN.pct + ' decided picks.' }[t];
    return '<div class="g2">' + panel('Stake and sample', '<div class="pb">' + facts([['Stake / unit size', '<span class="dim">Not posted</span>'], ['Units', 'As posted: 1 unit per pick unless the post gave a price'], ['Closing line coverage', esc(coverage)], ['Sample', esc(tn)]]) +
      '<p class="note" style="margin:10px 0 0">Tracked accounts rarely post what they stake, so Watchdog never guesses it. Units use the posted price at 1 unit risked; picks without a price count in the record, not in units.</p></div>') +
      panel('Badges', '<div class="pb">' + (bs.length ? '<ul class="facts">' + bs.map(function (b) { return '<li><span><b>' + esc(b[0]) + '</b><br><span class="dim small">' + esc(b[1]) + '</span></span></li>'; }).join('') + '</ul>' : '<p class="muted small" style="margin:0">No badges yet. They are earned from objective rules such as 100+ graded picks or a profitable last 90 days.</p>') + '<p class="note" style="margin:10px 0 0">Badges follow fixed rules on the graded record. They are not paid for and not awarded by hand.</p></div>') + '</div>';
  }
  function shareBar() {
    return '<div class="ex-share" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 14px"><button class="btn sm" id="ex-share" type="button">Share this profile</button><button class="btn sm ghost" id="ex-card" type="button">Download share card</button>' +
      '<input id="ex-url" readonly aria-label="Profile link" value="' + esc(shareUrl()) + '" style="flex:1;min-width:220px;max-width:480px"><span class="muted small" id="ex-msg" role="status"></span>' +
      '<span id="hwd-embed-slot" data-hwd-embed-id="' + esc(S.id) + '" data-hwd-embed-url="' + esc(shareUrl()) + '" hidden></span></div>';
  }

  // ---------- Pro block ----------
  function lockedBlock() {
    var items = [['Global date range', 'Every panel recomputes for the dates you pick'], ['Daily, weekly, monthly, yearly', 'Period table from the pick ledger'], ['Drawdown and underwater chart', 'Peak to trough, longest time under water'],
      ['Rolling 10 / 25 / 50 / 100', 'Win rate over each run of picks'], ['Streak history by category', 'Best, worst and current run in each sport, bet type and side'], ['Team drill-down', 'Every pick on one team, by bet type'], ['Profit factor and volatility', 'Plus biggest win, biggest loss, average odds on wins and losses']];
    return '<section class="prolock" id="explore-lock" style="margin-top:12px"><div><span class="lock">Watchdog Pro</span><h2>Slice this record any way you like</h2><p class="muted">The record, units, ROI, 7 and 30 day form and the 10 latest graded picks stay free. Pro shows every split and recomputes the whole profile from the full graded pick log.</p></div><ul>' +
      items.map(function (i) { return '<li><b>' + i[0] + '</b><span>' + i[1] + '</span></li>'; }).join('') + '</ul><a class="btn pro" data-offer="profile_explore_lock" href="pricing.html' + (S && S.id ? '?profile=' + encodeURIComponent(S.id) : '') + '">View Watchdog Pro</a></section>';
  }
  function controls(asc) {
    var first = asc.length ? asc[0].d : '', last = asc.length ? asc[asc.length - 1].d : '';
    return '<div class="fbar ex-bar" style="grid-template-columns:repeat(2,1fr) auto"><div class="fld"><label for="ex-from">From</label><input id="ex-from" type="date" min="' + first + '" max="' + last + '" value="' + esc(S.from) + '"></div>' +
      '<div class="fld"><label for="ex-to">To</label><input id="ex-to" type="date" min="' + first + '" max="' + last + '" value="' + esc(S.to) + '"></div>' +
      '<div class="fld"><label>Quick range</label><div class="tabs" id="ex-quick">' + [['', 'All'], ['30', '30d'], ['90', '90d'], ['365', '1y']].map(function (q) { return '<button class="tab" type="button" data-q="' + q[0] + '">' + q[1] + '</button>'; }).join('') + '</div></div></div>' +
      '<div class="fbar ex-bar" style="grid-template-columns:1fr 1fr"><div class="fld"><label>Period</label><div class="tabs" id="ex-per">' + A.PERIODS.map(function (x) { return '<button class="tab' + (S.period === x[0] ? ' on' : '') + '" type="button" data-per="' + x[0] + '">' + x[1] + '</button>'; }).join('') + '</div></div>' +
      '<div class="fld"><label>Rolling window (picks)</label><div class="tabs" id="ex-roll">' + A.ROLL_WINDOWS.map(function (n) { return '<button class="tab' + (S.roll === n ? ' on' : '') + '" type="button" data-roll="' + n + '">' + n + '</button>'; }).join('') + '</div></div></div>';
  }
  function renderResults() {
    charts = [];
    var a = A.range(S.asc, S.from, S.to), box = document.getElementById('ex-out'); if (!box) return;
    if (S.from && S.to && S.from > S.to) {
      box.innerHTML = '<div class="empty" role="alert">Choose an end date on or after the start date.</div>';
      return;
    }
    if (!a.length) { box.innerHTML = '<div class="empty" style="padding:30px">No graded picks between these dates.</div>'; return; }
    var R = A.analyze(a, { roll: S.roll, period: S.period }), s = R.summary, eq = R.eq, st = R.streaks, h = '';
    var many = s.w + s.l;
    var pf = s.profit_factor == null ? (s.w ? '<span class="dim" title="No losing units in this range">no losses</span>' : NA) : (many >= A.MIN.profit_factor ? s.profit_factor.toFixed(2) : '<span class="dim" title="Needs ' + A.MIN.profit_factor + ' decided picks">n&lt;' + A.MIN.profit_factor + '</span>');
    h += '<p class="muted small" style="margin:12px 0 8px">' + fmt(a.length) + ' graded picks from ' + day(a[0].d) + ' to ' + day(a[a.length - 1].d) + (S.from || S.to ? ' (filtered)' : ' (all time)') + '</p>';
    h += kpis([[rec(s), 'Record'], [sgn(s.net, 2), 'Units'], [roiCell(s.roi, many), 'ROI'], [pctCell(s.win_pct, many), 'Win %'], [fmt(s.picks), 'Graded picks'], [odds(s.avg_odds), 'Avg odds'], [odds(s.avg_odds_win), 'Avg odds on wins'], [odds(s.avg_odds_loss), 'Avg odds on losses']]);
    h += kpis([[pf, 'Profit factor'], [many >= A.MIN.volatility ? (s.volatility == null ? NA : s.volatility.toFixed(2)) : '<span class="dim">n&lt;' + A.MIN.volatility + '</span>', 'Volatility per pick'], [sgn(s.big_win, 2), 'Biggest win'], [sgn(s.big_loss, 2), 'Biggest loss'],
      [many >= A.MIN.drawdown ? sgn(eq.max_drawdown, 2) : '<span class="dim">n&lt;' + A.MIN.drawdown + '</span>', 'Max drawdown'], [st.current_label ? '<span class="' + (st.cur > 0 ? 'pos' : 'neg') + '">' + st.current_label + '</span>' : NA, 'Current streak'], ['<span class="dim">Not posted</span>', 'Avg stake'], [fmt(s.unpriced), 'Picks without a price']]);
    var eqc = lineChart(eq.pts, eq.dates, { label: 'Cumulative units', suf: 'u', signed: 1, color: eq.final >= 0 ? 'var(--win)' : 'var(--loss)', hex: eq.final >= 0 ? '#34d399' : '#f87171' });
    var ddc = many >= A.MIN.drawdown ? lineChart(eq.dd, eq.dates, { label: 'Drawdown from peak', suf: 'u', color: 'var(--loss)', hex: '#f87171', h: 160, empty: 'Not enough picks.' }) : '<div class="empty small">Drawdown needs at least ' + A.MIN.drawdown + ' decided picks (this range has ' + many + ').</div>';
    h += '<div class="g2">' + panel('Cumulative units', '<div class="pb">' + eqc + '</div>', '<span class="muted small">1 unit per priced pick</span>') +
      panel('Drawdown (underwater)', '<div class="pb">' + ddc + '<p class="note">Units below the running peak. Worst ' + sgn(eq.max_drawdown, 2, 'u') + ', longest stretch under water ' + fmt(eq.longest_underwater_picks) + ' picks' + (eq.underwater_now ? ', still under water now' : ', at a new high now') + '.</p></div>') + '</div>';
    var ro = R.rolling;
    h += panel('Rolling win rate, last ' + S.roll + ' decided picks', '<div class="pb">' + (ro.pts.length >= 2 ? lineChart(ro.pts, ro.dates, { label: 'Rolling win rate', suf: '%', dg: 1, base: 50, h: 200, color: 'var(--pro)', hex: '#e4c37a' }) + '<p class="note">Win rate over each run of ' + S.roll + ' decided picks (pushes skipped). Latest ' + ro.pts[ro.pts.length - 1].toFixed(1) + '%.</p>' : '<div class="empty small">Needs at least ' + S.roll + ' decided picks for a ' + S.roll + ' pick window: this range has ' + ro.have + '. Try a shorter window.</div>') + '</div>');
    var per = R.periods, plab = (A.PERIODS.filter(function (x) { return x[0] === S.period; })[0] || [])[1] || '';
    h += panel(plab + ' results', tbl(per.slice().reverse(), 'Period', { limit: 60, label: function (k) { return /^\d{4}-\d{2}$/.test(k) ? mlabel(k) : /^\d{4}-\d{2}-\d{2}$/.test(k) ? (S.period === 'W' ? 'Week of ' : '') + day(k) : k; } }), '<span class="muted small">By Pacific game date' + (per.length > 60 ? ', latest 60 shown' : '') + '</span>');
    h += '<div class="g2">' + panel('By sport', tbl(R.sport, 'Sport')) + panel('By bet type', tbl(R.market, 'Market')) + '</div>' +
      '<div class="g2">' + panel('Favorites and underdogs', tbl(R.side, 'Side')) + panel('By odds range', tbl(R.odds, 'Price')) + '</div>' +
      '<div class="g2">' + panel('After a win or a loss', tbl(R.after, 'Situation')) + panel('By day of the week', tbl(R.weekday, 'Day')) + '</div>';
    var sb = R.streaksBy;
    h += panel('Streak history by category', sb.length ? '<div class="tw"><table class="mini stk"><thead><tr><th class="l s1">Category</th><th class="s2">Picks</th><th class="s2">Best run</th><th class="s2">Worst run</th><th class="s5">Now</th><th class="s6">Last 10</th></tr></thead><tbody>' +
      sb.sort(function (x, y) { return y.picks - x.picks; }).slice(0, 24).map(function (r) { return '<tr><td class="l s1">' + esc({ sport: 'Sport', market: 'Bet type', side: 'Side' }[r.cat] + ': ' + r.key) + '</td><td class="s2" data-s="picks">' + fmt(r.picks) + '</td><td class="s2" data-l="best"><span class="pos">W' + r.best + '</span></td><td class="s2 s4" data-l="worst"><span class="neg">L' + (-r.worst) + '</span></td><td class="s5">' + (r.current_label ? '<span class="' + (r.cur > 0 ? 'pos' : 'neg') + '">' + r.current_label + '</span>' : NA) + '</td><td class="s6">' + esc(r.last10 || 'n/a') + '</td></tr>'; }).join('') + '</tbody></table></div>' :
      '<div class="empty small">Streaks by category need at least ' + A.MIN.streak + ' decided picks in a group.</div>', '<span class="muted small">' + A.MIN.streak + '+ decided picks</span>');
    var tl = A.teamList(a).filter(function (t) { return t.picks >= A.MIN.team; });
    h += panel('Team drill-down', '<div class="fbar ex-bar" style="grid-template-columns:1fr"><div class="fld"><label for="ex-team">Team backed (' + A.MIN.team + '+ picks)</label><select id="ex-team"><option value="">Choose a team</option>' + tl.map(function (t) { return '<option' + (t.team === S.team ? ' selected' : '') + ' value="' + esc(t.team) + '">' + esc(t.team) + ' (' + t.picks + ')</option>'; }).join('') + '</select></div></div><div id="ex-teamout"></div>',
      '<span class="muted small">A pick backs a team when the pick text starts with its name</span>');
    h += '<p class="note">Home and away, closing line value and conference splits are measured on the whole record at build time and do not move with the date range; they are shown in the sections above.</p>';
    box.innerHTML = h; hook(box); teamOut();
  }
  function teamOut() {
    var el = document.getElementById('ex-teamout'); if (!el) return;
    if (!S.team) { el.innerHTML = '<div class="empty small">Pick a team to see every graded pick that backed it in this date range.</div>'; return; }
    var d = A.teamDrill(A.range(S.asc, S.from, S.to), S.team);
    if (!d.picks) { el.innerHTML = '<div class="empty small">No picks on this team in this range.</div>'; return; }
    el.innerHTML = '<div class="pb"><p class="muted small" style="margin:0 0 8px">' + fmt(d.picks) + ' picks · ' + rec(d) + ' · ' + sgn(d.net, 2) + ' units · ROI ' + roiCell(d.roi, d.w + d.l) + '</p></div>' + tbl(d.by_market, 'Bet type');
  }
  function bind(box) {
    var g = function (id) { return document.getElementById(id); };
    function apply() { S.from = g('ex-from').value; S.to = g('ex-to').value; markQuick(); renderResults(); sync(); }
    function sync() { var u = g('ex-url'); if (u) u.value = shareUrl() + shareState(); try { history.replaceState(null, '', location.pathname + location.search + shareState()); } catch (e) {} }
    function markQuick() { [].forEach.call(box.querySelectorAll('#ex-quick .tab'), function (b) { b.classList.toggle('on', false); }); }
    g('ex-from').addEventListener('change', apply); g('ex-to').addEventListener('change', apply);
    box.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      if (b.hasAttribute('data-q')) {
        var q = b.getAttribute('data-q'), last = S.asc.length ? S.asc[S.asc.length - 1].d : '';
        S.to = ''; S.from = q && last ? new Date(Date.parse(last + 'T12:00:00Z') - (+q - 1) * 864e5).toISOString().slice(0, 10) : '';
        g('ex-from').value = S.from; g('ex-to').value = ''; [].forEach.call(box.querySelectorAll('#ex-quick .tab'), function (x) { x.classList.toggle('on', x === b); }); renderResults(); sync();
      } else if (b.hasAttribute('data-per')) { S.period = b.getAttribute('data-per'); [].forEach.call(box.querySelectorAll('#ex-per .tab'), function (x) { x.classList.toggle('on', x === b); }); renderResults(); sync(); }
      else if (b.hasAttribute('data-roll')) { S.roll = +b.getAttribute('data-roll'); [].forEach.call(box.querySelectorAll('#ex-roll .tab'), function (x) { x.classList.toggle('on', x === b); }); renderResults(); sync(); }
    });
    box.addEventListener('change', function (e) { if (e.target.id === 'ex-team') { S.team = e.target.value; teamOut(); } });
  }
  function readHash() {
    var m = /^#explore\?(.*)$/.exec(location.hash); if (!m) return;
    var params = new URLSearchParams(m[1]);
    ['from', 'to'].forEach(function (key) {
      var v = params.get(key);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) return;
      var stamp = Date.parse(v + 'T00:00:00Z');
      if (Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0, 10) === v) S[key] = v;
    });
    var period = params.get('per'), roll = Number(params.get('roll'));
    if (/^[DWMYA]$/.test(period)) S.period = period;
    if (A.ROLL_WINDOWS.indexOf(roll) >= 0) S.roll = roll;
  }

  // ---------- mount ----------
  function mount() {
    var host = document.getElementById('explore'), p = S.p; if (!host || !p) return;
    var pro = !!S.ledger;
    // Keep the phone's section toggle and its listener when the ledger arrives.
    var heading = host.querySelector('.sech');
    host.innerHTML = '<div class="sech"><h2>Explore the record</h2><span class="muted small">' + (pro ? 'Watchdog Pro' : 'Free: stake, badges, share. Pro: full slicing') + '</span></div>' + shareBar() + publicBlock(p) +
      (pro ? (S.demo ? '<div class="disclosure" style="margin:12px 0"><b>Preview demo ledger</b><p class="muted">This is a synthetic ledger generated in the browser for layout testing on localhost. It is not this account\'s picks.</p></div>' : '') +
        '<div class="panel" style="margin-top:12px">' + controls(S.asc) + '<div class="pb" id="ex-out"></div></div>' : lockedBlock());
    var g = function (id) { return document.getElementById(id); }, msg = function (t) { var m = g('ex-msg'); if (m) m.textContent = t; };
    if (heading) {
      var next = host.querySelector('.sech');
      heading.querySelector('.muted').textContent = next.querySelector('.muted').textContent;
      next.replaceWith(heading);
    }
    if (/^#explore(?:\?|$)/.test(location.hash)) g('ex-url').value = shareUrl() + shareState();
    g('ex-share').onclick = function () {
      var url = g('ex-url').value;
      if (navigator.share) navigator.share({ title: document.title, url: url }).catch(function () {});
      else if (navigator.clipboard) navigator.clipboard.writeText(url).then(function () { msg('Link copied.'); }, function () { g('ex-url').select(); msg('Press Ctrl+C to copy.'); });
      else { g('ex-url').select(); msg('Press Ctrl+C to copy.'); }
    };
    g('ex-card').onclick = function () { var a = document.createElement('a'); a.href = cardPng(p); a.download = 'watchdog-' + S.id + '.png'; document.body.appendChild(a); a.click(); a.remove(); msg('Share card saved.'); };
    if (pro) { bind(g('ex-out').parentNode); renderResults(); }
  }
  function addNav() {
    var nav = document.getElementById('snav'); if (!nav || nav.querySelector('a[href$="#explore"]')) return;
    var a = document.createElement('a'); a.className = 'tab'; a.href = location.pathname + location.search + '#explore'; a.textContent = 'Explore'; a.style.cssText = 'display:inline-flex;align-items:center';
    nav.appendChild(a);
  }
  function onProfile(e) {
    S.p = e.detail.p; S.id = e.detail.id; S.ledger = null; S.asc = [];
    var all = document.querySelectorAll('section.sec'), last = all[all.length - 1]; if (!last || document.getElementById('explore')) return;
    /* placed after every original section so the original header, cards, charts and ledger keep their live look */
    var sec = document.createElement('section'); sec.className = 'sec'; sec.id = 'explore'; last.after(sec); addNav();
    readHash();
    if (isLocal && /[?&]demo=pro(&|$)/.test(location.search)) { S.demo = true; S.ledger = demoLedger(S.p, S.id); S.asc = A.asc(S.ledger, true); }
    mount();
  }
  function onLedger(e) { S.ledger = e.detail.ledger || []; S.asc = A.asc(S.ledger, true); S.demo = false; mount(); }
  document.addEventListener('hwd:profile', onProfile);
  document.addEventListener('hwd:ledger', onLedger);
  window.HWDExplore = { state: S, demoLedger: demoLedger, badges: badges, cardPng: cardPng };
})();
