"""Offline checks for service review sources and evidence filters."""
import json
from pathlib import Path
import unittest

import reviewv2 as ui


ROOT = Path(__file__).resolve().parents[1] / 'content' / 'reviews_v2'


class ReviewEvidenceTests(unittest.TestCase):
    def test_all_evidence_groups(self):
        for path in ROOT.glob('*.json'):
            with self.subTest(service=path.stem):
                review = json.loads(path.read_text(encoding='utf8'))
                block = ui.customer_section(review)
                entries = review['customers']
                self.assertEqual(block.count('data-report='), len(entries))
                self.assertEqual(len(ui.reports(review)), sum(
                    c['type'] in ('Customer report', 'Forum post', 'Forum allegation')
                    for c in entries))
                for group, label, kinds in ui.REPORT_GROUPS:
                    n = sum(c['type'] in kinds for c in entries)
                    self.assertEqual(block.count('data-report="%s"' % group), n)
                    self.assertEqual(('data-show="%s"' % group) in block, bool(n))
                for entry in entries:
                    if entry['type'] in ('Not found', 'Our summary') and entry['source'] is None:
                        continue
                    index = entry['source']
                    self.assertIs(type(index), int)
                    self.assertGreaterEqual(index, 0)
                    self.assertTrue(entry['date'].strip())
                    self.assertIn(ui.E(review['sources'][index]['url']), block)
                    self.assertIn('· source %d<' % (index + 1), block)

    def test_additional_price_sources(self):
        review = json.loads((ROOT / 'northcoast-sports.json').read_text(encoding='utf8'))
        for index in [False, -1, len(review['sources'])]:
            review['pricing_sources'] = [index]
            with self.assertRaisesRegex(ValueError, 'invalid pricing citation'):
                ui.render(review, {}, {}, None)

    def test_shared_source_and_fragments(self):
        sources = [{'url': 'https://example.com/list' + fragment}
                   for fragment in ('', '#a', '#b', '?page=2')]
        self.assertEqual(len(ui.source_pages({'sources': sources})), 2)

    def test_betql_forum_links(self):
        review = json.loads((ROOT / 'betql.json').read_text(encoding='utf8'))
        links = {c['date']: review['sources'][c['source']]['url']
                 for c in review['customers'] if c['type'] == 'Forum post'}
        self.assertIn('/comments/ixezaw/', links['22 Sep 2020'])
        self.assertIn('/comments/lgi7jh/', links['10 Feb 2021'])
