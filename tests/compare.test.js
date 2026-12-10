// node tests/compare.test.js
const assert = require('assert'), L = require('../pro-lib.js');
const row = (d, pk, r, pl, mk, m, f) => ({ d, sp: 'NFL', m: m || 'Away @ Home', pk, mk: mk || 'Spread', r, pl, f: f || '1-2' });
// newest first, as the pick log ships
const a = [row('2026-12-03', 'Away −3', 'L', -1), row('2026-12-02', 'Over 41.5', 'W', 0.9, 'Total'), row('2026-12-01', 'Home +3', 'W', 0.9), row('2026-11-01', 'Home', 'P', 0, 'Moneyline', 'X @ Home')];
const s = L.periodStats(a, '');
assert.deepStrictEqual([s.w, s.l, s.p, s.picks, s.units, s.drawdown], [2, 1, 1, 4, 0.8, -1]);
assert.strictEqual(+s.roi.toFixed(2), 26.67);
assert.deepStrictEqual(s.daily.map(x => x.u), [0, 0.9, 1.8, 0.8]);
assert.strictEqual(L.periodStats(a, '2026-12-01').picks, 3);
assert.strictEqual(L.pickSide(row('2026-12-01', 'Away Player over 2.5', 'W', 1, 'Player prop: shots')), null);
assert.strictEqual(L.pickSide(row('2026-12-01', 'Somebody +3', 'W', 1)), null);
const b = [row('2026-12-03', 'Home +3', 'W', 0.9), row('2026-12-02', 'Over 42.5', 'W', 0.9, 'Total'), row('2026-12-01', 'Away −3', 'L', -1)];
const h = L.headToHead(a, b, '');
assert.deepStrictEqual([h.shared, h.agreed, h.split, h.aWon, h.bWon], [3, 1, 2, 1, 1]);
assert.strictEqual(h.games[0].d, '2026-12-03');
// an account on both sides of one game is not counted; a different final score is a different game
assert.strictEqual(L.headToHead(a.concat(row('2026-12-01', 'Away −3', 'L', -1)), b, '').shared, 2);
assert.strictEqual(L.headToHead([row('2026-12-01', 'Home +3', 'W', 1, 'Spread', 'Away @ Home', '9-9')], b, '').shared, 0);
console.log('compare tests ok');
