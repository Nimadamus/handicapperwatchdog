"""Recompute the headline figures of "2027 State of Sports Handicapping" from the three CSV files beside this script.
Python 3, no packages needed:  python reproduce_state_2027.py
Every pick with a price counts as one unit risked, so ROI = units / picks with a price."""
import csv, math, os, random

HERE = os.path.dirname(os.path.abspath(__file__))


def read(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def mean(v):
    return sum(v) / len(v)


def boot(rows, stat, n=2000):
    r = random.Random(2027)
    s = sorted(stat([r.choice(rows) for _ in rows]) for _ in range(n))
    return '%+.2f to %+.2f' % (s[int(.025 * n)], s[int(.975 * n)])


acc = read('state_2027_accounts.csv')
roi = lambda rows: 100 * sum(r['units'] for r in rows) / sum(r['picks_with_price'] for r in rows)
print('accounts', len(acc), 'graded picks', int(sum(r['graded_picks'] for r in acc)))
print('win rate %.2f%%' % (100 * sum(r['won'] for r in acc) / sum(r['won'] + r['lost'] for r in acc)))
print('ROI %.2f%%, 95%% range %s' % (roi(acc), boot(acc, roi, 400)))
for lo, hi in ((1, 19), (20, 49), (50, 99), (100, 199), (200, 399), (400, 10 ** 9), (100, 10 ** 9)):
    g = [r for r in acc if lo <= r['graded_picks'] <= hi and r['picks_with_price']]
    print('%d to %s picks: %d accounts, %d ahead, ROI %.2f%%' % (lo, hi if hi < 10 ** 9 else 'more', len(g), sum(r['units'] > 0 for r in g), roi(g)))
est = [r for r in acc if r['graded_picks'] >= 100]
e = [100 * r['units'] / r['picks_with_price'] for r in est]
print('established accounts', len(est), 'ahead', sum(x > 0 for x in e), 'ROI %.2f%%, 95%% range %s' % (roi(est), boot(est, roi)))
print('distribution', [sum((lo <= x < lo + 5) if -20 <= lo < 20 else (x < -20 if lo < -20 else x >= 20) for x in e) for lo in range(-25, 25, 5)])

h = [(r['first_half_roi_pct'], r['second_half_roi_pct']) for r in read('state_2027_halves.csv')]
h.sort(reverse=True)
k = len(h) // 4
for i, name in enumerate(('best quarter', 'second quarter', 'third quarter', 'worst quarter')):
    g = h[i * k:(i + 1) * k]
    print('%s: %d accounts, first half %+.2f%%, second half %+.2f%% (95%% range %s), %d ahead in the second half' % (
        name, len(g), mean([a for a, b in g]), mean([b for a, b in g]), boot([b for a, b in g], mean), sum(b > 0 for a, b in g)))
mx, my = mean([a for a, b in h]), mean([b for a, b in h])
print('correlation of the halves %.3f' % (sum((a - mx) * (b - my) for a, b in h) / math.sqrt(sum((a - mx) ** 2 for a, b in h) * sum((b - my) ** 2 for a, b in h))))

u = [r['units_per_30_days'] for r in read('state_2027_units_per_30_days.csv')]
for fee in (50, 100, 200):
    print('$%d a month:' % fee, ', '.join('%d of %d at $%d a unit' % (sum(x * unit > fee for x in u), len(u), unit) for unit in (10, 25, 50, 100)))
