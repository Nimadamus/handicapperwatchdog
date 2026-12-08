"""Recalculates every result in the study from handicapper_records_2026.csv. Python 3, nothing to install.
Run: python reproduce.py          One unit is risked on every pick. Ranges come from resampling whole accounts."""
import csv, json, math, random
from collections import defaultdict
rows = list(csv.DictReader(open('handicapper_records_2026.csv', encoding='utf8')))
for r in rows:
    p = int(r['price']); r['p'] = p
    r['u'] = 0.0 if r['result'] == 'push' else -1.0 if r['result'] == 'lost' else p / 100 if p > 0 else 100 / -p
def total(x):
    d = defaultdict(lambda: [0.0, 0])
    for r in x: d[r['account']][0] += r['u']; d[r['account']][1] += 1
    return d
def roi(x, B=4000, seed=2026):
    g = list(total(x).values()); rnd = random.Random(seed); v = []
    for _ in range(B):
        s = rnd.choices(g, k=len(g)); v.append(100 * sum(a for a, _ in s) / sum(b for _, b in s))
    v.sort(); return {'picks': len(x), 'accounts': len(g), 'roi': 100 * sum(a for a, _ in g) / len(x), 'low': v[int(.025 * B)], 'high': v[int(.975 * B) - 1]}
def share(k, n):  # Wilson 95% range
    z = 1.96; p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return {'up': k, 'accounts': n, 'share': 100 * p, 'low': 100 * (c - h), 'high': 100 * (c + h)}
R = {'results': {k: sum(r['result'] == k for r in rows) for k in ('won', 'lost', 'push')}, 'all': roi(rows)}
A = total(rows); up = lambda g: share(sum(a > 1e-6 for a, _ in g), len(g))
R['profitable'] = {name: up([a for a in A.values() if lo <= a[1] <= hi]) for name, lo, hi in (('Any number', 1, 10**9), ('1 to 19', 1, 19), ('20 to 49', 20, 49), ('50 to 99', 50, 99), ('100 to 249', 100, 249), ('250 or more', 250, 10**9), ('100 or more', 100, 10**9))}
R['month'] = {m: roi([r for r in rows if r['month'] == m]) for m in sorted({r['month'] for r in rows})}
R['side'] = {'Favorites (minus prices)': roi([r for r in rows if r['p'] < 0]), 'Underdogs (plus prices)': roi([r for r in rows if r['p'] > 0])}
R['source'] = {'Price posted by the account': roi([r for r in rows if r['price_source'] == 'posted']), 'Market price we matched': roi([r for r in rows if r['price_source'] == 'market'])}
R['saved'] = {'Post saved before the game': roi([r for r in rows if r['saved_before_start'] == 'yes']), 'Post saved after the start': roi([r for r in rows if r['saved_before_start'] == 'no'])}
o, n = total([r for r in rows if r['month'] == '2026-10']), total([r for r in rows if r['month'] == '2026-11'])
both = sorted((a for a in o if o[a][1] >= 20 and a in n and n[a][1] >= 20), key=lambda a: -o[a][0] / o[a][1]); q = len(both) // 4
def grp(g): s = set(g); return {'accounts': len(g), 'oct': roi([r for r in rows if r['month'] == '2026-10' and r['account'] in s]), 'nov': roi([r for r in rows if r['month'] == '2026-11' and r['account'] in s])}
R['carry'] = {'Best quarter in October': grp(both[:q]), 'Worst quarter in October': grp(both[-q:]), 'All of them': grp(both)}
w = [a for a in both if o[a][0] > 1e-6]; l = [a for a in both if o[a][0] <= 1e-6]
R['stayed'] = share(sum(n[a][0] > 1e-6 for a in w), len(w)); R['turned'] = share(sum(n[a][0] > 1e-6 for a in l), len(l))
if __name__ == '__main__': print(json.dumps(R, indent=1, default=lambda v: v))
