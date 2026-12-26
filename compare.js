(function () {
  'use strict';
  var box = document.getElementById('cmp'), L = window.ProLib;
  var COLORS = ['#3987e5', '#c98500', '#9085e9', '#d55181'];   // one per column; names and table carry identity too
  var PERIODS = [['', 'All time'], ['90', 'Last 90 days'], ['30', 'Last 30 days']];
  var MIN_PICKS = 20;   // below this a column is flagged and never highlighted as best
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var NA = '<span class="dim">n/a</span>';
  var sgn = function (v, d, suf) { if (v == null) return NA; var n = +v; return '<span class="' + (n > 0 ? 'pos' : n < 0 ? 'neg' : '') + '">' + (n > 0 ? '+' : '') + n.toFixed(d) + (suf || '') + '</span>'; };
  var pct = function (v) { return v == null ? NA : (+v).toFixed(1) + '%'; };
  var date = function (d) { return d ? new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }) : 'n/a'; };

  var ids = [], period = '';
  function restore() {
    var qs = new URLSearchParams(location.search), requested = qs.get('p') || '';
    var candidates = (qs.get('ids') || '').split(',').map(function (id) {
      return id.trim().toLowerCase();
    }).filter(function (id, i, list) { return id && list.indexOf(id) === i; });
    ids = candidates.filter(function (id) { return /^[0-9a-f]{10}$/.test(id) && idx[id]; }).slice(0, 4);
    period = requested === '30' || requested === '90' ? requested : '';
    var notes = [];
    if (ids.length < candidates.length) notes.push('Some requested records are unavailable or exceed the four-record limit.');
    if (period !== requested) notes.push('This period is unavailable. Showing all time.');
    document.getElementById('cmpNotice').textContent = notes.join(' ');
    document.getElementById('aq').value = '';
    document.getElementById('as').hidden = true;
    update();
  }
  function navigate() {
    var url = new URL(location.href);
    if (ids.length) url.searchParams.set('ids', ids.join(',')); else url.searchParams.delete('ids');
    if (period) url.searchParams.set('p', period); else url.searchParams.delete('p');
    if (url.href !== location.href) history.pushState(null, '', url.href);
    restore();
  }
  var idx = {}, list = [], follows = [], cache = {}, builtAt = '', seq = 0;

  HWD.ready.then(function (s) {
    if (!s.pro) {
      box.innerHTML = '<div class="pb center" style="padding:40px 20px"><span class="lock">Watchdog Pro</span><h2 style="margin:10px 0 6px">Side by side comparisons are part of Watchdog Pro</h2>' +
        '<p class="muted" style="margin:0 0 16px">Compare up to four handicappers over the same dates, see their units on one chart and who was right when they disagreed.</p><a class="btn pro" href="pricing.html">See Watchdog Pro</a></div>';
      return;
    }
    Promise.all([
      fetch('data/index.json', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw 0; return r.json(); }),
      Promise.resolve(HWD.follows ? HWD.follows() : []).catch(function () { return []; })
    ]).then(function (x) {
      builtAt = x[0].built_at || (x[0].meta && x[0].meta.built_at) || '';
      x[0].cappers.forEach(function (c) { idx[c.id] = c; });
      list = x[0].cappers.filter(function (c) { return c.profile && c.picks; }).sort(function (a, b) { return b.picks - a.picks; });
      follows = [].concat(x[1] || []);
      shell();
      window.addEventListener('popstate', restore);
      restore();
    }).catch(function () { box.innerHTML = '<div class="empty">The rankings could not be loaded. Reload to try again.</div>'; });
  });

  function name(id) { var c = idx[id]; return c && c.name || '#' + id.slice(0, 6).toUpperCase(); }
  function dot(i) { return '<i class="cdot" style="background:' + COLORS[i] + '"></i>'; }
  // the full pick log or none: a capped public ledger would give wrong window figures
  function load(id) {
    if (cache[id]) return cache[id];
    var c = idx[id];
    cache[id] = !c.profile ? Promise.resolve({ p: null, log: null }) : fetch('data/p/' + id + '.json', {cache:'no-store'}).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (p) {
      if (p.detail === false) return { p: p, log: null };
      function checked(d) {
        if (!d || !L.matchesLedger(d.ledger, c)) {
          if (HWD._c) delete HWD._c[id];
          throw Error('Incomplete history');
        }
        return { p: Object.assign(p, d.deep || {}), log: d.ledger };
      }
      return p.gated ? HWD.capper(id).then(checked) : checked(p);
    }).catch(function () { delete cache[id]; return { p: null, log: null }; });
    return cache[id];
  }

  function shell() {
    box.innerHTML = '<div class="cbar"><div class="cfind"><input id="aq" type="text" autocomplete="off" placeholder="Add a handicapper by name or Watchdog ID" aria-label="Add handicapper"><div class="csugg" id="as" hidden></div></div>' +
      '<div class="cseg" id="seg" role="group" aria-label="Period">' + PERIODS.map(function (p) { return '<button type="button" data-p="' + p[0] + '">' + p[1] + '</button>'; }).join('') + '</div></div>' +
      '<div id="cmpNotice" role="status" class="muted small"></div><div class="cchips" id="chips"></div><div id="out"></div>';
    var q = document.getElementById('aq'), sug = document.getElementById('as'), hits = [];
    function close() { sug.hidden = true; sug.innerHTML = ''; }
    function find() {
      var v = q.value.trim().toLowerCase().replace(/^#|^@|^u\//, '');
      hits = [];
      if (v.length < 2) { close(); return; }
      for (var i = 0; i < list.length && hits.length < 8; i++) {
        var c = list[i], n = (c.name || '').toLowerCase().replace(/^@|^u\//, '');
        if (ids.indexOf(c.id) < 0 && (n.indexOf(v) >= 0 || c.id.indexOf(v) === 0)) hits.push(c);
      }
      sug.hidden = false;
      sug.innerHTML = ids.length >= 4 ? '<p>Four is the maximum. Remove one first.</p>' : hits.length ? hits.map(function (c) {
        return '<button type="button" data-add="' + c.id + '"><b>' + esc(name(c.id)) + '</b><span class="dim small">' + c.picks + ' graded picks</span></button>'; }).join('') : '<p>No tracked handicapper matches that.</p>';
    }
    function add(id) { if (ids.length < 4 && ids.indexOf(id) < 0) { ids.push(id); q.value = ''; close(); navigate(); } }
    q.addEventListener('input', find);
    q.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') close();
      if (e.key === 'Enter') { e.preventDefault(); if (hits[0] && !sug.hidden) add(hits[0].id); }
    });
    document.addEventListener('click', function (e) { if (!e.target.closest('.cfind')) close(); });
    box.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      if (b.hasAttribute('data-add')) add(b.getAttribute('data-add'));
      else if (b.hasAttribute('data-rm')) { ids = ids.filter(function (x) { return x !== b.getAttribute('data-rm'); }); navigate(); }
      else if (b.hasAttribute('data-p')) { if (period !== b.getAttribute('data-p')) { period = b.getAttribute('data-p'); navigate(); } }
    });
  }

  function chips() {
    var h = ids.map(function (id, i) {
      var c = idx[id], n = esc(name(id));
      return '<span class="cchip">' + dot(i) + (c.profile ? '<a href="handicappers/' + (c.u ? c.u + '/' : id + '.html') + '">' + n + '</a>' : n) + '<button type="button" data-rm="' + id + '" aria-label="Remove ' + n + '">&times;</button></span>';
    }).join('');
    var mine = follows.filter(function (id) { return idx[id] && idx[id].picks && ids.indexOf(id) < 0; }).slice(0, 6);
    if (ids.length < 4 && mine.length) h += '<span class="dim small">From your watchlist:</span>' + mine.map(function (id) { return '<button type="button" class="chip" data-add="' + id + '">+ ' + esc(name(id)) + '</button>'; }).join('');
    var el = document.getElementById('chips'); el.innerHTML = h; el.hidden = !h;
  }

  function from() { return period ? new Date(Date.parse(asOf()) - (Number(period) - 1) * 864e5).toISOString().slice(0, 10) : ''; }

  function asOf() { return new Date(builtAt).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' }); }
  // every section names the dates it covers
  function span() { return period ? 'Games from ' + date(from()) + ' through ' + date(asOf()) : 'All tracked picks through ' + date(asOf()); }

  function update() {
    [].forEach.call(document.querySelectorAll('#seg button'), function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-p') === period); });
    chips();
    var out = document.getElementById('out'), mine = ++seq;
    if (!ids.length) { out.innerHTML = '<div class="empty">Add up to four handicappers to compare.</div>'; return; }
    out.innerHTML = '<div class="empty">Loading records...</div>';
    Promise.all(ids.map(load)).then(function (got) {
      if (mine !== seq) return;
      var f = from();
      var cols = ids.map(function (id, i) {
        var g = got[i], c = idx[id];
        if (period && g.log) {
          var end = asOf();
          g = Object.assign({}, g, {log: g.log.filter(function (r) { return r.d && r.d >= f && r.d <= end; })});
        }
        var st = g.log ? L.periodStats(g.log, f) : null;
        var s = period ? st : { w: c.w, l: c.l, p: c.p || 0, picks: c.picks, units: c.units, roi: c.roi, win_pct: c.win_pct, drawdown: g.p && g.p.advanced ? g.p.advanced.max_drawdown : null };
        return { id: id, i: i, c: c, p: g.p, log: g.log, st: st, s: s };
      });
      out.innerHTML = table(cols) + chartBox(cols, f) + versus(cols, f) + breakdown(cols, f, 'sp', 'By sport') + breakdown(cols, f, 'mk', 'By bet type');
      var retry = out.querySelector('#cmpretry');
      if (retry) retry.onclick = update;
      wireExport(out); wireChart(out, cols, f);
    });
  }

  function table(cols) {
    function row(label, show, val) {
      var best = null;
      if (val) {
        var vs = cols.map(function (o) { return o.s && o.s.picks >= MIN_PICKS && val(o) != null ? +val(o) : null; });
        var ok = vs.filter(function (v) { return v != null; });
        if (ok.length > 1) { var m = Math.max.apply(null, ok); if (ok.filter(function (v) { return v === m; }).length === 1) best = vs.indexOf(m); }
      }
      return '<tr><td class="l">' + label + '</td>' + cols.map(function (o, i) { return '<td' + (best === i ? ' class="cbest"' : '') + '>' + show(o) + '</td>'; }).join('') + '</tr>';
    }
    function per(f) { return function (o) { return o.s ? f(o.s, o) : NA; }; }
    var h = '<div class="tw"><table class="mini cmpt"><thead><tr><th class="l">' + PERIODS.filter(function (p) { return p[0] === period; })[0][1] + '</th>' +
      cols.map(function (o) { return '<th>' + dot(o.i) + esc(name(o.id)) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      row('Record', per(function (s) { return s.w + '-' + s.l + (s.p ? '-' + s.p : ''); })) +
      row('Graded picks', per(function (s) { return s.picks + (s.picks && s.picks < MIN_PICKS ? '<small>small sample</small>' : ''); })) +
      row('Units', per(function (s) { return s.picks ? sgn(s.units, 2) : NA; }), function (o) { return o.s.units; }) +
      row('ROI', per(function (s) { return sgn(s.roi, 1, '%'); }), function (o) { return o.s.roi; }) +
      row('Win rate', per(function (s) { return pct(s.win_pct); }), function (o) { return o.s.win_pct; }) +
      row('Max drawdown', per(function (s) { return s.picks ? sgn(s.drawdown, 2, 'u') : NA; }), function (o) { return o.s.drawdown == null ? null : -Math.abs(o.s.drawdown); });
    if (!period) {
      var adv = function (o) { return o.p && o.p.advanced || {}; };
      h += row('Average odds', function (o) { var a = o.p && o.p.overview && o.p.overview.avg_odds; return a == null ? NA : (a > 0 ? '+' : '') + a; }) +
        row('Current streak', function (o) { var k = o.c.streak; return k > 0 ? '<span class="pos">W' + k + '</span>' : k < 0 ? '<span class="neg">L' + (-k) + '</span>' : '0'; }) +
        (cols.some(function (o) { var v = adv(o).clv; return v && v.beat_pct != null; }) ? row('Beat closing line', function (o) { var v = adv(o).clv; return !v || v.beat_pct == null ? NA : pct(v.beat_pct) + '<small>of ' + v.n + '</small>'; }) : '') +
        row('Z score vs break even', function (o) { return sgn(adv(o).z && adv(o).z.z, 2); }) +
        row('Profitable months', function (o) { var m = o.p && o.p.summary || {}; return m.months ? (m.months_up || 0) + ' of ' + m.months : NA; }) +
        row('Tracked since', function (o) { return o.c.first_pick ? date(o.c.first_pick) : NA; });
    }
    var gone = cols.filter(function (o) { return !o.log; }).map(function (o) { return name(o.id); });
    return h + '</tbody></table></div><p class="cnote muted small">' + span() + '. ' + (period ? '' : 'All time starts when tracking began for each handicapper (see Tracked since). ') +
      'ROI is units divided by wins plus losses. ' + (period || !cols.some(function (o) { var v = o.p && o.p.advanced && o.p.advanced.clv; return v && v.beat_pct != null; }) ? '' : 'Closing line figures show only where at least half of a record has a closing price (count shown). ') +
      'Win rate leaves pushes out. Max drawdown is the largest fall from a high point in units inside the period. Highlighted: best among columns with at least ' + MIN_PICKS + ' graded picks. Past results do not guarantee future results.' +
      (gone.length ? ' Full history unavailable for ' + esc(gone.join(', ')) + '. Export paused.' : '') +
      (cols.some(function (o) { return !o.log && !o.p && o.c.profile; }) ? ' <button class="btn sm ghost" id="cmpretry" type="button">Retry missing records</button>' : '') +
      '<button class="btn sm ghost" id="cmpcsv" type="button"' + (gone.length ? ' disabled' : '') + '>Export CSV</button></p>';
  }

  // the CSV holds the cells of the summary table, nothing added
  function wireExport(out) {
    var tb = out.querySelector('table.cmpt'), b = out.querySelector('#cmpcsv'); if (!tb || !b) return;
    b.onclick = function () {
      var rows = [].map.call(tb.rows, function (tr) { return [].map.call(tr.cells, function (c) {
        var t = c.cloneNode(true); [].forEach.call(t.querySelectorAll('small'), function (x) { x.remove(); });
        var v = t.textContent.trim(); return v === 'n/a' ? '' : /^[+-]?\d+(\.\d+)?$/.test(v) ? +v : v;
      }); });
      var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([L.compareCSV(rows[0], rows.slice(1))], { type: 'text/csv;charset=utf-8' })); a.download = 'watchdog-compare.csv'; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
    };
  }

  // ---------- units over time ----------
  var W = 760, H = 300, PL = 48, PR = 12, PT = 12, PB = 26, scale = null;
  function day(d) { return Date.parse(d + 'T00:00:00Z') / 864e5; }
  function chartBox(cols, f) {
    var series = cols.filter(function (o) { return o.st && o.st.daily.length; });
    scale = null;
    if (!series.length) return '';
    var narrow = box.clientWidth < 600; W = narrow ? 360 : 760; H = narrow ? 260 : 300; PL = narrow ? 34 : 48;   // keeps axis text readable on a phone
    var end = new Date(builtAt).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });
    var x0 = day(f || series.map(function (o) { return o.st.daily[0].d; }).sort()[0]), x1 = day(end), lo = 0, hi = 0;
    series.forEach(function (o) { o.st.daily.forEach(function (p) { lo = Math.min(lo, p.u); hi = Math.max(hi, p.u); x1 = Math.max(x1, day(p.d)); }); });
    if (x1 <= x0) x0 = x1 - 1;
    var raw = (hi - lo || 2) / 4, mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), step = [1, 2, 5, 10].filter(function (m) { return m * mag >= raw; })[0] * mag;
    lo = Math.floor(lo / step) * step; hi = Math.max(Math.ceil(hi / step) * step, lo + step);
    var X = function (d) { return PL + (day(d) - x0) / (x1 - x0) * (W - PL - PR); }, Y = function (u) { return PT + (hi - u) / (hi - lo) * (H - PT - PB); };
    var g = '';
    for (var v = lo; v <= hi + step / 2; v += step) { var y = Y(v).toFixed(1), z = Math.abs(v) < step / 1000; g += '<line class="' + (z ? 'czero' : 'cgrid') + '" x1="' + PL + '" x2="' + (W - PR) + '" y1="' + y + '" y2="' + y + '"/><text x="' + (PL - 8) + '" y="' + (+y + 4) + '" text-anchor="end">' + (v > 0 && !z ? '+' : '') + (z ? 0 : +v.toFixed(2)) + '</text>'; }
    var label = function (n) { return new Date(n * 864e5).toLocaleDateString('en-US', x1 - x0 > 300 ? { month: 'short', year: 'numeric', timeZone: 'UTC' } : { month: 'short', day: 'numeric', timeZone: 'UTC' }); };
    g += '<text x="' + PL + '" y="' + (H - 6) + '">' + label(x0) + '</text><text x="' + (W - PR) + '" y="' + (H - 6) + '" text-anchor="end">' + label(x1) + '</text>';
    series.forEach(function (o) {
      // a step line: the total only moves on days with a graded pick
      var d = o.st.daily, path = 'M' + X(f || d[0].d).toFixed(1) + ' ' + Y(0).toFixed(1);
      d.forEach(function (p) { path += 'H' + X(p.d).toFixed(1) + 'V' + Y(p.u).toFixed(1); });
      g += '<path d="' + path + 'H' + (W - PR) + '" fill="none" stroke="' + COLORS[o.i] + '" stroke-width="2" stroke-linejoin="round"/>';
    });
    scale = { x0: x0, x1: x1, series: series };
    return '<section class="csec"><h2>Units over time</h2><p class="muted small">Running total of units on graded picks, by game date. ' + span() + '.</p><div class="cchart"><svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Running units for the selected handicappers">' + g +
      '<line id="cx" class="czero" y1="' + PT + '" y2="' + (H - PB) + '" style="display:none"/></svg><div class="ctip" id="ct" hidden></div></div></section>';
  }
  function wireChart(out) {
    var svg = out.querySelector('.cchart svg'); if (!svg || !scale) return;
    var line = svg.querySelector('#cx'), tip = out.querySelector('#ct'), sc = scale;
    function move(e) {
      var r = svg.getBoundingClientRect(), vx = Math.max(PL, Math.min(W - PR, (e.clientX - r.left) / r.width * W));
      var n = Math.round(sc.x0 + (vx - PL) / (W - PL - PR) * (sc.x1 - sc.x0)), d = new Date(n * 864e5).toISOString().slice(0, 10);
      var x = PL + (n - sc.x0) / (sc.x1 - sc.x0) * (W - PL - PR);
      line.setAttribute('x1', x); line.setAttribute('x2', x); line.style.display = '';
      tip.innerHTML = '<b>' + date(d) + '</b>' + sc.series.map(function (o) {
        var u = null; o.st.daily.some(function (p) { if (p.d > d) return true; u = p.u; return false; });
        return '<span>' + dot(o.i) + esc(name(o.id)) + '<em>' + (u == null ? 'no picks yet' : (u > 0 ? '+' : '') + u.toFixed(2) + 'u') + '</em></span>';
      }).join('');
      tip.hidden = false;
      var px = x / W * r.width + 16;
      tip.style.left = (px > r.width / 2 ? Math.max(0, px - tip.offsetWidth - 14) : px + 14) + 'px';
    }
    function leave() { line.style.display = 'none'; tip.hidden = true; }
    svg.addEventListener('pointermove', move); svg.addEventListener('pointerdown', move); svg.addEventListener('pointerleave', leave);
  }

  // ---------- head to head ----------
  function versus(cols, f) {
    var have = cols.filter(function (o) { return o.log; });
    if (have.length < 2) return '';
    var h = '<section class="csec"><h2>Head to head</h2><p class="muted small">Each match uses the same game, bet type and final score. Props and markets with conflicting picks are excluded. Opposite sides can both win or both lose when the lines differ. ' + span() + '.</p>';
    have.forEach(function (a, i) {
      have.slice(i + 1).forEach(function (b) {
        var r = L.headToHead(a.log, b.log, f), an = esc(name(a.id)), bn = esc(name(b.id));
        h += '<div class="cvs"><h3>' + dot(a.i) + an + ' vs ' + dot(b.i) + bn + '</h3>';
        if (!r.shared) { h += '<p class="muted small">No matching markets in this period.</p></div>'; return; }
        h += '<div class="cnums"><span><b>' + r.shared + '</b>matching markets</span><span><b>' + r.agreed + '</b>same side</span><span><b>' + r.split + '</b>opposite sides</span>' +
          (r.split ? '<span><b>' + r.aWon + ' to ' + r.bWon + '</b>outright split wins, ' + an + ' first</span>' : '') +
          (r.bothWon ? '<span><b>' + r.bothWon + '</b>both won</span>' : '') +
          (r.bothLost ? '<span><b>' + r.bothLost + '</b>both lost</span>' : '') +
          (r.pushed ? '<span><b>' + r.pushed + '</b>with a push</span>' : '') + '</div>';
        if (r.games.length > 5) h += '<p class="muted small">Latest 5 of ' + r.games.length + ' matches.</p>';
        h += r.games.slice(0, 5).map(function (g) {
          var side = function (o, x) { return '<span>' + dot(o.i) + esc(x.pk) + ' <b class="' + (x.r === 'W' ? 'pos' : x.r === 'L' ? 'neg' : '') + '">' + x.r + '</b></span>'; };
          return '<div class="cgame"><span class="dim">' + date(g.d) + ' &middot; ' + esc(g.sp) + ' &middot; ' + esc(g.m) + ' &middot; ' + esc(g.a.mk) + '</span>' + side(a, g.a) + side(b, g.b) + '</div>';
        }).join('') + '</div>';
      });
    });
    return h + '</section>';
  }

  // ---------- by sport and bet type ----------
  function breakdown(cols, f, key, title) {
    var g = cols.map(function (o) { return o.log ? L.groupBy(o.log, f, key) : {}; }), total = {};
    g.forEach(function (x) { Object.keys(x).forEach(function (k) { total[k] = (total[k] || 0) + x[k].picks; }); });
    var keys = Object.keys(total).sort(function (a, b) { return total[b] - total[a]; }).slice(0, 8);
    if (!keys.length) return '';
    return '<section class="csec"><h2>' + title + '</h2><p class="muted small">Units, with won, lost and pushed picks underneath. ' + span() + '.' + (Object.keys(total).length > 8 ? ' The 8 with the most picks are shown.' : '') + '</p><div class="tw"><table class="mini cmpt"><thead><tr><th class="l">Units</th>' + cols.map(function (o) { return '<th>' + dot(o.i) + esc(name(o.id)) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      keys.map(function (k) {
        return '<tr><td class="l">' + esc(k) + '</td>' + g.map(function (x) { var s = x[k]; return '<td>' + (s ? sgn(s.units, 2) + '<small>' + s.w + '-' + s.l + (s.p ? '-' + s.p : '') + '</small>' : NA) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table></div></section>';
  }
})();
