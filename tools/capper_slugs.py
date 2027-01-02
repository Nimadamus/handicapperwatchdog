"""Readable profile addresses: /handicappers/<name>/ with a stub at every old /handicappers/<hex>.html.

GitHub Pages has no server redirects, so the stub is a canonical plus an instant refresh, and a script that keeps the query and hash.
assign() is stable: an account keeps the address it was given even if a better record later claims the same name.
Addresses are tracked in tools/capper_slugs.json. Refresh it with: python tools/capper_slugs.py
"""
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = 'https://handicapperwatchdog.com/'
BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'capper_slugs.json')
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


def clean(book):
    return {k: [x for x in v if isinstance(x, str)] for k, v in book.items() if isinstance(v, list) and v} if isinstance(book, dict) else {}


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return {}


def merge(*books):
    """Join address books, most trusted first. A slug belongs to the first book's account; the last book has the newest current address."""
    owner, out = {}, {}
    for book in books:
        for cid, hist in book.items():
            for s in hist:
                owner.setdefault(s, cid)
    for book in books:
        for cid, hist in book.items():
            new = [s for s in hist if owner[s] == cid]
            out[cid] = [s for s in out.get(cid, []) if s not in new] + new
    return {k: v for k, v in out.items() if v}


def published_book(get=None, tries=3):
    """The address book the live site was last deployed with. 404 means none yet; any other failure stops the build,
    because guessing addresses could hand one account's page to another."""
    get = get or (lambda: urllib.request.urlopen(urllib.request.Request(ROOT + 'data/slugs.json', headers={'User-Agent': 'hwd-build'}), timeout=30).read())
    for n in range(tries):
        try:
            return clean(json.loads(get()))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            last = e
        except (OSError, ValueError) as e:
            last = e
        if n + 1 < tries:
            time.sleep(3)
    raise RuntimeError('address cache is missing and the published address book could not be read: %s' % last)


def assign(index, cache_path=None, published=published_book, book=BOOK):
    """Set r['u'] on every named row. Returns ({id: slug}, {old slug: id}) where old slugs are earlier addresses that need a stub.
    The tracked book (tools/capper_slugs.json) outranks the build cache. If the cache is gone, the live site's book fills in newer accounts."""
    past, tracked = load(cache_path) if cache_path else {}, load(book) if book else {}
    if cache_path and not past:
        past = published()
    past = merge(tracked, past)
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


def publish(site, slugs, cache_path):
    """data/slugs.json: the addresses of the accounts on the site, so a lost build cache can be refilled from the live site."""
    book = {k: v for k, v in load(cache_path).items() if k in slugs}
    with open(os.path.join(site, 'data', 'slugs.json'), 'w', encoding='utf-8') as f:
        json.dump(book, f, separators=(',', ':'), sort_keys=True)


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


# Exact profile IDs from the 28 Dec 2026 conflict audit. This scopes alias
# retirement only. The normal quality gate still decides profile eligibility.
AUDITED_IDS = frozenset("""
00488adee6 03dc4c9f6d 0432095da6 0503906b65 055ed312a8 077c516db2
0a56f932ab 0be87cbaa9 0f8fcfcd79 112661d506 120cf753cf 12b6171a98
156767c69d 1bdff1cad9 1c42ca7173 1cdcaf2237 20468aa481 210cc7ab44
214ba0774b 25c07cee32 25e145d622 262603ac3e 29d764c46e 2bde86a384
2cd3a0f03b 305238645b 30a2897299 362590a67c 362614a4ab 3cbfbb0030
3ed3c4f8c3 407d24bcf7 4352197ace 468d483c14 47785347c6 4938b32565
4a7dd86b4c 4e221835ef 4ee89250e7 4fdd1b5f82 50b2be69c5 5430db7633
551cb2eb14 55cf6a8d83 59c6e81726 5df921de0f 61508a81e7 63793c20e5
6419165fec 64a483e5a7 67beeb96bb 6a5521cc22 6f04993b67 6f26d68b29
72c3bd5a21 76c26820ce 790516e139 7c27b2d3c4 866aee123f 87904397e1
894f375619 8a0f5bb1a4 8c9cd90319 8cce303e14 8f12e98e34 93bf69670a
9cab42c73b 9dc6118963 a03a06c169 a36e79c3e6 a5e0eac3c2 a685f3ae28
a9d6109662 ab2f6a8f17 ac2ca12dd5 adc94678b7 b1ce7e6ffe b30e83263a
b5d744fd56 b6599761da b7a8895cef bac0dfaee4 bf3e3dea92 c2424bd224
c2430fefe5 c50587acd9 c578092ccb c65a2dc6cf c7937aaef4 c91f409aff
cc33a0df70 cc48f4ec3a cc918c835d ce44d673eb ce9b0cad80 d095785b12
d4453e4dfe d4698ff8d1 d5e0659a2a d836dfa7e2 da8f57f8b3 dfc692954b
dff3af23a3 e8bf5068d0 ea5d2e9413 f0a82886a9 f2841418a5 f52818c3db
f75f9d342f f8fd456c77 fc4368fe87 fc7df1db0e ff5dc77080
""".split())


def retire_excluded_aliases(site, slugs):
    """Omit generated ID redirects to excluded profiles. Never remove a record.

    GitHub Pages serves 404 for absent files. Re-evaluate on each build so
    an eligible profile gets its ordinary direct canonical stub back.
    """
    folder = os.path.join(site, 'handicappers')
    for cid in AUDITED_IDS:
        alias = os.path.join(folder, cid + '.html')
        if not os.path.isfile(alias):
            continue
        with open(alias, encoding='utf-8') as f:
            stub = f.read()
        if not is_stub(stub):  # unnamed accounts can own real ID pages
            continue
        slug = slugs.get(cid)
        if slug:
            if not re.fullmatch(r'[a-z0-9-]+', slug) or stub != stub_html(slug):
                raise ValueError('Unexpected profile alias for ' + cid)
            with open(os.path.join(folder, slug, 'index.html'), encoding='utf-8') as f:
                target = f.read()
            canonical = ROOT + 'handicappers/' + slug + '/'
            if (is_stub(target) or 'data-cid="%s"' % cid not in target
                    or '<link rel="canonical" href="%s">' % canonical not in target
                    or 'http-equiv="refresh"' in target.lower()):
                raise ValueError('Invalid profile destination for ' + cid)
            if '<meta name="robots" content="noindex,follow">' not in target:
                continue
            # Preserve the documented subscriber bookmark only while identity matches.
            # Keep both endpoints excluded from search. Never redirect a missing identity.
            if cid == '866aee123f' and slug == 'fourthandlucky':
                with open(alias, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(stub.replace('<title>Moved</title>', '<meta name="robots" content="noindex,follow"><title>Moved</title>'))
                continue
        os.remove(alias)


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


if __name__ == '__main__':  # add the live site's new accounts to the tracked book; an address already in it never changes owner
    req = urllib.request.Request(ROOT + 'data/index.json', headers={'User-Agent': 'hwd-build'})
    rows = json.loads(urllib.request.urlopen(req, timeout=60).read())['cappers']
    full = merge(load(BOOK), published_book())
    tmp = BOOK + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(full, f)
    slugs, old = assign(rows, book=tmp)
    os.remove(tmp)
    for cid, slug in slugs.items():
        full[cid] = [s for s in full.get(cid, []) if s != slug] + [slug]
    with open(BOOK, 'w', encoding='utf-8', newline='\n') as f:
        f.write('{\n%s\n}\n' % ',\n'.join('%s: %s' % (json.dumps(k), json.dumps(v)) for k, v in sorted(full.items())))
    print('%d accounts tracked' % len(full))
