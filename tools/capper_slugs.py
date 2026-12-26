"""Readable profile addresses: /handicappers/<name>/ with a stub at every old /handicappers/<hex>.html.

GitHub Pages has no server redirects, so the stub is a canonical plus an instant refresh, and a script that keeps the query and hash.
assign() is stable: an account keeps the address it was given (.cache/slugs.json) even if a better record later claims the same name.
"""
import json
import os
import re
import unicodedata

ROOT = 'https://handicapperwatchdog.com/'
STUB = '<meta name="hwd-stub"'
RESERVED = {'index', 'reviews', 'learn', 'research', 'sports', 'sportsbooks', 'handicappers', 'pricing', 'cappers', 'about', 'privacy',
            'terms', 'account', 'the-board', 'top-picks', 'how-we-grade', 'data', 'embed', 'og', 'api', 'admin', 'login'}
HEX = re.compile(r'[0-9a-f]{10}')
LINK = re.compile(r'handicappers/([0-9a-f]{10})\.html')


def slugify(name):
    s = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode().lower().strip()
    s = re.sub(r'^(?:u/|@)+', '', s)
    s = re.sub(r"['`]", '', s)
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:60].strip('-')


def assign(index, cache_path=None):
    """Set r['u'] on every named row. Returns ({id: slug}, {old slug: id}) where old slugs are earlier addresses that need a stub."""
    past = {}
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, encoding='utf-8') as f:
                past = {k: [x for x in v if isinstance(x, str)] for k, v in json.load(f).items() if isinstance(v, list)}
        except (OSError, ValueError, AttributeError):
            past = {}
    live = {r['id'] for r in index}
    owner = {}  # every slug ever used stays with its account, so an old link never lands on somebody else
    for cid, hist in past.items():
        for s in hist:
            owner.setdefault(s, cid)
    out = {}
    rows = sorted(index, key=lambda r: (r.get('first_pick') or '9999', r['id']))
    for r in rows:
        name = r.get('name')
        base = slugify(name) if name and not str(name).startswith('#') else ''
        r.pop('u', None)
        if not base:
            continue
        plat = slugify(r.get('src'))
        taken = lambda s: owner.get(s, r['id']) != r['id']
        bad = base in RESERVED or HEX.fullmatch(base)
        options = ([] if bad else [base]) + (['%s-%s' % (base, plat)] if plat else []) + ['%s-%s' % (base, r['id'][:4]), '%s-%s' % (base, r['id'])]
        hist = past.get(r['id'], [])
        keep = hist[-1] if hist and hist[-1] in options else None  # same name, same address
        slug = keep or next(s for s in options if not taken(s))
        owner[slug] = r['id']
        past[r['id']] = [s for s in hist if s != slug] + [slug]
        out[r['id']] = r['u'] = slug
    if cache_path:
        os.makedirs(os.path.dirname(cache_path) or '.', exist_ok=True)
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(past, f, separators=(',', ':'), sort_keys=True)
    old = {s: cid for cid, hist in past.items() if cid in live and cid in out for s in hist[:-1]}
    return out, old


def path_of(r):
    return 'handicappers/%s/' % r['u'] if r.get('u') else 'handicappers/%s.html' % r['id']


def file_of(r):
    return path_of(r) + 'index.html' if r.get('u') else path_of(r)


def stub_html(slug):
    url = '%shandicappers/%s/' % (ROOT, slug)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">\n<meta name="hwd-stub" content="moved"><title>Moved</title>'
            '<link rel="canonical" href="%s"><meta http-equiv="refresh" content="0;url=/handicappers/%s/">'
            '<script>location.replace("/handicappers/%s/"+location.search+location.hash)</script></head>'
            '<body><a href="/handicappers/%s/">This record moved here</a></body></html>\n') % (url, slug, slug, slug)


def write_stubs(site, slugs, old):
    folder, n = os.path.join(site, 'handicappers'), 0
    for cid, slug in slugs.items():
        with open(os.path.join(folder, cid + '.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(stub_html(slug))
        n += 1
    for was, cid in old.items():
        os.makedirs(os.path.join(folder, was), exist_ok=True)
        with open(os.path.join(folder, was, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(stub_html(slugs[cid]))
        n += 1
    return n


def page_files(site):
    """{account id: page file relative to the site}: readable pages first, hex pages for accounts without a readable name."""
    out = {}
    folder = os.path.join(site, 'handicappers')
    for name in sorted(os.listdir(folder)):
        rel = 'handicappers/' + name + ('' if name.endswith('.html') else '/index.html')
        if name == 'index.html' or not os.path.isfile(os.path.join(site, rel)):
            continue
        with open(os.path.join(site, rel), encoding='utf-8') as f:
            html = f.read()
        cid = None if is_stub(html) else re.search(r'data-cid="([0-9a-f]{10})"', html)
        if cid:
            out[cid.group(1)] = rel
    return out


def is_stub(html):
    return STUB in html[:4000]   # the security meta tag can sit in front of it


def link_pages(site, slugs):
    """Point every link, canonical and JSON-LD address in the built HTML straight at the readable page."""
    done = 0
    swap = lambda m: 'handicappers/%s/' % slugs[m.group(1)] if m.group(1) in slugs else m.group(0)
    for folder, _dirs, names in os.walk(site):
        for name in names:
            if not name.endswith('.html'):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding='utf-8', newline='') as f:
                html = f.read()
            if 'handicappers/' not in html or is_stub(html):
                continue
            new = LINK.sub(swap, html)
            if new != html:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)
                done += 1
    return done
