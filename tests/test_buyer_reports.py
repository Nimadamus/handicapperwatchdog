"""Buyer Reports pages: the feed is untrusted, private fields never reach a page, and nothing changes while the switch is off."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import buyer_reports as br

SLUGS = {'alpha', 'beta'}
GOOD = {'id': 'abcd1234', 'service': 'alpha', 'label': 'firsthand', 'name': 'Sam', 'month': '2026-11', 'purchase': 'canceled', 'price': '$99', 'plan': 'VIP', 'connection': 'none',
        'ratings': {'record': 'poor', 'pricing': 'mixed', 'cancel': 'good', 'support': 'na', 'overall': 'mixed'}, 'notes': {'cancel': 'Two clicks.'},
        'story': 'I paid for one month and got four picks a day.', 'published': '2026-12-01', 'disputed': False, 'reply': None, 'corrections': []}
PRIVATE = {'contact': 'buyer-secret@example.com', 'proof': 'PROOFBYTES', 'thread': [{'text': 'PRIVATETHREAD'}], 'log': ['AUDITLOG'], 'key': 'SECRETKEY', 'ip': 'IPHASH', 'state': 'pending'}
REVIEW = ('<html><head></head><body><nav><a href="#conflicts">Conflicts</a></nav><section class="panel edcard" id="customers">'
          '<span class="evt cust">Customer report</span><span class="evt seller">Seller curated</span><span class="evt alleg">Forum allegation</span></section>'
          '<section class="panel edcard essay" id="conflicts">x</section></body></html>')


def row(**over):
    r = copy.deepcopy(GOOD)
    r.update(over)
    return r


def document(depth, active, title, desc, canonical, body, robots='index,follow'):
    return ('<html><head><title>%s</title><meta name="robots" content="%s"><script async src="https://www.googletagmanager.com/gtag/js?id=G"></script>\n<script>window.dataLayer=[];gtag("x")</script>\n'
            '<script src="../../track.js?v=1" defer></script></head><body>%s</body></html>') % (title, robots, body)


class Feed(unittest.TestCase):
    def feed(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'feed.json'
            p.write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')
            return br.load(SLUGS, str(p))

    def test_private_fields_are_never_copied(self):
        got = self.feed({'reports': [row(**PRIVATE)]})
        self.assertEqual(set(got['alpha'][0]), set(GOOD))
        page = br.section('alpha', 'Alpha', got['alpha'])
        for word in ('buyer-secret', 'PROOFBYTES', 'PRIVATETHREAD', 'AUDITLOG', 'SECRETKEY', 'IPHASH'):
            self.assertNotIn(word, json.dumps(got) + page)

    def test_bad_rows_are_dropped_and_good_ones_stay(self):
        bad = [row(label='verified'), row(label=None), row(service='unknown'), row(purchase='x'), row(connection='x'), row(month='2026-13'), row(id='../x'), row(id='a"b<c'), row(published='soon'),
               row(disputed='no'), row(ratings={'record': 'five stars'}), row(name=''), row(story=''), row(story='x' * 2201), row(name=5), row(reply={'text': 'hi'}), row(corrections=[{'text': 'x'}]), None, 'x', {}]
        got = self.feed({'reports': bad + [row()]})
        self.assertEqual([r['id'] for r in got['alpha']], ['abcd1234'])

    def test_unreadable_feed_shows_nothing(self):
        for data in ('', 'not json', '[]', '{"reports": {}}', '{"error": "off"}'):
            self.assertEqual(self.feed(data), {})
        self.assertEqual(br.load(SLUGS, 'C:/no/such/file.json'), {})
        self.assertEqual(br.load(SLUGS, ''), {})
        with mock.patch('urllib.request.urlopen', side_effect=OSError):
            self.assertEqual(br.load(SLUGS, 'https://api.example.com/feed'), {})

    def test_every_word_is_escaped(self):
        x = '<img src=x onerror=alert(1)>"\''
        html = br.card(br.clean(row(name=x, plan=x, price=x, story=x + '\n\n' + x, notes={'cancel': x}, reply={'text': x, 'date': '2026-12-02'}, corrections=[{'text': x, 'date': '2026-12-03'}]), SLUGS))
        self.assertNotIn('<img', html)
        self.assertEqual(html.count('&lt;img src=x onerror=alert(1)&gt;&quot;&#x27;'), 8)


class Pages(unittest.TestCase):
    def test_labels_say_what_was_checked(self):
        self.assertEqual(len(br.EVIDENCE), 7)
        self.assertEqual(len({name for _, _, name, _ in br.EVIDENCE}), 7)
        first, seen, claim = (br.card(br.clean(row(label=k), SLUGS)) for k in ('firsthand', 'evidence', 'allegation'))
        self.assertIn('First-hand report, unverified', first)
        self.assertNotIn('proof of purchase', first)
        self.assertIn('It verifies the purchase only', seen)
        self.assertIn('Unresolved allegation', claim)
        self.assertIn('Owner, employee or contractor', br.card(br.clean(row(connection='staff'), SLUGS)))
        self.assertIn('Seller&#x27;s reply', br.card(br.clean(row(reply={'text': 'Our side.', 'date': '2026-12-02'}), SLUGS)))

    def test_no_stars_schema_or_average(self):
        html = br.section('alpha', 'Alpha', [br.clean(row(), SLUGS)]) + br.submit_page([('alpha', 'Alpha')]) + br.request_page()
        for word in ('ld+json', 'aggregateRating', 'ratingValue', 'itemprop', '★', 'out of 5'):
            self.assertNotIn(word, html)

    def test_section_goes_in_once_and_outside_reports_are_relabeled(self):
        page = br.add_to_review(REVIEW, 'alpha', 'Alpha', [])
        self.assertEqual(page.count('id="buyer-reports"'), 1)
        self.assertIn('No approved buyer reports for Alpha yet', page)
        self.assertIn('submit/#service=alpha', page)
        for word in ('>Customer report<', '>Seller curated<', '>Forum allegation<'):
            self.assertNotIn(word, page)
        for broken in (page, REVIEW.replace('id="conflicts"', 'id="other"')):
            with self.assertRaises(ValueError):
                br.add_to_review(broken, 'alpha', 'Alpha', [])

    def test_proof_warning_and_retention_match_the_server(self):
        page = br.submit_page([('alpha', 'Alpha')])
        for word in ('card numbers', 'passwords', 'paid picks', 'never published and never shown to the seller', 'after 14 days at the latest'):
            self.assertIn(word, page)
        js = (Path(br.HERE) / 'backend' / 'reports.mjs').read_text(encoding='utf-8')
        kept = js[js.index('RETENTION'):][:400]
        for key, days in (('undecided', 90), ('rejected', 30), ('proof', 14), ('contactAfterDecision', 30), ('request', 180), ('audit', 730)):
            self.assertRegex(kept, r'%s:\s*%d\b' % (key, days))


class Apply(unittest.TestCase):
    def site(self, d):
        (Path(d) / 'reviews').mkdir()
        for s in ('alpha', 'beta'):
            (Path(d) / 'reviews' / (s + '.html')).write_text(REVIEW, encoding='utf-8')
        (Path(d) / 'sitemap.xml').write_text('<urlset></urlset>', encoding='utf-8')
        (Path(d) / 'privacy.html').write_text('<head></head><p>First.</p>' + br.PRIVACY_MARK + ' 28 Oct.</p>', encoding='utf-8')
        return {str(p.relative_to(d)): p.read_bytes() for p in Path(d).rglob('*') if p.is_file()}

    def test_switch_off_changes_nothing(self):
        for value in (None, '', '0', 'true', 'on'):
            with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ):
                os.environ.pop('HWD_BUYER_REPORTS', None)
                if value is not None:
                    os.environ['HWD_BUYER_REPORTS'] = value
                before = self.site(d)
                self.assertEqual(br.apply(d, document, {'alpha': 'Alpha', 'beta': 'Beta'}), 0)
                self.assertEqual({str(p.relative_to(d)): p.read_bytes() for p in Path(d).rglob('*') if p.is_file()}, before)

    def test_preserve_sportsbook_search(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, HWD_BUYER_REPORTS='1'), mock.patch.object(br, 'load', return_value={}):
            self.site(d)
            path = Path(d) / 'data' / 'services.json'
            path.parent.mkdir()
            book = {'name': 'Book', 'page': 'sportsbooks/book/', 'kind': 'Sportsbook review'}
            path.write_text(json.dumps([{'name': 'Alpha', 'page': 'reviews/alpha.html'}, book]))
            br.apply(d, document, {'alpha': 'Alpha'})
            self.assertEqual(json.loads(path.read_text()), {'services': [['alpha', 'Alpha']], 'sportsbooks': [book]})

    def test_switch_on(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as f:
            before = self.site(d)
            feed = Path(f) / 'feed.json'
            feed.write_text(json.dumps({'reports': [row(**PRIVATE)]}), encoding='utf-8')
            with mock.patch.dict(os.environ, HWD_BUYER_REPORTS='1', HWD_BUYER_REPORTS_FEED=str(feed)):
                self.assertEqual(br.apply(d, document, {'alpha': 'Alpha', 'beta': 'Beta', 'gone': 'Not built'}), 1)
            self.assertEqual((Path(d) / 'sitemap.xml').read_bytes(), before['sitemap.xml'])
            for name in ('submit', 'request'):
                page = (Path(d) / 'reviews' / name / 'index.html').read_text(encoding='utf-8')
                self.assertIn('content="noindex,follow"', page)
                self.assertNotRegex(page, r'googletagmanager|gtag\(|track\.js')
            privacy, form = [(Path(d) / p).read_text(encoding='utf-8') for p in ('privacy.html', 'reviews/submit/index.html')]
            for page in (privacy, form):
                self.assertEqual(page.count(br.KEEP), 1)   # the very same table on both pages
            self.assertIn('reports.css', privacy)
            self.assertEqual(json.loads((Path(d) / 'data' / 'services.json').read_text(encoding='utf-8')), {'services': [['alpha', 'Alpha'], ['beta', 'Beta']]})
            self.assertIn('report-abcd1234', (Path(d) / 'reviews' / 'alpha.html').read_text(encoding='utf-8'))
            self.assertNotIn('report-abcd1234', (Path(d) / 'reviews' / 'beta.html').read_text(encoding='utf-8'))
            everything = b''.join(p.read_bytes() for p in Path(d).rglob('*') if p.is_file())
            for word in (b'buyer-secret', b'PROOFBYTES', b'PRIVATETHREAD', b'AUDITLOG', b'SECRETKEY', b'IPHASH'):
                self.assertNotIn(word, everything)


if __name__ == '__main__':
    unittest.main()
