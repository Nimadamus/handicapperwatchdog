"""Addresses never swap owners, even when the build cache is lost. Run: python tests/test_capper_slugs.py"""
import json
import os
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import capper_slugs as cs  # noqa: E402

A = {'id': 'aaaaaaaaaa', 'name': 'Sharp Joe', 'src': 'X', 'first_pick': '2026-05-01'}
B = {'id': 'bbbbbbbbbb', 'name': 'sharp joe', 'src': 'Reddit', 'first_pick': '2026-06-01'}


def run(rows, cache=None, live=None, book=None):
    return cs.assign([dict(r) for r in rows], cache, live or (lambda: {}), book)[0]


class Slugs(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cache = os.path.join(self.dir.name, 'c', 'slugs.json')
        self.book = os.path.join(self.dir.name, 'book.json')
        self.addCleanup(self.dir.cleanup)

    def test_tracked_book_survives_cache_reset(self):
        first = run([A, B], self.cache)
        self.assertEqual(first, {A['id']: 'sharp-joe', B['id']: 'sharp-joe-reddit'})
        with open(self.book, 'w') as f:
            json.dump({k: [v] for k, v in first.items()}, f)
        os.remove(self.cache)
        early = dict(B, first_pick='2025-01-01')   # B would now win the plain name from scratch
        self.assertEqual(run([A, early])[B['id']], 'sharp-joe')
        self.assertEqual(run([early, A], self.cache, book=self.book), first)

    def test_live_book_covers_accounts_added_after_the_tracked_book(self):
        first = run([A, B], self.cache)
        live = {k: [v] for k, v in first.items()}
        os.remove(self.cache)
        self.assertEqual(run([dict(B, first_pick='2025-01-01'), A], self.cache, lambda: live), first)

    def test_removed_owner_keeps_its_name(self):
        run([A, B], self.cache)
        self.assertEqual(run([B], self.cache), {B['id']: 'sharp-joe-reddit'})

    def test_tracked_book_outranks_a_bad_cache(self):
        with open(self.book, 'w') as f:
            json.dump({A['id']: ['sharp-joe'], B['id']: ['sharp-joe-reddit']}, f)
        os.makedirs(os.path.dirname(self.cache))
        with open(self.cache, 'w') as f:
            json.dump({B['id']: ['sharp-joe'], A['id']: ['sharp-joe-reddit']}, f)
        self.assertEqual(run([A, B], self.cache, book=self.book), {A['id']: 'sharp-joe', B['id']: 'sharp-joe-reddit'})

    def test_rename_keeps_the_old_address_forwarding(self):
        run([A], self.cache)
        slugs, old = cs.assign([dict(A, name='Joe Two')], self.cache, dict, None)
        self.assertEqual((slugs, old), ({A['id']: 'joe-two'}, {'sharp-joe': A['id']}))

    def test_unreadable_live_book_stops_the_build(self):
        def fail(code):
            def get():
                raise urllib.error.HTTPError('u', code, 'x', None, None)
            return get
        self.assertEqual(cs.published_book(fail(404), 1), {})
        with self.assertRaises(RuntimeError):
            cs.published_book(fail(503), 1)

    def test_tracked_file(self):
        book = cs.load(cs.BOOK)
        flat = [s for v in book.values() for s in v]
        self.assertGreater(len(book), 5000)
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(book['9a60f9c6c6'], ['snowspicks'])


if __name__ == '__main__':
    unittest.main()
