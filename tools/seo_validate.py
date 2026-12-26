"""Validate preview profile pages + measure text uniqueness.  python tools/seo_validate.py <site_off> <site_on> [--out file]
Indexable set = profile pages without a noindex robots tag in the ON build (same ids compared in the OFF build)."""
import collections, hashlib, itertools, json, os, re, statistics, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capper_slugs

off, on = sys.argv[1], sys.argv[2]
ROOT = 'https://handicapperwatchdog.com/'


def read(p):
    return open(p, encoding='utf-8').read()


def main_text(h):
    m = re.search(r'<main.*?<footer', h, flags=re.S)
    t = m.group(0) if m else h
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    t = re.sub(r'&[a-z]+;|&#\d+;', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


def sentences(t):
    return [s.strip() for s in re.split(r'(?<=[.?!])\s+', t) if len(s.split()) >= 4]


def mask(s):
    return re.sub(r'\d[\d,.]*', '#', s)


def shingles(t, k=5):
    w = re.findall(r'[a-z0-9#]+', mask(t).lower())
    return {hash(tuple(w[i:i + k])) for i in range(len(w) - k + 1)}


PAGES = {site: capper_slugs.page_files(site) for site in (off, on)}
ids = sorted(cid for cid, rel in PAGES[on].items() if 'noindex' not in read(on + '/' + rel))
fails = collections.defaultdict(list)
titles = collections.Counter()
res = {}
for cid in ids:
    h = read(on + '/' + PAGES[on][cid])
    t = re.search(r'<title>(.*?)</title>', h, re.S)
    d = re.search(r'<meta name="description" content="([^"]*)"', h)
    h1 = re.findall(r'<h1[ >].*?</h1>', h, re.S)
    can = re.findall(r'<link rel="canonical" href="([^"]+)"', h)
    t = t.group(1) if t else ''
    titles[t] += 1
    if not t or len(t) > 70: fails['title_missing_or_over_70'].append(cid)
    if not d or not (60 <= len(d.group(1)) <= 160): fails['description_len_not_60_160'].append(cid)
    if len(h1) != 1: fails['h1_count_%d' % len(h1)].append(cid)
    if can != [ROOT + re.sub(r'index\.html$', '', PAGES[on][cid])]: fails['canonical'].append(cid)
    lds = re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
    types = []
    try:
        for x in lds:
            g = json.loads(x)['@graph']
            types += [n['@type'] for n in g]
            for n in g:
                if n['@type'] == 'FAQPage' and (len(n['mainEntity']) < 3 or any(not q['name'] or not q['acceptedAnswer']['text'] for q in n['mainEntity'])):
                    fails['faq_incomplete'].append(cid)
    except Exception as e:
        fails['jsonld_parse'].append(cid)
    for need in ('ProfilePage', 'BreadcrumbList', 'FAQPage'):
        if need not in types: fails['missing_' + need].append(cid)
    if 'profstats' not in h: fails['no_stats_block'].append(cid)
    if re.search(r'pending', main_text(h), re.I) and re.search(r'pending (pick|bet)s? (are|is) (open|live)', main_text(h), re.I): fails['pending_mention'].append(cid)
dups = {t: c for t, c in titles.items() if c > 1}


def measure(site, label):
    txt = {cid: main_text(read(site + '/' + PAGES[site][cid])) for cid in ids}
    sent = {cid: sentences(t) for cid, t in txt.items()}
    cnt = collections.Counter(s for v in sent.values() for s in set(v))
    cntm = collections.Counter(mask(s) for v in sent.values() for s in set(v))
    shared = [sum(1 for s in set(v) if cnt[s] > 1) / max(len(set(v)), 1) for v in sent.values()]
    sharedm = [sum(1 for s in set(v) if cntm[mask(s)] > 1) / max(len(set(v)), 1) for v in sent.values()]
    words = [len(t.split()) for t in txt.values()]
    sh = {cid: shingles(t) for cid, t in txt.items()}
    # nearest neighbour similarity via shingle inverted index
    inv = collections.defaultdict(list)
    for cid, s in sh.items():
        for x in s: inv[x].append(cid)
    nn = []
    for cid, s in sh.items():
        c = collections.Counter(o for x in s for o in inv[x] if o != cid)
        best = max((v / (len(s) + len(sh[o]) - v) for o, v in c.items()), default=0)
        nn.append(best)
    med = lambda a: round(statistics.median(a), 3)
    return {'label': label, 'pages': len(ids), 'words_median': int(statistics.median(words)), 'words_min': min(words),
            'shared_sentence_ratio_median': med(shared), 'shared_sentence_ratio_p90': round(sorted(shared)[int(.9 * len(shared))], 3),
            'shared_masked_ratio_median': med(sharedm), 'shingle_jaccard_nearest_median': med(nn), 'shingle_jaccard_nearest_max': round(max(nn), 3)}


out = {'indexable_pages': len(ids), 'failures': {k: {'n': len(v), 'ids': v[:10]} for k, v in fails.items()}, 'duplicate_titles': dups,
       'before': measure(off, 'flag off'), 'after': measure(on, 'flag on')}
print(json.dumps(out, indent=1))
if '--out' in sys.argv:
    json.dump(out, open(sys.argv[sys.argv.index('--out') + 1], 'w'), indent=1)
