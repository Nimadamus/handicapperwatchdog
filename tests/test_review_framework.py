"""Offline checks. Run python -m unittest discover -s tests -p test_review_framework.py."""
import json
from pathlib import Path
import re
import unittest

import review_framework as ui


class EditorialTests(unittest.TestCase):
    def test_book_coverage(self):
        path = Path(__file__).resolve().parents[1] / "content" / "sportsbooks.json"
        doc = json.loads(path.read_text(encoding="utf8"))
        ui.validate(doc["books"], "sportsbook", doc["checked"])
        for book in doc["books"]:
            links, body = ui.findings(book)
            self.assertEqual(len(book["sections"]), links.count('href="#finding-'))
            self.assertEqual(len(book["sections"]), body.count('id="finding-'))

    def setUp(self):
        self.record = dict(approved=True, name="A & B", slug="a-b", checked="2026-12-01",
                           disclosure="Test only", dek="Offline fixture",
                           sources=[dict(title="Rule", url="https://example.invalid/rule")],
                           sections=[dict(title="Rules", basis="Published policy",
                                          references=[1], body=["<test>"])])

    def test_unpublished(self):
        self.assertEqual(ui.community_directory([]), ("", ""))
        self.assertEqual(ui.community_directory([dict(self.record, approved=False)]), ("", ""))

    def test_community_links(self):
        cards, body = ui.community_directory([self.record, dict(self.record, slug="second")])
        ids = re.findall(r' id="([^"]+)"', body)
        self.assertEqual(len(ids), len(set(ids)))
        for anchor in re.findall(r'href="#([^"]+)"', cards + body):
            self.assertIn(anchor, ids)
        self.assertIn("&lt;test&gt;", body)
        self.assertIn("A &amp; B", cards)
        self.assertEqual(100, sum(w for _, w, _ in ui.COMMUNITY_CRITERIA))

    def test_reject_unsupported_publication(self):
        for change in [dict(sources=[]), dict(disclosure=""), dict(sections=[]),
                       dict(sources=[dict(title="Invalid", url="javascript:void(0)")]),
                       dict(sections=[dict(self.record["sections"][0], references=[2])]),
                       dict(sections=[dict(self.record["sections"][0], basis="Allegation")])]:
            with self.assertRaises(ValueError):
                ui.community_directory([dict(self.record, **change)])
        with self.assertRaises(ValueError):
            ui.community_directory([self.record, self.record])
