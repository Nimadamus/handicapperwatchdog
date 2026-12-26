// node tests/luck_calculator.test.js
const assert = require('assert'), L = require('../luck_calculator.js');
const near = (a, b, e = 1e-9) => assert.ok(Math.abs(a - b) <= e, a + ' is not ' + b);
// exact tail with whole number arithmetic, a second way of getting the coin flip answer
function coin(w, n) { let c = 1n, t = 0n; for (let k = 0; k <= n; k++) { if (k >= w) t += c; c = c * BigInt(n - k) / BigInt(k + 1); } return Number(t * 10n ** 18n / 2n ** BigInt(n)) / 1e18; }
const at = (wins, losses, odds = -110, month = 60, fee = 100) => L.run({wins, losses, odds, month, fee});
near(L.noSkill(-110), .5, 1e-12);
for (const [w, l] of [[1, 0], [0, 1], [14, 6], [60, 40], [275, 225], [45, 55], [300, 200], [1200, 1100]]) {
  const r = at(w, l);
  near(r.tail, coin(w, w + l), 1e-9);
  near(L.curve(w + l, .5).slice(w).reduce((a, b) => a + b, 0), r.tail, 1e-9);
}
let r = at(60, 40);
near(r.roi, .6 * 21 / 11 - 1); near(r.even, 11 / 21);
// Wilson 95% range for 60 of 100, turned into ROI
const z = 1.959963984540054, c = (.6 + z * z / 200) / (1 + z * z / 100), h = z * Math.sqrt(.24 / 100 + z * z / 40000) / (1 + z * z / 100);
near(r.low, (c - h) * 21 / 11 - 1, 1e-4); near(r.high, (c + h) * 21 / 11 - 1, 1e-4);
near(r.bet, 100 / (60 * r.roi)); assert.strictEqual(r.betLow, null);
near(at(275, 225).bet * 60 * at(275, 225).roi, 100, 1e-9);
assert.strictEqual(at(60, 40, -110, 60, 0).bet, null, 'no fee, no bet needed');
assert.strictEqual(at(50, 50).bet, null, 'a losing record never covers a fee');
assert.ok(L.noSkill(150) < .4 && L.noSkill(-200) > .6);
assert.strictEqual(at(0, 5).tail, 1);
assert.ok(Number.isFinite(at(5500, 4500).tail) && at(5500, 4500).tail > 0);
assert.deepStrictEqual([[45, 55], [11, 9], [14, 6], [60, 40], [300, 200]].map(x => L.verdict(at(...x))[1]),
  ['Not a winning record', 'Could easily be luck', 'Promising, not proven', 'Hard to explain by luck', 'Very hard to explain by luck']);
console.log('luck calculator tests ok');
