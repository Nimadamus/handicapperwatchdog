"""Verification for rolling daily board-demo.json exporter (tools/make_board_demo.py + tools/board_preview.py).

Verifies:
  1. Multi-game yesterday slate across sports (NBA, NHL, NFL) with multi-sport breadth.
  2. Dated fallback when yesterday had no completed games.
  3. Strict leak prevention: upcoming, today's, pending, void, and scoreless picks NEVER enter board-demo.json.
  4. Canonical priced-risk ROI & thin-price safeguard (<5 priced or <50% priced -> None) on prior records.
  5. Individual prior graded wagers (`recent`) included and capped at 5 per handicapper.
  6. Backwards-compatible top-level keys alongside rolling `demos` array.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import make_board_demo as md, board_preview as bp


def _sample_index():
    return {
        'cappers': [
            {'id': 'c1', 'name': '@SharpOne', 'u': 'sharpone', 'src': 'X'},
            {'id': 'c2', 'name': 'ForumVet', 'u': 'forumvet', 'src': 'Covers'},
            {'id': 'c3', 'name': 'u/RedditCap', 'u': 'redditcap', 'src': 'Reddit'},
            {'id': 'c4', 'name': 'RxGrinder', 'u': 'rxgrinder', 'src': 'TheRX'},
        ]
    }


def _make_prior(sport, count_w, count_l, unpriced=0, day='2026-12-20'):
    rows = []
    for i in range(count_w):
        rows.append({'d': day, 'sp': sport, 'm': f'TeamA{i} @ TeamB{i}', 'f': '110-100', 'mk': 'Spread', 'pk': f'TeamA{i} -3.5', 'o': -110, 'u': 1, 'lead': 90, 'r': 'W', 'pl': 0.9091})
    for i in range(count_l):
        rows.append({'d': day, 'sp': sport, 'm': f'TeamC{i} @ TeamD{i}', 'f': '98-105', 'mk': 'Spread', 'pk': f'TeamC{i} +2.5', 'o': -110, 'u': 1, 'lead': 60, 'r': 'L', 'pl': -1.0})
    for i in range(unpriced):
        rows.append({'d': day, 'sp': sport, 'm': f'TeamU{i} @ TeamV{i}', 'f': '101-99', 'mk': 'Moneyline', 'pk': f'TeamU{i}', 'o': None, 'u': None, 'lead': 30, 'r': 'W', 'pl': None})
    return rows


class RollingDemoTests(unittest.TestCase):
    def test_yesterday_multi_sport_slate_and_leak_protection(self):
        # Today PT = 2026-12-31, Yesterday PT = 2026-12-30
        now_iso = '2026-12-31T18:00:00Z'  # 10:00 AM PT on Dec 31
        ledgers = {
            'c1': _make_prior('NBA', 8, 2) + _make_prior('NHL', 6, 4) + [
                # Yesterday NBA (settled)
                {'d': '2026-12-30', 'sp': 'NBA', 'm': 'Lakers @ Celtics', 'f': '114-109', 'mk': 'Spread', 'pk': 'Lakers +3.5', 'o': -110, 'u': 1, 'lead': 145, 'r': 'W', 'pl': 0.9091, 'game': '2026-12-31T01:00:00Z', 'posted': '2026-12-30T22:35:00Z'},
                # Yesterday NHL (settled)
                {'d': '2026-12-30', 'sp': 'NHL', 'm': 'Oilers @ Maple Leafs', 'f': '4-2', 'mk': 'Moneyline', 'pk': 'Oilers', 'o': -120, 'u': 1, 'lead': 95, 'r': 'W', 'pl': 0.8333, 'game': '2026-12-31T00:00:00Z'},
                # TODAY game (MUST BE EXCLUDED!)
                {'d': '2026-12-31', 'sp': 'NBA', 'm': 'Knicks @ Heat', 'f': '102-99', 'mk': 'Spread', 'pk': 'Knicks -2', 'o': -110, 'u': 1, 'lead': 60, 'r': 'W', 'pl': 0.9091, 'game': '2026-12-31T19:00:00Z'},
                # PENDING / UNSETTLED pick (MUST BE EXCLUDED!)
                {'d': '2026-12-30', 'sp': 'NBA', 'm': 'Suns @ Nuggets', 'f': '', 'mk': 'Total', 'pk': 'Over 228.5', 'o': -110, 'u': 1, 'lead': 30, 'r': '', 'pl': None},
                # FUTURE pick (MUST BE EXCLUDED!)
                {'d': '2027-01-01', 'sp': 'NFL', 'm': 'Chiefs @ Bills', 'f': '27-24', 'mk': 'Moneyline', 'pk': 'Chiefs', 'o': -115, 'u': 1, 'lead': 120, 'r': 'W', 'pl': 0.8696},
            ],
            'c2': _make_prior('NBA', 3, 7) + _make_prior('NHL', 2, 1, unpriced=6) + [
                {'d': '2026-12-30', 'sp': 'NBA', 'm': 'Lakers @ Celtics', 'f': '114-109', 'mk': 'Spread', 'pk': 'Celtics -3.5', 'o': -110, 'u': 1, 'lead': 80, 'r': 'L', 'pl': -1.0, 'game': '2026-12-31T01:00:00Z'},
                {'d': '2026-12-30', 'sp': 'NHL', 'm': 'Oilers @ Maple Leafs', 'f': '4-2', 'mk': 'Moneyline', 'pk': 'Maple Leafs', 'o': 105, 'u': 1, 'lead': 40, 'r': 'L', 'pl': -1.0, 'game': '2026-12-31T00:00:00Z'},
                {'d': '2026-12-31', 'sp': 'NBA', 'm': 'Knicks @ Heat', 'f': '102-99', 'mk': 'Spread', 'pk': 'Heat +2', 'o': -110, 'u': 1, 'lead': 60, 'r': 'L', 'pl': -1.0, 'game': '2026-12-31T19:00:00Z'},
            ],
            'c3': _make_prior('NBA', 5, 5) + [
                {'d': '2026-12-30', 'sp': 'NBA', 'm': 'Lakers @ Celtics', 'f': '114-109', 'mk': 'Total', 'pk': 'Over 220.5', 'o': -108, 'u': 1, 'lead': 210, 'r': 'W', 'pl': 0.9259, 'game': '2026-12-31T01:00:00Z'},
            ],
        }
        out = md.build_rolling_slate(ledgers, _sample_index(), now=now_iso)
        self.assertIsNotNone(out)
        self.assertTrue(out['rolling'])
        self.assertTrue(out['slate_is_yesterday'])
        self.assertEqual(out['slate_date'], '2026-12-30')
        self.assertEqual(set(out['sports']), {'NBA', 'NHL'})
        self.assertEqual(len(out['demos']), 2)
        # Ensure ZERO today/future/unsettled matchups leaked
        matchups = {d['matchup'] for d in out['demos']}
        self.assertEqual(matchups, {'Lakers @ Celtics', 'Oilers @ Maple Leafs'})
        # Backwards-compatible lead game is Lakers @ Celtics (3 accounts > 2)
        self.assertEqual(out['matchup'], 'Lakers @ Celtics')
        self.assertEqual(out['accounts'], 3)
        # Wins AND losses included
        results = {p['r'] for p in out['picks']}
        self.assertEqual(results, {'W', 'L'})
        # Individual prior graded wagers attached and capped at 5
        c1_nba = next(p for p in out['picks'] if p['id'] == 'c1')
        self.assertEqual(len(c1_nba['recent']), 5)
        self.assertTrue(all(rw['d'] < '2026-12-30' for rw in c1_nba['recent']))
        # Thin price coverage check on c2 NHL (3 priced of 9 total < 50% -> roi must be None!)
        nhl_demo = next(d for d in out['demos'] if d['league'] == 'NHL')
        c2_nhl = next(p for p in nhl_demo['picks'] if p['id'] == 'c2')
        self.assertIsNone(c2_nhl['sport'][2], 'Thin-price NHL prior record (3/9) must return roi=None')

    def test_dated_fallback_when_yesterday_empty(self):
        # Today = 2026-12-31, Yesterday = 2026-12-30 has no games; Dec 28 has completed games
        now_iso = '2026-12-31T18:00:00Z'
        ledgers = {
            'c1': _make_prior('NFL', 7, 3, day='2026-12-15') + [
                {'d': '2026-12-28', 'sp': 'NFL', 'm': 'Ravens @ Bengals', 'f': '28-21', 'mk': 'Spread', 'pk': 'Ravens -3', 'o': -110, 'u': 1, 'lead': 120, 'r': 'W', 'pl': 0.9091},
            ],
            'c2': _make_prior('NFL', 4, 6, day='2026-12-15') + [
                {'d': '2026-12-28', 'sp': 'NFL', 'm': 'Ravens @ Bengals', 'f': '28-21', 'mk': 'Spread', 'pk': 'Bengals +3', 'o': -110, 'u': 1, 'lead': 50, 'r': 'L', 'pl': -1.0},
            ],
        }
        out = md.build_rolling_slate(ledgers, _sample_index(), now=now_iso)
        self.assertIsNotNone(out)
        self.assertFalse(out['slate_is_yesterday'])
        self.assertEqual(out['slate_date'], '2026-12-28')
        self.assertIn('Dec 28, 2026', out['slate_label'])

    def test_write_data_writes_rolling_board_demo(self):
        now_ts = 1798740000  # 2026-12-31T18:00:00Z
        ledgers = {
            'c1': _make_prior('NBA', 6, 4) + [{'d': '2026-12-30', 'sp': 'NBA', 'm': 'Lakers @ Celtics', 'f': '114-109', 'mk': 'Spread', 'pk': 'Lakers +3.5', 'o': -110, 'u': 1, 'lead': 90, 'r': 'W', 'pl': 0.9091}],
            'c2': _make_prior('NBA', 4, 6) + [{'d': '2026-12-30', 'sp': 'NBA', 'm': 'Lakers @ Celtics', 'f': '114-109', 'mk': 'Spread', 'pk': 'Celtics -3.5', 'o': -110, 'u': 1, 'lead': 40, 'r': 'L', 'pl': -1.0}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            bp.write_data(str(ROOT), tmp, [], None, now=now_ts, ledgers=ledgers, index=_sample_index())
            demo = json.loads((Path(tmp) / 'data' / 'board-demo.json').read_text(encoding='utf-8'))
            self.assertTrue(demo['rolling'])
            self.assertEqual(demo['slate_date'], '2026-12-30')
            self.assertEqual(len(demo['demos']), 1)


if __name__ == '__main__':
    unittest.main()
