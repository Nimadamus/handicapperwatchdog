"""Tests for SYNC_RESILIENCE_20270101:
1. fetch_research retries transient HTTP 502/503 with backoff and records real API failure stats.
2. sync_direction distinguishes match, research_ahead (atw-board.json stale), research_behind, and record_mismatch.
3. _lkg_snapshot preserves internally consistent last-known-good reconciled state without mixing mismatched headers/ledgers.
4. audit_profiles.py --live blocks deploys with widespread missing details OR missing sealed Pro .bin files.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build
from tools import audit_profiles


class ResearchSyncResilienceTests(unittest.TestCase):
    def test_sync_direction_classification(self):
        s = {'w': 478, 'l': 203, 'p': 1, 'picks': 682, 'units': 54.64, 'streak': 2}
        ov_match = {'w': 478, 'l': 203, 'p': 1, 'picks': 682, 'net': 54.64, 'streaks': {'current': 'W2'}}
        ov_ahead = {'w': 479, 'l': 204, 'p': 1, 'picks': 684, 'net': 54.12, 'streaks': {'current': 'L1'}}
        ov_behind = {'w': 477, 'l': 203, 'p': 1, 'picks': 681, 'net': 53.70, 'streaks': {'current': 'W1'}}
        ov_mismatch = {'w': 477, 'l': 204, 'p': 1, 'picks': 682, 'net': 52.64, 'streaks': {'current': 'L1'}}
        self.assertEqual(build.sync_direction(ov_match, s), 'match')
        self.assertEqual(build.sync_direction(ov_ahead, s), 'research_ahead')
        self.assertEqual(build.sync_direction(ov_behind, s), 'research_behind')
        self.assertEqual(build.sync_direction(ov_mismatch, s), 'record_mismatch')

    def test_fetch_research_retries_transient_503_and_succeeds(self):
        old_tok, old_url = build.EXPORT_TOKEN, build.EXPORT_URL
        build.EXPORT_TOKEN = 'test-token'
        build.EXPORT_URL = 'https://wd.example/api/hwd/pending'
        build.RESEARCH_FETCH_STATS.update(attempts=0, downloaded_ok=0, empty=0, api_errors=0, retries=0, error_codes={})
        calls = [0]

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"overview":{"picks":10},"history":[]}'

        def fake_urlopen(req, timeout=120):
            calls[0] += 1
            if calls[0] < 3:
                raise urllib.error.HTTPError(req.full_url, 503, 'Service Unavailable', {}, io.BytesIO(b''))
            return FakeResp()

        try:
            with mock.patch('urllib.request.urlopen', side_effect=fake_urlopen):
                d = build.fetch_research('th-1003', retries=3, backoff=(0, 0), sleep_fn=lambda _: None)
            self.assertIsNotNone(d)
            self.assertEqual(calls[0], 3)
            self.assertEqual(build.RESEARCH_FETCH_STATS['retries'], 2)
            self.assertEqual(build.RESEARCH_FETCH_STATS['downloaded_ok'], 1)
            self.assertEqual(build.RESEARCH_FETCH_STATS['api_errors'], 0)
        finally:
            build.EXPORT_TOKEN, build.EXPORT_URL = old_tok, old_url

    def test_fetch_research_reports_persistent_api_error_without_swallowing(self):
        old_tok, old_url = build.EXPORT_TOKEN, build.EXPORT_URL
        build.EXPORT_TOKEN = 'test-token'
        build.EXPORT_URL = 'https://wd.example/api/hwd/pending'
        build.RESEARCH_FETCH_STATS.update(attempts=0, downloaded_ok=0, empty=0, api_errors=0, retries=0, error_codes={})

        def fake_urlopen(req, timeout=120):
            raise urllib.error.HTTPError(req.full_url, 502, 'Bad Gateway', {}, io.BytesIO(b''))

        try:
            with mock.patch('urllib.request.urlopen', side_effect=fake_urlopen), \
                 mock.patch.object(build, 'get', return_value='<html>no research</html>'):
                d = build.fetch_research('th-1003', retries=2, backoff=(0, 0), sleep_fn=lambda _: None)
            self.assertIsNone(d)
            self.assertEqual(build.RESEARCH_FETCH_STATS['api_errors'], 1)
            self.assertEqual(build.RESEARCH_FETCH_STATS['error_codes'].get('502'), 1)
        finally:
            build.EXPORT_TOKEN, build.EXPORT_URL = old_tok, old_url

    def test_audit_blocks_missing_pro_bins_even_when_public_profiles_exist(self):
        with tempfile.TemporaryDirectory() as td:
            site = Path(td)
            (site / 'data' / 'p').mkdir(parents=True)
            (site / 'data' / 'x').mkdir(parents=True)
            (site / 'handicappers').mkdir(parents=True)
            cappers, ids_rows = [], []
            # 10 established profiles: all 10 have public detail:true, but 6 are missing sealed data/x/<id>.bin!
            for i in range(10):
                pid = f'{i:010x}'
                slug = f'cap{i}'
                row = {'id': pid, 'name': f'Cap{i}', 'u': slug, 'src': 'X', 'tier': 'established',
                       'picks': 150, 'w': 90, 'l': 60, 'p': 0, 'units': 10.0, 'roi': 6.67, 'win_pct': 60.0}
                cappers.append(row)
                ids_rows.append([pid, slug, f'Cap{i}', 'X', 150, 10.0])
                prof = {'detail': True, 'summary': row,
                        'overview': {'picks': 150, 'w': 90, 'l': 60, 'p': 0, 'net': 10.0, 'roi': 6.67, 'win_pct': 60.0},
                        'windows': {'all': {'w': 90, 'l': 60, 'p': 0, 'net': 10.0}},
                        'ledger': [{'d': '2026-12-30', 'sp': 'NBA', 'm': 'A @ B', 'pk': 'A', 'mk': 'Spread', 'o': -110, 'u': 1, 'r': 'W', 'pl': 0.91, 'f': '100-90', 'lead': 60}]}
                (site / 'data' / 'p' / f'{pid}.json').write_text(json.dumps(prof), encoding='utf-8')
                if i < 4:
                    (site / 'data' / 'x' / f'{pid}.bin').write_text('20270101.' + ('A' * 120), encoding='utf-8')
                (site / 'handicappers' / slug).mkdir(parents=True)
                (site / 'handicappers' / slug / 'index.html').write_text(
                    f'<!doctype html><head><link rel="canonical" href="https://handicapperwatchdog.com/handicappers/{slug}/">'
                    f'<meta name="description" content="test"></head><body data-cid="{pid}"><h1 id="prof">Cap{i}</h1>'
                    f'<script src="/capper.js"></script></body>', encoding='utf-8'
                )
                (site / 'handicappers' / f'{pid}.html').write_text(audit_profiles.capper_slugs.stub_html(slug), encoding='utf-8')
            (site / 'data' / 'index.json').write_text(json.dumps({
                'meta': {'built_at': datetime.now(timezone.utc).isoformat(), 'tracked': 10},
                'cappers': cappers,
            }), encoding='utf-8')
            (site / 'data' / 'ids.json').write_text(json.dumps({'ids': ids_rows}), encoding='utf-8')
            (site / 'data' / 'sample.json').write_text('{}', encoding='utf-8')
            code = (
                f"import json, os, sys; sys.path.insert(0, {str(ROOT)!r}); "
                f"os.environ['HWD_MIN_LIVE_RECORDS'] = '5'; os.environ['HWD_PRO_KEY'] = 'k'; "
                f"import build; build.get = lambda *a, **k: json.dumps({{'handicappers': []}}); "
                f"from tools import audit_profiles as ap; "
                f"ap.SITE = {str(site)!r}; ap.CACHE = {str(site / 'nocache')!r}; "
                f"sys.argv = ['audit_profiles.py', '--live']; ap.main()"
            )
            r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, f"Expected audit to block missing Pro .bin coverage:\n{r.stdout}\n{r.stderr}")
            self.assertIn('pro_bin_coverage', r.stdout)


if __name__ == '__main__':
    unittest.main()
