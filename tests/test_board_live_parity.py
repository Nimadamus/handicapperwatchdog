"""The live feed in backend/board-live.mjs must give the board the site build gives: same rows kept, same fields, same order, same public counts."""
import json, os, random, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import board_preview, ranked_pending as feed
from tools.retention import live_context, pending_board
JS = """import { readFileSync } from 'node:fs';
const { normalizeExport, joinBoard, records, previewCounts } = await import(process.argv[3]);
const d = JSON.parse(readFileSync(process.argv[2], 'utf8')), n = normalizeExport(d.export, d.now * 1000), b = joinBoard(n.picks, records(d.ctx));
process.stdout.write(JSON.stringify({ board: b, preview: previewCounts(b, n.baked_at) }));"""


def case(seed):
    r, now = random.Random(seed), 1798500000
    iso = lambda m: (datetime.fromtimestamp(now, timezone.utc) + timedelta(minutes=m)).isoformat().replace('+00:00', r.choice(['Z', '+00:00']))
    slugs = ['th-%04d' % i for i in range(60)]
    ids = {s: '%010x' % (int(s[3:]) * 7919 + 1) for s in slugs}
    index = [{'id': ids[s], 'w': r.randint(0, 99), 'l': r.randint(0, 99), 'p': r.randint(0, 5), 'picks': 100, 'units': r.choice([None, round(r.uniform(-30, 30), 2)]),
              'roi': r.choice([None, 1.5]), 'tier': r.choice(['A', 'B', None]), 'last_pick': '2026-12-28', 'r30': r.choice([None, [1, 2]]), 'bs': r.choice([{}, {'NFL': [1, 2, 3]}])} for s in slugs[:55]]
    for s in index:
        if r.random() < .8: s['name'] = '@n\u00e9' + s['id'][:4]
        if r.random() < .5: s['src'] = 'X'
        if r.random() < .3: s['u'] = 1
    starts = [iso(r.randint(5, 3000)) for _ in range(12)]
    picks = []
    for _ in range(300):
        k = r.randrange(12)
        p = {'slug': r.choice(slugs), 'league': ['NFL', 'NBA', 'NHL', 'Soccer'][k % 4], 'matchup': 'T%d @ U%d' % (k, k), 'bet_type': r.choice(['Spread', 'Total', 'Moneyline']), 'selection': 'T%d %s' % (k, r.choice(['-3.5', '+3', 'ML'])),
             'odds': r.choice([None, -110, 150, 100]), 'line': r.choice([None, -3.5, 44]), 'units': r.choice([None, 1, 2.5]), 'start': starts[k], 'lead_min': r.choice([None, 10, 999.5, -20])}
        if r.random() < .15:
            p.update(r.choice([{'slug': 'x'}, {'slug': 'th-00001'}, {'league': ''}, {'selection': 5}, {'selection': 'x' * 151}, {'matchup': 'a @b'}, {'matchup': 'a @\u00e9'}, {'selection': 'HTTPS://x'}, {'selection': '<i>'},
                               {'odds': 99}, {'odds': True}, {'odds': '100'}, {'units': 0}, {'units': 1001}, {'line': 'x'}, {'lead_min': 'x'}, {'start': '2027-02-01T00:00:00'}, {'start': None}, {'start': iso(-1)}, {'extra': 1}]))
        picks.append(p)
    return {'picks': picks + picks[:20], 'board_baked_at': iso(-4), 'skipped': 0}, index, ids, now


class Parity(unittest.TestCase):
    def test_same_board_and_counts(self):
        with tempfile.TemporaryDirectory() as d:
            f, js = Path(d) / 'in.json', Path(d) / 'run.mjs'
            js.write_text(JS, encoding='utf8')
            for seed in range(25):
                export, index, ids, now = case(seed)
                data = feed.normalize(export, now)
                by = {}
                for p in data['picks']:
                    by.setdefault(ids[p['slug']], []).append({k: p[k] for k in feed.FIELDS})
                board = pending_board({'by_id': by}, index, now)
                f.write_text(json.dumps({'export': export, 'now': now, 'ctx': live_context(index, ids, by, 'b', now)}), encoding='utf8')
                r = subprocess.run(['node', str(js), str(f), (ROOT / 'backend/board-live.mjs').as_uri()], capture_output=True, encoding='utf8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                self.assertEqual(r.returncode, 0, r.stderr)
                got = json.loads(r.stdout)
                self.assertGreater(len(board), 150)
                key = lambda x: (x['start'], -(x['cu'] if x['cu'] is not None else -1e9), json.dumps(x, sort_keys=True))
                self.assertEqual(sorted(got['board'], key=key), sorted(json.loads(json.dumps(board)), key=key))
                self.assertEqual([(x['start'], x['cu']) for x in got['board']], [(x['start'], x['cu']) for x in board])
                self.assertEqual(got['preview'], json.loads(json.dumps(board_preview.preview(board, data['board_baked_at'], now))))

    def test_records_file_holds_only_what_the_board_needs(self):
        row = {'id': 'a' * 10, 'w': 1, 'l': 1, 'p': 0, 'picks': 2, 'units': 1, 'roi': 1, 'tier': 'A', 'spark': [1], 'link': 'x', 'last_pick': '2026-12-20'}
        out = live_context([row, dict(row, id='b' * 10, last_pick='2026-01-01'), dict(row, id='c' * 10, last_pick='')], {'th-0001': 'a' * 10, 'th-0002': 'b' * 10, 'th-0003': 'c' * 10}, {'c' * 10: []}, 't', 1798500000)
        rows = [x.split(' ', 2) for x in out['rows'].split('\n')]
        self.assertEqual([x[:2] for x in rows], [['th-0001', 'a' * 10], ['th-0003', 'c' * 10]])
        self.assertEqual(set(json.loads(rows[0][2])), {'w', 'l', 'p', 'picks', 'units', 'roi', 'tier'})


if __name__ == '__main__':
    unittest.main()
