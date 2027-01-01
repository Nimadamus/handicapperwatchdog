"""Whole site SEO & indexing safeguard check for a built folder.
  python tools/seo_site_check.py <site> [--before <older build>]

Fails on:
- A noindex, stub/refresh, duplicate, non-canonical or missing URL in sitemap.xml
- An indexable HTML page omitted from sitemap.xml
- Accidental noindex on any core indexable page
- Blanket disallow or missing Sitemap directive in robots.txt
- Broken internal links, anchors or assets
- Noindex profile link bleed from hub pages (index, cappers, sports/*, research/today)
- Orphan indexable pages (0 inbound links from indexable pages)
- Invalid JSON-LD, missing BreadcrumbList on non-home pages, incomplete Article/Dataset/ProfilePage schema
- Canonical mismatch, multiple canonicals, bad H1 count, missing/extreme meta description, or duplicate title
- Review verification box / related section / head-to-head / buyer guide / study card regressions
- With --before: an address that existed before and is gone
"""
import collections
import json
import os
import re
import struct
import sys
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

ROOT = 'https://handicapperwatchdog.com/'
HOST = 'handicapperwatchdog.com'
# Written only when the build has the full grading archive, which a local preview does not. Listed in the output, never hidden.
FULL_DATA_ONLY = {'research/odds-and-profit.html'}
# Ids that research_tools.js adds in the browser.
STUDIES = {'learn/are-sports-handicappers-legit.html': 'study-legit', 'research/do-hot-handicappers-stay-hot.html': 'study-hot-hand',
           'research/state-of-records.html': 'study-state-of-records'}
VERSUS_PAGES = 16
BUYER_GUIDES = ('learn/free-sports-picks-vs-paid-picks.html', 'learn/sports-handicapper-guarantees-explained.html', 'learn/how-to-verify-a-handicapper-record.html')
SCRIPT_ANCHORS = {('research/tools.html', 'fees')}
CORE_INDEXABLE = (
    'index.html', 'cappers.html', 'the-board.html', 'betting-board.html', 'how-we-grade.html',
    'pricing.html', 'about.html', 'reviews/index.html', 'learn/index.html', 'research/index.html',
    'sports/index.html', 'sportsbooks/index.html', 'news/index.html', 'handicappers/index.html',
)
ISO_DT = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$')


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base = None
        self.ids, self.links, self.assets, self.ld, self.canon = set(), [], [], [], []
        self.noindex, self.h1, self.title, self.desc, self._in, self.refresh = False, 0, '', None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'):
            self.ids.add(a['id'])
        if tag == 'a' and a.get('name'):
            self.ids.add(a['name'])
        if tag == 'base':
            self.base = a.get('href')
        elif tag in ('a', 'area') and a.get('href') is not None:
            self.links.append(a['href'])
        elif tag == 'link' and a.get('rel') == 'canonical':
            self.canon.append(a.get('href'))
        elif tag == 'link' and a.get('href') and a.get('rel') not in ('preconnect', 'dns-prefetch'):
            self.assets.append(a['href'])
        elif tag in ('script', 'img', 'source', 'iframe') and a.get('src'):
            self.assets.append(a['src'])
        elif tag == 'meta' and (a.get('name') or '').lower() == 'robots' and 'noindex' in (a.get('content') or '').lower():
            self.noindex = True
        elif tag == 'meta' and (a.get('name') or '').lower() == 'description' and self.desc is None:
            self.desc = a.get('content') or ''
        elif tag == 'meta' and a.get('property') == 'og:image':
            self.assets.append(a.get('content') or '')
        elif tag == 'meta' and (a.get('http-equiv') or '').lower() == 'refresh':
            self.refresh = True
        elif tag == 'h1':
            self.h1 += 1
        if tag == 'script' and a.get('type') == 'application/ld+json':
            self._in = 'ld'
            self.ld.append('')
        elif tag == 'title' and not self.title:
            self._in = 'title'

    def handle_endtag(self, tag):
        if tag in ('script', 'title'):
            self._in = None

    def handle_data(self, d):
        if self._in == 'ld':
            self.ld[-1] += d
        elif self._in == 'title':
            self.title += d


def files_of(site):
    return {os.path.relpath(os.path.join(d, f), site).replace(os.sep, '/') for d, _x, fs in os.walk(site) for f in fs}


def address(rel):
    return ROOT + (rel[:-10] if rel.endswith('index.html') else rel)


def resolve(url, files):
    """The file an address is served from on GitHub Pages, or None."""
    p = unquote(urlsplit(url).path).lstrip('/')
    if p in files:
        return p
    for c in ((p.rstrip('/') + '/index.html').lstrip('/'), p + '.html'):
        if c in files:
            return c
    return None


def _is_crawl_hub(rel):
    return rel in ('index.html', 'cappers.html', 'research/today.html') or rel.startswith('sports/')


def check(site, before=None):
    files = files_of(site)
    pages, bad = {}, collections.defaultdict(list)
    for rel in sorted(f for f in files if f.endswith('.html')):
        pages[rel] = p = Page()
        with open(os.path.join(site, rel), encoding='utf-8') as f:
            p.feed(f.read())

    # 1. robots.txt guard
    robots_path = os.path.join(site, 'robots.txt')
    if not os.path.isfile(robots_path):
        bad['robots.txt'].append('missing robots.txt')
    else:
        with open(robots_path, encoding='utf-8') as rf:
            rtxt = rf.read()
        if re.search(r'(?m)^\s*Disallow:\s*/\s*$', rtxt):
            bad['robots.txt'].append('blanket Disallow: / found')
        if 'Sitemap: ' + ROOT + 'sitemap.xml' not in rtxt:
            bad['robots.txt'].append('missing Sitemap reference')

    # 2. Core indexable pages must exist and must never be accidentally noindexed
    for core in CORE_INDEXABLE:
        if core not in pages:
            bad['core page missing'].append(core)
        elif pages[core].noindex or pages[core].refresh:
            bad['accidental noindex on core page'].append(core)

    n_links = n_ld = 0
    notes = []
    inbound = collections.defaultdict(set)
    for rel, p in pages.items():
        here = urljoin(address(rel), p.base) if p.base else address(rel)
        indexable_src = not p.noindex and not p.refresh
        for href, asset in [(h, False) for h in p.links] + [(h, True) for h in p.assets]:
            u = urlsplit(urljoin(here, href.strip()))
            if u.scheme not in ('http', 'https') or u.netloc != HOST:
                continue
            n_links += 1
            to = resolve(u.geturl(), files)
            if to is None and u.path.lstrip('/') in FULL_DATA_ONLY:
                notes.append('%s -> %s' % (rel, href))
            elif to is None:
                bad['broken link'].append('%s -> %s' % (rel, href))
            else:
                if not asset and indexable_src and to in pages and to != rel:
                    inbound[to].add(rel)
                if not asset and _is_crawl_hub(rel) and to in pages and to.startswith('handicappers/') and to != 'handicappers/index.html' and pages[to].noindex:
                    bad['noindex profile link bleed'].append('%s -> %s' % (rel, to))
                if not asset and u.fragment and to in pages and '=' not in u.fragment and unquote(u.fragment) not in pages[to].ids and (to, u.fragment) not in SCRIPT_ANCHORS:
                    bad['anchor not in the HTML'].append('%s -> %s' % (rel, href))
            if u.path == '/reviews/index.html':
                bad['old reviews address'].append(rel)

        ld_types = set()
        for raw in p.ld:
            n_ld += 1
            try:
                doc = json.loads(raw)
            except ValueError as e:
                bad['invalid JSON-LD'].append('%s: %s' % (rel, e))
                continue
            for node in doc.get('@graph', [doc]) if isinstance(doc, dict) else doc:
                if not isinstance(node, dict):
                    continue
                t = node.get('@type')
                if isinstance(t, list):
                    ld_types.update(t)
                elif t:
                    ld_types.add(t)
                if not t or 'schema.org' not in str(doc.get('@context') if isinstance(doc, dict) else ''):
                    bad['invalid JSON-LD'].append('%s: no type or context' % rel)
                if t == 'Article':
                    lack = [k for k in ('headline', 'author', 'publisher', 'image', 'datePublished', 'dateModified') if not node.get(k)]
                    if lack:
                        bad['invalid JSON-LD'].append('%s: Article without %s' % (rel, ', '.join(lack)))
                if t == 'Dataset':
                    lack = [k for k in ('name', 'description', 'license', 'creator') if not node.get(k)]
                    if lack:
                        bad['invalid JSON-LD'].append('%s: Dataset without %s' % (rel, ', '.join(lack)))
                if t == 'ProfilePage':
                    for dk in ('dateModified', 'dateCreated'):
                        val = node.get(dk)
                        if val and not ISO_DT.match(str(val)):
                            bad['invalid JSON-LD'].append('%s: ProfilePage %s not ISO datetime (%s)' % (rel, dk, val))

        if len(p.canon) > 1:
            bad['canonical'].append('%s has %d' % (rel, len(p.canon)))
        if not p.noindex and not p.refresh:
            if p.canon != [address(rel)]:
                bad['canonical'].append('%s -> %s' % (rel, p.canon))
            if p.h1 != 1:
                bad['h1 count'].append('%s has %d' % (rel, p.h1))
            if not p.desc or not (50 <= len(p.desc.strip()) <= 165):
                bad['meta description'].append('%s (len=%d)' % (rel, len((p.desc or '').strip())))
            if rel != 'index.html' and 'BreadcrumbList' not in ld_types:
                bad['missing BreadcrumbList'].append(rel)
        if (rel == 'index.html' or rel.split('/')[0] in ('reviews', 'learn', 'research', 'sports', 'sportsbooks', 'news', 'handicappers')) and not p.noindex and not p.refresh and not p.ld:
            bad['no JSON-LD'].append(rel)

    # 3. Orphan check across indexable pages
    for rel, p in pages.items():
        if rel == 'index.html' or p.noindex or p.refresh:
            continue
        if not inbound.get(rel):
            bad['orphan indexable page'].append(rel)

    # 4. Sitemap check
    with open(os.path.join(site, 'sitemap.xml'), encoding='utf-8') as f:
        xml = f.read()
    locs = [unescape(x) for x in re.findall(r'<loc>(.*?)</loc>', xml)]
    mods = re.findall(r'<lastmod>(.*?)</lastmod>', xml)
    for loc in locs:
        to = resolve(loc, files)
        if to is None:
            bad['sitemap URL without a page'].append(loc)
        elif pages[to].noindex or pages[to].refresh:
            bad['noindex URL in sitemap'].append(loc)
        elif pages[to].canon != [loc]:
            bad['sitemap URL is not the canonical'].append(loc)
    if len(set(locs)) != len(locs):
        bad['sitemap duplicates'].append(str(len(locs) - len(set(locs))))
    left = [r for r, p in pages.items() if not p.noindex and not p.refresh and address(r) not in set(locs)]
    if left:
        bad['indexable page missing from sitemap'].extend(left)

    seen = collections.defaultdict(list)
    for rel, p in pages.items():
        if not p.noindex and not p.refresh:
            seen[p.title.strip()].append(rel)
    bad['duplicate title'] += ['%s: %s' % (t, ', '.join(r)) for t, r in seen.items() if len(r) > 1]

    reviews = 0
    for rel in pages:
        if not rel.startswith('reviews/') or rel in ('reviews/index.html', 'reviews/compare-paid-pick-services.html', 'reviews/how-we-rate.html',
                                                        'reviews/submit/index.html', 'reviews/request/index.html') or '-vs-' in rel:  # the last two are noindex forms
            continue
        reviews += 1
        with open(os.path.join(site, rel), encoding='utf-8') as f:
            html = f.read()
        box = re.search(r'<section class="vbox".*?</section>', html, re.S)
        if not box or '../how-we-grade.html"' not in box.group(0) or '../about.html#standards"' not in box.group(0):
            bad['review without verification box'].append(rel)
        sec = re.search(r'<section class="edsec relsec" id="related">.*?</section>', html, re.S)
        got = sec.group(0) if sec else ''
        peers = len(set(re.findall(r'<a class="rel" href="([a-z0-9-]+\.html)"', got)))
        guides = len(set(re.findall(r'<a class="rel" href="\.\./(?:learn|research)/([^"]+)"', got)))
        if not 4 <= peers <= 6 or not 2 <= guides <= 3:
            bad['review related section'].append('%s has %d reviews and %d guides' % (rel, peers, guides))
    versus = [r for r in pages if r.startswith('reviews/') and '-vs-' in r]
    if len(versus) != VERSUS_PAGES:
        bad['head to head pages'].append('%d, expected %d' % (len(versus), VERSUS_PAGES))
    for rel in versus:
        p, name = pages[rel], rel.split('/')[1]
        pair = [x + '.html' for x in name[:-5].split('-vs-')]
        types = {n.get('@type') for raw in p.ld for n in json.loads(raw).get('@graph', [])}
        linked_from = ['reviews/index.html', 'reviews/compare-paid-pick-services.html'] + ['reviews/' + x for x in pair]
        with open(os.path.join(site, rel), encoding='utf-8') as f:
            table = '<table class="vs">' in f.read()
        for ok, what in ((len(p.title) <= 62, 'title over 62'), (table, 'no table'), (set(pair) <= set(p.links), 'review not linked'),
                         ({'Article', 'FAQPage', 'BreadcrumbList'} <= types, 'schema missing'), (address(rel) in set(locs), 'not in the sitemap')):
            if not ok:
                bad['head to head pages'].append('%s: %s' % (rel, what))
        for r in linked_from:
            if r not in pages or name not in pages[r].links:
                bad['head to head pages'].append('%s is not linked from %s' % (rel, r))
    linked = {}
    for rel in BUYER_GUIDES:
        if rel not in pages:
            bad['buyer guide'].append('%s is missing' % rel)
            continue
        p = pages[rel]
        types = {n.get('@type') for raw in p.ld for n in json.loads(raw).get('@graph', [])}
        out = {resolve(urljoin(address(rel), h), files) for h in p.links}
        into = {r for r, q in pages.items() if any(resolve(urljoin(address(r), h), files) == rel for h in q.links if rel.split('/')[1] in h)}
        linked[rel] = [sum(r.startswith(f) and r != f + 'index.html' for r in into) for f in ('reviews/', 'research/', 'learn/')]
        for ok, what in (({'Article', 'FAQPage', 'BreadcrumbList'} <= types, 'schema missing'), (address(rel) in set(locs), 'not in the sitemap'),
                         ('learn/index.html' in into, 'not on the guides page'), (min(linked[rel]) > 0, 'not linked from reviews, research and guides: %s' % linked[rel]),
                         (any(str(x).startswith('reviews/') for x in out) and any(str(x).startswith('research/') for x in out), 'does not link to reviews and research')):
            if not ok:
                bad['buyer guide'].append('%s: %s' % (rel, what))
    for rel, card in STUDIES.items():
        if rel not in pages:
            bad['study card'].append('%s is missing' % rel)
            continue
        png, url = os.path.join(site, 'og', card + '.png'), '%sog/%s.png' % (ROOT, card)
        with open(os.path.join(site, rel), encoding='utf-8') as f:
            html = f.read()
        head = b''
        if os.path.isfile(png):
            with open(png, 'rb') as f:
                head = f.read(24)
        if head[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack('>II', head[16:24]) != (1200, 630):
            bad['study card'].append('%s is not a 1200x630 PNG' % card)
        if any(re.findall(r'<meta (?:property|name)="%s" content="([^"]*)"' % k, html) != [url] for k in ('og:image', 'twitter:image')):
            bad['study card'].append('%s does not use its card' % rel)
        if html.count('class="citebox"') != 1 or 'https://x.com/intent/post?' not in html:
            bad['study card'].append('%s has no cite box' % rel)
    if before:
        bad['address removed'] += sorted(f for f in files_of(before) - files if not f.startswith('data/'))
    kind = collections.Counter(loc[len(ROOT):].split('/')[0] if '/' in loc[len(ROOT):] else 'root' for loc in locs)
    print('pages %d (noindex %d), reviews %d, internal links and assets %d, JSON-LD blocks %d' % (
        len(pages), sum(p.noindex for p in pages.values()), reviews, n_links, n_ld))
    print('head to head pages %d, study cards %d' % (len(versus), len(STUDIES)))
    print('buyer guides, linked from [reviews, research, guides]: %s' % {k.split('/')[1][:-5]: v for k, v in linked.items()})
    print('sitemap %d URLs %s, lastmod on %d, newest %s, distinct dates %d' % (len(locs), dict(kind), len(mods), max(mods or ['none']), len(set(mods))))
    print('indexable but not in the sitemap: %s' % (left or 'none'))
    if notes:
        print('NOTE page only a full data build writes, check it live: %d links  e.g. %s' % (len(notes), notes[:2]))
    fails = {k: v for k, v in bad.items() if v}
    for k, v in fails.items():
        print('FAIL %s: %d  e.g. %s' % (k, len(v), v[:4]))
    print('RESULT: %s' % ('FAIL' if fails else 'PASS'))
    return not fails


if __name__ == '__main__':
    old = sys.argv[sys.argv.index('--before') + 1] if '--before' in sys.argv else None
    sys.exit(0 if check(os.path.abspath(sys.argv[1]), old) else 1)
