"""Fast uniqueness check without a full build: base page text (flag off) + the generated block text. python tools/seo_quickjac.py <site_off> <live_dir>"""
import collections, glob, json, os, re, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile_seo as P
off, live = sys.argv[1], sys.argv[2]
idx = json.load(open(live + '/index.json', encoding='utf-8'))['cappers']
P.set_context(idx)
by = {r['id']: r for r in idx}
mask = lambda s: re.sub(r'\d[\d,.]*', '#', s)
def main_text(h):
    m = re.search(r'<main.*?<footer', h, flags=re.S); t = m.group(0) if m else h
    t = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', t, flags=re.S); t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', re.sub(r'&[a-z]+;|&#\d+;', ' ', t)).strip()
ids = [os.path.basename(p)[:-5] for p in glob.glob(off + '/handicappers/*.html') if 'noindex' not in open(p, encoding='utf-8').read() and not p.endswith('index.html')]
txt, sent = {}, {}
for cid in ids:
    pub = json.load(open('%s/p/%s.json' % (live, cid), encoding='utf-8'))
    b = P.block(by[cid], pub, by[cid].get('name') or cid)
    bh = b['html']
    if os.environ.get('NOTABLES'): bh = re.sub(r'<h3>(Key stats|By month|By bet type|Recent form)</h3><div class="tw">.*?</div>', '', bh, flags=re.S)
    if os.environ.get('NOFAQ'): bh = re.sub(r'<section class="edsec proffaq">.*?</section>', '', bh, flags=re.S)
    t = main_text(open('%s/handicappers/%s.html' % (off, cid), encoding='utf-8').read()) + ' ' + re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', bh))
    txt[cid] = t
    sent[cid] = [s.strip() for s in re.split(r'(?<=[.?!])\s+', t) if len(s.split()) >= 4]
cnt = collections.Counter(mask(s) for v in sent.values() for s in set(v))
shared = [sum(1 for s in set(v) if cnt[mask(s)] > 1) / len(set(v)) for v in sent.values()]
sh = {c: {hash(tuple(w[i:i + 5])) for i in range(len(w) - 4)} for c, t in txt.items() for w in [re.findall(r'[a-z0-9#]+', mask(t).lower())]}
inv = collections.defaultdict(list)
for c, s in sh.items():
    for x in s: inv[x].append(c)
nn = []
for c, s in sh.items():
    co = collections.Counter(o for x in s for o in inv[x] if o != c)
    nn.append(max((k / (len(s) + len(sh[o]) - k) for o, k in co.items()), default=0))
print('pages', len(ids), 'words median', statistics.median(len(t.split()) for t in txt.values()),
      'masked shared median %.3f' % statistics.median(shared), 'jaccard nn median %.3f max %.3f' % (statistics.median(nn), max(nn)))
