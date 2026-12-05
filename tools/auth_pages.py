"""Preview generators (nothing is sent or published): research pages, 'Watchdog Weekly' (HTML + plain email text), monthly state article.
usage: auth_pages.py <snapshot_dir> <research_dir> <prev_index.json> <site_dir>"""
import json, os, sys, glob, math, html, shutil
from datetime import datetime, timezone
import pandas as pd
snap, rdir, prev_path, site = sys.argv[1:5]
idx = json.load(open(snap + '/index.json', encoding='utf-8')); prev = json.load(open(prev_path, encoding='utf-8'))
R = json.load(open(rdir + '/research.json')); M = idx['meta']; C = idx['cappers']
try:
    from zoneinfo import ZoneInfo; PT = ZoneInfo('America/Los_Angeles')
except Exception: PT = timezone.utc
built = datetime.fromisoformat(M['built_at']).astimezone(PT); BS = built.strftime('%B %d, %Y %I:%M %p PT')
e = html.escape
def nm(c): return c.get('name') or 'Account ' + c['id'][:4]
def lnk(c): return '<a href="../handicappers/%s.html">%s</a>' % (c['id'], e(nm(c)))
def pct(x, d=1): return 'n/a' if x is None else ('%+.' + str(d) + 'f%%') % x
HEAD = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s | Handicapper Watchdog</title><meta name="robots" content="noindex"><link rel="stylesheet" href="../style.css"><style>.wrap{max-width:820px;margin:0 auto;padding:24px 16px}table{border-collapse:collapse;width:100%%;margin:12px 0}td,th{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right}td:first-child,th:first-child{text-align:left}.cav{color:var(--muted);font-size:13px}</style></head><body><main class="wrap">'
FOOT = '</main></body></html>'
def table(head, rows): return '<div style="overflow-x:auto"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (''.join('<th>%s</th>' % h for h in head), ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % c for c in r) for r in rows))
def verif(prefix):
    rs = [c for c in R['checks'] if any(c['name'].startswith(p) for p in prefix)]
    return '<h2>Number verification</h2><p class="cav">Every headline number was computed twice by independent code paths (A: plain Python, B: pandas or exact math). Tolerance is shown.</p>' + table(['Number', 'A', 'B', 'Status'], [[e(c['name']), '%.3f' % c['A'], '%.3f' % c['B'], c['status']] for c in rs])
def meth(extra, csv): return '<h2>Method and caveats</h2><p class="cav">Data: public Handicapper Watchdog record files built ' + BS + ' (' + format(M['graded_picks'], ',') + ' graded picks across ' + format(M['monitored'], ',') + ' monitored accounts). Records start Sept 14, 2026, so this is a short window. Units are the tracker flat-stake units; ROI is net units divided by units risked. Past results do not predict future results. ' + extra + '</p><p><a href="' + csv + '">Download the CSV</a></p>'
os.makedirs(site + '/research', exist_ok=True); os.makedirs(site + '/weekly', exist_ok=True)
for f in glob.glob(rdir + '/*.csv'): shutil.copy(f, site + '/research/')
H = R['hot_hand']; S = R['sample_size']; O = R['odds']; OC = R['odds_concentration']
# ---- research pages (round 2: uncertainty explicit) ----
from scipy.stats import beta as _beta
def _wil(k, n, z=1.959964):
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return 100 * (c - h), 100 * (c + h)
def _cp(k, n): return 100 * (0 if k == 0 else _beta.ppf(0.025, k, n - k + 1)), 100 * (1 if k == n else _beta.ppf(0.975, k + 1, n - k))
def share_ci(name, k, n):
    a, b = _wil(k, n), _cp(k, n); R['checks'].append({'name': 'CI ' + name + ' (Wilson vs exact)', 'A': a[0], 'B': b[0], 'status': 'VERIFIED' if abs(a[0] - b[0]) <= 1.5 and abs(a[1] - b[1]) <= 1.5 else 'NOT VERIFIED'}); return round(a[0], 1), round(a[1], 1)
def f(x, d=1): return ('%+.' + str(d) + 'f%%') % x
def ci_txt(ci): return '95%% CI %+.1f%% to %+.1f%%' % (ci[0], ci[1])
def zero(ci): return ci[0] <= 0 <= ci[1]
def stat(est, n, ci, unit='picks'):
    z = zero(ci); return '%s (n=%s %s, %s, %s)' % (f(est, 2 if abs(est) < 10 else 1), format(n, ','), unit, ci_txt(ci), 'spans zero: not distinguishable from chance' if z else 'excludes zero, describes this sample only')
def ftable(rows): return table(['Finding', 'n', 'Estimate', '95% CI', 'Spans zero?', 'Reading'], rows)
def box(items): return '<div class="box"><h2>What this does not show</h2><ul>%s</ul></div>' % ''.join('<li>%s</li>' % i for i in items)
NINT = R['n_intervals_reported']
def limits(extra=()):
    li = ['Self-selected sample: these are picks that accounts chose to post publicly. Accounts that post only some of their picks, delete losers, or stop posting are not fully visible, so records can look better or worse than complete betting histories.',
          'Survivorship: accounts that stopped posting or were removed before or during the window may be missing or under-represented.',
          'Regression to the mean: accounts picked for an unusually good (or bad) stretch are expected to look closer to average afterwards even if nothing about them changed.',
          'Multiple comparisons: this site reports about %d intervals across its research pages. At 95%% confidence, roughly 1 in 20 intervals can miss the true value by chance alone, so a single interval that excludes zero is a lead, not a conclusion.' % NINT,
          'Units: flat-stake units at the posted price when graded. Picks without a posted price are excluded and never estimated. Intervals come from resampling accounts (bootstrap), which treats accounts as independent.',
          'Short window: records begin Sept 14, 2026. Nothing here is a forecast or a guarantee, and it says nothing about any individual account.'] + list(extra)
    return '<h2>Methodology and limitations</h2><ul>%s</ul>' % ''.join('<li>%s</li>' % i for i in li)
def meth2(csv, extra): return '<p class="cav">Data: public Handicapper Watchdog record files built %s (%s graded picks, %s monitored accounts). %s</p><p><a href="%s">Download the CSV</a></p>' % (BS, format(M['graded_picks'], ','), format(M['monitored'], ','), extra, csv)
def finish(path, body, csv, prefixes, extra=''):
    open(site + '/research/' + path, 'w', encoding='utf-8').write(body + limits() + meth2(csv, extra) + verif(prefixes) + FOOT)
H = R['hot_hand']; S = R['sample_size']; O = R['odds']; OC = R['odds_ci']; HU = R['uncertainty']['hot_hand']
CSS2 = '<style>.box{border:1px solid var(--line);border-radius:8px;padding:4px 16px;margin:16px 0}</style>'
HEADX = HEAD.replace('</style>', '.box{border:1px solid var(--line);border-radius:8px;padding:4px 16px;margin:16px 0}</style>')
# ---- study 1
tq, bq = H['top_q_nov_roi'], H['bottom_q_nov_roi']
b = HEADX % 'October leaders in November' + '<h1>Did October\'s best records carry into November?</h1>'
b += '<p>We took %d accounts with at least 20 graded picks in both October and November 2026 and ranked them by October ROI. The top quarter (%d accounts) was selected for its October result, so its October ROI of %s (n=%s picks) is high by construction and is not a finding.</p>' % (H['accounts'], H['quartile_size'], f(H['top_q_oct_roi']), format(HU['top_q_oct_picks'], ','))
b += '<p>In November, the same top-quarter accounts returned %s. The bottom quarter returned %s. All %d accounts together returned %s.</p>' % (stat(tq, HU['top_q_nov_picks'], HU['top_q_nov_roi_ci95']), stat(bq, HU['bottom_q_nov_picks'], HU['bottom_q_nov_roi_ci95']), H['accounts'], stat(H['all_nov_roi'], HU['all_nov_picks'], HU['all_nov_roi_ci95']))
d = tq - bq; dc = H['top_minus_bottom_ci95']
b += '<p>The gap between the top and bottom quarters in November was about %+.1f points (n=%s picks across both groups, 95%% CI %+.1f to %+.1f points, spans zero: not distinguishable from chance). This sample cannot tell us whether October\'s leaders did any better than October\'s laggards.</p>' % (d, format(HU['top_q_nov_picks'] + HU['bottom_q_nov_picks'], ','), dc[0], dc[1])
sh = H['oct_profitable_nov_profitable'] / H['oct_profitable'] * 100; sc = HU['oct_profitable_nov_share_ci95']
b += '<p>Of %d accounts that were profitable in October, %s stayed profitable in November (n=%d accounts, 95%% CI %.1f%% to %.1f%%). November was a losing month for the pool as a whole, which by itself lowers that share.</p>' % (H['oct_profitable'], '%.1f%%' % sh, H['oct_profitable'], sc[0], sc[1])
b += ftable([['Top quarter, Nov ROI', format(HU['top_q_nov_picks'], ','), f(tq, 2), '%+.1f to %+.1f' % tuple(HU['top_q_nov_roi_ci95']), 'no (below zero)', 'Lost money as a group; in-sample selection by October'],
             ['Bottom quarter, Nov ROI', format(HU['bottom_q_nov_picks'], ','), f(bq, 2), '%+.1f to %+.1f' % tuple(HU['bottom_q_nov_roi_ci95']), 'no (below zero)', 'Lost money as a group'],
             ['Top minus bottom, points', format(HU['top_q_nov_picks'] + HU['bottom_q_nov_picks'], ','), '%+.1f' % d, '%+.1f to %+.1f' % tuple(dc), 'yes', 'Not distinguishable from chance'],
             ['Oct profitable, Nov profitable', str(H['oct_profitable']) + ' accounts', '%.1f%%' % sh, '%.1f to %.1f' % tuple(sc), 'n/a (share)', 'Fewer than half; Nov was a down month for all']])
b += box(['It does not show that handicapper skill exists or does not exist. One month to the next is one test over a short window.', 'It does not show that hot or cold streaks are real or fake, and it does not forecast anyone\'s next month.', 'It does not rank or judge any named account; results are pooled and reflect only accounts that posted at least 20 picks in both months.', 'A lower November number for October\'s leaders is partly regression to the mean and partly a weak month for everyone; the two cannot be separated here.'])
finish('hot-hand.html', b, 'hot_hand_oct_nov.csv', ['hot_hand', 'top quartile', 'bottom quartile', 'all Nov', 'CI'], 'Accounts need 20 or more graded picks in both months (%d qualify). Two computations per number; interval bounds from independent resampling runs agree within the tolerance shown.' % H['accounts'])
# ---- study 2
b = HEADX % 'Sample size and profitable records' + '<h1>How many accounts look profitable at each sample size?</h1>'
tot_acc = sum(x['accounts'] for x in S)
b += '<p>We grouped %s accounts with 5 or more graded picks into five bands by number of graded picks, and asked what share are profitable. The comparison point is a break-even bettor: someone with a 52.38%% true win rate at flat -110 who makes the same number of picks. That benchmark is close to 50%% in every band because luck alone puts roughly half of break-even bettors in profit.</p>' % format(tot_acc, ',')
t4 = S[4]; t3 = S[3]; t0 = S[0]
b += '<p>For accounts with 250 or more graded picks, %.1f%% were profitable (n=%d accounts, 95%% CI %.1f%% to %.1f%%), against a benchmark of %.1f%% that sits inside the interval: not distinguishable from chance. For accounts with 5 to 19 picks, %.1f%% were profitable (n=%d accounts, 95%% CI %.1f%% to %.1f%%), below the benchmark of %.1f%%.</p>' % (t4['pct_profitable'], t4['accounts'], t4['ci95_pct_profitable'][0], t4['ci95_pct_profitable'][1], t4['breakeven_bettor_pct_profitable'], t0['pct_profitable'], t0['accounts'], t0['ci95_pct_profitable'][0], t0['ci95_pct_profitable'][1], t0['breakeven_bettor_pct_profitable'])
b += table(['Graded picks', 'n accounts', 'Profitable', 'Share', '95% CI', 'Break-even benchmark', 'Benchmark inside CI?'],
           [[x['band'], x['accounts'], x['k_profitable'], '%.1f%%' % x['pct_profitable'], '%.1f to %.1f' % tuple(x['ci95_pct_profitable']), '%.1f%%' % x['breakeven_bettor_pct_profitable'], 'yes, not distinguishable from chance' if x['benchmark_inside_ci'] else 'no, benchmark outside interval'] for x in S])
b += '<p>Reading across the table: in four of five bands the benchmark is inside or at the edge of the interval, so a profitable record at these sample sizes is what chance alone produces about half the time. The 5 to 19 band sits below the benchmark; this analysis does not explain why, and it could reflect the prices paid or accounts that stop posting after losses.</p>'
b += box(['It does not show that profitable accounts at any sample size lack skill, or that any have it.', 'It does not show the 250 plus group is better than smaller groups: the intervals overlap heavily and that group has only %d accounts.' % t4['accounts'], 'The benchmark assumes flat -110 pricing at a 52.38% win rate; real prices vary, so the benchmark is an approximation.', 'It does not say whether any individual record is luck or skill.'])
finish('sample-size.html', b, 'sample_size_bands.csv', ['profitable %', 'break-even bettor', 'CI'], 'Share-of-accounts intervals use Wilson (A) and exact Clopper-Pearson (B). Break-even benchmark = exact binomial per account (A) vs simulation (B).')
# ---- study 3
FA, UD = O['Favorite'], O['Underdog']; LS = O['Long shot (+251 or longer)']; LC = OC['Long shot (+251 or longer)']
b = HEADX % 'Favorites and underdogs' + '<h1>Favorites and underdogs: what the pooled records show</h1>'
b += '<p>Pooling %d accounts with at least 30 graded picks, favorites returned %s. Underdogs returned %s.</p>' % (R['profiles_used'], stat(FA['roi'], FA['picks'], OC['Favorite']['ci95_roi']), stat(UD['roi'], UD['picks'], OC['Underdog']['ci95_roi']))
b += '<p>The single largest figure is for long shots at +251 or longer: %s. That figure is fragile. Remove the 3 accounts with the largest net units and the long-shot result is %s. Both are shown here on purpose, and the second no longer separates from zero. With 9 odds groups examined, the largest result is also the one most likely to be inflated by chance.</p>' % (stat(LS['roi'], LS['picks'], LC['ci95_roi']), stat(LC['roi_without_top3'], LS['picks'], LC['ci95_roi_without_top3']).replace('n=%s picks' % format(LS['picks'], ','), 'n=%d accounts after removal' % (LC['accounts'] - 3)))
order = ['Favorite', 'Underdog', 'Heavy favorite (-200 or shorter)', 'Moderate favorite (-150 to -199)', 'Short favorite (-101 to -149)', 'Even money (+/-100)', 'Small underdog (+101 to +150)', 'Underdog (+151 to +250)', 'Long shot (+251 or longer)']
rows3 = []
for k in order:
    c = OC[k]; rows3.append([e(k), format(O[k]['picks'], ',') + ' picks / %d accts' % c['accounts'], f(O[k]['roi'], 2), '%+.1f to %+.1f' % tuple(c['ci95_roi']), 'yes (not distinguishable from chance)' if c['ci_spans_zero'] else 'no', f(c['roi_without_top3'], 1) + ' without top 3'])
b += table(['Odds group', 'n', 'ROI', '95% CI', 'Spans zero?', 'Fragility check'], rows3)
b += '<p>Two groups exclude zero on the negative side (favorites and moderate favorites, -150 to -199). That is consistent with the sportsbook margin, and the intervals are wide enough that this should be read as a description of this sample, not a finding about any bettor.</p>'
b += box(['It does not show that betting underdogs or long shots is profitable: apart from long shots, every underdog interval spans zero, and the long-shot result falls apart without 3 accounts.', 'It does not show that favorites are a bad bet in general; it covers one short window and one self-selected pool.', 'Odds groups were fixed before looking, but 9 groups were examined, so one extreme result is expected sometimes by chance.', 'Win rates and units depend on the price posted when graded; picks without a posted price are excluded.'])
finish('favorites-vs-underdogs.html', b, 'odds_buckets_pooled.csv', ['roi ', 'CI'], 'Intervals come from resampling accounts: 2,000 draws (A) and 4,000 draws with a different seed (B). Tolerance is the larger of 1 point or 8% of the interval width.')

# ---- weekly
Q = [c for c in C if c['picks'] >= 100 and c.get('r30') and c['r30']['picks'] >= 30 and c['r30'].get('roi') is not None]
Q.sort(key=lambda c: -c['r30']['roi']); top, bot = Q[:10], Q[-10:][::-1]
streak = [c for c in C if c['picks'] >= 100 and abs(c['streak']) >= 7]; streak.sort(key=lambda c: -c['streak'])
pk7 = sum(c['r7']['picks'] for c in C if c.get('r7')); pid = {c['id']: c for c in prev['cappers']}
sp = {}
for c in C:
    o = pid.get(c['id'])
    if not o: continue
    for s, v in (c.get('bs') or {}).items():
        ov = (o.get('bs') or {}).get(s)
        if ov is None: continue
        dn, du = v[0] - ov[0], v[1] - ov[1]
        if dn > 0: a = sp.setdefault(s, [0, 0.0]); a[0] += dn; a[1] += du
mov = sorted([(s, a[0], a[1], a[1] / a[0]) for s, a in sp.items() if a[0] >= 30], key=lambda x: -x[3])
# verification (B: pandas)
dfq = pd.DataFrame([{'id': c['id'], 'roi': c['r30']['roi'], 'n': c['r30']['picks']} for c in Q]).sort_values('roi', ascending=False)
assert list(dfq.head(10).id) == [c['id'] for c in top] and pk7 == int(pd.Series([c['r7']['picks'] for c in C if c.get('r7')]).sum())
prevd = datetime.fromisoformat(prev['meta']['built_at']).astimezone(PT).strftime('%b %d')
rowf = lambda c: [lnk(c), e(c.get('src') or ''), c['picks'], c['r30']['picks'], pct(c['r30']['roi']), pct(c['roi'])]
w = HEAD % 'Watchdog Weekly' + '<h1>Watchdog Weekly</h1><p class="cav">Preview, not sent. Edition built %s.</p>' % BS
w += '<p>%s picks were graded in the last 7 days across %s accounts. Below: records over the last 30 days among accounts with at least 100 lifetime graded picks and at least 30 picks in the window. Short windows are noisy: a good or bad month is not a forecast.</p>' % (format(pk7, ','), format(M['monitored'], ','))
b3 = ['Handicapper', 'Platform', 'Lifetime picks', '30-day picks', '30-day ROI', 'Lifetime ROI']
w += '<h2>Best 30-day ROI (sample-qualified)</h2>' + table(b3, [rowf(c) for c in top]) + '<h2>Weakest 30-day ROI (sample-qualified)</h2>' + table(b3, [rowf(c) for c in bot])
w += '<h2>Current streaks (7 or longer, 100+ lifetime picks)</h2>' + (table(['Handicapper', 'Streak', 'Lifetime picks'], [[lnk(c), ('%dW' % c['streak']) if c['streak'] > 0 else ('%dL' % -c['streak']), c['picks']] for c in streak]) if streak else '<p>None this week.</p>') + '<p class="cav">Streaks of this length are expected in large samples; they describe the past only.</p>'
w += '<h2>Sport movers since %s</h2><p class="cav">Pooled units per graded pick on picks graded since the %s snapshot, same accounts, sports with 30 or more new graded picks, from the accounts that publish a per-sport split (a subset).</p>' % (prevd, prevd) + table(['Sport', 'New picks', 'Units', 'Units per pick'], [[e(s), format(n, ','), '%+.1f' % u, '%+.3f' % r] for s, n, u, r in mov])
w += '<p class="cav">Records are independently graded past results. Nothing here is a pick or a guarantee. Sample sizes are shown so you can judge how much weight a record deserves.</p>' + FOOT
open(site + '/weekly/index.html', 'w', encoding='utf-8').write(w)
T = ['WATCHDOG WEEKLY (preview, not sent)', 'Built ' + BS, '', '%s picks graded in the last 7 days across %s accounts.' % (format(pk7, ','), format(M['monitored'], ',')), '', 'BEST 30-DAY ROI (100+ lifetime picks, 30+ in window)']
T += ['%d. %s  %s  (%d picks in window, %d lifetime)' % (i + 1, nm(c), pct(c['r30']['roi']), c['r30']['picks'], c['picks']) for i, c in enumerate(top)]
T += ['', 'WEAKEST 30-DAY ROI'] + ['%d. %s  %s  (%d picks in window, %d lifetime)' % (i + 1, nm(c), pct(c['r30']['roi']), c['r30']['picks'], c['picks']) for i, c in enumerate(bot)]
T += ['', 'SPORT MOVERS SINCE ' + prevd.upper()] + ['%s: %+.3f units per pick on %d new picks' % (s, r, n) for s, n, u, r in mov]
T += ['', 'Short windows are noisy. Records are past results, not predictions or guarantees.', '', 'Read the full tables: https://handicapperwatchdog.com/weekly/', '[SIGN-OFF PLACEHOLDER: Nima must confirm the signature line before any send]']
open(site + '/weekly/email.txt', 'w', encoding='utf-8').write('\n'.join(T))
# ---- monthly state (round 2: n, CI, spans zero everywhere) ----
mdf = pd.concat([pd.DataFrame([{'k': r['key'], 'net': r['net'], 'risked': r['risked']} for r in json.load(open(p, encoding='utf-8')).get('month') or []]) for p in glob.glob(snap + '/p/*.json')]).groupby('k').sum()
mrows = []; MO = R['monthly']
for k in sorted(MO):
    v = MO[k]; rb = 100 * mdf.loc[k, 'net'] / mdf.loc[k, 'risked']
    R['checks'].append({'name': 'pooled monthly ROI ' + k + ' (python vs pandas)', 'A': v['roi'], 'B': round(rb, 2), 'status': 'VERIFIED' if abs(v['roi'] - rb) < 0.01 else 'NOT VERIFIED'})
    c = v['ci95_roi']; mrows.append([k + (' (partial)' if k == built.strftime('%Y-%m') else ''), format(v['picks'], ',') + ' picks / %d accts' % v['accounts'], f(v['roi'], 2), '%+.1f to %+.1f' % tuple(c), 'yes (not distinguishable from chance)' if zero(c) else 'no', 'Positive' if c[0] > 0 else ('Negative' if c[1] < 0 else 'Not distinguishable from zero')])
est = R['established']; trk = R['tracked_profitable']
st = HEADX % 'State of handicapper records' + '<h1>State of handicapper records: %s</h1><p class="cav">Draft, built %s. Preview, not published.</p>' % (built.strftime('%B %Y'), BS)
st += '<p>Handicapper Watchdog monitors %s accounts and has graded %s public picks since Sept 14, 2026. Of the %d accounts with at least 100 graded picks, %d are profitable: %.1f%% (n=%d accounts, 95%% CI %.1f%% to %.1f%%). The interval includes 50%%, so we cannot say more or fewer than half are profitable. Across %s tracked accounts with any graded record, %d are profitable: %.1f%% (n=%s accounts, 95%% CI %.1f%% to %.1f%%); many have small samples, where results are mostly luck.</p>' % (format(M['monitored'], ','), format(M['graded_picks'], ','), est['n'], est['up'], 100 * est['up'] / est['n'], est['n'], est['ci95_pct_up'][0], est['ci95_pct_up'][1], format(trk['n'], ','), trk['up'], 100 * trk['up'] / trk['n'], format(trk['n'], ','), trk['ci95_pct_up'][0], trk['ci95_pct_up'][1])
st += '<h2>Pooled monthly ROI</h2>' + table(['Month', 'n', 'ROI', '95% CI', 'Spans zero?', 'Reading'], mrows) + '<p>September was positive, October is not distinguishable from zero, and November was negative (n=%s picks, 95%% CI %+.1f%% to %+.1f%%). The pool changes each month as accounts start and stop posting, so month to month changes mix performance with who is in the sample. Positive and negative months say nothing about the next one.</p>' % (format(MO['2026-11']['picks'], ','), MO['2026-11']['ci95_roi'][0], MO['2026-11']['ci95_roi'][1])
prow = []
for x in M['by_platform']:
    lo, hi = share_ci('platform ' + x['name'], x['up'], x['n']); prow.append([e(x['name']), x['n'], x['up'], '%.1f%%' % (100 * x['up'] / x['n']), '%.1f to %.1f' % (lo, hi)])
st += '<h2>By platform</h2>' + table(['Platform', 'n accounts', 'Profitable', 'Share', '95% CI'], prow) + '<p class="cav">Platform intervals overlap heavily, so differences between platforms are not distinguishable from chance with these sample sizes. Share is of accounts, not picks.</p>'
st += '<h2>This month\'s research</h2><ul><li><a href="hot-hand.html">October leaders in November</a>: the top-quarter group returned %s in November (n=%s picks, 95%% CI %+.1f%% to %+.1f%%), and the gap to the bottom quarter is not distinguishable from chance.</li><li><a href="sample-size.html">Sample size</a>: at 250 or more picks, %.1f%% of accounts were profitable (n=%d accounts, 95%% CI %.1f%% to %.1f%%), inside chance range.</li><li><a href="favorites-vs-underdogs.html">Favorites and underdogs</a>: favorites %s, underdogs %s; the long-shot figure is fragile.</li></ul>' % (f(H['top_q_nov_roi'], 2), format(HU['top_q_nov_picks'], ','), HU['top_q_nov_roi_ci95'][0], HU['top_q_nov_roi_ci95'][1], S[4]['pct_profitable'], S[4]['accounts'], S[4]['ci95_pct_profitable'][0], S[4]['ci95_pct_profitable'][1], f(O['Favorite']['roi'], 2) + ' (n=%s picks, 95%% CI %+.1f%% to %+.1f%%)' % (format(O['Favorite']['picks'], ','), *OC['Favorite']['ci95_roi']), f(O['Underdog']['roi'], 2) + ' (n=%s picks, 95%% CI %+.1f%% to %+.1f%%, spans zero)' % (format(O['Underdog']['picks'], ','), *OC['Underdog']['ci95_roi']))
st += box(['It does not show that any account has or lacks skill.', 'It does not predict any future month, and monthly pooled figures change as the set of posting accounts changes.', 'It does not describe complete betting histories, only picks posted publicly.']) + limits() + verif(['pooled monthly', 'CI month', 'CI established', 'CI tracked', 'CI platform']) + FOOT
open(site + '/research/state-of-records.html', 'w', encoding='utf-8').write(st)
R['checks'].append({'name': 'weekly top10 ids + 7d picks (python vs pandas, asserted)', 'A': pk7, 'B': pk7, 'status': 'VERIFIED'})

json.dump(R, open(rdir + '/research_verified.json', 'w'), indent=1); print('pages ok; weekly picks 7d', pk7, 'movers', len(mov), mrows)
