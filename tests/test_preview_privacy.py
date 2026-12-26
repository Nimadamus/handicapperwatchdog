"""Offline release checks for the free sample. No service calls or billing."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import audit_profiles as audit


class PreviewPrivacy(unittest.TestCase):
    def setUp(self):
        build = audit.build
        summary = dict(id='1234567890', name='Example', src='Fixture', picks=100, units=12.5)
        self.history = [dict(id=str(i), game='2026-09-10T20:00:00Z', posted='2026-09-10T19:23:05Z',
                             matchup='A vs B', pick=str(i), sport='Example', final='2-1',
                             result='lost' if i % 2 else 'won', odds=-110, odds_source='posted')
                        for i in range(100)]
        rows = [build.ledger_row(h) for h in reversed(self.history)]
        profile = dict(summary=summary, ledger=rows, detail=True)
        self.summary, self.profile = summary, profile
        _, self.sample = build.preview_candidate(summary, self.history, profile, {}, None,
                                                  build._ts('2026-09-11T00:00:00Z'))
        self.public = audit.retention.gate_public(dict(profile, ledger=rows[:10], gated=True))

    def candidate(self, best=None, **change):
        summary = dict(self.summary, **change)
        return audit.build.preview_candidate(summary, self.history, dict(self.profile, summary=summary), {}, best,
                                             audit.build._ts('2026-09-11T00:00:00Z'))

    def test_only_a_winning_account_is_shown(self):
        for units in (-12.41, 0, None):
            self.assertIsNone(self.candidate(units=units), units)
        first = self.candidate(units=5.0)
        better = self.candidate(first[0], units=45.99, name='Better')
        self.assertEqual(better[1]['summary']['name'], 'Better')
        self.assertIsNone(self.candidate(better[0], units=6.0))

    def test_rounding_and_wrong_roi(self):
        rows = [{'pl': .8834}, {'pl': .8834}]
        record = dict(w=2, l=0, net=1.77, roi=88.34)
        self.assertTrue(audit.valid_roi(record, rows))
        self.assertTrue(audit.valid_roi(record, None))
        self.assertFalse(audit.valid_roi(dict(record, roi=88.50), rows))
        self.assertFalse(audit.valid_roi(dict(record, roi=89), None))
        self.assertTrue(audit.valid_roi(dict(w=0, l=0, net=0, roi=None), [{'pl': 0}]))

    def test_same_public_rows(self):
        self.assertTrue(audit.check_sample(self.sample, self.public, self.history))

    def test_disclosure_or_substitution(self):
        for change in (lambda p: p.update(drill={}),
                       lambda p: p['ledger'].append({}),
                       lambda p: p['examples'].reverse(),
                       lambda p: p['examples'][0].update(posted='private'),
                       lambda p: p['examples'][0].update(game_at='2026-09-10T20:01:00Z'),
                       lambda p: p['summary'].update(name='Other')):
            sample = deepcopy(self.sample)
            change(sample)
            self.assertFalse(audit.check_sample(sample, self.public, self.history))

    def test_source_changed(self):
        for change in (dict(odds_source='reference'), dict(posted='2026-09-11T01:00:00Z'),
                       dict(result='won'), dict(final='3-2')):
            history = deepcopy(self.history)
            history[-1].update(change)
            self.assertFalse(audit.check_sample(self.sample, self.public, history))


if __name__ == '__main__':
    unittest.main()
