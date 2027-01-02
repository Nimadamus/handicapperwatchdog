(function () {
  'use strict';
  var root = document.getElementById('prof');
  var id = document.body.getAttribute('data-cid') || new URLSearchParams(location.search).get('id') || '';
  var PRO = 'pricing.html' + (/^[a-f0-9]{10}$/.test(id) ? '?profile=' + id : '');
  function proUrl(slot) {
    var sep = PRO.indexOf('?') >= 0 ? '&' : '?';
    return PRO + (slot ? sep + 'from=' + encodeURIComponent(slot) : '') + '#plans';
  }
  function freshPend(p) {
    var b = p && p.pend;
    if (!b || !(b.n > 0)) return null;
    var age = Date.now() - Date.parse(b.at);
    if (!(age >= 0 && age < 54e5)) return null;
    return { n: +b.n, t: +(b.t || 0), k: b.t > 0 ? +b.t : +b.n };
  }
  // Conversion preview (off unless ?conv=1 was opened once on this device, ?conv=0 clears): the Pro prompt built from this profile's own real counts.
  var CONV = (function () { try { var q = /[?&]conv=(\d)/.exec(location.search); if (q) { q[1] === '1' ? localStorage.setItem('hwd_conv', '1') : localStorage.removeItem('hwd_conv'); } return localStorage.getItem('hwd_conv') === '1'; } catch (e) { return /[?&]conv=1/.test(location.search); } })();
  // Small screens: the record tiles come before the Pro box.
  function recordFirst() {
    var hero = root.querySelector('.phero'), stats = root.querySelector('.phero + .kpis');
    var offer = hero && hero.querySelector('.unl');
    if (!window.matchMedia || !stats || !offer) return;
    var narrow = matchMedia('(max-width:900px)');
    function placeOffer() {
      offer.classList.toggle('unl-below', narrow.matches);
      if (narrow.matches) stats.after(offer);
      else hero.appendChild(offer);
    }
    placeOffer();
    if (narrow.addEventListener) narrow.addEventListener('change', placeOffer);
    else narrow.addListener(placeOffer);
  }
  function compareWindows(s) {
    var r = s.r30;
    if (!r || !Number.isFinite(s.roi) || !Number.isFinite(r.roi) ||
        !Number.isInteger(r.picks) || r.picks < 20 || !(s.picks > r.picks)) return '';
    var delta = r.roi - s.roi;
    var contrast = r.roi * s.roi < 0 ? 'The two periods have opposite signs. ' : '';
    var text = Math.abs(delta) < .005 ? 'The displayed ROI is the same.' :
      'Recent ROI is ' + Math.abs(delta).toFixed(2) + ' percentage points ' + (delta > 0 ? 'higher.' : 'lower.');
    return '<details class="proSample recordWindow" data-sample="period"><summary>Compare the last 30 days with all ' + fmt(s.picks) + ' grades</summary>' +
      '<div class="windowGrid"><div>Full record<b>' + sgn(s.roi,2,'%') + '</b>' + fmt(s.picks) + ' grades</div>' +
      '<div>Last 30 days<b>' + sgn(r.roi,2,'%') + '</b>' + fmt(r.picks) + ' grades</div></div>' +
      '<p>' + contrast + text + ' The full record includes these recent grades.</p>' +
      '<p>Which sports and prices moved the result? Open the full log and filter it by date, sport or odds.</p>' +
      '<a class="btn ghost full" data-offer="period" href="' + PRO + '">Explore Pro for ' + esc(s.name || 'this record') + '</a></details>';
  }
  function convUnl(p, o, L) {
    var total = +o.picks || 0, more = Math.max(0, total - L.length);
    var label = esc(p.summary.name || 'this account');
    var fp = freshPend(p);
    var rows = L.slice(0, 10);
    var head = fp
      ? label + ' has ' + fmt(fp.k) + ' upcoming pick' + (fp.k === 1 ? '' : 's') + (fp.t > 0 ? ' today' : '')
      : (more ? 'You\u2019ve seen ' + fmt(L.length) + ' of ' + fmt(total) + ' graded picks' : 'Track ' + label + ' & live board picks');
    var sub = fp
      ? 'See their selections before game time and investigate their complete graded history' + (more ? ' (' + fmt(more) + ' additional graded picks + full splits).' : ' and supported breakdowns.')
      : (more ? 'Unlock the remaining ' + fmt(more) + ' selections, detailed betting breakdowns and upcoming picks from ' + label + ' — plus thousands of other tracked accounts across the internet.' : 'All ' + fmt(total) + ' graded picks for ' + label + ' are shown below. Watchdog Pro adds upcoming picks before game time, supported breakdowns and thousands of tracked accounts.');
    var pendPreview = '';
    if (fp) {
      var bars = '';
      for (var i = 0; i < Math.min(3, fp.k); i++) bars += '<div class="lockrow"><i></i><i></i><i></i></div>';
      pendPreview = '<div class="unl-pendbox" aria-hidden="true"><span>Locked before scheduled start</span><div class="lockrows">' + bars + '</div></div>';
    }
    var ctaText = fp
      ? 'Unlock Upcoming Picks & Full History →'
      : (more ? 'Unlock Full History & Upcoming Picks →' : 'Unlock Live Board & Breakdowns →');
    return '<div class="unl" style="display:none"><span class="lock">Watchdog Pro</span><b>' + head + '</b><p>' + sub + '</p>' +
      pendPreview +
      '<p class="unl-live small" id="unlLiveBoard" hidden></p>' +
      '<ul class="unl-benefits">' +
        '<li><b>Eligible live pending picks</b> before scheduled game start</li>' +
        '<li><b>Complete graded pick logs</b> (' + (total ? fmt(total) + ' picks on this account' : 'every established account') + ')</li>' +
        '<li><b>Sport, market, odds &amp; date splits</b> — click any row to inspect exact picks</li>' +
        '<li><b>Daily watchlist dashboard</b> + optional morning results email</li>' +
      '</ul>' +
      '<a class="btn pro full" data-offer="profile_history" href="' + proUrl('profile_history') + '">' + ctaText + '</a>' +
      '<p class="small"><b>$49.99/month</b> (cancel anytime) or <b>$499 lifetime</b>. <a href="betting-board.html" style="color:var(--pro,#5cc8ff);text-decoration:underline">Preview the betting board</a></p>' +
      '<form class="unl-lead" id="hwdFreeCapperAlert" data-cid="' + esc(p.summary.id || '') + '" novalidate>' +
        '<span class="unl-lead-t">Not ready for Pro? Get ' + label + '\'s verified weekly results free:</span>' +
        '<div class="unl-lead-row"><input type="email" name="email" autocomplete="email" placeholder="you@example.com" aria-label="Email for free weekly graded results" required>' +
        '<input type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px">' +
        '<button type="submit" class="btn sm ghost">Track free</button></div>' +
        '<span class="unl-lead-msg small muted" role="status" aria-live="polite"></span>' +
      '</form>' +
      compareWindows(p.summary) +
      (rows.length ? '<details class="proSample" data-sample="profile"><summary>Try filtering ' + rows.length + ' public results</summary><div class="sampleTabs"><button type="button" data-outcome="all" aria-pressed="true">All</button><button type="button" data-outcome="W" aria-pressed="false">Wins</button><button type="button" data-outcome="L" aria-pressed="false">Losses</button></div><div class="sampleRows">' +
        rows.map(function (r) { return '<div data-result="' + esc(r.r) + '"><span>' + esc(r.sp || '') + ' · ' + esc(r.pk || r.m || '') + '</span><strong>' + esc(r.r) + '</strong></div>'; }).join('') +
        '</div><p role="status">' + rows.length + ' public results</p></details>' : '') + '</div>';
  }
  function loadLiveBoardCounts() {
    var el = document.getElementById('unlLiveBoard');
    if (!el || PRO_ON) return;
    var api = (window.HWD && HWD.api) || '';
    var fetchPreview = function (url) {
      return fetch(url, { credentials: 'omit', cache: 'no-cache' }).then(function (r) { if (!r.ok) throw Error('counts'); return r.json(); });
    };
    (api ? fetchPreview(api + '/api/public/board-preview').catch(function () { return fetchPreview('data/board-preview.json'); })
         : fetchPreview('data/board-preview.json'))
      .then(function (d) {
        if (!el || PRO_ON || !d || !d.totals) return;
        var picks = +d.totals.picks || 0, games = +d.totals.games || 0, accts = +d.totals.accounts || 0;
        if (picks > 0) {
          el.innerHTML = '<span class="statusdot"></span>Live on Watchdog Pro now: <b>' + fmt(picks) + ' pending picks</b> across <b>' + fmt(games) + ' upcoming games</b> (' + fmt(accts) + ' tracked accounts).';
          el.hidden = false;
        }
      }).catch(function () {});
  }
  // The bars hold no pick data: the real rows are only ever served to a signed in Pro member.
  function lockedRows(o, L) {
    var total = +o.picks || 0;
    if (!L.length || total <= L.length) return '';
    var from = fmt(L.length + 1), bar = '';
    for (var i = 0; i < Math.min(4, total - L.length); i++) bar += '<div class="lockrow"><i></i><i></i><i></i></div>';
    return '<div class="lockedPicks" id="lockedPicks"><p><span class="lock">Watchdog Pro</span> <b>' +
      (total === L.length + 1 ? 'Pick #' + from : 'Picks #' + from + ' to #' + fmt(total)) + '</b></p><div class="lockrows" aria-hidden="true">' + bar + '</div></div>';
  }
  document.addEventListener('click', function (e) {
    var button = e.target.closest('[data-outcome]'); if (!button) return;
    var box = button.closest('details'), n = 0;
    box.querySelectorAll('[data-outcome]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === button)); });
    box.querySelectorAll('[data-result]').forEach(function (x) {
      x.hidden = button.dataset.outcome !== 'all' && button.dataset.outcome !== x.dataset.result;
      if (!x.hidden) n++;
    });
    box.querySelector('[role=status]').textContent = n + ' matching public results';
  });
  var fmt = function (n) { return n == null ? 'n/a' : Number(n).toLocaleString('en-US'); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var sgn = function (v, d, suf) { if (v == null) return '<span class="dim">n/a</span>'; var n = +v; return '<span class="' + (n > 0 ? 'pos' : n < 0 ? 'neg' : '') + '">' + (n > 0 ? '+' : '') + n.toFixed(d) + (suf || '') + '</span>'; };
  var pct = function (v) { return v == null ? '<span class="dim">n/a</span>' : (+v).toFixed(1) + '%'; };
  var odds = function (v) { return v == null ? '<span class="dim">n/a</span>' : (v > 0 ? '+' : '') + v; };
  var rec = function (r) { return r.w + '-' + r.l + (r.p ? '-' + r.p : ''); };
  var strk = function (s) { return !s ? '<span class="dim">n/a</span>' : '<span class="' + (s[0] === 'W' ? 'pos' : 'neg') + '">' + esc(s) + '</span>'; };
  var label = function (k) { return esc(String(k).replace('|', ' · ')); };
  var day = function (iso) { return iso ? new Date(iso.length === 10 ? iso + 'T12:00:00Z' : iso).toLocaleDateString('en-US', { timeZone: 'America/Los_Angeles', month: 'short', day: 'numeric', year: 'numeric' }) : 'n/a'; };
  var TIER = { established: ['est', 'Established record', '100 or more graded picks.'], developing: ['dev', 'Developing record', '20 to 99 graded picks. Results can still swing a lot.'], small: ['sm', 'Small sample', 'Under 20 graded picks. Too few to judge skill.'] };

  if (!/^[0-9a-f]{10}$/.test(id)) { root.innerHTML = missing(); return; }
  function completeLedger(data, overview) {
    if (!data || !Array.isArray(data.ledger) || !overview || data.ledger.length !== Number(overview.picks)) return false;
    var counts = { W: 0, L: 0, P: 0 };
    for (var row of data.ledger) {
      if (!row || !Object.prototype.hasOwnProperty.call(counts, row.r)) return false;
      counts[row.r]++;
    }
    return counts.W === overview.w && counts.L === overview.l && counts.P === (overview.p || 0);
  }
  function loadProfile() {
    var ctrl = new AbortController(), timer = setTimeout(function () { ctrl.abort(); }, 12000);
    fetch('data/p/' + id + '.json?v=' + Math.floor(Date.now() / 6e4), {signal: ctrl.signal, cache:'no-cache'}).then(function (r) {
      if (!r.ok) throw Error('profile ' + r.status);
      return r.json();
    }).finally(function () { clearTimeout(timer); }).then(function (p) {
    if (!p || !p.summary || p.summary.id !== id) throw Error('Invalid profile');
    if (!p.gated || !window.HWD) return p;
    return HWD.ready.then(function (st) {
      if (!st.pro) return p;
      return HWD.capper(id).then(function (d) { if (!completeLedger(d, p.overview)) return p; Object.assign(p, d.deep || {}); p.unlocked = true; p.locked = false; return p; }).catch(function () { return p; });
    });
  }).then(render).catch(function (err) {
      var status = err.message === 'profile 404' ? 'Profile not found' : 'Profile temporarily unavailable';
      root.innerHTML = '<div class="empty" role="alert"><h1>' + status +
        '</h1><button type="button" class="btn" id="retryProfile">Retry</button> <a href="cappers.html">Browse rankings</a></div>';
      document.getElementById('retryProfile').onclick = function () {
        this.disabled = true; this.textContent = 'Retrying...'; loadProfile();
      };
    });
  }
  loadProfile();

  function missing() {
    return '<div class="empty" style="padding:70px 20px"><h1 style="font-size:22px;margin-bottom:8px">Profile not available yet</h1><p class="muted">Profiles are built as records come in. This capper may still be in the queue.</p><a class="btn" href="cappers.html">Browse the rankings</a></div>';
  }

  // ---------- blocks ----------
  function panel(title, body, right) { return '<div class="panel"><div class="ph"><h3>' + title + '</h3>' + (right || '') + '</div>' + body + '</div>'; }
  function roiBar(v) {
    if (v == null) return '';
    var w = Math.min(50, Math.abs(v) / 2), c = v >= 0 ? 'var(--win)' : 'var(--loss)';
    return '<span class="rbar" aria-hidden="true"><i style="background:' + c + ';left:' + (v >= 0 ? 50 : 50 - w) + '%;width:' + w + '%"></i></span>';
  }
  function table(rows, first, opts) {
    opts = opts || {};
    rows = (rows || []).filter(function (r) { return r && r.picks; });
    if (opts.sort) rows = rows.slice().sort(function (a, b) { return b.picks - a.picks; });
    if (opts.limit) rows = rows.slice(0, opts.limit);
    if (!rows.length) return '<div class="empty small">Not enough graded picks yet.</div>';
    return '<div class="tw"><table class="mini stk"><thead><tr><th class="l s1">' + first + '</th><th class="s2">Picks</th><th class="s2">Record</th><th class="hm s2">Win %</th><th class="s5">Units</th><th class="s6">ROI</th><th class="hm bc"></th><th class="hm ao s2">Avg odds</th></tr></thead><tbody>' +
      rows.map(function (r) {
        var small = r.picks < 10;
        return '<tr' + (r.dk ? ' class="drill" data-dk="' + esc(r.dk) + '" data-lab="' + esc(first + ': ' + String(r.key).replace('|', ' · ')) + '" tabindex="0" title="See the picks behind this row"' : '') + (small ? ' style="opacity:.62"' : '') + '><td class="l s1">' + label(r.key) + (small ? ' <span class="badge sm" title="Fewer than 10 picks">small</span>' : '') + '</td><td class="s2" data-s="' + (r.picks === 1 ? 'pick' : 'picks') + '">' + fmt(r.picks) + '</td><td class="s2">' + rec(r) +
          '</td><td class="hm s2' + (small ? ' s0' : '') + '" data-s="won">' + (small ? '<span class="dim" title="Fewer than 10 picks: percentage hidden">n&lt;10</span>' : pct(r.win_pct)) + '</td><td class="s5">' + sgn(r.net, 2) + '</td><td class="s6">' + (small ? '<span class="dim" title="Fewer than 10 picks: percentage hidden">n&lt;10</span>' : sgn(r.roi, 1, '%')) + '</td><td class="hm bc" style="padding-left:0">' + (small ? '' : roiBar(r.roi)) + '</td><td class="hm ao s2 s4" data-l="avg">' + odds(r.avg_odds) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  function facts(list) { return '<ul class="facts">' + list.map(function (f) { return '<li><span>' + f[0] + '</span><b class="num">' + f[1] + '</b></li>'; }).join('') + '</ul>'; }
  function dots(list) { return '<div class="dots">' + (list || []).map(function (r) { return '<span class="d ' + (r === 'W' ? 'dw' : r === 'L' ? 'dl' : 'dp') + '">' + r + '</span>'; }).join('') + '</div>'; }

  var charts = [];
  // pts: numbers (nulls dropped from the front); o: {suf, dates, label, zero, digits}
  function chart(pts, first, last, o) {
    o = o || {};
    var dates = o.dates || null;
    if (pts) { var k0 = 0; while (k0 < pts.length && pts[k0] == null) k0++; pts = pts.slice(k0); if (dates) dates = dates.slice(k0); }
    if (!pts || pts.length < 2) return '<div class="empty small">Not enough graded picks to chart yet.</div>';
    var suf = o.suf == null ? 'u' : o.suf, dg = o.digits == null ? 2 : o.digits;
    var i = charts.push({ pts: pts, dates: dates, suf: suf, dg: dg, plain: !!o.plain }) - 1;
    var W = 900, H = 240, L = 44, R = 10, T = 12, B = 26, base = o.zero == null ? 0 : o.zero;
    var mn = Math.min.apply(null, pts.concat(base)), mx = Math.max.apply(null, pts.concat(base)), pad = Math.max(1, (mx - mn) * 0.08); mn -= pad; mx += pad;
    var x = function (k) { return L + k * (W - L - R) / (pts.length - 1); }, y = function (v) { return T + (mx - v) * (H - T - B) / (mx - mn); };
    var ticks = [mx - pad, (mx + mn) / 2, mn + pad].map(function (v) { return Math.round(v); }).filter(function (v, k, a) { return a.indexOf(v) === k; });
    var d = pts.map(function (v, k) { return (k ? 'L' : 'M') + x(k).toFixed(1) + ' ' + y(v).toFixed(1); }).join('');
    var endv = pts[pts.length - 1], up = endv >= base, col = o.plain ? 'var(--pro)' : up ? 'var(--win)' : 'var(--loss)', hex = o.plain ? '#e4c37a' : up ? '#34d399' : '#f87171', gid = 'g' + i;
    var aria = (o.label || 'Cumulative units') + ', now ' + (+endv).toFixed(dg) + suf;
    return '<div class="chart" data-c="' + i + '"><svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="' + esc(aria) + '">' +
      '<defs><linearGradient id="' + gid + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="' + hex + '" stop-opacity=".22"/><stop offset="1" stop-color="' + hex + '" stop-opacity="0"/></linearGradient></defs>' +
      ticks.map(function (v) { return '<line class="gl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(v) + '" y2="' + y(v) + '" vector-effect="non-scaling-stroke"/>'; }).join('') +
      '<line class="zl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y(base) + '" y2="' + y(base) + '" vector-effect="non-scaling-stroke"/>' +
      '<path d="' + d + 'L' + x(pts.length - 1) + ' ' + (H - B) + 'L' + L + ' ' + (H - B) + 'Z" fill="url(#' + gid + ')"/>' +
      '<path d="' + d + '" fill="none" stroke="' + col + '" stroke-width="2.2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>' +
      '<line class="hx" x1="0" x2="0" y1="' + T + '" y2="' + (H - B) + '" stroke="var(--dim)" stroke-width="1" vector-effect="non-scaling-stroke" opacity="0"/></svg>' +
      ticks.map(function (v) { return '<span class="yl" style="top:' + (y(v) / H * 100).toFixed(2) + '%">' + (v > 0 && !o.plain ? '+' : '') + v + esc(suf) + '</span>'; }).join('') +
      '<div class="xl"><span>' + esc(first || (dates && dates[0] ? day(dates[0]) : 'First graded pick')) + '</span><span>' + esc(last || (dates && dates[dates.length - 1] ? day(dates[dates.length - 1]) : 'Latest')) + '</span></div><div class="tip" hidden></div></div>';
  }
  function hookCharts() {
    root.querySelectorAll('.chart[data-c]').forEach(function (c) {
      if (c.getAttribute('data-hooked')) return; c.setAttribute('data-hooked', '1');
      var m = charts[+c.getAttribute('data-c')], pts = m.pts, svg = c.querySelector('svg'), tip = c.querySelector('.tip'), hx = c.querySelector('.hx');
      var bars = m.weekly ? svg.querySelectorAll('rect') : null, activeBar;
      function hide() {
        tip.hidden = true;
        if (hx) hx.setAttribute('opacity', '0');
        if (activeBar) activeBar.setAttribute('opacity', '.55');
      }
      function show(clientX) {
        var bounds = svg.getBoundingClientRect();
        if (!bounds.width) return;
        var fx = Math.max(0, Math.min(1, (clientX - bounds.left) / bounds.width));
        var k, position;
        if (bars) {
          k = Math.min(bars.length - 1, Math.floor(fx * bars.length));
          if (activeBar) activeBar.setAttribute('opacity', '.55');
          activeBar = bars[k];
          activeBar.setAttribute('opacity', '1');
          tip.textContent = activeBar.querySelector('title').textContent;
          position = (k + 0.5) / bars.length;
        } else {
          k = Math.max(0, Math.min(pts.length - 1, Math.round((fx * 900 - 44) / 846 * (pts.length - 1))));
          var sx = 44 + k * 846 / (pts.length - 1);
          hx.setAttribute('x1', sx); hx.setAttribute('x2', sx); hx.setAttribute('opacity', '.6');
          position = sx / 900;
          tip.innerHTML = (m.plain ? (+pts[k]).toFixed(m.dg) + esc(m.suf) : sgn(pts[k], m.dg, m.suf)) +
            (m.dates && m.dates[k] ? '<br><span class="dim small">' + day(m.dates[k]) + '</span>' : '');
        }
        tip.hidden = false;
        var half = tip.offsetWidth / 2;
        tip.style.left = Math.max(half, Math.min(bounds.width - half, position * bounds.width)) + 'px';
        tip.style.top = Math.ceil(tip.offsetHeight * 1.2 + 4) + 'px';
      }
      c.addEventListener('pointerdown', function (e) { show(e.clientX); });
      c.addEventListener('pointermove', function (e) { show(e.clientX); });
      c.addEventListener('pointerleave', function (e) { if (e.pointerType !== 'touch') hide(); });
      c.addEventListener('pointercancel', hide);
      c.addEventListener('chartclose', hide);
    });
  }
  // horizontal bars: items [{k, v, sub}], value in units unless suf given
  function hbars(items, o) {
    o = o || {};
    items = (items || []).filter(function (it) { return it && it.v != null; });
    if (!items.length) return '<div class="empty small">Not enough graded picks yet.</div>';
    var peak = Math.max.apply(null, items.map(function (it) { return Math.abs(it.v); }).concat(0.01));
    return '<div class="hbars" role="list">' + items.map(function (it) {
      var w = Math.max(1, Math.round(50 * Math.abs(it.v) / peak)), pos = it.v >= 0;
      return '<div class="hbr' + (it.small ? ' hsm' : '') + '" role="listitem"' + (it.small ? ' title="Fewer than 10 picks"' : '') + '><span class="hbk">' + label(it.k) + (it.sub ? ' <span class="dim small">' + it.sub + '</span>' : '') + '</span>' +
        '<span class="hbt" aria-hidden="true"><i class="' + (pos ? 'up' : 'dn') + '" style="' + (pos ? 'left:50%' : 'right:50%') + ';width:' + w + '%"></i></span>' +
        '<b class="num">' + sgn(it.v, o.digits == null ? 2 : o.digits, o.suf == null ? 'u' : o.suf) + '</b></div>';
    }).join('') + '</div>';
  }
  // weekly pick counts as small vertical bars
  function activity(series) {
    if (!series || series.length < 2) return '<div class="empty small">Not enough weeks of activity yet.</div>';
    var W = 900, H = 160, n = series.length, peak = Math.max.apply(null, series.map(function (x) { return x[1]; }).concat(1)), bw = W / n;
    var i = charts.push({weekly:true}) - 1;
    return '<div class="chart act" data-c="' + i + '"><svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" role="img" aria-label="Graded picks per week, ' + n + ' weeks, peak ' + peak + '">' +
      series.map(function (x, k) { var h = Math.round((H - 6) * x[1] / peak); return '<rect x="' + (k * bw + bw * 0.15).toFixed(1) + '" y="' + (H - h) + '" width="' + (bw * 0.7).toFixed(1) + '" height="' + h + '" rx="1.5" fill="var(--ink2)" opacity=".55"><title>Week of ' + day(x[0]) + ': ' + x[1] + ' picks</title></rect>'; }).join('') +
      '</svg><div class="tip" hidden></div><div class="xl"><span>Week of ' + day(series[0][0]) + '</span><span>Peak ' + peak + ' picks a week</span><span>Week of ' + day(series[n - 1][0]) + '</span></div></div>';
  }

  function kpis(list) { return '<div class="kpis">' + list.map(function (k) { return '<div class="kpi"><b>' + k[0] + '</b><span>' + k[1] + '</span></div>'; }).join('') + '</div>'; }

  function sportPane(name, s) {
    var o = s.overall, st = s.streaks || {};
    return '<div style="margin-bottom:16px">' + kpis([[rec(o), 'Record'], [sgn(o.net, 2), 'Units'], [sgn(o.roi, 1, '%'), 'ROI'], [pct(o.win_pct), 'Win %'], [fmt(o.picks), 'Graded picks'],
      [odds(o.avg_odds), 'Avg odds'], [strk(st.current), 'Current streak'], [sgn(o.max_drawdown, 2), 'Max drawdown']]) + '</div>' +
      '<div class="pgrid">' + panel(esc(name) + ' cumulative units', '<div class="pb">' + chart(s.curve) + '</div>') + panel('Recent form', table(s.form, 'Window')) + '</div>' +
      '<div class="g2">' + panel('Markets', table(s.markets, 'Market')) + panel('Favorites and underdogs', table(s.fav_dog, 'Side')) + '</div>' +
      '<div class="g2">' + panel('By odds range', table(s.odds, 'Price')) + panel('Overs and unders', table(s.over_under, 'Total')) + '</div>' +
      '<div class="g2">' + panel('By day of the week', table(s.weekday, 'Day'), '<span class="muted small">Game day, Pacific</span>') + panel('By month', table(s.month, 'Month')) + '</div>';
  }

  function tabs(name, items) {
    return '<div class="tabs" data-tabs="' + name + '" style="margin-bottom:14px">' + items.map(function (t, i) { return '<button class="tab' + (i ? '' : ' on') + '" data-i="' + i + '">' + t[0] + '</button>'; }).join('') + '</div>' +
      items.map(function (t, i) { return '<div data-pane="' + name + '" data-i="' + i + '"' + (i ? ' hidden' : '') + '>' + t[1] + '</div>'; }).join('');
  }

  // ---------- page ----------
  var DEEP_DEFAULTS = { curve: [], curve_dates: [], form_days: [], sports: [], markets: [], streaks: {}, sport_detail: {}, month: [], weekday: [], season: [], after: [], form_picks: [], fav_dog: [], plus_money: [], odds_buckets: [], over_under: [], home_away: [],
    teams_backing: [], teams_fading: [], conference_backing: [], division_backing: [], market_detail: [], roi_curve: [], rolling_win: [], activity: [] };
  // free profiles carry no deep data at all: it is sealed for Pro at build time, so this only tidies the page around what is absent
  function lockDeep(p) {
    ['charts', 'situations', 'teams', 'calendar'].forEach(function (k) {
      var el = document.getElementById(k); if (el) el.remove();
      var a = document.querySelector('#snav a[href$="#' + k + '"]'); if (a) a.remove();
    });
    [].forEach.call(root.querySelectorAll('.panel'), function (el) {
      var h = el.querySelector('h2,h3,.phtitle'), txt = h ? h.textContent : '';
      if (/Advanced metrics|Form by recent|After a win|Best and worst|Consistency/.test(txt)) el.remove();
    });
    [].forEach.call(root.querySelectorAll('.g2'), function (g) { if (!g.children.length) g.remove(); });
    ['sports', 'markets'].forEach(function (k) {
      var el = document.getElementById(k); if (el) el.remove();
      var a = document.querySelector('#snav a[href$="#' + k + '"]'); if (a) a.remove();
    });
    var ov = document.getElementById('overview'), W = p.windows || {}, s = p.summary || {};
    var run = (p.overview || {}).streaks || {}, adv = p.advanced || {};
    if (ov) ov.innerHTML = '<div class="sech"><h2>Recent record</h2></div>' +
      panel('Cumulative units', '<div class="pb">' + chart(p.curve, 'From ' + day(s.first_pick), day(p.generated_at)) + '</div>', '<span class="muted small">1 unit per pick</span>') +
      '<div class="g2">' + panel('Recent form', table([['Last 7 days', W.r7], ['Last 30 days', W.r30]].filter(function (x) { return x[1]; }).map(function (x) { return Object.assign({}, x[1], { key: x[0] }); }), 'Window')) +
      panel('Streaks', '<div class="pb">' + facts([['Current streak', strk(run.current)], ['Longest win run', fmt(run.longest_win)], ['Longest losing run', fmt(run.longest_loss)], ['Max drawdown', sgn(adv.max_drawdown, 2, 'u')]]) + '</div>') + '</div><div class="g2">' +
      panel('Last 20 results', '<div class="pb">' + dots(p.last_results) + '<p class="note" style="margin:10px 0 0">Newest first. Pushes shown as P.</p></div>') +
      panel('Verification', '<div class="pb"><p class="muted" style="margin:0">Every pick in this record was captured from a public post made before the game started and graded on the final score. First tracked pick ' + day(s.first_pick) + '.</p></div>') + '</div>';
    var who = esc((p.summary && p.summary.name) || 'this handicapper');
    var items = [['Upcoming picks before game time', 'See what ' + who + ' and thousands of tracked accounts are taking before tip-off'],
      ['Which sports drive profits & losses?', 'Sport-by-sport record, units, ROI, streaks and markets'],
      ['Are they profitable on spreads, totals or moneylines?', 'Complete bet-type splits with individual graded picks behind every supported stat'],
      ['Favorites vs. underdogs & odds ranges', 'See whether short-price favorites or plus-money dogs built this record'],
      ['Teams backed & faded', 'See exact performance by team, conference and division'],
      ['Performance charts & calendar', 'ROI over time, rolling win rate, drawdown, weekday and monthly splits'],
      ['Complete graded history', 'Every qualifying pick with posting time, odds, result and units — losses included'],
      ['Compare records side by side', 'Put up to four tracked handicappers on one chart']];
    var box = document.createElement('section');
    box.className = 'sec prolock'; box.id = 'pro-file';
    var more = Math.max(0, (+(p.overview && p.overview.picks) || 0) - ((p.ledger || []).length));
    var fp = freshPend(p);
    box.innerHTML = '<div><span class="lock">Watchdog Pro</span><h2>Investigate ' + who + '&rsquo;s full record</h2><p class="muted">' +
      (fp ? who + ' has ' + fmt(fp.k) + ' upcoming pick' + (fp.k === 1 ? '' : 's') + (fp.t > 0 ? ' today' : '') + '. ' : '') +
      (more ? 'You&rsquo;ve seen ' + fmt((p.ledger || []).length) + ' of ' + fmt(+(p.overview && p.overview.picks) || 0) + ' graded picks. Unlock the remaining ' + fmt(more) + ' selections and ' : 'Unlock ') +
      'supported sport, market, odds, team and calendar breakdowns in Watchdog Pro ($49.99/month or $499 lifetime). Click supported stats to see every individual wager behind the number.</p></div>' +
      '<ul>' + items.map(function (i) { return '<li><b>' + i[0] + '</b><span>' + i[1] + '</span></li>'; }).join('') + '</ul><a class="btn pro" data-offer="profile_deep_lock" href="' + proUrl('profile_deep_lock') + '">Unlock Full History &amp; Upcoming Picks →</a>';
    if (ov) ov.after(box);
    hookCharts();
  }
  function render(p) {
    if (p.detail === false) return renderBasic(p);
    Object.keys(DEEP_DEFAULTS).forEach(function (k) { if (p[k] == null) p[k] = DEEP_DEFAULTS[k]; });
    var s = p.summary, o = p.overview || {}, a = p.advanced || {}, c = s.id.slice(0, 6).toUpperCase(), w = s.name || '#' + c, t = TIER[s.tier] || TIER.small;
    var z = a.z || {}, be = a.break_even || {}, clv = a.clv || {}, ost = o.streaks || {};
    document.title = (s.name ? s.name + ' Record' : 'Handicapper #' + c) + ': ' + rec(o) + ', ' + (o.net > 0 ? '+' : '') + (+o.net).toFixed(2) + ' Units | Handicapper Watchdog';
    var sportNames = Object.keys(p.sport_detail || {});
    var h = '';
    var sportHref = function (name) {
      var slug = String(name).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
      var known = { nfl: 1, mlb: 1, nhl: 1, ncaaf: 1 };
      return known[slug] ? ('sports/' + slug + '.html') : ('cappers.html?q=' + encodeURIComponent(name));
    };

    h += '<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><a href="cappers.html">Rankings</a><span aria-hidden="true">/</span><span aria-current="page">' + esc(w) + '</span></nav>';
      var pricedN = Math.max(0, (+o.picks || 0) - (+o.unpriced || 0));
      var covTxt = (+o.picks > 0) ? ' · Price coverage: ' + fmt(pricedN) + ' of ' + fmt(o.picks) + ' (' + Math.round(100 * pricedN / (+o.picks)) + '%)' : '';
      var fpHero = freshPend(p);
      var isProUser = !!(p._pro || (window.HWD && window.HWD.pro) || document.documentElement.classList.contains('bb-member'));
      h += (fpHero ? '<div class="disclosure" style="margin:0 0 14px;border-color:rgba(90,196,255,.5);background:rgba(12,38,68,.85)"><b>' + esc(w) + ' has ' + fmt(fpHero.k) + ' upcoming pick' + (fpHero.k === 1 ? '' : 's') + '.</b> ' +
        (isProUser
          ? 'Open the Live Betting Board to view their selections before game time. <a class="btn sm pro" style="margin-left:10px" href="betting-board.html">Open Live Betting Board →</a>'
          : 'See their selections before game time and investigate their complete graded history. <a class="btn sm pro" style="margin-left:10px" data-offer="profile_pending_banner" href="' + proUrl('profile_pending_banner') + '">Unlock Upcoming Picks →</a>') +
        '</div>' : '');
      h += '<section class="phero"><div><div class="pid"><div class="pav">' + esc((w.replace(/^u\//, '').replace(/[^A-Za-z0-9]/g, '').slice(0, 2) || c.slice(0, 2)).toUpperCase()) + '</div><div><div class="eyebrow">' + (s.src ? 'Tracked on ' + esc(s.src) : 'Watchdog ID') + '</div>' +
      '<h1 class="idc">' + esc(w) + '</h1>' + (s.link && s.src ? '<p class="muted small" style="margin:6px 0 0">Public account: <a href="' + esc(s.link) + '" rel="nofollow noopener" target="_blank">' + esc(w) + ' on ' + esc(s.src) + '</a></p>' : '<p class="muted small">' + (s.name ? 'Public source link unavailable.' : 'Public source name and link unavailable. Use the Watchdog ID for this record.') + '</p>') +
      '<div class="pmeta"><span class="badge ' + t[0] + '" title="' + t[2] + '">' + t[1] + '</span>' +
      (s.sports || []).slice(0, 4).map(function (x) { return '<a class="badge" href="' + sportHref(x) + '">' + esc(x) + '</a>'; }).join('') + '</div>' +
      '<p class="muted small" style="margin:8px 0 0">' + statusTag(p.status, 0, p.last_game || s.last_pick) + ' Tracked since ' + day(s.first_pick) + ' · last graded game ' + day(p.last_game || s.last_pick) + ' · graded through ' + day(p.generated_at) + covTxt + '</p></div></div></div>' +
convUnl(p, o, p.ledger || []) + '</section>';

    var _sm = ((o.w || 0) + (o.l || 0)) < 10, _hid = '<span class="dim" title="Fewer than 10 decided picks: percentage hidden">n&lt;10</span>';
    h += kpis([[rec(o), 'Record'], [sgn(o.net, 2), 'Units won'], [_sm ? _hid : sgn(o.roi, 1, '%'), 'ROI'], [_sm ? _hid : pct(o.win_pct), 'Win %'], [fmt(o.picks), 'Graded picks'],
      [odds(o.avg_odds), 'Avg odds'], [strk(ost.current), 'Current streak'], [s.r30 ? sgn(s.r30.net, 2) : '<span class="dim">n/a</span>', 'Last 30 days']]);

    var secs = [['overview', 'Overview'], ['charts', 'Charts'], ['sports', 'Sports'], ['markets', 'Markets'], ['situations', 'Sides and prices'], ['teams', 'Teams'], ['calendar', 'Calendar'], ['picks', 'Pick ledger']];
    h += '<nav class="snav" aria-label="Profile sections"><div class="tabs" id="snav">' + secs.map(function (x, i) { return '<a class="tab' + (i ? '' : ' on') + '" href="' + location.pathname + location.search + '#' + x[0] + '" style="display:inline-flex;align-items:center">' + x[1] + '</a>'; }).join('') + '</div></nav>';

    var months = s.months || 0;
    h += '<section class="sec" id="overview"><h2 class="sronly">Record overview</h2><div class="pgrid">' +
      panel('Cumulative units', '<div class="pb">' + chart(p.curve, 'From ' + day(s.first_pick), day(p.generated_at)) + '</div>', '<span class="muted small">1 unit per pick</span>') +
      '<div class="stack">' + panel('Last 20 results', '<div class="pb">' + dots(p.last_results) + '<p class="note" style="margin:10px 0 0">Newest first. Pushes shown as P.</p></div>') +
      panel('Consistency', '<div class="pb">' + facts([['Profitable months', months ? (s.months_up || 0) + ' of ' + months : 'n/a'], ['Longest win run', fmt(ost.longest_win)], ['Longest losing run', fmt(ost.longest_loss)],
        ['Max drawdown', sgn(a.max_drawdown, 2, 'u')], ['Peak', sgn(a.peak_units, 2, 'u')]]) + '</div>') + '</div></div>' +
      '<div class="g2">' + panel('Performance by period', table(p.form_days, 'Window'), '<span class="muted small">By game date</span>') +
        panel('Tracking', '<div class="pb">' + facts([['Watchdog ID', '#' + esc(c)], ['Stake / unit size', '<span class="dim">Not posted</span>'], ['First tracked pick', day(s.first_pick)], ['Most recent graded game', day(p.last_game || s.last_pick)], ['Monitoring status', statusTag(p.status, 1)],
          ['Graded picks', fmt(o.picks)], ['Picks per week', p.per_week == null ? 'n/a' : (+p.per_week).toFixed(1)], ['Avg units risked', p.avg_risk == null ? 'n/a' : (+p.avg_risk).toFixed(2)]]) +
          '</div>') + '</div>' +
      strengths(p) +
      '<div class="g2">' + panel('Advanced metrics', '<div class="pb">' + facts([['Z score vs break even', z.z == null ? 'n/a' : sgn(z.z, 2)], ['Win % needed at their prices', be.needed_pct == null ? 'n/a' : pct(be.needed_pct)],
        ['Gap to break even', be.gap_pts == null ? 'n/a' : sgn(be.gap_pts, 2, ' pts')], ...(clv.beat_pct == null ? [] : [['Avg closing line value', clv.avg_pts == null ? 'n/a' : sgn(clv.avg_pts, 2, ' pts')], ['Beat the closing line', pct(clv.beat_pct)]]),
        ['Volatility per pick', a.volatility == null ? 'n/a' : (+a.volatility).toFixed(2)]]) +
        '<p class="note" style="margin:10px 0 0">Z score compares wins with what a break even bettor would win at the same prices. ' + (clv.beat_pct == null ? 'Closing line figures are not shown: too few of these picks have a closing price.' : 'Closing line value is measured on ' + fmt(clv.n) + ' picks with a closing price.') + '</p></div>') +
      panel('Verification', '<div class="pb">' + facts([['Graded picks in this record', fmt(o.picks)], ['Picks without a price', fmt(o.unpriced || 0) + ' <span class="dim small">(in W-L, not units)</span>'], ['Pending picks', '<span class="dim">never counted</span>'],
        ['Sample size', '<span class="badge ' + t[0] + '">' + t[1] + '</span>'], ['Record graded through', day(p.generated_at)]]) +
        '<p class="note" style="margin:10px 0 0">' + t[2] + ' Every pick was captured from a public post made before the game started and graded on the final score.</p></div>') + '</div>' +
      '<div class="g2">' + panel('Form by recent picks', table(p.form_picks, 'Window')) + panel('After a win or a loss', table(p.after, 'Situation')) + '</div>' + '</section>';

    var sportBars = sportNames.map(function (n) { var x = p.sport_detail[n].overall; return { k: n, v: x.net, sub: rec(x) + ', ' + fmt(x.picks) + ' picks', small: x.picks < 10 }; });
    var monthBars = (p.month || []).slice().sort(function (a, b) { return String(a.key) < String(b.key) ? -1 : 1; }).slice(-12).map(function (x) { return { k: x.key, v: x.net, sub: rec(x) }; });
    var rn = p.rolling_n || 50;
    h += '<section class="sec" id="charts"><div class="sech"><h2>Charts</h2><span class="muted small">Every point is computed from graded picks</span></div>' + panel('Performance over time', '<div class="pb">' + tabs('ch', [
      ['Cumulative units', chart(p.curve, null, null, { dates: p.curve_dates, label: 'Cumulative units' }) + '<p class="note">Profit if 1 unit had been risked on every priced pick.</p>'],
      ['ROI over time', chart(p.roi_curve, null, null, { dates: p.curve_dates, suf: '%', digits: 1, label: 'Lifetime ROI' }) + '<p class="note">Lifetime ROI after each graded pick. Starts after 10 priced units risked. ROI is net units divided by priced units risked.</p>'],
      ['Rolling win %', chart(p.rolling_win, null, null, { suf: '%', digits: 1, zero: 50, plain: 1, label: 'Rolling win rate' }) + '<p class="note">Win rate over each run of ' + rn + ' decided picks. The center line is 50%. Break even at -110 is 52.4%.</p>'],
      ['Picks per week', activity(p.activity) + '<p class="note">Graded picks by game week, Pacific time.</p>']]) + '</div>') +
      '<div class="g2">' + panel('Units by sport', '<div class="pb">' + hbars(sportBars) + '</div>') + panel('Units by month', '<div class="pb">' + hbars(monthBars) + '</div>', '<span class="muted small">Last 12 months</span>') + '</div></section>';

    h += '<section class="sec" id="sports"><div class="sech"><h2>Sport by sport</h2><span class="muted small">' + sportNames.length + ' sports</span></div>' +
      (sportNames.length ? tabs('sp', sportNames.map(function (n) { return [esc(n) + ' <span class="dim">' + p.sport_detail[n].overall.picks + '</span>', sportPane(n, p.sport_detail[n])]; })) : '<div class="empty">No sport data yet.</div>') + '</section>';

    h += '<section class="sec" id="markets"><div class="sech"><h2>Markets</h2></div><div class="g2">' + panel('By market', table(p.markets, 'Market', { sort: 1 })) + panel('By sport and market', table(p.market_detail, 'Sport · market', { sort: 1, limit: 14 })) + '</div></section>';
    h += '<section class="sec" id="situations"><div class="sech"><h2>Sides and prices</h2></div><div class="g2">' + panel('Favorites and underdogs', table(p.fav_dog, 'Side')) + panel('Plus money', table(p.plus_money, 'Price')) + '</div>' +
      '<div class="g2">' + panel('By odds range', table(p.odds_buckets, 'Price')) + '<div class="stack">' + panel('Overs and unders', table(p.over_under, 'Total')) + panel('Home and away', table(p.home_away, 'Side')) + '</div></div></section>';
    h += '<section class="sec" id="teams"><div class="sech"><h2>Teams</h2></div><div class="g2">' + panel('Teams backed most', table(p.teams_backing, 'Team', { sort: 1, limit: 12 })) + panel('Teams faded most', table(p.teams_fading, 'Team', { sort: 1, limit: 12 })) + '</div>' +
      '<div class="g2">' + panel('Conferences backed', table(p.conference_backing, 'Conference', { sort: 1, limit: 10 })) + panel('Divisions backed', table(p.division_backing, 'Division', { sort: 1, limit: 10 })) + '</div></section>';
    h += '<section class="sec" id="calendar"><div class="sech"><h2>Calendar</h2></div><div class="g2">' + panel('By day of the week', table(p.weekday, 'Day')) + '<div class="stack">' + panel('By month', table(p.month, 'Month')) + panel('By season', table(p.season, 'Season')) + '</div></div></section>';

    // pick ledger: the most recent graded picks. Never the post text, post link or account.
    var L = p.ledger || [];
    var opt = function (arr) { var seen = {}; return arr.filter(function (v) { if (!v || seen[v]) return false; seen[v] = 1; return true; }).sort().map(function (v) { return '<option>' + esc(v) + '</option>'; }).join(''); };
    h += '<section class="sec" id="picks"><div id="ppend"></div><div class="sech"><h2>Pick ledger</h2><span class="muted small" id="lhead">' + fmt(L.length) + ' most recent of ' + fmt(o.picks) + ' graded picks</span></div><div class="panel">' +
      (L.length ? '<div class="fbar lfbar"><div class="fld"><label for="lq">Search</label><input id="lq" placeholder="Team or pick"></div>' +
        '<div class="fld"><label for="lsp">Sport</label><select id="lsp"><option value="">All</option>' + opt(L.map(function (r) { return r.sp; })) + '</select></div>' +
        '<div class="fld"><label for="lmk">Bet type</label><select id="lmk"><option value="">All</option>' + opt(L.map(function (r) { return r.mk; })) + '</select></div>' +
        '<div class="fld"><label for="lr">Result</label><select id="lr"><option value="">All</option><option value="W">Wins</option><option value="L">Losses</option><option value="P">Pushes</option></select></div>' +
        '<div class="fld"><label for="lfrom">From</label><input id="lfrom" type="date"></div><div class="fld"><label for="lto">To</label><input id="lto" type="date"></div></div>' +
        '<div class="record-tools"><div class="record-actions"><label>Compare decisions <select id="decisionSize"><option>10</option><option selected>25</option><option>50</option><option>100</option></select></label>' +
        '<button class="btn sm ghost" type="button" id="resetRecord">Reset filters</button><button class="btn sm ghost" type="button" hidden id="saveRecord">Save view</button><button class="btn sm ghost" type="button" hidden id="forgetRecord">Forget view</button></div>' +
        '<div role="status" class="small muted" id="recordStatus"></div><div id="recordStats" aria-live="polite"></div>' +
        '<details><summary>How to read this comparison</summary><p>Windows use consecutive wins and losses in ledger order, newest first. Pushes count only in the full selection. ROI divides net units by decisions. Unpriced decisions count with zero units. Drawdown measures the fall from the highest cumulative units within each window, starting at zero.</p>' +
        '<p>Priced ROI uses one unit risked per priced decision and the actual American odds. The record ROI above includes unpriced decisions in its denominator. Both exclude pushes.</p><p>Approximate 95% ranges group related picks by Pacific game date. They require at least 20 effective dates, complete dates and variation. Uneven daily counts reduce effective dates. Correlation across days, rare longshots and selecting filters after seeing results can make these ranges too narrow. Windows are descriptive and may share dates. A difference does not establish an edge. Rates require 10 decisions and drawdowns require 20.</p></details>' +
        '<nav aria-label="TrustMyRecord research"><span>TrustMyRecord</span><a id="recordSim" rel="noopener" href="https://trustmyrecord.com/sports-simulators/?utm_source=handicapperwatchdog&utm_medium=cross_site&utm_campaign=capper_profile_sim">Simulators</a><a rel="noopener" href="https://trustmyrecord.com/model-builder/?utm_source=handicapperwatchdog&utm_medium=cross_site&utm_campaign=capper_profile">Model Builder</a><a rel="noopener" href="https://trustmyrecord.com/sportsbook/?utm_source=handicapperwatchdog&utm_medium=cross_site&utm_campaign=capper_profile">Sportsbook</a></nav></div>' +
        '<div class="tw"><table class="mini ledger stk"><thead><tr><th class="l s2">Date</th><th class="l hg">Sport</th><th class="l hg">Game</th><th class="l s1">Pick</th><th class="s2">Odds</th><th class="hm">Risk</th><th class="s5">Result</th><th class="hm s2">Final</th><th class="s6">Units</th><th class="hm s2">Before start</th></tr></thead><tbody id="lrows"></tbody></table></div>' + lockedRows(o, L) +
        '<div class="tfoot"><span id="lcount" class="muted small"></span><div class="pager"><button class="btn sm ghost" id="lprev" type="button">Previous</button><span id="lpg"></span><button class="btn sm ghost" id="lnext" type="button">Next</button></div></div>'
        : '<div class="empty small">No graded picks to list yet.</div>') +
      '<div class="lockfoot" id="lockfoot"><span class="lock">Watchdog Pro</span><span>' +
      ((+o.picks || 0) > L.length
        ? '<b>You&rsquo;ve seen ' + fmt(L.length) + ' of ' + fmt(o.picks) + ' graded picks.</b> Unlock the remaining ' + fmt(Math.max(0, (+o.picks || 0) - L.length)) + ' selections, detailed betting breakdowns and upcoming picks from ' + esc(w) + ' — plus thousands of other tracked accounts ($49.99/mo or $499 lifetime).'
        : 'All ' + fmt(o.picks) + ' graded picks for ' + esc(w) + ' are visible above. Unlock upcoming picks before game time, supported breakdowns and thousands of tracked accounts in Watchdog Pro ($49.99/mo or $499 lifetime).') +
      '</span><a class="btn sm pro" data-offer="profile_ledger_lock" href="' + proUrl('profile_ledger_lock') + '">' + ((+o.picks || 0) > L.length ? 'Unlock Full History &amp; Upcoming Picks' : 'Unlock Live Board &amp; Breakdowns') + '</a></div></div>' +
      '<p class="note">Posted timing shows the time from the public post to the scheduled game start' + (s.src ? ' (Source: ' + esc(s.src) + ')' : '') + '. Odds are the posted price when stated, or a matched reference price when available; unpriced picks count in the record but not in units or ROI.</p></section>';

    root.innerHTML = h;
    recordFirst();
    // Explore mounts after the main profile and can carry filters in its fragment.
    if (location.hash) setTimeout(function () {
      var at = document.getElementById(location.hash.slice(1).split('?')[0]);
      if (at) at.scrollIntoView();
    }, 0);
    try { document.dispatchEvent(new CustomEvent('hwd:profile', { detail: { p: p, id: id } })); } catch (e) {}  /* parity: explore.js */
    hookCharts();
    document.addEventListener('pointerdown', function (e) {
      root.querySelectorAll('.chart .tip:not([hidden])').forEach(function (tip) {
        if (!tip.parentNode.contains(e.target)) tip.parentNode.dispatchEvent(new Event('chartclose'));
      });
    });
    ledger(L);
    afterRender(p);
    if (window.HWD) HWD.ready.then(function (st) { var card = root.querySelector('.unl'); if (card && st.api) card.style.display = ''; if (st.pro) { PRO_ON = true; pendBadge(p, true); memberCard('Checking your full history…'); unlock(s, o); } if (st.api) HWD.followButton(id, st.pro); compareLink(); });
    root.addEventListener('keydown', function (e) { var tr = e.target.closest && e.target.closest('tr.drill'); if (tr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); drillOpen(tr); } });
    root.addEventListener('click', function (e) {
      var dtr = e.target.closest && e.target.closest('tr.drill'); if (dtr) { drillOpen(dtr); return; }
      var b = e.target.closest('button.tab'); if (!b) return;
      var box = b.parentNode, name = box.getAttribute('data-tabs'), i = b.getAttribute('data-i');
      box.querySelectorAll('.tab').forEach(function (x) { x.classList.toggle('on', x === b); });
      root.querySelectorAll('[data-pane="' + name + '"]').forEach(function (pn) { pn.hidden = pn.getAttribute('data-i') !== i; });
    });
    var links = [].slice.call(document.querySelectorAll('#snav a'));
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (en) {
        en.forEach(function (x) { if (x.isIntersecting) links.forEach(function (l) {
          var on = l.hash === '#' + x.target.id, bar = l.parentNode;
          l.classList.toggle('on', on);
          if (on) bar.scrollLeft += l.getBoundingClientRect().left - bar.getBoundingClientRect().left - (bar.clientWidth - l.offsetWidth) / 2;   // phone: keep the current section in view
        }); });
      }, { rootMargin: '-130px 0px -65% 0px' });
      links.forEach(function (l) { var el = document.getElementById(l.hash.slice(1)); if (el) io.observe(el); });   // links include Explore, secs does not
    }
    // Phone: every section after the overview folds to its heading, so the page is a few screens long instead of twenty.
    // Nothing is removed: a tap on the heading or on a section link opens it.
    if (window.matchMedia) {
      var phone = matchMedia('(max-width:760px)');
      var fold = function (sec, shut) {
        sec.classList.toggle('shut', shut);
        var b = sec.querySelector('.sectog'); if (b) { b.setAttribute('aria-expanded', shut ? 'false' : 'true'); b.lastChild.textContent = shut ? 'Show' : 'Hide'; }
      };
      function prepareSections() {
        if (!phone.matches) return;
        root.querySelectorAll('section.sec:not(.fold)').forEach(function (sec) {
          var hd = sec.querySelector('.sech'), h2 = hd && hd.querySelector('h2'); if (!h2 || !sec.id || hd.parentNode !== sec) return;
          var b = document.createElement('button'); b.type = 'button'; b.className = 'sectog';
          b.innerHTML = '<span class="sronly"></span><span></span>'; b.firstChild.textContent = h2.textContent + ': ';
          hd.appendChild(b); sec.classList.add('fold'); fold(sec, !sec.querySelector('#lockfoot'));   // the pick ledger stays open: its locked rows show how much history there is
          hd.addEventListener('click', function (e) { if (!phone.matches || e.target.closest('a')) return; fold(sec, !sec.classList.contains('shut')); });
        });
        openFor(location.hash);
      }
      var openFor = function (hash) {
        if (!phone.matches || !hash) return;
        var sectionId;
        try { sectionId = decodeURIComponent(hash.slice(1).split('?')[0]); } catch (_) { return; }
        var t = document.getElementById(sectionId), sec = t && t.closest('section.sec');
        if (sec && sec.classList.contains('shut')) { fold(sec, false); setTimeout(function () { t.scrollIntoView(); }, 0); }
      };
      document.addEventListener('click', function (e) { var a = e.target.closest && e.target.closest('a[href*="#"]'); if (a && a.pathname === location.pathname) openFor(a.hash); });
      window.addEventListener('hashchange', function () { openFor(location.hash); });
      if (phone.addEventListener) phone.addEventListener('change', prepareSections);
      else phone.addListener(prepareSections);
      prepareSections();
    }
  }
  function compareLink() {
    var host = document.querySelector('.pid > div:last-child'); if (!host || document.getElementById('cbtn')) return;
    var a = document.createElement('a'); a.id = 'cbtn'; a.className = 'btn sm ghost'; a.style.margin = '10px 0 0 8px'; a.href = 'compare.html?ids=' + id; a.textContent = 'Compare with others (Pro)';
    host.appendChild(a);
  }
  function wireFreeCapperLead() {
    var form = document.getElementById('hwdFreeCapperAlert');
    if (!form || PRO_ON) { if (form && PRO_ON) form.hidden = true; return; }
    try { if (localStorage.getItem('hwd_free_recap_done') === '1') { form.hidden = true; return; } } catch (_) {}
    var msg = form.querySelector('.unl-lead-msg'), cid = form.getAttribute('data-cid') || '';
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var em = String(form.elements.email.value || '').trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(em)) { msg.textContent = 'Enter a valid email address.'; return; }
      var btn = form.querySelector('button[type="submit"]'); btn.disabled = true; msg.textContent = 'Sending confirmation link...';
      var base = (window.HWD && HWD.api) || '';
      fetch(base + '/api/signup', {
        method: 'POST', credentials: 'include', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email: em, follow: cid, reviews: true, website: form.elements.website.value || '' })
      }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, b: b }; }); })
        .then(function (res) {
          if (res.ok) {
            try { localStorage.setItem('hwd_free_recap_done', '1'); } catch (_) {}
            form.querySelector('.unl-lead-row').hidden = true;
            msg.textContent = res.b.message || 'Check your inbox to confirm your free weekly alerts.';
            try { if (window.gtag) gtag('event', 'hwd_lead_signup', { placement: 'profile_paywall', profile_id: cid }); } catch (_) {}
          } else { btn.disabled = false; msg.textContent = res.b.error || 'Could not save your email. Try again.'; }
        }).catch(function () { btn.disabled = false; msg.textContent = 'Could not reach the server. Try again.'; });
    });
  }
  function afterRender(p) { if (p.locked) lockDeep(p); pendBadge(p, false); gradedBadge(p); loadLiveBoardCounts(); wireFreeCapperLead(); }
  // Real count of this account's tracked picks on games that have not started. The count is public, the picks are Pro.
  function pendBadge(p, pro) {
    var was = root.querySelector('.pendbadge'); if (was) was.remove();
    var fp = freshPend(p), h1 = root.querySelector('h1.idc'); if (!fp || !h1) return;
    var k = fp.k, a = document.createElement('a');
    a.className = 'pendbadge'; a.href = pro ? 'betting-board.html' : proUrl('pending_badge'); a.setAttribute('data-offer', 'pending_badge');
    a.innerHTML = '<b>' + fmt(k) + ' Active Pending Pick' + (k === 1 ? '' : 's') + (fp.t > 0 ? ' Tonight' : '') + '</b><span>' + (pro ? 'Open the picks' : 'Unlock with Pro') + '</span>';
    h1.after(a);
  }
  // The account's own shareable badge: established records that are ahead.
  function gradedBadge(p) {
    var s = p.summary, o = p.overview || {}, at = document.getElementById('picks');
    if (!s.name || !at || !(o.picks >= 100) || !(o.net > 0) || document.getElementById('graded-badge')) return;
    var site = 'https://handicapperwatchdog.com/', canon = document.querySelector('link[rel="canonical"]'), page = canon && canon.href.indexOf('/handicappers/') > 0 ? canon.href : site + 'handicappers/' + id + '.html';
    var code = '<a href="' + page + '" title="' + esc(s.name) + ' graded record at Handicapper Watchdog"><img src="' + site + 'embed/badge.svg" alt="' + esc(s.name) + ' record graded by Handicapper Watchdog" width="240" height="60" style="border:0;max-width:100%;height:auto"></a>';
    var box = document.createElement('section'); box.className = 'sec gradedbox'; box.id = 'graded-badge';
    box.innerHTML = '<div><h2>Is this your record?</h2><p class="muted">Put the badge on your site or in your bio. It links to this page, where the record updates as games are graded.</p>' +
      '<img src="embed/badge.svg" alt="Graded by Handicapper Watchdog" width="240" height="60"></div>' +
      '<div class="fld"><label for="gradedCode">Badge code</label><textarea id="gradedCode" readonly rows="5" spellcheck="false"></textarea><button type="button" class="btn sm" id="gradedCopy">Copy code</button> <a class="small" href="embed/?id=' + id + '">Live record card</a></div>';
    at.after(box);
    var ta = document.getElementById('gradedCode'); ta.value = code;
    document.getElementById('gradedCopy').onclick = function () {
      var btn = this, done = function () { btn.textContent = 'Copied'; };
      ta.select();
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(ta.value).then(done, function () { document.execCommand('copy'); done(); });
      else { document.execCommand('copy'); done(); }
    };
  }
  function statusTag(st, long, last) {
    var idle = last ? (Date.now() - new Date(String(last).slice(0, 10) + 'T12:00:00Z').getTime()) / 864e5 : 0;
    if (idle > 60) return '<span class="badge sm">Inactive</span>' + (long ? ' <span class="dim small">no graded game in ' + Math.floor(idle) + ' days</span>' : '');
    if (st === 'active') return '<span class="badge est">Active</span>' + (long ? ' <span class="dim small">graded game in the last 14 days</span>' : '');
    if (st === 'quiet') return '<span class="badge sm">Quiet</span>' + (long ? ' <span class="dim small">no graded game in 14 days</span>' : '');
    return '';
  }
  function strengths(p) {
    function card(t, x, min) {
      if (!x) return panel(t, '<div class="pb"><p class="muted small" style="margin:0">Not enough data: this needs at least two groups with ' + (min || 20) + ' or more graded picks each.</p></div>');
      var row = function (lab, r) { return '<li><span>' + lab + ': <b>' + label(r.key) + '</b> <span class="dim small">' + rec(r) + ', ' + fmt(r.picks) + ' picks</span></span><b class="num">' + sgn(r.roi, 1, '%') + '</b></li>'; };
      return panel(t, '<div class="pb"><ul class="facts">' + row('Best', x.best) + row('Worst', x.worst) + '</ul><p class="note" style="margin:10px 0 0">By ROI, groups with ' + x.min + ' or more graded picks. Past results only.</p></div>');
    }
    return '<div class="g2">' + card('Best and worst sports', p.best_sport) + card('Best and worst bet types', p.best_market) + '</div>';
  }
  var ledgerSet = null;
  function ledger(L) {
    if (ledgerSet) return ledgerSet(L);
    var tb = document.getElementById('lrows'); if (!tb) return;
    var PER = 10, pg = 1, view = L;
    var g = function (id) { return document.getElementById(id); };
    var lead = function (m) { if (m == null) return '<span class="dim">n/a</span>'; if (m < 60) return m + 'm'; if (m < 2880) return Math.floor(m / 60) + 'h ' + (m % 60) + 'm'; return Math.floor(m / 1440) + 'd'; };
    var yr = new Date().getFullYear();
    var sday = function (d) { if (!d) return 'n/a'; var t = new Date(d + 'T12:00:00Z'); return t.toLocaleDateString('en-US', t.getUTCFullYear() === yr ? { month: 'short', day: 'numeric', timeZone: 'UTC' } : { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }); };
    var res = { W: '<span class="st pos">Win</span>', L: '<span class="st neg">Loss</span>', P: '<span class="dim">Push</span>' };
    var prefKey = 'hwd:record:v1:' + id;
    var fields = ['lsp', 'lmk', 'decisionSize'];
    var fullAvailable = false;
    function compare() {
      var size = +g('decisionSize').value, sport = g('lsp').value;
      var simulator = /^(NFL|MLB|NBA|NHL)$/.test(sport);
      g('recordSim').href = 'https://trustmyrecord.com/' + (simulator ? sport.toLowerCase() + '-simulator' : 'sports-simulators') + '/?utm_source=handicapperwatchdog&utm_medium=cross_site&utm_campaign=capper_profile_sim';
      g('recordSim').textContent = simulator ? sport + ' simulator' : 'Simulators';
      var host = g('recordStats');
      if (!view.length || g('lr').value) {
        host.textContent = g('lr').value ? 'Choose all results to compare performance without selecting outcomes.' : 'No decisions to compare for these filters.';
        return;
      }
      if (!window.HWDA || typeof HWDA.splitRecord !== 'function') {
        host.textContent = 'Refresh this page to load record comparisons. Your filtered picks are still available.';
        return;
      }
      var r = HWDA.splitRecord(view, size), n = r.total.w + r.total.l;
      function card(title, x) {
        var count = x.w + x.l, rates = count >= HWDA.MIN.pct;
        return '<div><strong>' + title + '</strong><b>' + rec(x) + ' · ' + sgn(x.net, 2, 'u') + '</b>' +
          (rates ? '<span>Win ' + pct(x.win_pct) + ' · Record ROI ' + sgn(x.roi, 2, '%') + '</span>' +
            (x.interval ? '<span>Win rate 95% range ' + pct(x.interval[0]) + ' to ' + pct(x.interval[1]) + '</span>' : '<span>Win range unavailable</span>') :
            '<span>Too few decisions for rates</span>') +
          (x.evidence.roi.n >= HWDA.MIN.pct ? '<span>Priced ROI ' + sgn(x.evidence.roi.value, 2, '%') + ' (' + x.evidence.roi.n + ' decisions)</span>' +
            (x.evidence.roi.interval ? '<span>Priced ROI 95% range ' + pct(x.evidence.roi.interval[0]) + ' to ' + pct(x.evidence.roi.interval[1]) + '</span>' : '<span>Priced ROI range unavailable</span>') : '') +
          '<span>' + (x.evidence.win.days == null ? 'Incomplete dates' : x.evidence.win.days + ' game dates') + '</span>' +
          (count >= HWDA.MIN.drawdown ? '<span>Worst drawdown ' + sgn(x.drawdown, 2, 'u') + '</span><span>From peak ' + sgn(x.underwater, 2, 'u') + '</span>' : '') +
          '<span>' + count + ' decisions · ' + x.unpriced + ' unpriced picks</span></div>';
      }
      var note = fullAvailable ? 'Full log' : 'Visible log';
      host.innerHTML = '<p>' + note + ' · ' + esc(sport || 'All sports') + ' · ' + esc(g('lmk').value || 'All bet types') + '</p>' +
        '<div class="record-grid">' + card('Filtered record', r.total) + (r.recent ? card('Latest ' + size, r.recent) : '') +
        (r.previous ? card('Previous ' + size, r.previous) : '') + '</div>' +
        (r.previous ? '' : '<p>' + (2 * size - n) + ' more decisions needed for two complete windows.</p>');
    }
    g('decisionSize').onchange = compare;
    g('resetRecord').onclick = function () {
      ['lsp','lmk','lr','lfrom','lto','lq'].forEach(function (k) { g(k).value = ''; });
      g('decisionSize').value = '25';
      apply();
    };
    function savedView() {
      g('saveRecord').hidden = false;
      var status = g('recordStatus');
      function unavailable() { status.textContent = 'Browser storage unavailable. Filters still work.'; }
      try {
        var prefs = JSON.parse(localStorage.getItem(prefKey));
        if (prefs) {
          g('forgetRecord').hidden = false;
          var valid = fields.every(function (k) {
            return Array.from(g(k).options).some(function (x) { return x.value === prefs[k]; });
          });
          if (valid && !g('lsp').value && !g('lmk').value && g('decisionSize').value === '25') {
            fields.forEach(function (k) { g(k).value = prefs[k]; });
            status.textContent = 'Saved sport, bet type and window restored on this browser.';
          } else if (!valid) status.textContent = 'Saved filters unavailable for this record.';
        }
      } catch (e) { unavailable(); }
      g('saveRecord').onclick = function () {
        var value = {};
        fields.forEach(function (k) { value[k] = g(k).value; });
        try {
          localStorage.setItem(prefKey, JSON.stringify(value));
          g('forgetRecord').hidden = false;
          status.textContent = 'Sport, bet type and window saved on this browser for this profile.';
        } catch (e) { unavailable(); }
      };
      g('forgetRecord').onclick = function () {
        try {
          localStorage.removeItem(prefKey);
          this.hidden = true;
          status.textContent = 'Saved view removed.';
        } catch (e) { unavailable(); }
      };
    }
    function apply() {
      var q = g('lq').value.trim().toLowerCase(), sp = g('lsp').value, mk = g('lmk').value, r = g('lr').value, f = g('lfrom').value, t = g('lto').value;
      view = L.filter(function (x) {
        return (!sp || x.sp === sp) && (!mk || x.mk === mk) && (!r || x.r === r) && (!f || (x.d && x.d >= f)) && (!t || (x.d && x.d <= t)) &&
          (!q || (String(x.m || '') + ' ' + String(x.pk || '')).toLowerCase().indexOf(q) >= 0);
      });
      pg = 1; compare(); draw();
    }
    function draw() {
      var pages = Math.max(1, Math.ceil(view.length / PER)), rows = view.slice((pg - 1) * PER, pg * PER);
      tb.innerHTML = rows.length ? rows.map(function (x) {
        return '<tr><td class="l nowrap s2">' + sday(x.d) + '</td><td class="l hg">' + esc(x.sp) + '</td><td class="l hg">' + esc(x.m) + '</td><td class="l s1"><b>' + esc(x.pk) + '</b> <span class="dim small">' + esc(x.mk) + '</span><span class="sg dim small">' + esc(x.sp) + ' &middot; ' + esc(x.m) + '</span></td>' +
          '<td class="s2">' + odds(x.o) + '</td><td class="hm">' + (x.u ? (+x.u).toFixed(2) : '<span class="dim">unpriced</span>') + '</td><td class="s5">' + (res[x.r] || esc(x.r)) + '</td><td class="hm s2' + (x.f ? '' : ' s0') + '" data-l="final">' + esc(x.f || '') + '</td><td class="s6">' + (x.u ? sgn(x.pl, 2) : '<span class="dim">N/A</span>') + '</td><td class="hm s2 s4' + (x.lead == null ? ' s0' : '') + '" data-s="before">' + lead(x.lead) + '</td></tr>';
      }).join('') : '<tr><td colspan="10" class="empty">No picks match these filters.</td></tr>';
      g('lcount').textContent = fmt(view.length) + ' of ' + fmt(L.length) + ' listed picks';
      g('lpg').textContent = pg + ' / ' + pages; g('lprev').disabled = pg <= 1; g('lnext').disabled = pg >= pages;
    }
    ['lsp', 'lmk', 'lr', 'lfrom', 'lto'].forEach(function (id) { g(id).addEventListener('change', apply); });
    g('lq').addEventListener('input', apply);
    g('lprev').onclick = function () { if (pg > 1) { pg--; draw(); } };
    g('lnext').onclick = function () { if (pg * PER < view.length) { pg++; draw(); } };
    ledgerSet = function (next) {
      L = next;
      var fill = function (id, vals) { var el = g(id), cur = el.value, seen = {}; el.innerHTML = '<option value="">All</option>' + vals.filter(function (v) { if (!v || seen[v]) return false; seen[v] = 1; return true; }).sort().map(function (v) { return '<option>' + esc(v) + '</option>'; }).join(''); el.value = cur; };
      fill('lsp', L.map(function (r) { return r.sp; })); fill('lmk', L.map(function (r) { return r.mk; }));
      fullAvailable = PRO_ON && next === FULL;
      if (fullAvailable) savedView();
      apply();
    };
    compare(); draw();
  }
  // Watchdog Pro: the full ledger, decrypted in the browser
  var FULL = null, DRILL = null, PRO_ON = false;
  function drillOpen(tr) {
    var dk = tr.getAttribute('data-dk'), lab = tr.getAttribute('data-lab') || '', dlg = document.getElementById('drill');
    if (!dlg) { dlg = document.createElement('dialog'); dlg.id = 'drill'; dlg.className = 'drill-dlg'; document.body.appendChild(dlg); dlg.addEventListener('click', function (e) { if (e.target === dlg || e.target.closest('[data-close]')) dlg.close(); }); }
    var head = '<div class="dh"><div><span class="lock">Watchdog Pro</span><h3>' + esc(lab) + '</h3></div><button class="btn sm ghost" data-close type="button" aria-label="Close">Close</button></div>';
    var idx = DRILL && DRILL[dk];
    if (!FULL || !idx) {
      dlg.innerHTML = head + '<div class="db"><p class="muted">' + (PRO_ON ? 'The pick list for this row is still loading. Try again in a moment.' : 'See the exact graded picks behind this row, and behind every other row on this page, with Watchdog Pro. The breakdowns are part of Pro too.') + '</p>' +
        (PRO_ON ? '' : '<a class="btn pro" data-offer="profile_drill" href="' + PRO + '">View Watchdog Pro</a>') + '</div>';
    } else {
      var rows = idx.map(function (i) { return FULL[i]; }).filter(Boolean), w = 0, l = 0, pu = 0, net = 0, risked = 0;
      rows.forEach(function (x) { if (x.r === 'W') w++; else if (x.r === 'L') l++; else pu++; net += +x.pl || 0; risked += +x.u || 0; });
      var res = { W: '<span class="st pos">Win</span>', L: '<span class="st neg">Loss</span>', P: '<span class="dim">Push</span>' };
      var thin = risked > 0 && risked < rows.length && (risked < 5 || risked * 2 < rows.length);
      dlg.innerHTML = head + '<div class="db"><p class="muted small" style="margin:0 0 10px">' + fmt(rows.length) + ' graded picks · ' + w + '-' + l + (pu ? '-' + pu : '') + ' · ' + sgn(net, 2) + ' units' + (risked && !thin ? ' · ' + sgn(100 * net / risked, 1, '%') + ' ROI' : '') + '</p>' +
        '<div class="tw"><table class="mini ledger stk"><thead><tr><th class="l s2">Date</th><th class="l s1">Pick</th><th class="s2">Odds</th><th class="s5">Result</th><th class="hm s2">Final</th><th class="s6">Units</th></tr></thead><tbody>' +
        rows.map(function (x) { return '<tr><td class="l nowrap s2">' + esc(x.d ? (+x.d.slice(5, 7)) + '/' + (+x.d.slice(8, 10)) + '/' + x.d.slice(2, 4) : '') + '</td><td class="l s1"><b>' + esc(x.pk) + '</b> <span class="dim small">' + esc(x.mk) + '</span><span class="sg dim small" style="display:block">' + esc(x.sp) + ' &middot; ' + esc(x.m) + '</span></td><td class="s2">' + odds(x.o) + '</td><td class="s5">' + (res[x.r] || esc(x.r)) + '</td><td class="hm s2' + (x.f ? '' : ' s0') + '" data-l="final">' + esc(x.f || '') + '</td><td class="s6">' + (x.u ? sgn(x.pl, 2) : '<span class="dim">N/A</span>') + '</td></tr>'; }).join('') +
        '</tbody></table></div></div>';
    }
    if (dlg.open) return;
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  }
  // On phones recordFirst moves the offer outside .phero. Update it in either location.
  function memberCard(message, action) {
    var card = root.querySelector('.unl');
    if (!card) return;
    card.classList.add('owned');
    card.innerHTML = '<b>' + esc(message) + '</b>' + (action || '');
    // Profile pages use a site-root base, so a bare fragment would open the homepage.
    var picks = card.querySelector('a[href="#picks"]');
    if (picks) picks.href = location.pathname + location.search + '#picks';
  }
  function unlock(s, o) {
    HWD.capper(s.id).then(function (d) {
      if (!completeLedger(d, o)) throw Error('Incomplete ledger');
      if (root.querySelector('#pro-file')) return loadProfile();   // it rendered locked, the sealed file is here now: draw the full profile
      memberCard('Your full history is open', '<a class="btn sm pro" href="#picks">View all ' + fmt(d.ledger.length) + ' graded picks</a>');
      HWD.stage && HWD.stage('history_ready');
      FULL = d.ledger; DRILL = d.drill || null;
      try { document.dispatchEvent(new CustomEvent('hwd:ledger', { detail: { ledger: FULL } })); } catch (e) {}  /* parity: explore.js */
      ledger(d.ledger || []);
      var hd = document.getElementById('lhead'); if (hd) hd.textContent = 'All ' + fmt((d.ledger || []).length) + ' graded picks';
      var lp = document.getElementById('lockedPicks'); if (lp) lp.remove();
      var lf = document.getElementById('lockfoot'); if (lf) lf.innerHTML = '<span class="lock">Watchdog Pro</span><span>Full graded log unlocked for your account.</span>';
    }).catch(function () {
      HWD.stage && HWD.stage('history_error');
      if (HWD._c) delete HWD._c[s.id];
      memberCard('Only the public sample loaded', '<button type="button" class="btn sm ghost" id="retryFull">Retry full history</button>');
      var retry = document.getElementById('retryFull');
      if (retry) retry.onclick = function () { retry.disabled = true; unlock(s,o); };
      var lf = document.getElementById('lockfoot');
      if (lf) lf.innerHTML = '<span class="lock">Watchdog Pro</span><span>The full log could not be verified. Showing the public record. Refresh or sign in again from your account page.</span>';
    });
  }
  function renderBasic(p) {
    var s = p.summary, c = s.id.slice(0, 6).toUpperCase(), w = s.name || '#' + c, t = TIER[s.tier] || TIER.small, none = p.reason === 'no_grades';
    document.title = (s.name || 'Handicapper #' + c) + ': ' + (none ? 'No Graded Picks Yet' : rec(s)) + ' | Handicapper Watchdog';
    var why = none
      ? 'Watchdog monitors this public account, but none of its picks have been graded yet. A record starts with the first pick posted before a game and graded from the final score. This page fills in on its own when that happens.'
      : p.reason === 'unreconciled'
      ? 'The detailed breakdown is held back because the pick history did not reproduce this record exactly at the last update. Watchdog does not publish analytics it cannot reconcile. The headline record below comes straight from the grading ledger.'
      : p.reason === 'updating' ? 'Grades on this account changed since its breakdown was last built, so the breakdown is being rebuilt from the current graded results. It returns at a coming update. The headline record below is current.'
      : 'The detailed breakdown for this account is still being built. The headline record below comes straight from the grading ledger.';
    root.innerHTML = '<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><a href="cappers.html">Rankings</a><span aria-hidden="true">/</span><span aria-current="page">' + esc(w) + '</span></nav>' +
      '<section class="phero"><div><div class="pid"><div class="pav">' + esc((w.replace(/^u\//, '').replace(/[^A-Za-z0-9]/g, '').slice(0, 2) || c.slice(0, 2)).toUpperCase()) + '</div><div><div class="eyebrow">' + (s.src ? 'Tracked on ' + esc(s.src) : 'Watchdog ID') + '</div><h1 class="idc">' + esc(w) + '</h1>' + (s.link && s.src ? '<p class="muted small" style="margin:6px 0 0">Public account: <a href="' + esc(s.link) + '" rel="nofollow noopener" target="_blank">' + esc(w) + ' on ' + esc(s.src) + '</a></p>' : '<p class="muted small">' + (s.name ? 'Public source link unavailable.' : 'Public source name and link unavailable. Use the Watchdog ID for this record.') + '</p>') +
      '<div class="pmeta"><span class="badge ' + t[0] + '" title="' + t[2] + '">' + t[1] + '</span></div><p class="muted small" style="margin:8px 0 0">' + (s.last_pick ? 'Last pick ' + day(s.last_pick) : 'No graded picks yet') + '</p></div></div></div>' +
      (none ? '' : '<div class="unl"><b>Breakdown unavailable</b><p>Upgrading will not unlock this record while it is being verified.</p><a class="btn ghost" href="cappers.html">Browse other records</a></div>') + '</section>' +
      kpis([[rec(s), 'Record'], [sgn(s.units, 2), 'Units won'], [sgn(s.roi, 1, '%'), 'ROI'], [pct(s.win_pct), 'Win %'], [fmt(s.picks), 'Graded picks'], [s.streak > 0 ? '<span class="pos">W' + s.streak + '</span>' : s.streak < 0 ? '<span class="neg">L' + (-s.streak) + '</span>' : '<span class="dim">n/a</span>', 'Current streak']]) +
      '<div class="disclosure" style="margin:16px 0"><b>' + (none ? 'No graded picks yet' : 'Detailed analytics not shown') + '</b><p class="muted">' + why + '</p></div>' +
       '<div id="ppend" style="margin-top:18px"></div>';
    recordFirst();
  }
})();
