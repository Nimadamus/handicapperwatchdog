"""Offline regression tests for SEO indexing safeguards, sitemap hygiene, noindex link bleed prevention, and schema validation."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

import build
from tools import profile_seo, seo_site_check


class SeoSafeguardsTests(unittest.TestCase):
    def test_no_noindex_profile_links_in_hub_helpers(self):
        cappers = [
            {'id': 'aaaaaaaaaa', 'name': 'IndexableCap', 'u': 'indexablecap', 'picks': 250, 'w': 140, 'l': 110, 'p': 0,
             'units': 24.5, 'roi': 9.8, 'win_pct': 56.0, 'streak': 3, 'last_pick': '2026-12-30', 'profile': True,
             'bs': {'NFL': [120, 15.0, 12.5, 56.0, '67-53']}},
            {'id': 'bbbbbbbbbb', 'name': 'NoindexCap', 'u': 'noindexcap', 'picks': 110, 'w': 60, 'l': 50, 'p': 0,
             'units': 10.0, 'roi': 9.1, 'win_pct': 54.5, 'streak': 2, 'last_pick': '2026-12-30', 'profile': True,
             'bs': {'NFL': [40, 8.0, 20.0, 60.0, '24-16']}},
        ]
        link_ids = {'aaaaaaaaaa'}
        ranked_html = build._ranked(cappers, 100, link_ids=link_ids)
        self.assertIn('handicappers/aaaaaaaaaa.html', ranked_html)
        self.assertNotIn('handicappers/bbbbbbbbbb.html', ranked_html)
        self.assertIn('NoindexCap', ranked_html)

        sport_html = build._sport_table(cappers, 'NFL', link_ids=link_ids)
        self.assertIn('handicappers/aaaaaaaaaa.html', sport_html)
        self.assertNotIn('handicappers/bbbbbbbbbb.html', sport_html)

        self.assertIn('handicappers/aaaaaaaaaa.html', build._plink('aaaaaaaaaa', link_ids=link_ids))
        self.assertNotIn('<a ', build._plink('bbbbbbbbbb', link_ids=link_ids))

        il_html = build._itemlist(cappers, 'https://handicapperwatchdog.com/cappers.html', 'Rankings', link_ids=link_ids)
        il_doc = json.loads(il_html.split('>', 1)[1].rsplit('<', 1)[0])
        self.assertEqual(len(il_doc['itemListElement']), 1)
        self.assertEqual(il_doc['itemListElement'][0]['url'], 'https://handicapperwatchdog.com/handicappers/indexablecap/')

    def test_profile_seo_uses_public_context_and_ledger(self):
        index = [
            {'id': f'{i:010x}', 'name': f'Cap{i}', 'tier': 'established', 'src': 'X', 'picks': 220 + i,
             'w': 120, 'l': 100, 'p': 0, 'units': 5.0 + i * 0.2, 'roi': 2.0 + i * 0.1, 'win_pct': 54.5,
             'first_pick': '2026-09-15', 'last_pick': '2026-12-30', 'sports': ['NFL', 'NBA']}
            for i in range(15)
        ]
        profile_seo.set_context(index)
        r = index[0]
        pub = {
            'detail': True, 'locked': True,
            'overview': {'w': 120, 'l': 100, 'p': 0, 'picks': 220, 'net': 5.0, 'roi': 2.0, 'avg_odds': -110,
                         'streaks': {'longest_win': 7, 'longest_loss': 4, 'current': 'W2'}},
            'advanced': {'max_drawdown': -8.5, 'peak_units': 12.0, 'volatility': 1.02, 'volatility_n': 220, 'avg_stake': 1.0},
            'windows': {'r7': {'picks': 10, 'w': 6, 'l': 4, 'p': 0, 'net': 1.5, 'roi': 15.0},
                        'r30': {'picks': 40, 'w': 22, 'l': 18, 'p': 0, 'net': 2.2, 'roi': 5.5}},
            'ledger': [{'d': '2026-12-30', 'sp': 'NBA', 'm': 'A @ B', 'pk': 'A -3', 'mk': 'Spread', 'o': -110, 'u': 1, 'r': 'W', 'pl': 0.91, 'f': '110-100'} for _ in range(6)],
        }
        blk = profile_seo.block(r, pub, r['name'])
        self.assertGreater(blk['prose_words'], 140)
        self.assertIn('established', blk['html'])
        self.assertIn('X', blk['html'])
        self.assertIn('NBA', blk['html'])

    def test_static_research_datasets_have_license_and_breadcrumbs(self):
        for fn in ('favorites-vs-underdogs.html', 'hot-hand.html', 'sample-size.html'):
            html = (ROOT_DIR / 'research_static' / fn).read_text(encoding='utf-8')
            self.assertIn('"license": "https://handicapperwatchdog.com/terms.html"', html, fn)
            self.assertIn('"BreadcrumbList"', html, fn)
        for fn in ('state-of-records.html', 'state-of-sports-handicapping-2027.html'):
            html = (ROOT_DIR / 'research_static' / fn).read_text(encoding='utf-8')
            self.assertIn('"@type": "Article"', html, fn)
            self.assertIn('"BreadcrumbList"', html, fn)
            self.assertIn('"image":', html, fn)

    def test_seo_site_check_catches_regressions(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            (site / 'robots.txt').write_text('User-agent: *\nDisallow: /\n', encoding='utf-8')
            (site / 'sitemap.xml').write_text(
                '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                '<url><loc>https://handicapperwatchdog.com/secret.html</loc></url></urlset>',
                encoding='utf-8',
            )
            (site / 'index.html').write_text(
                '<!doctype html><html><head><title>Home</title><meta name="robots" content="noindex">'
                '<link rel="canonical" href="https://handicapperwatchdog.com/"></head><body><h1>Home</h1>'
                '<a href="handicappers/bad/">Bad</a></body></html>',
                encoding='utf-8',
            )
            (site / 'secret.html').write_text(
                '<!doctype html><html><head><title>Secret</title><meta name="robots" content="noindex">'
                '<link rel="canonical" href="https://handicapperwatchdog.com/secret.html"></head><body><h1>Secret</h1></body></html>',
                encoding='utf-8',
            )
            (site / 'orphan.html').write_text(
                '<!doctype html><html><head><title>Orphan</title><meta name="description" content="Short">'
                '<link rel="canonical" href="https://handicapperwatchdog.com/orphan.html"></head><body><h1>Orphan</h1></body></html>',
                encoding='utf-8',
            )
            (site / 'handicappers' / 'bad').mkdir(parents=True)
            (site / 'handicappers' / 'bad' / 'index.html').write_text(
                '<!doctype html><html><head><title>Bad</title><meta name="robots" content="noindex,follow">'
                '<link rel="canonical" href="https://handicapperwatchdog.com/handicappers/bad/"></head><body><h1>Bad</h1></body></html>',
                encoding='utf-8',
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = seo_site_check.check(str(site))
            out = buf.getvalue()
            self.assertFalse(ok)
            self.assertIn('FAIL robots.txt', out)
            self.assertIn('FAIL accidental noindex on core page', out)
            self.assertIn('FAIL noindex URL in sitemap', out)
            self.assertIn('FAIL orphan indexable page', out)
            self.assertIn('FAIL indexable page missing from sitemap', out)
            self.assertIn('FAIL noindex profile link bleed', out)
            self.assertIn('FAIL missing BreadcrumbList', out)

    def test_embed_index_is_noindex(self):
        html = (ROOT_DIR / 'embed' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('noindex,follow', html)


if __name__ == '__main__':
    unittest.main()
