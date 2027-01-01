"""What the public betting board files may say. Invented picks only."""
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import board_preview as bp

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc).timestamp()


def picks(n, matchup='Jets @ Bills', league='NFL', start='2026-12-30T01:00:00Z', tag='x'):
    return [dict(id='%s%09d' % (tag, i), name='@zqsecret%s%d' % (tag, i), u='zqhandle%d' % i, league=league, matchup=matchup, start=start,
                 selection='Bills -3.%d zqsel' % i, bet_type='Zqmarket', odds=-1234, units=77.77, cpicks=100) for i in range(n)]


class BoardPreview(unittest.TestCase):
    def test_bucket_rounds_down_and_hides_small_games(self):
        self.assertEqual([bp.bucket(n) for n in (0, 1, 4, 5, 9, 10, 24, 25, 49, 50, 300)],
                         ['', '', '', '5+', '5+', '10+', '10+', '25+', '25+', '50+', '50+'])

    def test_started_games_are_left_out_and_order_is_the_clock(self):
        board = picks(3, 'Late @ Game', start='2026-12-30T05:00:00Z') + picks(60, 'Big @ Later', start='2026-12-30T04:00:00Z', tag='y') \
            + picks(6, 'Gone @ Home', start='2026-12-28T05:00:00Z', tag='z')
        out = bp.preview(board, 'now', NOW)
        self.assertEqual([g['matchup'] for g in out['games']], ['Big @ Later', 'Late @ Game'])
        self.assertEqual(out['totals'], dict(picks=63, accounts=63, games=2))

    def test_only_allowed_fields_and_nothing_about_a_pick(self):
        board = picks(12) + picks(2, 'A @ B', 'NHL', tag='y')
        with tempfile.TemporaryDirectory() as d:
            out = bp.write_data(str(ROOT), d, board, 'now', NOW)
            raw = Path(d, 'data', 'board-preview.json').read_text(encoding='utf-8')
        self.assertEqual(set(out), {'baked_at', 'totals', 'leagues', 'games'})
        for g in out['games']:
            self.assertEqual(set(g), {'league', 'matchup', 'start', 'bucket', 'picks', 'accounts', 'established'})
            self.assertGreaterEqual(g['picks'], g['accounts'])
            self.assertLessEqual(g['established'], g['accounts'])
        self.assertEqual(out['leagues'], [['NFL', 1]])      # a league under 5 picks is not broken out
        self.assertFalse(re.search(r'zq|-1234|77\.77|x0000|side|over|under', raw, re.I), raw)

    def test_the_public_files_do_not_move_when_the_sides_flip(self):
        a = picks(12)
        b = [dict(p, selection='Jets +3.5', name='@other', odds=250) for p in a]
        self.assertEqual(json.dumps(bp.preview(a, 'now', NOW)), json.dumps(bp.preview(b, 'now', NOW)))

    def test_empty_board(self):
        out = bp.preview([], 'now', NOW)
        self.assertIsNone(out['baked_at'])
        self.assertEqual(out['games'], [])

    def test_the_example_is_a_finished_game(self):
        demo = json.loads((ROOT / 'content' / 'board-demo.json').read_text(encoding='utf-8'))
        self.assertLess(bp._stamp(demo['start']), datetime.now(timezone.utc).timestamp())
        self.assertTrue(all(p['r'] in 'WLP' for p in demo['picks']))


if __name__ == '__main__':
    unittest.main()
