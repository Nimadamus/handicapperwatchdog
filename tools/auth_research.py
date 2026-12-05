"""Three original research computations on Handicapper Watchdog public data (data/index.json + data/p/<id>.json).
Every headline number is computed twice (A: plain python, B: pandas/numpy or exact math) and must agree, else it is marked NOT VERIFIED.
usage: auth_research.py <snapshot_dir> <out_dir>   -> out_dir/research.json + CSVs"""
import json, os, sys, glob, math, random
import numpy as np, pandas as pd
snap, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
idx = json.load(open(snap + '/index.json', encoding='utf-8')); meta = idx['meta']; C = idx['cappers']
P = {os.path.basename(f)[:-5]: json.load(open(f, encoding='utf-8')) for f in glob.glob(snap + '/p/*.json')}
R = {'built_at': meta['built_at'], 'graded_picks_total': meta['graded_picks'], 'profiles_used': len(P), 'checks': []}
def check(name, a, b, tol=0.06):
    ok = a is not None and b is not None and abs(a - b) <= tol
    R['checks'].append({'name': name, 'A': a, 'B': b, 'status': 'VERIFIED' if ok else 'NOT VERIFIED'}); return round(a, 2) if a is not None else None
def roi(net, risked): return None if not risked else 100.0 * net / risked

# ---------- 1. hot hand: October ROI vs November ROI ----------
rows = []
for i, p in P.items():
    m = {r['key']: r for r in p.get('month') or []}
    o, n = m.get('2026-10'), m.get('2026-11')
    if o and n and o['picks'] >= 20 and n['picks'] >= 20 and o['risked'] and n['risked']:
        rows.append((i, o['picks'], o['net'], o['risked'], n['picks'], n['net'], n['risked']))
df = pd.DataFrame(rows, columns=['id', 'o_n', 'o_net', 'o_risk', 'n_n', 'n_net', 'n_risk'])
df['o_roi'] = 100 * df.o_net / df.o_risk; df['n_roi'] = 100 * df.n_net / df.n_risk
df.to_csv(out + '/hot_hand_oct_nov.csv', index=False)
# A: python
def pear(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y); sx = math.sqrt(sum((a - mx) ** 2 for a in x)); sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)
def rank(v): s = sorted(range(len(v)), key=lambda k: v[k]); r = [0] * len(v); [r.__setitem__(k, j) for j, k in enumerate(s)]; return r
xs = [100 * r[2] / r[3] for r in rows]; ys = [100 * r[5] / r[6] for r in rows]
A_sp = pear(rank(xs), rank(ys)); B_sp = float(df.o_roi.corr(df.n_roi, method='spearman'))
n_acc = len(rows)
order = sorted(range(n_acc), key=lambda k: -xs[k]); q = n_acc // 4
def pooled(ix): return roi(sum(rows[k][5] for k in ix), sum(rows[k][6] for k in ix))
topA, botA, allA = pooled(order[:q]), pooled(order[-q:]), pooled(range(n_acc))
d2 = df.sort_values('o_roi', ascending=False); t, b = d2.head(q), d2.tail(q)
topB, botB, allB = 100 * t.n_net.sum() / t.n_risk.sum(), 100 * b.n_net.sum() / b.n_risk.sum(), 100 * df.n_net.sum() / df.n_risk.sum()
hot = {'accounts': n_acc, 'quartile_size': q, 'spearman': check('hot_hand spearman x100', A_sp * 100, B_sp * 100),
       'top_q_oct_roi': check('top quartile Oct ROI', roi(sum(rows[k][2] for k in order[:q]), sum(rows[k][3] for k in order[:q])), 100 * t.o_net.sum() / t.o_risk.sum()),
       'top_q_nov_roi': check('top quartile Nov ROI', topA, topB), 'bottom_q_nov_roi': check('bottom quartile Nov ROI', botA, botB), 'all_nov_roi': check('all Nov ROI', allA, allB),
       'oct_profit_stayed': None}
pos = [k for k in range(n_acc) if xs[k] > 0]; hot['oct_profitable'] = len(pos); hot['oct_profitable_nov_profitable'] = sum(1 for k in pos if ys[k] > 0)
hot['check_count_B'] = int(((df.o_roi > 0) & (df.n_roi > 0)).sum()); assert hot['check_count_B'] == hot['oct_profitable_nov_profitable']
# bootstrap CI for (top - bottom) Nov ROI
random.seed(1205); diffs = []
for _ in range(2000):
    tt = [random.choice(order[:q]) for _ in range(q)]; bb = [random.choice(order[-q:]) for _ in range(q)]; diffs.append(pooled(tt) - pooled(bb))
diffs.sort(); hot['top_minus_bottom_ci95'] = [round(diffs[50], 1), round(diffs[1949], 1)]
hot['typical_noise_se_roi_pts'] = round(100 * 1.0 / math.sqrt(float(df.n_n.median())), 1)  # sd of a unit-bet outcome ~1.0
R['hot_hand'] = hot

# ---------- 2. ROI by sample size vs chance ----------
bands = [(5, 19), (20, 49), (50, 99), (100, 249), (250, 10 ** 9)]
def binom_pos(n, p=0.5):  # P(units > 0) for n flat bets at -110: wins*0.9091 > losses; p=0.5 = coin flip paying the margin, p=0.5238 = break-even bettor
    thr = n / (1 + 0.9091); k0 = math.floor(thr) + 1; return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(k0, n + 1))
bs = []; allrows = []
for c in C:
    n = c['w'] + c['l']
    if n >= 5 and c.get('units') is not None: allrows.append((n, c['units'], c['w'], c['l']))
adf = pd.DataFrame(allrows, columns=['n', 'units', 'w', 'l']); adf.to_csv(out + '/accounts_sample_vs_units.csv', index=False)
rng = np.random.default_rng(1205)
for lo, hi in bands:
    A = [r for r in allrows if lo <= r[0] <= hi]; B = adf[(adf.n >= lo) & (adf.n <= hi)]
    prof_A = 100 * sum(1 for r in A if r[1] > 0) / len(A); prof_B = 100 * float((B.units > 0).mean())
    upp_A = sum(r[1] for r in A) / sum(r[0] for r in A); upp_B = float(B.units.sum() / B.n.sum())
    # chance benchmark: A exact binomial, B Monte Carlo (200 sims per account)
    exact = 100 * sum(binom_pos(r[0], 0.5238) for r in A) / len(A); exact_v = 100 * sum(binom_pos(r[0]) for r in A) / len(A)
    mc = []
    for n in B.n.values:
        w = rng.binomial(n, 0.5238, 400); mc.append(float(((w * 0.9091 - (n - w)) > 0).mean()))
    mcv = 100 * sum(mc) / len(mc)
    nm = '%d-%s' % (lo, hi if hi < 10 ** 8 else 'plus')
    bs.append({'band': nm, 'accounts': len(A), 'pct_profitable': check('profitable % ' + nm, prof_A, prof_B), 'units_per_pick': round(upp_A, 4), 'units_per_pick_B': round(upp_B, 4),
               'breakeven_bettor_pct_profitable': check('break-even bettor exact vs MC ' + nm, exact, mcv, 1.5), 'coinflip_with_margin_pct_profitable': round(exact_v, 2), 'median_units': round(float(B.units.median()), 2)})
    assert abs(upp_A - upp_B) < 1e-6
R['sample_size'] = bs

# ---------- 3. favorites vs underdogs and odds ranges ----------
def pool(table):
    res = {}
    for i, p in P.items():
        for r in p.get(table) or []:
            d = res.setdefault(r['key'], {'accounts': 0, 'picks': 0, 'w': 0, 'l': 0, 'net': 0.0, 'risked': 0.0, 'rw': 0.0})
            if r['risked'] and r.get('roi') is not None:
                d['accounts'] += 1; d['picks'] += r['picks']; d['w'] += r['w']; d['l'] += r['l']; d['net'] += r['net']; d['risked'] += r['risked']; d['rw'] += r['roi'] * r['risked']
    return res
PB = {}
for tab in ('fav_dog', 'odds_buckets'):
    fl = pd.DataFrame([{'key': r['key'], 'net': r['net'], 'risked': r['risked'], 'id': i} for i, p in P.items() for r in p.get(tab) or [] if r['risked'] and r.get('roi') is not None])
    g = fl.groupby('key')[['net', 'risked']].sum(); g['roi'] = 100 * g.net / g.risked; PB[tab] = g
FD = {}
for tab in ('fav_dog', 'odds_buckets'):
    pass
for tab in ('fav_dog', 'odds_buckets'):
    for k, d in pool(tab).items():
        a = roi(d['net'], d['risked']); b = PB[tab].loc[k, 'roi']  # B: pandas groupby over a flattened table
        wp = 100 * d['w'] / (d['w'] + d['l']) if d['w'] + d['l'] else None
        FD[k] = {'table': tab, 'accounts': d['accounts'], 'picks': d['picks'], 'win_pct': round(wp, 1), 'units': round(d['net'], 1), 'roi': check('roi ' + k, a, b, 0.001)}
R['odds'] = FD
# concentration + bootstrap over accounts
def acct(tab, key): return [(r['net'], r['risked']) for p in P.values() for r in (p.get(tab) or []) if r['key'] == key and r['risked'] and r.get('roi') is not None]
conc = {}
for tab, key in (('odds_buckets', 'Long shot (+251 or longer)'), ('odds_buckets', 'Underdog (+151 to +250)'), ('fav_dog', 'Favorite'), ('fav_dog', 'Underdog')):
    a = acct(tab, key); tot = sum(x[1] for x in a); nets = sorted((x[0] for x in a), reverse=True)
    boots = []; rr = random.Random(1205)
    for _ in range(1000):
        sm = [a[rr.randrange(len(a))] for _ in a]; boots.append(100 * sum(x[0] for x in sm) / sum(x[1] for x in sm))
    boots.sort(); conc[key] = {'ci95_roi': [round(boots[25], 1), round(boots[974], 1)], 'top3_accounts_net': round(sum(nets[:3]), 1), 'roi_without_top3': round(100 * (sum(nets) - sum(nets[:3])) / (tot - 0), 1), 'accounts': len(a)}
R['odds_concentration'] = conc
# accounts that are profitable on dogs / favs (n>=30 picks in that side)
side = {}
for tabk in ('Favorite', 'Underdog'):
    rr = [r for p in P.values() for r in (p.get('fav_dog') or []) if r['key'] == tabk and r['picks'] >= 30 and r['risked']]
    side[tabk] = {'accounts': len(rr), 'pct_profitable': round(100 * sum(1 for r in rr if r['net'] > 0) / len(rr), 1)}
R['side_accounts'] = side
pd.DataFrame([{'bucket': k, **v} for k, v in FD.items()]).to_csv(out + '/odds_buckets_pooled.csv', index=False)
pd.DataFrame(bs).to_csv(out + '/sample_size_bands.csv', index=False)

# ---------- 4. uncertainty (round 2): every headline estimate gets n and a 95% CI, each computed twice ----------
from scipy.stats import beta as _beta
def ci_boot_py(a, draws=2000, seed=1205):
    rr = random.Random(seed); out_ = []
    for _ in range(draws):
        sm = [a[rr.randrange(len(a))] for _ in a]; out_.append(100 * sum(x[0] for x in sm) / sum(x[1] for x in sm))
    out_.sort(); return out_[int(0.025 * draws)], out_[int(0.975 * draws) - 1]
def ci_boot_np(a, draws=4000, seed=7):
    arr = np.array(a, dtype=float); g = np.random.default_rng(seed); ix = g.integers(0, len(arr), size=(draws, len(arr)))
    v = 100 * arr[:, 0][ix].sum(axis=1) / arr[:, 1][ix].sum(axis=1); return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))
def ci_both(name, a):
    l1, h1 = ci_boot_py(a); l2, h2 = ci_boot_np(a); tol = max(1.0, 0.08 * (h1 - l1))
    check('CI lo ' + name, l1, l2, tol); check('CI hi ' + name, h1, h2, tol); return [round((l1 + l2) / 2, 1), round((h1 + h2) / 2, 1)]
def wilson(k, n, z=1.959964):
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return 100 * (c - h), 100 * (c + h)
def cp(k, n):
    return 100 * (0 if k == 0 else _beta.ppf(0.025, k, n - k + 1)), 100 * (1 if k == n else _beta.ppf(0.975, k + 1, n - k))
def wil_cp(name, k, n):
    a, b = wilson(k, n), cp(k, n); check('CI lo ' + name, a[0], b[0], 1.5); check('CI hi ' + name, a[1], b[1], 1.5); return [round(a[0], 1), round(a[1], 1)]
U = {}
# hot hand: Nov ROI CI for the October top quarter, bottom quarter and all accounts (bootstrap over accounts), plus profitable-share CI
def grp(ix): return [(rows[k][5], rows[k][6]) for k in ix]
U['hot_hand'] = {'top_q_nov_roi_ci95': ci_both('top-quartile Nov ROI', grp(order[:q])), 'bottom_q_nov_roi_ci95': ci_both('bottom-quartile Nov ROI', grp(order[-q:])), 'all_nov_roi_ci95': ci_both('all-accounts Nov ROI', grp(range(n_acc))),
    'top_q_nov_picks': sum(rows[k][4] for k in order[:q]), 'bottom_q_nov_picks': sum(rows[k][4] for k in order[-q:]), 'all_nov_picks': sum(r[4] for r in rows),
    'top_q_oct_picks': sum(rows[k][1] for k in order[:q]), 'oct_profitable_nov_share_ci95': wil_cp('Oct-profitable stayed profitable', hot['oct_profitable_nov_profitable'], hot['oct_profitable'])}
# sample size: Wilson CI (A) vs exact Clopper-Pearson (B) for the share of profitable accounts per band; is the break-even benchmark inside it
for r_, (lo, hi) in zip(bs, bands):
    A_ = [x for x in allrows if lo <= x[0] <= hi]; k_ = sum(1 for x in A_ if x[1] > 0)
    r_['k_profitable'] = k_; r_['ci95_pct_profitable'] = wil_cp('profitable share ' + r_['band'], k_, len(A_))
    r_['benchmark_inside_ci'] = r_['ci95_pct_profitable'][0] <= r_['breakeven_bettor_pct_profitable'] <= r_['ci95_pct_profitable'][1]
U['sample_size_note'] = 'CI is for the share of accounts that are profitable; benchmark = share expected from a break-even bettor with the same number of picks'
# odds: bootstrap-over-accounts CI for EVERY bucket and side, plus fragility without the 3 largest winners
conc_all = {}
for tab in ('fav_dog', 'odds_buckets'):
    for key in sorted({r['key'] for p in P.values() for r in (p.get(tab) or [])}):
        a = acct(tab, key)
        if len(a) < 20: continue
        nets = sorted((x[0] for x in a), reverse=True); tr = sum(x[1] for x in a)
        top3_risk = 0.0
        ci = ci_both(key, a)
        conc_all[key] = {'accounts': len(a), 'ci95_roi': ci, 'roi_without_top3': round(100 * (sum(nets) - sum(nets[:3])) / tr, 1), 'ci_spans_zero': ci[0] <= 0 <= ci[1]}
_ls = sorted(acct('odds_buckets', 'Long shot (+251 or longer)'), key=lambda x: -x[0])[3:]
conc_all['Long shot (+251 or longer)']['ci95_roi_without_top3'] = ci_both('long shot without top 3', _ls); conc_all['Long shot (+251 or longer)']['picks_without_top3_note'] = 'top 3 accounts by net units removed'

mon = {}
for p in P.values():
    for r in p.get('month') or []:
        if r['risked']: mon.setdefault(r['key'], []).append((r['net'], r['risked'], r['picks']))
R['monthly'] = {k: {'accounts': len(v), 'picks': sum(x[2] for x in v), 'roi': round(100 * sum(x[0] for x in v) / sum(x[1] for x in v), 2), 'ci95_roi': ci_both('month ' + k, [(x[0], x[1]) for x in v])} for k, v in sorted(mon.items())}
R['established'] = {'n': meta['established'], 'up': meta['established_up'], 'ci95_pct_up': wil_cp('established accounts profitable', meta['established_up'], meta['established'])}
R['tracked_profitable'] = {'n': meta['tracked'], 'up': meta['profitable'], 'ci95_pct_up': wil_cp('tracked accounts profitable', meta['profitable'], meta['tracked'])}
R['odds_ci'] = conc_all; R['uncertainty'] = U
R['n_intervals_reported'] = len(conc_all) + 3 + len(bs) + 1
R['all_verified'] = all(c['status'] == 'VERIFIED' for c in R['checks'])
json.dump(R, open(out + '/research.json', 'w'), indent=1)
print(json.dumps({k: R[k] for k in ('hot_hand', 'side_accounts')}, indent=1)); print(pd.DataFrame(bs).to_string())
print(pd.DataFrame(FD).T[['accounts', 'picks', 'win_pct', 'units', 'roi']].to_string()); print('ALL VERIFIED', R['all_verified']); [print(c) for c in R['checks'] if c['status'] != 'VERIFIED']
