// Watchdog Pro preview library (impl-pro-1205). Pure functions, no DOM, no network: board rows, filter and sort,
// consensus (graded games only), CSV, alert matching with a dry run dispatcher, daily digest, pending picks contract.
// Philosophy: proof free, action paid. Nothing here invents a missing field: absent stays null and prints as blank/"not posted".
(function (root, factory) { if (typeof module === 'object' && module.exports) module.exports = factory(); else root.ProLib = factory(); })(this, function () {
  'use strict';
  var GRADED = { W: 1, L: 1, P: 1 };
  var TIER_RANK = { established: 3, developing: 2, small: 1 };
  var num = function (v) { return v == null || v === '' || isNaN(+v) ? null : +v; };
  var r2 = function (v) { return Math.round(v * 100) / 100; };

  // ---------- pick parsing ----------
  // side key: totals -> Over/Under, spread/moneyline/puck line -> the team (ML and spread on one team are ONE pick per account).
  function periodOf(mk) { return /first half|1st half|1h/i.test(mk || '') ? '1H' : /first quarter|1st quarter|1q/i.test(mk || '') ? '1Q' : 'G'; }
  function parseSide(pk, mk) {
    var s = String(pk || '').replace(/−/g, '-').trim(), m = /^(over|under)\b/i.exec(s);
    if (/team total|player prop|prop/i.test(mk || '')) return null;            // ambiguous owner of the number: never grouped
    if (/total/i.test(mk || '') || m) return m ? { kind: 'total', side: m[1][0].toUpperCase() + m[1].slice(1).toLowerCase() } : null;
    var team = s.replace(/\s*[+-]\d+(\.\d+)?\s*$/, '').replace(/\s+(ML|moneyline)$/i, '').trim();
    return team ? { kind: 'side', side: team } : null;
  }
  function gameKey(r) { return [r.date, r.sport, r.game, periodOf(r.market)].join('|'); }
  function sideKey(r) { var p = parseSide(r.pick, r.market); return p ? gameKey(r) + '|' + p.kind + ':' + p.side : null; }

  // ---------- board ----------
  // index: public data/index.json, ledgers: {id: [ledger rows]} (public last 10 in preview; the full decrypted ledger for a Pro account).
  function buildBoard(index, ledgers) {
    var by = {}; (index.cappers || []).forEach(function (c) { by[c.id] = c; });
    var out = [];
    Object.keys(ledgers || {}).forEach(function (id) {
      var c = by[id]; if (!c) return;
      (ledgers[id] || []).forEach(function (l, i) {
        out.push({
          rid: id + ':' + i, id: id, name: c.name || ('#' + id.slice(0, 6).toUpperCase()), src: c.src || null, tier: c.tier || null,
          sample: c.picks, roi: num(c.roi), roi30: c.r30 ? num(c.r30.roi) : null, roi7: c.r7 ? num(c.r7.roi) : null, units: num(c.units),
          date: l.d || null, sport: l.sp || null, game: l.m || null, market: l.mk || null, pick: l.pk || null,
          odds: num(l.o), stake: num(l.u), result: l.r || null, pl: num(l.pl), final: l.f || null, link: c.link || null
        });
      });
    });
    return out;
  }
  function daysBetween(a, b) { return Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 864e5); }
  // f: {sports[], markets[], tiers[], minSample, roiWindow 'all'|'30d'|'7d', minRoi, recencyDays, today, q, results[], followedOnly+follows}
  function filterRows(rows, f) {
    f = f || {};
    var q = (f.q || '').trim().toLowerCase();
    var key = f.roiWindow === '7d' ? 'roi7' : f.roiWindow === '30d' ? 'roi30' : 'roi';
    return rows.filter(function (r) {
      if (f.sports && f.sports.length && f.sports.indexOf(r.sport) < 0) return false;
      if (f.markets && f.markets.length && f.markets.indexOf(r.market) < 0) return false;
      if (f.tiers && f.tiers.length && f.tiers.indexOf(r.tier) < 0) return false;
      if (f.minSample && !(r.sample >= f.minSample)) return false;
      if (f.minRoi != null && f.minRoi !== '' && !(r[key] != null && r[key] >= +f.minRoi)) return false;
      if (f.recencyDays != null && f.recencyDays !== '' && f.today) { if (!r.date || daysBetween(r.date, f.today) > +f.recencyDays) return false; }
      if (f.results && f.results.length && f.results.indexOf(r.result) < 0) return false;
      if (f.followedOnly && (f.follows || []).indexOf(r.id) < 0) return false;
      if (q && (r.name || '').toLowerCase().indexOf(q) < 0 && (r.game || '').toLowerCase().indexOf(q) < 0 && (r.pick || '').toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
  }
  // stable sort; null/blank values always last whatever the direction
  function sortRows(rows, key, dir) {
    var d = dir === 'asc' ? 1 : -1, rank = key === 'tier';
    return rows.map(function (r, i) { return [r, i]; }).sort(function (a, b) {
      var x = a[0][key], y = b[0][key]; if (rank) { x = TIER_RANK[x] || null; y = TIER_RANK[y] || null; }
      var nx = x == null || x === '', ny = y == null || y === '';
      if (nx || ny) return nx && ny ? a[1] - b[1] : nx ? 1 : -1;
      if (x < y) return -d; if (x > y) return d; return a[1] - b[1];
    }).map(function (p) { return p[0]; });
  }

  // ---------- consensus ----------
  // Graded games only. Accounts must clear the record qualifier (minSample graded picks). One pick per account per game side.
  // includePending is for the Pro only pending experience (flag); the public build never passes it.
  function consensus(rows, o) {
    o = o || {}; var minSample = o.minSample == null ? 100 : o.minSample, minAgree = o.minAgree || 2, seenAcct = {}, games = {}, skipped = { ungraded: 0, unqualified: 0, unparsed: 0 };
    rows.forEach(function (r) {
      var graded = !!GRADED[r.result];
      if (!graded && !o.includePending) { skipped.ungraded++; return; }
      if (graded && o.includePending && o.pendingOnly) return;
      if (!(r.sample >= minSample)) { skipped.unqualified++; return; }
      var p = parseSide(r.pick, r.market); if (!p) { skipped.unparsed++; return; }
      var gk = gameKey(r), dk = r.id + '|' + gk + '|' + p.kind + ':' + p.side; if (seenAcct[dk]) return; seenAcct[dk] = 1;
      var g = games[gk] = games[gk] || { gk: gk, date: r.date, sport: r.sport, game: r.game, period: periodOf(r.market), sides: {} };
      (g.sides[p.kind + ':' + p.side] = g.sides[p.kind + ':' + p.side] || []).push(r);
    });
    var out = [];
    Object.keys(games).forEach(function (gk) {
      var g = games[gk], keys = Object.keys(g.sides).sort(function (a, b) { return g.sides[b].length - g.sides[a].length; });
      var top = keys[0], agree = g.sides[top], against = []; keys.slice(1).forEach(function (k) { against = against.concat(g.sides[k]); });
      if (agree.length < minAgree) return;
      var res = {}; agree.forEach(function (r) { res[r.result || 'pending'] = 1; });
      var rk = Object.keys(res), net = 0, anyNet = false;
      agree.forEach(function (r) { if (r.pl != null) { net += r.pl; anyNet = true; } });
      out.push({ date: g.date, sport: g.sport, game: g.game, period: g.period, side: top.split(':').slice(1).join(':'), kind: top.split(':')[0],
        agree: agree.map(function (r) { return { id: r.id, name: r.name, pick: r.pick, odds: r.odds, result: r.result }; }),
        against: against.map(function (r) { return { id: r.id, name: r.name, pick: r.pick, result: r.result }; }),
        n_agree: agree.length, n_against: against.length, contested: against.length > 0,
        result: rk.length === 1 ? rk[0] : 'mixed', net: anyNet ? r2(net) : null });
    });
    out.sort(function (a, b) { return b.date < a.date ? -1 : b.date > a.date ? 1 : b.n_agree - a.n_agree; });
    out.skipped = skipped; return out;
  }

  // ---------- CSV (RFC 4180; same columns as on screen; absent value = blank cell, never filled in) ----------
  var BOARD_COLS = [['date', 'Date'], ['name', 'Handicapper'], ['tier', 'Tier'], ['sample', 'Graded picks'], ['sport', 'Sport'], ['game', 'Game'], ['market', 'Market'], ['pick', 'Pick'], ['odds', 'Odds'], ['result', 'Result'], ['pl', 'Units']];
  var CONS_COLS = [['date', 'Date'], ['sport', 'Sport'], ['game', 'Game'], ['side', 'Side'], ['n_agree', 'Accounts agreeing'], ['n_against', 'Accounts against'], ['result', 'Result'], ['net', 'Net units']];
  function cell(v) {
    if (v == null) return '';
    var s = String(v);
    if (typeof v === 'string' && /^([=+@\t\r]|-(?![\d.]))/.test(s)) s = "'" + s;          // spreadsheet formula guard on text only
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(cols, rows) {
    return [cols.map(function (c) { return cell(c[1]); }).join(',')].concat(rows.map(function (r) { return cols.map(function (c) { return cell(r[c[0]]); }).join(','); })).join('\r\n') + '\r\n';
  }
  function parseCSV(text) {
    var rows = [], row = [], f = '', q = false, i = 0, c;
    for (; i < text.length; i++) {
      c = text[i];
      if (q) { if (c === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
      else if (c === '"') q = true; else if (c === ',') { row.push(f); f = ''; }
      else if (c === '\r') { /* skip */ } else if (c === '\n') { row.push(f); rows.push(row); row = []; f = ''; } else f += c;
    }
    if (f !== '' || row.length) { row.push(f); rows.push(row); }
    return rows.map(function (r) { return r.map(function (x) { return /^'([=+@\t\r]|-(?![\d.]))/.test(x) ? x.slice(1) : x; }); });
  }
  // compare table export: rows of [label, v1, v2...] built by the page from the same values it shows
  function compareCSV(headers, lines) { return toCSV(headers.map(function (h, i) { return [i, h]; }), lines.map(function (l) { var o = {}; l.forEach(function (v, i) { o[i] = v; }); return o; })); }

  // ---------- open contest picks ----------
  // Contest dates are text such as "Dec 7" without a year. Only a date that is clearly past is dropped: the source lists pending picks only.
  function contestOpen(d, today) {
    var t = Date.parse(today + 'T00:00:00Z'), y = new Date(t).getUTCFullYear(), best = null;
    [y - 1, y, y + 1].forEach(function (q) { var x = Date.parse(d + ' ' + q + ' 00:00:00 GMT'); if (!isNaN(x) && (best == null || Math.abs(x - t) < Math.abs(best - t))) best = x; });
    return best == null || best >= t;
  }
  // how many of the same contestants hold the opposite side of the same game (a total against a total, a team against a team)
  function contestAgainst(e, list) {
    var tot = /^(over|under)$/i;
    return list.reduce(function (n, x) { return n + (x.d === e.d && x.m === e.m && x.side !== e.side && tot.test(x.side) === tot.test(e.side) ? x.n : 0); }, 0);
  }

  // ---------- alert rules + dry run dispatcher ----------
  // rule: {id, name, scope 'followed'|'all', types['graded','consensus','streak'], sports[], markets[], minSample, minRoi30, streak, channel 'email'|'push', on}
  // event: {type, capper:{id,name,sample,roi30,streak}, row?, consensus?}
  function ruleMatches(rule, ev, follows, o) {
    if (rule.on === false) return false;
    if (ev.type === 'pending' && !(o && o.allowPending)) return false;                // pending picks never alert unless the review flag is on
    if ((rule.types || ['graded']).indexOf(ev.type) < 0) return false;
    if (rule.capperIds && rule.capperIds.indexOf(ev.capper.id) < 0) return false;
    if ((rule.scope || 'followed') === 'followed' && (follows || []).indexOf(ev.capper.id) < 0) return false;
    var sport = ev.row ? ev.row.sport : ev.consensus ? ev.consensus.sport : null, market = ev.row ? ev.row.market : null;
    if (rule.sports && rule.sports.length && rule.sports.indexOf(sport) < 0) return false;
    if (rule.markets && rule.markets.length && market && rule.markets.indexOf(market) < 0) return false;
    if (rule.minSample && !(ev.capper.sample >= rule.minSample)) return false;
    if (rule.minRoi30 != null && rule.minRoi30 !== '' && !(ev.capper.roi30 != null && ev.capper.roi30 >= +rule.minRoi30)) return false;
    if (ev.type === 'streak' && !(Math.abs(ev.capper.streak || 0) >= (rule.streak || 3))) return false;
    return true;
  }
  // per account alert preferences {id: {graded, consensus, streak, channel}} become one rule per account
  function rulesFromPrefs(prefs) {
    return Object.keys(prefs || {}).map(function (id) {
      var p = prefs[id], t = ['graded', 'consensus', 'streak'].filter(function (k) { return p[k]; });
      return t.length ? { id: 'acct-' + id, name: 'Account ' + id, scope: 'all', capperIds: [id], types: t, channel: p.channel === 'push' ? 'push' : 'email' } : null;
    }).filter(Boolean);
  }
  function describe(ev) {
    if (ev.type === 'graded') return ev.capper.name + ': ' + ev.row.pick + ' (' + ev.row.game + ') graded ' + ev.row.result + (ev.row.pl != null ? ' ' + (ev.row.pl > 0 ? '+' : '') + ev.row.pl + 'u' : '');
    if (ev.type === 'consensus') return ev.consensus.n_agree + ' accounts on ' + ev.consensus.side + ' in ' + ev.consensus.game + ' graded ' + ev.consensus.result;
    if (ev.type === 'streak') return ev.capper.name + ' is on a ' + (ev.capper.streak > 0 ? 'W' : 'L') + Math.abs(ev.capper.streak) + ' streak';
    return ev.type;
  }
  // Dry run only: returns the alerts it WOULD send. There is no send path in this module. One alert per (rule, event) and per day dedupe.
  function dispatch(rules, events, follows, o) {
    var seen = {}, out = [];
    events.forEach(function (ev) {
      rules.forEach(function (rule) {
        if (!ruleMatches(rule, ev, follows, o)) return;
        var evk = ev.type + ':' + (ev.row ? ev.capper.id + ':' + ev.row.date + ':' + ev.row.game + ':' + ev.row.pick : ev.consensus ? ev.consensus.date + ':' + ev.consensus.game + ':' + ev.consensus.period + ':' + ev.consensus.side : ev.capper.id + ':' + ev.capper.streak);
        var dk = rule.id + '|' + evk; if (seen[dk]) return; seen[dk] = 1;
        out.push({ rule: rule.id, rule_name: rule.name, channel: rule.channel || 'email', type: ev.type, capper: ev.capper.id, text: describe(ev), sent: false, dry_run: true });
      });
    });
    return out;
  }
  function eventsFrom(board, index, cons, since) {
    var ev = [], by = {}; (index.cappers || []).forEach(function (c) { by[c.id] = c; });
    var cap = function (id) { var c = by[id] || {}; return { id: id, name: c.name || ('#' + id.slice(0, 6).toUpperCase()), sample: c.picks, roi30: c.r30 ? c.r30.roi : null, streak: c.streak }; };
    board.forEach(function (r) { if (GRADED[r.result] && (!since || r.date > since)) ev.push({ type: 'graded', capper: cap(r.id), row: r }); });
    (cons || []).forEach(function (g) { if (!since || g.date > since) ev.push({ type: 'consensus', capper: cap(g.agree[0].id), consensus: g }); });
    var seen = {}; board.forEach(function (r) { if (!seen[r.id] && by[r.id] && Math.abs(by[r.id].streak || 0) >= 3) { seen[r.id] = 1; ev.push({ type: 'streak', capper: cap(r.id) }); } });
    return ev;
  }

  // ---------- since your last visit, followed activity ----------
  function sinceVisit(board, follows, lastVisit) {
    var mine = board.filter(function (r) { return follows.indexOf(r.id) >= 0 && GRADED[r.result] && (!lastVisit || r.date > lastVisit); });
    var net = 0; mine.forEach(function (r) { net += r.pl || 0; });
    return { rows: mine, picks: mine.length, w: mine.filter(function (r) { return r.result === 'W'; }).length, l: mine.filter(function (r) { return r.result === 'L'; }).length, net: r2(net) };
  }

  // ---------- daily digest (template + generator; the sender is not part of this module) ----------
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function buildDigest(o) {
    var board = o.board, follows = o.follows || [], today = o.today, cons = o.consensus || [], since = o.since || null;
    var fa = sinceVisit(board, follows, since);
    var latest = board.reduce(function (m, r) { return r.date && r.date > m ? r.date : m; }, '');
    var day = board.filter(function (r) { return r.date === latest && GRADED[r.result] && r.sample >= 100; });
    var dayNet = 0; day.forEach(function (r) { dayNet += r.pl || 0; });
    var cday = cons.filter(function (g) { return g.date === latest; }).slice(0, 5);
    var top = day.slice().sort(function (a, b) { return (b.pl || 0) - (a.pl || 0); }).slice(0, 3);
    var subject = 'Your Watchdog Pro digest: ' + fa.picks + ' graded pick' + (fa.picks === 1 ? '' : 's') + ' from accounts you follow';
    var L = ['Handicapper Watchdog Pro digest for ' + (today || latest), 'Proof is graded. This digest lists finished games only.', ''];
    L.push('FOLLOWED ACCOUNTS (' + (since ? 'since ' + since : 'last results') + '): ' + fa.picks + ' graded, ' + fa.w + '-' + fa.l + ', ' + (fa.net > 0 ? '+' : '') + fa.net + 'u');
    fa.rows.slice(0, 12).forEach(function (r) { L.push('  ' + r.date + '  ' + r.name + '  ' + r.pick + ' (' + r.game + ')  ' + r.result + (r.pl != null ? '  ' + (r.pl > 0 ? '+' : '') + r2(r.pl) + 'u' : '')); });
    if (!fa.rows.length) L.push('  Nothing new graded from accounts you follow.');
    L.push('', 'TODAY\'S BOARD (' + latest + ', accounts with 100+ graded picks): ' + day.length + ' graded, net ' + (dayNet > 0 ? '+' : '') + r2(dayNet) + 'u');
    top.forEach(function (r) { L.push('  ' + r.name + '  ' + r.pick + ' (' + r.game + ')  ' + r.result + '  ' + (r.pl > 0 ? '+' : '') + r2(r.pl) + 'u'); });
    L.push('', 'CONSENSUS ON FINISHED GAMES: ' + cday.length);
    cday.forEach(function (g) { L.push('  ' + g.n_agree + ' accounts on ' + g.side + ' (' + g.game + '): ' + g.result + (g.contested ? ' [contested by ' + g.n_against + ']' : '')); });
    L.push('', 'Manage alerts: [account page link added by the sender]', 'Unsubscribe: [one click link added by the sender]');
    var html = '<!doctype html><html><body style="margin:0;background:#0b1220;font:15px/1.5 system-ui,Segoe UI,Arial;color:#e6edf6"><div style="max-width:600px;margin:0 auto;padding:24px">' +
      '<h1 style="font-size:20px;margin:0 0 4px;color:#e7c675">Watchdog Pro digest</h1><p style="margin:0 0 18px;color:#9fb0c6">' + esc(today || latest) + ' &middot; finished games only</p>' +
      '<h2 style="font-size:16px;margin:18px 0 6px">Accounts you follow</h2><p style="margin:0 0 6px">' + fa.picks + ' graded, ' + fa.w + '-' + fa.l + ', ' + (fa.net > 0 ? '+' : '') + fa.net + 'u</p>' +
      (fa.rows.slice(0, 12).map(function (r) { return '<div style="padding:6px 0;border-top:1px solid #22304a">' + esc(r.name) + ' &middot; ' + esc(r.pick) + ' <span style="color:#9fb0c6">' + esc(r.game) + '</span> <span style="color:' + (r.result === 'W' ? '#5ad08a' : r.result === 'L' ? '#ff7b7b' : '#9fb0c6') + '">' + esc(r.result) + '</span></div>'; }).join('') || '<p style="color:#9fb0c6">Nothing new graded from accounts you follow.</p>') +
      '<h2 style="font-size:16px;margin:18px 0 6px">Board for ' + esc(latest) + '</h2><p style="margin:0 0 6px">' + day.length + ' graded from accounts with 100+ graded picks, net ' + (dayNet > 0 ? '+' : '') + r2(dayNet) + 'u</p>' +
      '<h2 style="font-size:16px;margin:18px 0 6px">Consensus on finished games</h2>' +
      (cday.map(function (g) { return '<div style="padding:6px 0;border-top:1px solid #22304a">' + g.n_agree + ' accounts on ' + esc(g.side) + ' &middot; ' + esc(g.game) + ' &middot; ' + esc(g.result) + (g.contested ? ' (contested)' : '') + '</div>'; }).join('') || '<p style="color:#9fb0c6">No qualified agreement.</p>') +
      '<p style="margin:24px 0 0;color:#9fb0c6;font-size:12px">Manage alerts: {{ACCOUNT_LINK}} &middot; Unsubscribe: {{UNSUBSCRIBE_LINK}}. Records are graded results, not advice.</p></div></body></html>';
    return { subject: subject, text: L.join('\n'), html: html, stats: { followed: fa.picks, board: day.length, consensus: cday.length, latest: latest } };
  }

  // ---------- Pro only pending picks review: contract + eligibility ----------
  var PENDING_FIELDS = ['id', 'capper', 'league', 'matchup', 'bet_type', 'selection', 'line', 'odds', 'units', 'start', 'posted_at', 'source_post'];
  var PENDING_CFG = { platforms: ['X', 'Covers', 'Reddit', 'TheRX', 'Predictem', 'Sportsbook Review'], minSample: 100, tiers: ['established', 'developing'], minConfidence: 0.85, maxAgeHours: 36,
    oddsMin: -2000, oddsMax: 2000, lineMax: { NFL: 30, NCAAF: 45, NBA: 30, NCAAB: 40, NHL: 4, MLB: 4 }, privateKeys: /screenshot|image|photo|paid|private|dm|group|telegram|discord|email|phone|real_?name/i, hostBlock: /(^|\.)(trustmyrecord\.com|t\.me|discord\.(gg|com)|patreon\.com|whop\.com)$/i };
  function validatePending(p, ctx) {
    var c = Object.assign({}, PENDING_CFG, ctx && ctx.cfg || {}), now = (ctx && ctx.now) || Date.now(), why = [], cap = ctx && ctx.capper || {};
    var start = Date.parse(p.start || ''), posted = Date.parse(p.posted_at || '');
    if (c.platforms.indexOf(cap.src) < 0) why.push('platform_not_allowed');
    if (!(cap.sample >= c.minSample)) why.push('sample_below_min');
    if (c.tiers.indexOf(cap.tier) < 0) why.push('tier_not_eligible');
    if (!(p.parse_confidence >= c.minConfidence)) why.push('parser_confidence_low');
    if (p.held_for_review || p.flag) why.push('held_for_review');
    if (!isFinite(start)) why.push('no_start_time'); else if (start <= now) why.push('game_started');
    if (!isFinite(posted)) why.push('no_post_time'); else if (now - posted > c.maxAgeHours * 36e5) why.push('too_old');
    var url; try { url = new URL(p.source_post); } catch (e) { url = null; }
    if (!url || url.protocol !== 'https:') why.push('no_public_source_link'); else if (c.hostBlock.test(url.hostname)) why.push('private_or_paid_source');
    Object.keys(p).forEach(function (k) { if (c.privateKeys.test(k) && p[k]) why.push('private_field:' + k); });
    if (p.odds != null && !(+p.odds <= c.oddsMin || +p.odds >= c.oddsMax ? false : Math.abs(+p.odds) >= 100)) why.push('odds_out_of_range');
    if (p.line != null && c.lineMax[p.league] != null && Math.abs(+p.line) > c.lineMax[p.league] && !/total/i.test(p.bet_type || '')) why.push('line_out_of_range');
    if (!p.matchup || !p.selection || !p.bet_type) why.push('missing_core_field');
    if (ctx && ctx.takedown && (ctx.takedown.indexOf(cap.id) >= 0 || ctx.takedown.indexOf(p.id) >= 0)) why.push('taken_down');
    return why;
  }
  function sanitizePending(p) { var o = {}; PENDING_FIELDS.forEach(function (k) { o[k] = p[k] == null ? null : p[k]; }); return o; }
  // ML + spread on the same team in the same game = ONE pick per account (first kept)
  function reviewPending(list, ctx) {
    var acc = [], rej = [], seen = {};
    list.forEach(function (p) {
      var cap = (ctx.cappers || {})[p.capper] || {}, why = validatePending(p, Object.assign({}, ctx, { capper: Object.assign({ id: p.capper }, cap) }));
      var side = parseSide(p.selection, p.bet_type), dk = side ? p.capper + '|' + p.matchup + '|' + periodOf(p.bet_type) + '|' + side.kind + ':' + side.side : null;
      if (!why.length && dk) { if (seen[dk]) why.push('duplicate_same_side'); else seen[dk] = 1; }
      if (why.length) rej.push({ id: p.id, reasons: why }); else acc.push(sanitizePending(p));
    });
    return { accepted: acc, rejected: rej };
  }

  // ---------- compare: window figures and head to head, from full pick logs only ----------
  function decided(r) { return r && (r.r === 'W' || r.r === 'L' || r.r === 'P'); }
  // log is newest first. from = first game date counted, '' for all. Units, ROI (units / wins + losses) and the running
  // curve use the same rows, so the table and the chart can never disagree.
  // Reconcile a graded log with the same snapshot before deriving filters or charts.
  function matchesLedger(log, record) {
    if (!record || !Array.isArray(log) || log.length !== Number(record.picks)) return false;
    var counts = {W:0,L:0,P:0}, net = 0;
    for (var i = 0; i < log.length; i++) {
      var r = log[i];
      if (!decided(r) || !r.d) return false;
      counts[r.r]++;
      net += Number(r.pl || 0);
    }
    var published = record.units == null ? record.net : record.units;
    return counts.W === record.w && counts.L === record.l && counts.P === (record.p || 0) &&
      Number.isFinite(net) && (published == null || Math.abs(net - published) <= 0.00500001);
  }
  function periodStats(log, from) {
    var w = 0, l = 0, p = 0, u = 0, peak = 0, dd = 0, daily = [], rows = (log || []).filter(function (r) { return decided(r) && r.d && (!from || r.d >= from); }).reverse();
    rows.sort(function (a, b) { return a.d < b.d ? -1 : a.d > b.d ? 1 : 0; });
    rows.forEach(function (r) {
      if (r.r === 'W') w++; else if (r.r === 'L') l++; else p++;
      u += +r.pl || 0; peak = Math.max(peak, u); dd = Math.min(dd, u - peak);
      var last = daily[daily.length - 1];
      if (last && last.d === r.d) last.u = +u.toFixed(2); else daily.push({ d: r.d, u: +u.toFixed(2) });
    });
    return { w: w, l: l, p: p, picks: w + l + p, units: +u.toFixed(2), roi: w + l ? 100 * u / (w + l) : null, win_pct: w + l ? 100 * w / (w + l) : null, drawdown: +dd.toFixed(2), daily: daily };
  }
  function groupBy(log, from, key) {
    var o = {};
    (log || []).forEach(function (r) { var k = r[key]; if (k && decided(r) && r.d && (!from || r.d >= from)) (o[k] = o[k] || []).push(r); });
    Object.keys(o).forEach(function (k) { o[k] = periodStats(o[k], ''); });
    return o;
  }
  var SIDE_MARKETS = { 'Spread': 'game', 'Moneyline': 'game', 'Puck line': 'game', 'Run line': 'game', 'Total': 'game total', 'First half spread': 'first half', 'First half moneyline': 'first half', 'First half total': 'first half total', 'First 5 moneyline': 'first five' };
  // which side of which game a pick is on; null when it cannot be told for certain (props, team totals, odd text)
  function pickSide(r) {
    var scope = SIDE_MARKETS[r.mk], teams = String(r.m || '').split(' @ '), pk = String(r.pk || ''), side = null;
    if (!scope || teams.length !== 2 || !r.d) return null;
    if (/total$/.test(scope)) { var ou = /^(over|under)\b/i.exec(pk); side = ou ? ou[1].toLowerCase() : null; }
    else teams.forEach(function (t) { if (pk === t || pk.indexOf(t + ' ') === 0) side = t; });
    return side ? { key: [r.d, r.sp, r.m, r.mk].join('|'), side: side } : null;
  }
  // games both accounts have a graded pick on: how often they agreed, and who was right when they did not
  function headToHead(logA, logB, from) {
    function index(log) {
      var o = {};
      (log || []).forEach(function (r) {
        if (!decided(r) || (from && r.d < from)) return;
        var s = pickSide(r); if (!s) return;
        var k = s.key + '|' + (r.f || '');   // the final score keeps two games of a doubleheader apart
        if (!o[k]) o[k] = { side: s.side, r: r }; else if (o[k].side !== s.side || o[k].r.pk !== r.pk || o[k].r.r !== r.r) o[k].mixed = true;
      });
      return o;
    }
    var a = index(logA), b = index(logB), out = { shared: 0, agreed: 0, split: 0, aWon: 0, bWon: 0, bothWon: 0, bothLost: 0, pushed: 0, games: [] };
    Object.keys(a).forEach(function (k) {
      var x = a[k], y = b[k]; if (!y || x.mixed || y.mixed) return;
      out.shared++;
      if (x.side === y.side) { out.agreed++; return; }
      out.split++;
      if (x.r.r === 'W' && y.r.r === 'L') out.aWon++; else if (y.r.r === 'W' && x.r.r === 'L') out.bWon++;
      else if (x.r.r === 'P' || y.r.r === 'P') out.pushed++;
      else if (x.r.r === 'W') out.bothWon++;
      else out.bothLost++;
      out.games.push({ d: x.r.d, sp: x.r.sp, m: x.r.m, a: x.r, b: y.r });
    });
    out.games.sort(function (p, q) { return q.d.localeCompare(p.d) || p.m.localeCompare(q.m) || p.a.mk.localeCompare(q.a.mk); });
    return out;
  }

  // ---------- discovery ----------
  // DISCOVERY_20261210. Pure screen over the published index rows and the Pro dashboard cube
  // (cube[id] = { k: { 'sport|bet type': [W,L,P,units] x all,90,30,7 }, dd: [all,90,30,7], ds: { sport: [4] }, f }).
  // A figure the data cannot support stays null, and a filter on a missing figure leaves the account out.
  var WINDOWS = { 0: 0, 90: 1, 30: 2, 7: 3 };
  function cubeSlice(c, sp, mk, days) {
    var o = (WINDOWS[days] || 0) * 4, w = 0, l = 0, p = 0, u = 0, total = 0;
    Object.keys((c && c.k) || {}).forEach(function (key) {
      var i = key.indexOf('|'), a = c.k[key], here = a[o] + a[o + 1] + a[o + 2];
      total += here;
      if ((sp && key.slice(0, i) !== sp) || (mk && key.slice(i + 1) !== mk)) return;
      w += a[o]; l += a[o + 1]; p += a[o + 2]; u += a[o + 3];
    });
    return { w: w, l: l, p: p, n: w + l + p, units: r2(u), roi: w + l ? 100 * u / (w + l) : null, total: total };
  }
  function drawdownOf(c, sp, mk, days) {
    if (!c || mk) return null;                       // not published by bet type
    var a = sp ? (c.ds || {})[sp] : c.dd, v = a ? a[WINDOWS[days] || 0] : null;
    return v == null ? null : Math.abs(v);
  }
  var has = function (v) { return v !== '' && v != null; };
  function screen(cappers, cube, f, o) {
    o = o || {}; cube = cube || {};
    var q = String(f.q || '').trim().toLowerCase(), plain = !f.sp && !f.mk && !+f.days, out = [];
    (cappers || []).forEach(function (c) {
      var name = c.name || ('#' + String(c.id).slice(0, 6).toUpperCase()), cu = cube[c.id];
      if (f.src && c.src !== f.src) return;
      if (q && name.toLowerCase().indexOf(q) < 0) return;
      if (f.followed && (o.follows || []).indexOf(c.id) < 0) return;
      var x;
      if (plain) x = c.units == null ? null : { w: c.w, l: c.l, p: c.p, n: c.picks, units: c.units, roi: c.roi, total: c.picks };
      else x = cu ? cubeSlice(cu, f.sp, f.mk, +f.days) : null;
      if (!x || !x.n || x.n < +f.min) return;
      var win = x.w + x.l ? 100 * x.w / (x.w + x.l) : null;
      var focus = (f.sp || f.mk) && x.total ? 100 * x.n / x.total : null;
      var dd = drawdownOf(cu, f.sp, f.mk, +f.days);
      var mo = (cu && cu.m) || [c.months || 0, c.months_up || 0]; // months travel with the sealed cube
      var cons = mo[0] >= 3 ? 100 * mo[1] / mo[0] : null;
      var idle = c.last_pick && o.today ? daysBetween(c.last_pick, o.today) : null;
      var m30 = cu ? cubeSlice(cu, f.sp, f.mk, 30) : null;
      if (has(f.focus) && +f.focus && (f.sp || f.mk) && !(focus != null && focus >= +f.focus)) return;
      if (has(f.minRoi) && !(x.roi != null && x.roi >= +f.minRoi)) return;
      if (has(f.minUnits) && !(x.units >= +f.minUnits)) return;
      if (has(f.minWin) && !(win != null && win >= +f.minWin)) return;
      if (has(f.maxDd) && !(dd != null && dd <= +f.maxDd)) return;
      if (has(f.consist) && !(cons != null && cons >= +f.consist)) return;
      if (has(f.active) && !(idle != null && idle <= +f.active)) return;
      if (f.up30 && !(m30 && m30.n && m30.units > 0)) return;
      out.push({ c: c, id: c.id, name: name, src: c.src || '', w: x.w, l: x.l, p: x.p, n: x.n, units: x.units, roi: x.roi, win: win,
        focus: focus, dd: dd, cons: cons, months: mo[0], months_up: mo[1], last: c.last_pick || '',
        u30: m30 && m30.n ? m30.units : null, n30: m30 ? m30.n : null, form: cu ? cu.f : null, formv: cu && cu.f ? cu.f.split('W').length - 1 : null });
    });
    var k = f.sort || 'units', dir = +f.dir || (k === 'name' || k === 'dd' ? 1 : -1);
    return out.sort(function (a, b) {
      var x = a[k], y = b[k];
      if (x == null || x === '') return (y == null || y === '') ? b.n - a.n : 1;
      if (y == null || y === '') return -1;
      if (typeof x === 'string') return x.localeCompare(y) * dir || b.n - a.n;
      return (x - y) * dir || b.n - a.n;
    });
  }

  return { screen: screen, cubeSlice: cubeSlice, parseSide: parseSide, sideKey: sideKey, gameKey: gameKey, buildBoard: buildBoard, filterRows: filterRows, sortRows: sortRows, consensus: consensus,
    BOARD_COLS: BOARD_COLS, CONS_COLS: CONS_COLS, toCSV: toCSV, parseCSV: parseCSV, compareCSV: compareCSV, contestOpen: contestOpen, contestAgainst: contestAgainst, ruleMatches: ruleMatches, rulesFromPrefs: rulesFromPrefs, dispatch: dispatch, eventsFrom: eventsFrom,
    sinceVisit: sinceVisit, buildDigest: buildDigest, validatePending: validatePending, reviewPending: reviewPending, matchesLedger: matchesLedger, periodStats: periodStats, groupBy: groupBy, pickSide: pickSide, headToHead: headToHead, sanitizePending: sanitizePending, PENDING_CFG: PENDING_CFG, PENDING_FIELDS: PENDING_FIELDS };
});
