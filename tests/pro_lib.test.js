// node tests/pro_lib.test.js <sample_dir with index.json and p/<id>.json>   (public data only)
const fs = require('fs'), path = require('path'), L = require('../pro-lib.js');
const dir = process.argv[2]; let pass = 0, fail = 0;
const ok = (c, m) => { if (c) pass++; else { fail++; console.log('FAIL', m); } };
const index = JSON.parse(fs.readFileSync(path.join(dir, 'index.json'), 'utf8')), ledgers = {};
fs.readdirSync(path.join(dir, 'p')).forEach(f => { const d = JSON.parse(fs.readFileSync(path.join(dir, 'p', f), 'utf8')); if (d.ledger && d.ledger.length) ledgers[f.slice(0, -5)] = d.ledger; });
const board = L.buildBoard(index, ledgers); ok(board.length === Object.values(ledgers).reduce((n, a) => n + a.length, 0), 'board rows = ledger rows');
const today = board.reduce((m, r) => r.date > m ? r.date : m, '');

// filter: every returned row obeys every filter; counts match an independent loop
const f = { sports: ['NFL', 'NBA'], tiers: ['established'], minSample: 300, roiWindow: '30d', minRoi: 0, recencyDays: 3, today };
const got = L.filterRows(board, f); let exp = 0;
for (const r of board) { const c = index.cappers.find(x => x.id === r.id); const roi30 = c.r30 ? c.r30.roi : null;
  if (['NFL', 'NBA'].includes(r.sport) && c.tier === 'established' && c.picks >= 300 && roi30 != null && roi30 >= 0 && (Date.parse(today) - Date.parse(r.date)) / 864e5 <= 3) exp++; }
ok(got.length === exp && exp > 0, 'filter count ' + got.length + ' vs ' + exp);
ok(got.every(r => r.tier === 'established' && r.sample >= 300 && r.roi30 >= 0), 'filter rows obey');
ok(L.filterRows(board, { roiWindow: '7d', minRoi: -999 }).every(r => r.roi7 != null), 'null roi7 excluded when ROI filter on');
// sort: ordered, nulls last in both directions, stable
for (const dir_ of ['asc', 'desc']) { const s = L.sortRows(board, 'odds', dir_); let nullSeen = false, prev = null, good = true;
  for (const r of s) { if (r.odds == null) nullSeen = true; else { if (nullSeen) good = false; if (prev != null && (dir_ === 'asc' ? r.odds < prev : r.odds > prev)) good = false; prev = r.odds; } }
  ok(good, 'sort odds ' + dir_); }
const st = L.sortRows(board, 'tier', 'desc'); ok(st[0].tier === 'established' && st.length === board.length, 'sort tier');

// consensus: compare with a brute force over raw ledger rows
const cons = L.consensus(board, { minSample: 100, minAgree: 2 });
const brute = {}; const seen = new Set();
for (const r of board) { if (!['W', 'L', 'P'].includes(r.result) || !(r.sample >= 100)) continue;
  const s = String(r.pick).replace(/−/g, '-'); let side;
  if (/total/i.test(r.market)) { const m = /^(over|under)/i.exec(s); if (!m) continue; side = m[1].toLowerCase(); }
  else if (/team total|prop/i.test(r.market)) continue; else side = s.replace(/\s*[+-]\d+(\.\d+)?\s*$/, '').replace(/\s+ML$/i, '').toLowerCase();
  const per = /first half/i.test(r.market) ? '1H' : /first quarter/i.test(r.market) ? '1Q' : 'G';
  const g = [r.date, r.sport, r.game, per].join('|'), k = r.id + '|' + g + '|' + side; if (seen.has(k)) continue; seen.add(k);
  (brute[g] = brute[g] || {})[side] = (brute[g][side] || new Set()).add(r.id); }
let bc = 0; for (const g in brute) { const m = Math.max(...Object.values(brute[g]).map(x => x.size)); if (m >= 2) bc++; }
ok(cons.length === bc && bc > 0, 'consensus games ' + cons.length + ' vs brute ' + bc);
ok(cons.every(g => g.n_agree >= 2 && g.agree.every(a => ['W', 'L', 'P'].includes(a.result))), 'consensus graded only, >=2 accounts');
ok(cons.every(g => new Set(g.agree.map(a => a.id)).size === g.n_agree), 'one pick per account');
// ungraded rows never enter public consensus; pending needs the explicit flag
const fake = board.slice(0, 40).map(r => Object.assign({}, r, { result: null, pl: null }));
ok(L.consensus(fake, {}).length === 0 && L.consensus(fake, {}).skipped.ungraded === 40, 'public consensus drops ungraded');
// ML + spread same team = one pick
const a = { id: 'a', sample: 500, date: '2026-12-04', sport: 'NFL', game: 'X @ Y', market: 'Spread', pick: 'Y -3', result: 'W', pl: 1 }, b = Object.assign({}, a, { id: 'b', market: 'Moneyline', pick: 'Y' }), a2 = Object.assign({}, a, { market: 'Moneyline', pick: 'Y' });
ok(L.consensus([a, a2], {}).length === 0, 'ML+spread same account = one pick'); ok(L.consensus([a, b], {}).length === 1, 'two accounts same team agree');
ok(L.consensus([a, Object.assign({}, b, { pick: 'X +3' })], {}).length === 0, 'opposite sides no consensus');

// CSV round trip on real rows + hostile values + blanks
const cols = L.BOARD_COLS, sample = board.slice(0, 500); const csv = L.toCSV(cols, sample), back = L.parseCSV(csv);
ok(back.length === 1 + sample.length && back[0].join() === cols.map(c => c[1]).join(), 'csv shape');
let rt = true; sample.forEach((r, i) => cols.forEach((c, j) => { const v = r[c[0]]; if ((v == null ? '' : String(v)) !== back[i + 1][j]) { rt = false; } })); ok(rt, 'csv round trip all cells');
const hostile = [{ date: 'd', name: '=SUM(1,2),"q"\nz', tier: null, sample: 5, sport: '+x', game: '-bad', market: '@m', pick: "O'Neil", odds: -110, result: null, pl: -1 }];
const hb = L.parseCSV(L.toCSV(cols, hostile))[1]; ok(hb[1] === hostile[0].name && hb[5] === '-bad' && hb[2] === '' && hb[10] === '-1' && hb[7] === "O'Neil", 'csv hostile + blank stays blank');
ok(!/^=/m.test(L.toCSV(cols, hostile).split('\r\n')[1]), 'csv formula guarded');
const nopl = board.filter(r => r.odds == null); ok(nopl.every(r => L.toCSV([['odds', 'Odds']], [r]).split('\r\n')[1] === ''), 'missing odds exported blank (' + nopl.length + ' rows)');

// alerts
const follows = [board[0].id, board[5].id]; const ev = L.eventsFrom(board, index, cons, null);
const rules = [{ id: 'r1', name: 'Followed graded', scope: 'followed', types: ['graded'] }, { id: 'r2', name: 'NFL consensus', scope: 'all', types: ['consensus'], sports: ['NFL'] }, { id: 'r3', name: 'off', on: false, scope: 'all', types: ['graded'] }, { id: 'r4', name: 'pending', scope: 'all', types: ['pending'] }];
const al = L.dispatch(rules, ev.concat([{ type: 'pending', capper: ev[0].capper, row: { sport: 'NFL' } }]), follows);
ok(al.length > 0 && al.every(x => x.sent === false && x.dry_run), 'alerts dry run only');
ok(al.filter(x => x.rule === 'r1').every(x => follows.includes(x.capper)), 'followed scope respected');
ok(al.filter(x => x.rule === 'r1').length === board.filter(r => follows.includes(r.id) && ['W', 'L', 'P'].includes(r.result)).length, 'r1 count = followed graded rows');
ok(al.filter(x => x.rule === 'r2').length === cons.filter(g => g.sport === 'NFL').length, 'r2 = NFL consensus');
ok(!al.some(x => x.rule === 'r3' || x.type === 'pending'), 'disabled rule and pending never fire');
ok(L.dispatch(rules, ev, follows).length === al.length, 'dedupe stable'); ok(new Set(al.map(x => x.rule + x.text)).size === al.length, 'no duplicate alerts');
ok(L.dispatch([{ id: 'x', scope: 'all', types: ['graded'], minSample: 100000 }], ev, follows).length === 0, 'min sample rule');

const prefs = { [follows[0]]: { graded: true, channel: 'push' }, ['zz00000000']: { graded: false, consensus: false } };
const pr = L.rulesFromPrefs(prefs); ok(pr.length === 1 && pr[0].capperIds[0] === follows[0], 'prefs -> one rule (no types = no rule)');
const pa = L.dispatch(pr, ev, []); ok(pa.length === board.filter(r => r.id === follows[0] && ['W', 'L', 'P'].includes(r.result)).length && pa.every(x => x.capper === follows[0] && x.channel === 'push'), 'per account pref alerts only that account');
// digest
const dg = L.buildDigest({ board, follows, today, consensus: cons, since: null });
ok(dg.subject.indexOf('Pro digest') > 0 && dg.text.indexOf('finished games only') > 0 && /unsubscribe/i.test(dg.text) && dg.html.indexOf('{{UNSUBSCRIBE_LINK}}') > 0, 'digest template');
ok(dg.stats.board === board.filter(r => r.date === dg.stats.latest && ['W', 'L', 'P'].includes(r.result) && r.sample >= 100).length, 'digest board count');
ok(!/pending/i.test(dg.html.replace(/finished games only/g, '')) , 'digest has no pending section');
// pending contract
const NOW = Date.parse('2026-12-05T18:00:00Z'), cap = { id: 'c1', src: 'X', sample: 400, tier: 'established' };
const good = { id: 'p1', capper: 'c1', league: 'NFL', matchup: 'A @ B', bet_type: 'Spread', selection: 'B -3', line: -3, odds: -110, units: 1, start: '2026-12-06T01:00:00Z', posted_at: '2026-12-05T15:00:00Z', source_post: 'https://x.com/h/status/1', parse_confidence: 0.95 };
const V = (o, c) => L.validatePending(Object.assign({}, good, o), { now: NOW, capper: Object.assign({}, cap, c) });
ok(V({}).length === 0, 'good pending passes');
[[{ parse_confidence: 0.5 }, 'parser_confidence_low'], [{ start: '2026-12-05T17:00:00Z' }, 'game_started'], [{ posted_at: '2026-12-03T00:00:00Z' }, 'too_old'], [{ source_post: 'https://t.me/x' }, 'private_or_paid_source'],
 [{ source_post: 'http://x.com/a' }, 'no_public_source_link'], [{ odds: 5000 }, 'odds_out_of_range'], [{ odds: -50 }, 'odds_out_of_range'], [{ line: -99 }, 'line_out_of_range'], [{ flag: 'held' }, 'held_for_review'], [{ screenshot: 'a.png' }, 'private_field:screenshot'], [{ matchup: null }, 'missing_core_field']]
 .forEach(([o, r]) => ok(V(o).indexOf(r) >= 0, 'pending rejects ' + r));
ok(V({}, { src: 'TrustMyRecord' }).indexOf('platform_not_allowed') >= 0 && V({}, { sample: 20 }).indexOf('sample_below_min') >= 0 && V({}, { tier: 'small' }).indexOf('tier_not_eligible') >= 0, 'pending platform/sample/tier');
const rv = L.reviewPending([good, Object.assign({}, good, { id: 'p2', bet_type: 'Moneyline', selection: 'B' }), Object.assign({}, good, { id: 'p3', capper: 'zz' })], { now: NOW, cappers: { c1: cap }, takedown: [] });
ok(rv.accepted.length === 1 && rv.rejected.some(x => x.id === 'p2' && x.reasons.includes('duplicate_same_side')) && rv.rejected.some(x => x.id === 'p3'), 'pending dup + unknown capper');
ok(Object.keys(rv.accepted[0]).join() === L.PENDING_FIELDS.join() && !('parse_confidence' in rv.accepted[0]), 'pending output whitelist only');
ok(L.reviewPending([good], { now: NOW, cappers: { c1: cap }, takedown: ['p1'] }).accepted.length === 0, 'takedown by id');
// DISCOVERY_20261210: screen over index rows + dashboard cube
{
  const caps = [{ id: 'a', name: 'Ann', src: 'X', picks: 10, w: 6, l: 4, p: 0, units: 2, roi: 20, months: 4, months_up: 3, last_pick: '2026-12-09' },
    { id: 'b', name: 'Bob', src: 'Y', picks: 40, w: 18, l: 22, p: 0, units: -5, roi: -12.5, months: 2, months_up: 2, last_pick: '2026-10-01' },
    { id: 'c', name: 'Cat', src: 'X', picks: 30, w: 20, l: 10, p: 0, units: 8, roi: 26.7, months: 5, months_up: 2, last_pick: '2026-12-01' }];
  const w = (x) => [].concat(x, x, x, x);
  const cube = { a: { k: { 'NFL|Spread': w([5, 3, 0, 2]), 'NBA|Total': w([1, 1, 0, 0]) }, dd: [-3, -3, -3, -3], ds: { NFL: [2, 2, 2, 2] }, f: 'WWL' },
    c: { k: { 'NBA|Total': w([20, 10, 0, 8]) }, dd: [6, 6, 6, 6], ds: { NBA: [6, 6, 6, 6] }, f: 'WWW' } };
  const S = (f, o) => L.screen(caps, cube, f, o || { today: '2026-12-10' }).map(r => r.id).join('');
  ok(S({}) === 'cab', 'screen default sort units desc');
  ok(S({ min: 30 }) === 'cb', 'screen min graded');
  ok(S({ sp: 'NFL' }) === 'a' && S({ sp: 'NBA', focus: 50 }) === 'c', 'screen sport + specialization share');
  ok(S({ maxDd: 4 }) === 'a' && S({ sort: 'dd' }) === 'acb', 'screen drawdown magnitude, unknown left out / last');
  ok(S({ mk: 'Total', maxDd: 99 }) === '', 'drawdown unavailable by bet type');
  ok(S({ consist: 60 }) === 'a' && S({ active: 14 }) === 'ca', 'screen consistency (3+ months) and recency');
  ok(S({ followed: true }, { follows: ['b'] }) === 'b' && S({ src: 'X', q: 'ca' }) === 'c', 'screen watchlist, source, search');
  ok(S({ up30: true }) === 'ca' && S({ minRoi: 25 }) === 'c' && S({ minWin: 55, minUnits: 1 }) === 'ca', 'screen thresholds');
}
console.log('boardRows', board.length, 'consensusGames', cons.length, 'alerts', al.length, 'pass', pass, 'fail', fail); process.exit(fail ? 1 : 0);
