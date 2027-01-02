"""Offline regression checks for the December recovery cohort."""
import json
from pathlib import Path
import tempfile
import unittest

import reviewv2
from tools import capper_slugs as routes


class RecoveryTests(unittest.TestCase):
    def test_pilot_scope_and_price_evidence(self):
        folder = Path(__file__).resolve().parents[1] / 'content' / 'reviews_v2'
        changed = set()
        for file in folder.glob('*.json'):
            rev = json.loads(file.read_text(encoding='utf-8'))
            block = reviewv2.buyer_check(rev)
            if block:
                changed.add(file.stem)
                ref = rev['pricing_source']
                self.assertIn('href="#source-%d"' % (ref + 1), block)
                self.assertIn(rev['sources'][ref]['accessed'], block)
                self.assertIn('Watchdog Pro', block)
                self.assertNotIn('aggregateRating', block)
        self.assertEqual(changed, {'stu-feiner', 'the-jewish-sharp', 'wayne-allyn-root-winningedge',
                                   'sharp-football-analysis', 'wunderdog'})

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.folder = self.site / 'handicappers'
        self.folder.mkdir()
        self.cid = '866aee123f'
        self.slug = 'fourthandlucky'
        self.alias = self.folder / (self.cid + '.html')
        self.target = self.folder / self.slug / 'index.html'
        self.target.parent.mkdir()
        self.slugs = {self.cid: self.slug}
        self.html = ('<link rel="canonical" href="%shandicappers/%s/"><body data-cid="%s">' %
                     (routes.ROOT, self.slug, self.cid))
        routes.write_stubs(self.site, self.slugs, {})

    def test_exclusion_and_return(self):
        self.assertEqual(len(routes.AUDITED_IDS), 113)
        gated = '<meta name="robots" content="noindex,follow">' + self.html
        self.target.write_text(gated)
        routes.retire_excluded_aliases(self.site, self.slugs)
        self.assertIn('content="noindex,follow"', self.alias.read_text())
        self.assertIn('0;url=/handicappers/fourthandlucky/', self.alias.read_text())
        self.assertEqual(self.target.read_text(), gated)
        self.target.write_text(self.html)
        routes.write_stubs(self.site, self.slugs, {})
        routes.retire_excluded_aliases(self.site, self.slugs)
        self.assertEqual(self.alias.read_text(), routes.stub_html(self.slug))

    def test_wrong_identity_or_chain_blocks_build(self):
        for bad in [self.html.replace(self.cid, '0123456789'), routes.stub_html('different'),
                    self.html + '<meta http-equiv="refresh" content="0;url=/">']:
            self.target.write_text(bad)
            with self.assertRaises(ValueError):
                routes.retire_excluded_aliases(self.site, self.slugs)

    def test_retired_alias_and_real_id_page(self):
        routes.retire_excluded_aliases(self.site, {})
        self.assertFalse(self.alias.exists())
        self.alias.write_text('Real unnamed profile')
        routes.retire_excluded_aliases(self.site, {})
        self.assertEqual(self.alias.read_text(), 'Real unnamed profile')

    def test_unrelated_routes_unchanged(self):
        self.assertNotIn('8b870bc39f', routes.AUDITED_IDS)
        other = self.folder / '8b870bc39f.html'
        routes.write_stubs(self.site, {'8b870bc39f': 'huntnbaheaters'}, {})
        routes.retire_excluded_aliases(self.site, {})
        self.assertEqual(other.read_text(), routes.stub_html('huntnbaheaters'))
