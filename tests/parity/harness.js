// node harness: reads ledgers JSON (newest first), runs analytics.js, writes results JSON
const fs = require('fs'), path = require('path');
const A = require('../../analytics.js');
const [inp, out, tmrPath] = process.argv.slice(2);
const data = JSON.parse(fs.readFileSync(inp, 'utf8'));
let tmrStreaks = null;
try {
  const src = fs.readFileSync(tmrPath, 'utf8'), m = /function anStreaks\(asc\) \{[\s\S]*?\n        \}\n/.exec(src);
  if (m) tmrStreaks = new Function(m[0] + '; return anStreaks;')();
} catch (e) {}
const res = data.map(c => {
  const asc = A.asc(c.ledger, true), rng = A.range(asc, c.from, c.to);
  const R = A.analyze(asc, { roll: 25, period: 'M' }), Rr = A.analyze(rng, { roll: 10, period: 'W' });
  const tm = tmrStreaks ? tmrStreaks(asc.map(x => ({ result: x.r === 'W' ? 'won' : x.r === 'L' ? 'lost' : 'push' }))) : null;
  return { id: c.id, full: R, ranged: Rr, nrange: rng.length, tmr: tm, html: A.tier(asc.length), teamN: A.teamList(asc).length };
});
fs.writeFileSync(out, JSON.stringify(res));
console.log(JSON.stringify({ tmr: !!tmrStreaks }));
