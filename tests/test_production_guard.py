"""Proves production build guards block staging fixtures and future-dated demos."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import audit_profiles


class ProductionGuardTests(unittest.TestCase):
    def test_valid_roi_uses_priced_risk_and_coverage_guard(self):
        # SnowsPicks-like record: +54.64 net on 593 priced risk out of 682 graded (89 unpriced) -> +9.2%
        ov = {'picks': 682, 'w': 478, 'l': 203, 'p': 1, 'unpriced': 89, 'risked': 593.0, 'net': 54.64, 'roi': 9.2}
        self.assertTrue(audit_profiles.valid_roi(ov, None))
        # Thin price coverage (<5 priced out of 60) must require roi is None
        thin_ok = {'picks': 60, 'w': 40, 'l': 20, 'p': 0, 'unpriced': 56, 'risked': 4.0, 'net': 3.5, 'roi': None}
        thin_bad = dict(thin_ok, roi=87.5)
        self.assertTrue(audit_profiles.valid_roi(thin_ok, None))
        self.assertFalse(audit_profiles.valid_roi(thin_bad, None))

    def test_live_audit_blocks_two_capper_staging_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            site = Path(td)
            (site / 'data' / 'p').mkdir(parents=True)
            (site / 'handicappers' / 'snowspicks').mkdir(parents=True)
            today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            cappers = [
                {'id': 'a1b2c3d4e5', 'name': 'SnowsPicks', 'u': 'snowspicks', 'src': 'X',
                 'picks': 10, 'w': 6, 'l': 4, 'p': 0, 'units': 1.5, 'roi': 15.0, 'win_pct': 60.0}
            ]
            (site / 'data' / 'index.json').write_text(json.dumps({
                'meta': {'built_at': datetime.now(timezone.utc).isoformat(), 'tracked': 1, 'staging_fixture': True},
                'cappers': cappers,
            }), encoding='utf-8')
            (site / 'data' / 'ids.json').write_text(json.dumps({'ids': [['a1b2c3d4e5', 'snowspicks', 'SnowsPicks', 'X', 10, 1.5]]}), encoding='utf-8')
            (site / 'data' / 'sample.json').write_text('{}', encoding='utf-8')
            (site / 'data' / 'board-demo.json').write_text(json.dumps({'day': today, 'matchup': 'A @ B'}), encoding='utf-8')
            (site / 'data' / 'p' / 'a1b2c3d4e5.json').write_text(json.dumps({
                'detail': False, 'summary': cappers[0], 'ledger': []
            }), encoding='utf-8')
            (site / 'handicappers' / 'snowspicks' / 'index.html').write_text(
                '<!doctype html><head><link rel="canonical" href="https://handicapperwatchdog.com/handicappers/snowspicks/">'
                '<meta name="description" content="test"></head><body data-cid="a1b2c3d4e5"><h1 id="prof">SnowsPicks</h1>'
                '<script src="/capper.js"></script></body>', encoding='utf-8'
            )
            # Run audit_profiles with SITE redirected and live tracker fetch stubbed cleanly
            code = (
                f"import json, sys; sys.path.insert(0, {str(ROOT)!r}); "
                f"import build; build.get = lambda *a, **k: json.dumps({{'handicappers': []}}); "
                f"from tools import audit_profiles as ap; "
                f"ap.SITE = {str(site)!r}; ap.CACHE = {str(site / 'nocache')!r}; "
                f"sys.argv = ['audit_profiles.py', '--live']; ap.main()"
            )
            r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, f"Expected live audit to block fixture deploy, got stdout:\n{r.stdout}\n{r.stderr}")
            self.assertIn('production_scale_floor', r.stdout)
            self.assertIn('demo_safety', r.stdout)


if __name__ == '__main__':
    unittest.main()
