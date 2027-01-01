/* Handicapper Watchdog: ledger analytics (parity with the TrustMyRecord Watchdog Pro board).
 * Pure functions on the graded pick ledger, no DOM. Used by explore.js in the browser and by tests/parity in node.
 * Formulas match build.py (agg, streaks, drawdown, odds_bucket, roi_from = net units / priced risked units x 100, unpriced picks excluded from ROI with thin-price guard) and the
 * TMR board (anStreaks, equity minus running peak). Stake is never inferred: a ledger row carries u (units risked) only when
 * the post gave a price, and the profile reports average stake as "not posted".
 * Ledger row: {d:'YYYY-MM-DD' (Pacific game date), sp, m (matchup), pk, mk, o (American odds or null), u (units risked), r:'W'|'L'|'P', pl (units)}
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.HWDA = api;
})(typeof window !== 'undefined' ? window : this, function () {
  'use strict';
  // Fewer picks than this in a row or panel: win % and ROI are hidden (the record and units are still shown).
  var MIN = { pct: 10, streak: 8, rolling: 10, drawdown: 20, profit_factor: 20, team: 3, volatility: 20 };
  var ROLL_WINDOWS = [10, 25, 50, 100];
  var PERIODS = [['D', 'Daily'], ['W', 'Weekly'], ['M', 'Monthly'], ['Y', 'Yearly'], ['A', 'All time']];
  var DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  var ODDS_ORDER = ['Heavy favorite (-200 or shorter)', 'Moderate favorite (-150 to -199)', 'Small favorite (-101 to -149)',
    'Small dog (+100 to +149)', 'Dog (+150 to +249)', 'Long shot (+250 or longer)'];

  function r2(x) { return Math.round(x * 100) / 100; }
  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }
  function isDate(d) { return typeof d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d); }

  // Oldest first. The sealed ledger is newest first (build.py writes hist[::-1]); equal dates keep the reversed order.
  function asc(rows, newestFirst) {
    var a = (rows || []).filter(function (x) { return x && (x.r === 'W' || x.r === 'L' || x.r === 'P'); });
    if (newestFirst !== false) a = a.slice().reverse(); else a = a.slice();
    var idx = a.map(function (x, i) { return [x, i]; });
    idx.sort(function (p, q) { var a1 = p[0].d || '', b1 = q[0].d || ''; return a1 < b1 ? -1 : a1 > b1 ? 1 : p[1] - q[1]; });
    return idx.map(function (p) { return p[0]; });
  }
  // Inclusive date range on the Pacific game date. Rows without a date are excluded once any bound is set.
  function range(a, from, to) {
    if (!from && !to) return a;
    return a.filter(function (x) { return isDate(x.d) && (!from || x.d >= from) && (!to || x.d <= to); });
  }

  // Average American price through the break even rate: a plain mean gives impossible prices such as -82. Same rule in build.py mean_odds.
  function beRate(o) { o = Number(o); return o > 0 ? 100 / (o + 100) : -o / (100 - o); }
  function meanOdds(sum, n) {
    if (!n) return null;
    var m = sum / n;
    return Math.round(m > 0.5 ? -100 * m / (1 - m) : 100 * (1 - m) / m);
  }

  function summarize(a) {
    var s = { picks: a.length, w: 0, l: 0, p: 0, net: 0, risked: 0, priced: 0, unpriced: 0, oddsN: 0, oddsSum: 0, winOddsSum: 0, winOddsN: 0, lossOddsSum: 0, lossOddsN: 0,
      grossWin: 0, grossLoss: 0, bigWin: null, bigLoss: null, plN: 0, plSum: 0, plSq: 0 };
    a.forEach(function (x) {
      var pl = num(x.pl), hasO = x.o != null && isFinite(Number(x.o));
      if (x.r === 'W') s.w++; else if (x.r === 'L') s.l++; else s.p++;
      s.net += pl; s.risked += num(x.u);
      if (hasO) s.priced++; else s.unpriced++;
      if (hasO && Math.abs(Number(x.o)) >= 100) {
        var q = beRate(x.o);
        s.oddsN++; s.oddsSum += q;
        if (x.r === 'W') { s.winOddsSum += q; s.winOddsN++; }
        if (x.r === 'L') { s.lossOddsSum += q; s.lossOddsN++; }
      }
      if (pl > 0) { s.grossWin += pl; if (s.bigWin == null || pl > s.bigWin) s.bigWin = pl; }
      if (pl < 0) { s.grossLoss += -pl; if (s.bigLoss == null || pl < s.bigLoss) s.bigLoss = pl; }
      if (num(x.u) > 0) { s.plN++; s.plSum += pl; s.plSq += pl * pl; }
    });
    var dec = s.w + s.l;
    var thinPrice = s.risked > 0 && s.risked < s.picks && (s.risked < 5 || s.risked * 2 < s.picks);
    return {
      picks: s.picks, w: s.w, l: s.l, p: s.p, net: r2(s.net), risked: r2(s.risked),
      priced: s.priced,
      roi: (s.risked > 0 && !thinPrice) ? r2(100 * s.net / s.risked) : null,
      win_pct: dec ? Math.round(1000 * s.w / dec) / 10 : null,
      avg_odds: meanOdds(s.oddsSum, s.oddsN),
      avg_odds_win: meanOdds(s.winOddsSum, s.winOddsN),
      avg_odds_loss: meanOdds(s.lossOddsSum, s.lossOddsN),
      unpriced: s.unpriced,
      gross_win: r2(s.grossWin), gross_loss: r2(s.grossLoss),
      profit_factor: s.grossLoss > 0 ? r2(s.grossWin / s.grossLoss) : null,   // null: no losing units yet (undefined, not infinite)
      big_win: s.bigWin == null ? null : r2(s.bigWin), big_loss: s.bigLoss == null ? null : r2(s.bigLoss),
      avg_win: s.w ? r2(s.grossWin / s.w) : null, avg_loss: s.l ? r2(-s.grossLoss / s.l) : null,
      // population standard deviation of units per priced pick (same basis as the profile "Volatility per pick" card)
      volatility: s.plN > 1 ? Math.round(1000 * Math.sqrt(Math.max(0, s.plSq / s.plN - Math.pow(s.plSum / s.plN, 2)))) / 1000 : null,
      volatility_n: s.plN,
      stake: null   // stake is not posted by the tracked accounts: never inferred
    };
  }

  // Equity curve and underwater curve, TMR formula: running sum of units, drawdown = running sum minus running peak (peak starts at 0).
  function equity(a) {
    var c = 0, pk = 0, mdd = 0, pts = [], dd = [], dates = [], inDd = 0, longest = 0;
    a.forEach(function (x) {
      c += num(x.pl); if (c > pk) pk = c;
      var d = c - pk; if (d < mdd) mdd = d;
      if (d < 0) { inDd++; if (inDd > longest) longest = inDd; } else inDd = 0;
      pts.push(r2(c)); dd.push(r2(d)); dates.push(x.d || null);
    });
    return { pts: pts, dd: dd, dates: dates, max_drawdown: r2(mdd), peak: r2(pk), final: r2(c), longest_underwater_picks: longest, underwater_now: a.length ? pts[pts.length - 1] < r2(pk) : false };
  }

  // TMR anStreaks, on W/L only (pushes skipped). Returns best run, worst run (negative), current run (signed) and the last ten decided results.
  function streaks(a) {
    var best = 0, worst = 0, run = 0, dec = [];
    a.forEach(function (x) {
      if (x.r === 'W') run = run > 0 ? run + 1 : 1; else if (x.r === 'L') run = run < 0 ? run - 1 : -1; else return;
      dec.push(x.r);
      if (run > best) best = run; if (run < worst) worst = run;
    });
    var l10 = dec.slice(-10), w10 = l10.filter(function (v) { return v === 'W'; }).length;
    return { best: best, worst: worst, cur: run, decided: dec.length, last10: l10.length ? w10 + '-' + (l10.length - w10) : null,
      current_label: run > 0 ? 'W' + run : run < 0 ? 'L' + (-run) : null };
  }

  // Win rate over each run of n decided picks. Needs n decided picks; fewer returns an empty series (the UI says so).
  function rolling(a, n) {
    var dec = a.filter(function (x) { return x.r === 'W' || x.r === 'L'; }), out = [], dts = [];
    if (dec.length < n) return { n: n, have: dec.length, pts: out, dates: dts };
    var w = 0, i;
    for (i = 0; i < dec.length; i++) {
      if (dec[i].r === 'W') w++;
      if (i >= n && dec[i - n].r === 'W') w--;
      if (i >= n - 1) { out.push(Math.round(1000 * w / n) / 10); dts.push(dec[i].d || null); }
    }
    return { n: n, have: dec.length, pts: out, dates: dts };
  }
  // Units over each run of n picks (any result), the TMR "rolling 10" form generalised to a window
  function rollingUnits(a, n) {
    var out = [], s = 0, i;
    for (i = 0; i < a.length; i++) { s += num(a[i].pl); if (i >= n) s -= num(a[i - n].pl); if (i >= n - 1) out.push(r2(s)); }
    return { n: n, have: a.length, pts: out };
  }

  function weekStart(d) {   // Monday of the ISO week, Pacific game date already
    var p = d.split('-'), t = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])), wd = (t.getUTCDay() + 6) % 7;
    t.setUTCDate(t.getUTCDate() - wd); return t.toISOString().slice(0, 10);
  }
  function weekday(d) { var p = d.split('-'); return DAYS[(new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).getUTCDay() + 6) % 7]; }
  function periodKey(unit, d) {
    if (!isDate(d)) return null;
    return unit === 'D' ? d : unit === 'W' ? weekStart(d) : unit === 'M' ? d.slice(0, 7) : unit === 'Y' ? d.slice(0, 4) : 'All time';
  }
  function oddsBucket(o) {
    if (o == null || !isFinite(Number(o))) return null; o = Number(o);
    if (o <= -200) return ODDS_ORDER[0];
    if (o <= -150) return ODDS_ORDER[1];
    if (o < 100 && o < 0) return ODDS_ORDER[2];
    if (o < 150) return ODDS_ORDER[3];
    if (o < 250) return ODDS_ORDER[4];
    return ODDS_ORDER[5];
  }
  var KEYS = {
    sport: function (x) { return x.sp || null; },
    market: function (x) { return x.mk || null; },
    side: function (x) { return x.o == null ? null : Number(x.o) < 0 ? 'Favorite' : 'Underdog'; },
    odds: function (x) { return oddsBucket(x.o); },
    weekday: function (x) { return isDate(x.d) ? weekday(x.d) : null; },
    month: function (x) { return isDate(x.d) ? x.d.slice(0, 7) : null; },
    overunder: function (x) { var t = String(x.pk || '').trim().toLowerCase(); return /^over\b/.test(t) ? 'Over' : /^under\b/.test(t) ? 'Under' : null; }
  };
  function group(a, keyf) {
    var g = {}, order = [];
    a.forEach(function (x) { var k = keyf(x); if (k == null || k === '') return; if (!g[k]) { g[k] = []; order.push(k); } g[k].push(x); });
    return order.map(function (k) { var s = summarize(g[k]); s.key = k; s.rows = g[k]; return s; });
  }
  function table(a, keyname, order) {
    var t = group(a, KEYS[keyname]);
    if (order) t.sort(function (x, y) { var i = order.indexOf(x.key), j = order.indexOf(y.key); return (i < 0 ? 99 : i) - (j < 0 ? 99 : j); });
    else if (keyname === 'month') t.sort(function (x, y) { return x.key < y.key ? -1 : 1; });
    else t.sort(function (x, y) { return y.picks - x.picks; });
    return t;
  }
  // Rows of a period table, oldest first
  function periods(a, unit) {
    var t = group(a, function (x) { return periodKey(unit, x.d); });
    t.sort(function (x, y) { return x.key < y.key ? -1 : x.key > y.key ? 1 : 0; });
    return t;
  }
  // After a win / after a loss: the previous decided pick in time order
  function after(a) {
    var prev = null, aw = [], al = [];
    a.forEach(function (x) {
      if (x.r === 'P') return;
      if (prev === 'W') aw.push(x); else if (prev === 'L') al.push(x);
      prev = x.r;
    });
    var out = [];
    if (aw.length) { var s = summarize(aw); s.key = 'After a win'; out.push(s); }
    if (al.length) { var t = summarize(al); t.key = 'After a loss'; out.push(t); }
    return out;
  }
  // Streak history by category: best run, worst run, current run, last 10 for every group with MIN.streak or more decided picks
  function streaksBy(a, keynames) {
    var out = [];
    (keynames || ['sport', 'market', 'side']).forEach(function (k) {
      group(a, KEYS[k]).forEach(function (g) {
        var st = streaks(g.rows);
        if (st.decided >= MIN.streak) out.push({ cat: k, key: g.key, picks: g.picks, best: st.best, worst: st.worst, cur: st.cur, current_label: st.current_label, last10: st.last10 });
      });
    });
    return out;
  }

  // Teams: the matchup is "Away @ Home" (or "A vs B"); a pick backs a team when the pick text starts with that team name.
  function sides(m) {
    var s = String(m || ''), p = s.split(/\s+(?:@|vs\.?|v)\s+/i);
    return p.length === 2 ? [p[0].trim(), p[1].trim()] : null;
  }
  function backed(x) {
    var sd = sides(x.m), pk = String(x.pk || '').trim().toLowerCase();
    if (!sd) return null;
    for (var i = 0; i < 2; i++) { var t = sd[i].toLowerCase(); if (t && pk.indexOf(t) === 0) return sd[i]; }
    return null;
  }
  function teamList(a) {
    var c = {};
    a.forEach(function (x) { var t = backed(x); if (t) c[t] = (c[t] || 0) + 1; });
    return Object.keys(c).map(function (k) { return { team: k, picks: c[k] }; }).sort(function (x, y) { return y.picks - x.picks || (x.team < y.team ? -1 : 1); });
  }
  function teamDrill(a, team) {
    var rows = a.filter(function (x) { return backed(x) === team; });
    var s = summarize(rows); s.key = team; s.rows = rows;
    s.by_market = group(rows, KEYS.market).sort(function (x, y) { return y.picks - x.picks; }).map(function (g) { delete g.rows; return g; });
    return s;
  }

  // Wilson score interval for a binomial win rate. Pushes are not decisions.
  function winInterval(w, l) {
    var n = w + l;
    if (!Number.isInteger(w) || !Number.isInteger(l) || w < 0 || l < 0 || !n) return null;
    var z = 1.95996398454, z2 = z * z, p = w / n;
    var center = w + z2 / 2, radius = z * Math.sqrt(n * p * (1 - p) + z2 / 4);
    return [Math.max(0, 100 * (center - radius) / (n + z2)), Math.min(100, 100 * (center + radius) / (n + z2))];
  }

  // Cluster scores by Pacific game date. This keeps same-game and same-day
  // observations together. Never infer a price or fill a missing game date.
  function evidence(list) {
    var days = new Map(), priced = new Map(), missing = false;
    list.forEach(function (x) {
      if (x.r !== 'W' && x.r !== 'L') return;
      if (!isDate(x.d)) missing = true;
      function add(groups, value) {
        var row = groups.get(x.d) || { n: 0, sum: 0 };
        row.n++; row.sum += value; groups.set(x.d, row);
      }
      add(days, x.r === 'W' ? 1 : 0);
      var price = Number(x.o);
      if (Number.isFinite(price) && Math.abs(price) >= 100) {
        add(priced, x.r === 'L' ? -1 : price > 0 ? price / 100 : -100 / price);
      }
    });
    function estimate(groups, bounded) {
      var n = 0, sum = 0, sizes = 0, variance = 0, g = groups.size;
      groups.forEach(function (r) { n += r.n; sum += r.sum; sizes += r.n * r.n; });
      var mean = n ? sum / n : null;
      var result = { n: n, days: missing ? null : g, value: n ? 100 * mean : null, interval: null };
      // Effective group count also guards against a single oversized slate.
      if (missing || g < 20 || n * n / sizes < 20) return result;
      groups.forEach(function (r) { variance += Math.pow(r.sum - mean * r.n, 2); });
      if (variance < 1e-12) return result;
      // Small-sample correction and conservative t(19) critical value.
      var half = 2.0931 * Math.sqrt(variance * g / (g - 1)) / n;
      result.interval = [100 * Math.max(bounded ? 0 : -1, mean - half),
                         100 * (bounded ? Math.min(1, mean + half) : mean + half)];
      return result;
    }
    return { win: estimate(days, true), roi: estimate(priced, false) };
  }

  function splitRecord(rows, size) {
    var a = asc(rows), dec = a.filter(function (x) { return x.r !== 'P'; });
    function details(list) {
      var s = summarize(list), eq = equity(list);
      s.evidence = evidence(list);
      s.interval = s.evidence.win.interval;
      s.drawdown = eq.max_drawdown;
      s.underwater = eq.dd.length ? eq.dd[eq.dd.length - 1] : null;
      return s;
    }
    var n = ROLL_WINDOWS.indexOf(size) === -1 ? 25 : size;
    return { total: details(a), recent: dec.length >= n ? details(dec.slice(-n)) : null,
      previous: dec.length >= 2 * n ? details(dec.slice(-2 * n, -n)) : null };
  }

  function tier(n) { return n >= 100 ? 'established' : n >= 20 ? 'developing' : 'small'; }
  // percentages are only shown at MIN.pct picks or more
  function pctOk(n) { return n >= MIN.pct; }

  // Everything the explorer shows, from one filtered ledger
  function analyze(a, o) {
    o = o || {};
    var rn = o.roll || 50, eq = equity(a);
    return {
      summary: summarize(a), eq: eq, streaks: streaks(a), rolling: rolling(a, rn), rollingUnits: rollingUnits(a, rn),
      periods: periods(a, o.period || 'M'), sport: table(a, 'sport'), market: table(a, 'market'), side: table(a, 'side', ['Favorite', 'Underdog']),
      odds: table(a, 'odds', ODDS_ORDER), weekday: table(a, 'weekday', DAYS), overunder: table(a, 'overunder'), after: after(a), streaksBy: streaksBy(a)
    };
  }

  return { evidence: evidence, splitRecord: splitRecord, winInterval: winInterval, MIN: MIN, ROLL_WINDOWS: ROLL_WINDOWS, PERIODS: PERIODS, DAYS: DAYS, ODDS_ORDER: ODDS_ORDER, asc: asc, range: range, summarize: summarize, equity: equity,
    streaks: streaks, rolling: rolling, rollingUnits: rollingUnits, periods: periods, periodKey: periodKey, weekStart: weekStart, oddsBucket: oddsBucket, group: group,
    table: table, after: after, streaksBy: streaksBy, sides: sides, backed: backed, teamList: teamList, teamDrill: teamDrill, tier: tier, pctOk: pctOk, analyze: analyze, KEYS: KEYS };
});
