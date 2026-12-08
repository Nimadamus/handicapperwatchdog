// node tests/contest.test.js   open contest picks: past games drop out, and the other side is counted
const A = require('assert'), L = require('../pro-lib.js');
A.equal(L.contestOpen('Dec 7', '2026-12-07'), true);
A.equal(L.contestOpen('Dec 6', '2026-12-07'), false);
A.equal(L.contestOpen('Jan 1', '2026-12-31'), true);    // next year
A.equal(L.contestOpen('Dec 31', '2027-01-01'), false);  // last year
A.equal(L.contestOpen('TBD', '2026-12-07'), true);      // unreadable dates stay
const g = { d: 'Dec 7', m: 'BOS @ NYK' };
const list = [['BOS', 12], ['NYK', 7], ['Over', 9], ['Under', 4]].map(([side, n]) => ({ ...g, side, n })).concat({ d: 'Dec 8', m: g.m, side: 'NYK', n: 50 });
A.deepEqual(list.slice(0, 4).map((e) => L.contestAgainst(e, list)), [7, 12, 4, 9]);
console.log('contest: ok');
