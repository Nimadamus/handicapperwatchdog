"""Inbound internal link counts per page for a built site dir (static HTML only).  python tools/seo_linkcount.py <site> [--json out]"""
import json, os, re, statistics, sys
from urllib.parse import urljoin, urlparse

site = os.path.abspath(sys.argv[1])
ROOT = 'https://handicapperwatchdog.com/'
pages = {}
for d, _, fs in os.walk(site):
    for f in fs:
        if f.endswith('.html'):
            rel = os.path.relpath(os.path.join(d, f), site).replace(os.sep, '/')
            pages[rel] = open(os.path.join(d, f), encoding='utf-8', errors='replace').read()


def norm(u):
    p = urlparse(u)
    if p.netloc and p.netloc != 'handicapperwatchdog.com':
        return None
    path = p.path.lstrip('/')
    if path == '' or path.endswith('/'):
        path += 'index.html'
    return path


inb = {k: set() for k in pages}
for rel, h in pages.items():
    m = re.search(r'<base href="([^"]+)"', h)
    base = urljoin(ROOT + rel, m.group(1)) if m else ROOT + rel
    body = re.sub(r'<script.*?</script>', '', h, flags=re.S)
    for href in re.findall(r'<a\s[^>]*href="([^"#]+)', body):
        if href.startswith(('mailto:', 'tel:', 'javascript:')):
            continue
        t = norm(urljoin(base, href))
        if t in inb and t != rel:
            inb[t].add(rel)


def kind(k):
    if 'name="hwd-stub"' in pages[k][:4000]:
        return 'moved_stub'
    if k.startswith('handicappers/') and k != 'handicappers/index.html':
        return 'profile_indexable' if 'noindex' not in pages[k] else 'profile_noindex'
    for p in ('reviews/', 'research/', 'sports/', 'learn/', 'sportsbooks/'):
        if k.startswith(p):
            return p[:-1]
    return 'other'


out = {}
for k in ('profile_indexable', 'profile_noindex', 'reviews', 'research', 'sports', 'learn', 'sportsbooks', 'other'):
    ks = [p for p in pages if kind(p) == k or (k == 'reviews' and p.startswith('reviews/'))]
    ks = [p for p in ks if kind(p) == k] if k != 'reviews' else [p for p in pages if p.startswith('reviews/')]
    c = [len(inb[p]) for p in ks]
    if c:
        out[k] = {'zero_or_one': sum(1 for x in c if x <= 1), 'pages': len(c), 'median': statistics.median(c), 'min': min(c), 'max': max(c), 'zero': sum(1 for x in c if x == 0)}
out['_inbound'] = {k: len(v) for k, v in inb.items()}
for k, v in out.items():
    if k != '_inbound':
        print(k, v)
if '--json' in sys.argv:
    json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'))
