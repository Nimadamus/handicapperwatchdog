// node tools/pro_generate.js <sample_dir> <out_dir> : real public sample -> digest_sample.html/.txt and alerts_dryrun.json. Sends NOTHING.
const fs = require('fs'), path = require('path'), L = require('../pro-lib.js');
const [dir, out] = process.argv.slice(2); fs.mkdirSync(out, { recursive: true });
const index = JSON.parse(fs.readFileSync(path.join(dir, 'index.json'), 'utf8')), ledgers = {};
fs.readdirSync(path.join(dir, 'p')).forEach(f => { const d = JSON.parse(fs.readFileSync(path.join(dir, 'p', f), 'utf8')); if (d.ledger && d.ledger.length) ledgers[f.slice(0, -5)] = d.ledger; });
const board = L.buildBoard(index, ledgers), today = board.reduce((m, r) => r.date > m ? r.date : m, '');
const follows = index.cappers.filter(c => ledgers[c.id] && c.last_pick === today).sort((a, b) => b.units - a.units).slice(0, 5).map(c => c.id);
const cons = L.consensus(board, { minSample: 100 }), since = new Date(Date.parse(today) - 2 * 864e5).toISOString().slice(0, 10);
const dg = L.buildDigest({ board, follows, today, consensus: cons, since });
fs.writeFileSync(path.join(out, 'digest_sample.html'), dg.html); fs.writeFileSync(path.join(out, 'digest_sample.txt'), 'Subject: ' + dg.subject + '\n\n' + dg.text + '\n');
const rules = [{ id: 'followed-graded', name: 'Graded picks from accounts I follow', scope: 'followed', types: ['graded'], channel: 'email' },
  { id: 'nfl-consensus', name: 'NFL consensus settled', scope: 'all', types: ['consensus'], sports: ['NFL'], channel: 'push' }, { id: 'hot-streak', name: 'Streaks of 5+', scope: 'all', types: ['streak'], streak: 5, minSample: 300, channel: 'email' }];
const al = L.dispatch(rules, L.eventsFrom(board, index, cons, since), follows);
fs.writeFileSync(path.join(out, 'alerts_dryrun.json'), JSON.stringify({ generated_for: today, note: 'DRY RUN: nothing was sent', follows, rules, alerts: al }, null, 1));
console.log('digest', JSON.stringify(dg.stats), 'alerts', al.length, 'follows', follows.length);
