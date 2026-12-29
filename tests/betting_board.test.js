// node tests/betting_board.test.js   The counting rules on the betting board, on invented picks and on the settled example.
const assert = require('assert'), fs = require('fs'), path = require('path'), B = require('../betting-board.js');
const start = '2026-12-30T01:00:00Z', g = 'Jets @ Bills';
const p = (id, bet_type, selection, x) => Object.assign({ id, name: '@' + id, league: 'NFL', matchup: g, start, bet_type, selection, odds: -110 }, x);
let n = 0; const ok = (name, f) => { f(); n++; };

ok('sides', () => {
  const side = (t, s, m) => B.market({ bet_type: t, selection: s, matchup: m || g });
  assert.equal(side('Spread', 'Jets +3.5').side, 'away'); assert.equal(side('Moneyline', 'Bills').side, 'home');
  assert.equal(side('Total', 'Over 44.5').side, 'over'); assert.equal(side('Total', 'Under 44.5').side, 'under');
  assert.equal(side('Team total', 'Bills Over 23.5').team, 'Bills');
  assert.equal(side('Spread', 'Sabres -3').side, '');          // a team not in this game is never guessed
});
ok('one account with the spread and the moneyline counts once', () => {
  const r = B.normalise([p('a', 'Spread', 'Bills -3.5'), p('a', 'Moneyline', 'Bills'), p('b', 'Spread', 'Jets +3.5'), p('c', 'Total', 'Over 44')]);
  assert.equal(B.heads(B.onSide(r, 'side', 'home')), 1); assert.equal(B.heads(B.onSide(r, 'side', 'away')), 1);
  assert.equal(B.heads(B.onSide(r, 'total', 'over')), 1); assert.equal(B.heads(r), 3);
});
ok('a first half pick is not mixed with the full game', () => {
  const r = B.normalise([p('a', '1H Spread', 'Bills -1.5'), p('b', 'Spread', 'Bills -3.5')]);
  assert.equal(B.heads(B.onSide(r, 'side', 'home')), 1);
});
ok('flags stay inside one game', () => {
  const r = B.normalise([p('a', 'Spread', 'Bills -3.5'), p('a', 'Moneyline', 'Jets'), p('b', 'Spread', 'Bills -3.5'), p('b', 'Spread', 'Rams -3', { matchup: 'Rams @ Cardinals' })]);
  const f = B.flags(r); assert.equal(f[0], 'Both sides'); assert.equal(f[1], 'Both sides'); assert.equal(f[2], undefined); assert.equal(f[3], undefined);
});
ok('blank values sort last both ways', () => {
  const r = B.normalise([p('a', 'Spread', 'Bills -3.5', { units: null }), p('b', 'Spread', 'Bills -3.5', { units: 1 }), p('c', 'Spread', 'Bills -3.5', { units: 3 })]);
  const get = (x) => r[x.i].units;
  assert.deepEqual(r.slice().sort(B.sorter(get, -1)).map((x) => x.id), ['c', 'b', 'a']);
  assert.deepEqual(r.slice().sort(B.sorter(get, 1)).map((x) => x.id), ['b', 'c', 'a']);
});
ok('the settled example adds up', () => {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, '../content/board-demo.json'), 'utf8')), r = B.normalise(d.picks);
  assert.ok(Date.parse(d.start) < Date.now()); assert.ok(d.picks.every((x) => /^[WLP]$/.test(x.r)));
  assert.equal(r.filter((x) => !x.m.side).length, 0);
  assert.ok(d.picks.some((x) => x.r === 'L') && d.picks.some((x) => x.r === 'W'));
});
console.log('betting board ok,', n, 'checks');
