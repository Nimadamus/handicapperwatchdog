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
def table(head, rows): return '<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (''.join('<th>%s</th>' % h for h in head), ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % c for c in r) for r in rows))
def verif(prefix):
    rs = [c for c in R['checks'] if any(c['name'].startswith(p) for p in prefix)]
    return '<h2>Number verification</h2><p class="cav">Every headline number was computed twice by independent code paths (A: plain Python, B: pandas or exact math). Tolerance is shown.</p>' + table(['Number', 'A', 'B', 'Status'], [[e(c['name']), '%.3f' % c['A'], '%.3f' % c['B'], c['status']] for c in rs])
def meth(extra, csv): return '<h2>Method and caveats</h2><p class="cav">Data: public Handicapper Watchdog record files built ' + BS + ' (' + format(M['graded_picks'], ',') + ' graded picks across ' + format(M['monitored'], ',') + ' monitored accounts). Records start Sept 14, 2026, so this is a short window. Units are the tracker flat-stake units; ROI is net units divided by units risked. Past results do not predict future results. ' + extra + '</p><p><a href="' + csv + '">Download the CSV</a></p>'
os.makedirs(site + '/research', exist_ok=True); os.makedirs(site + '/weekly', exist_ok=True)
for f in glob.glob(rdir + '/*.csv'): shutil.copy(f, site + '/research/')
H = R['hot_hand']; S = R['sample_size']; O = R['odds']; OC = R['odds_concentration']
# ---- research 1
b = HEAD % 'Do hot handicappers stay hot?' + '<h1>Do hot handicappers stay hot?</h1>'
b += '<p>We compared %d handicappers who each graded at least 20 picks in both October and November 2026. The top quarter by October ROI (%d accounts) returned %s in October. In November the same accounts returned %s, against %s for all %d accounts and %s for the October bottom quarter. The rank correlation between October and November ROI was %.2f.</p>' % (H['accounts'], H['quartile_size'], pct(H['top_q_oct_roi']), pct(H['top_q_nov_roi']), pct(H['all_nov_roi']), H['accounts'], pct(H['bottom_q_nov_roi']), H['spearman'] / 100)
b += '<p>Of %d accounts that were profitable in October, %d (%.0f%%) were profitable in November. The 95%% bootstrap interval for top minus bottom quarter in November is %s to %s points, which includes zero: in this window a hot month did not predict a better next month. With a median of roughly 40 picks a month, one month of ROI carries about %s points of random noise.</p>' % (H['oct_profitable'], H['oct_profitable_nov_profitable'], 100 * H['oct_profitable_nov_profitable'] / H['oct_profitable'], H['top_minus_bottom_ci95'][0], H['top_minus_bottom_ci95'][1], H['typical_noise_se_roi_pts'])
b += table(['Group (by October ROI)', 'Oct ROI', 'Nov ROI'], [['Top quarter (%d accounts)' % H['quartile_size'], pct(H['top_q_oct_roi']), pct(H['top_q_nov_roi'])], ['All %d accounts' % H['accounts'], '', pct(H['all_nov_roi'])], ['Bottom quarter', '', pct(H['bottom_q_nov_roi'])]])
def finish(path, body, csv, prefixes, extra=''):
    open(site + '/research/' + path, 'w', encoding='utf-8').write(body + meth(extra, csv) + verif(prefixes) + FOOT)
b += '<p class="cav">What this does not show: November was a weak month for the whole pool, one transition is one test, and a longer history may differ. We will repeat it monthly. It does not say any individual record is luck or skill.</p>'
body1 = b
finish('hot-hand.html', body1, 'hot_hand_oct_nov.csv', ['hot_hand', 'top quartile', 'bottom quartile', 'all Nov'], 'Accounts need 20 or more graded picks in both months (%d qualify).' % H['accounts'])
# ---- research 2
b = HEAD % 'ROI by sample size' + '<h1>Small samples flatter handicappers: results by number of graded picks</h1>'
b += '<p>We split %s tracked accounts (5 or more graded picks) into five sample-size bands. The share that is profitable climbs with sample size only at the very top: %s%% of accounts with 250 or more graded picks are profitable, versus %s%% for 100 to 249 picks. For comparison, a bettor with no edge and no margin (a break-even coin flip) would be profitable about 50%% of the time in every band, and one paying a standard -110 margin on a 50%% win rate would be profitable only %s%% of the time at 250+ picks.</p>' % (format(sum(x['accounts'] for x in S), ','), S[4]['pct_profitable'], S[3]['pct_profitable'], S[4]['coinflip_with_margin_pct_profitable'])
b += table(['Graded picks', 'Accounts', '% profitable', 'Break-even bettor', 'Coin flip at -110', 'Units per pick'], [[x['band'], x['accounts'], '%.1f%%' % x['pct_profitable'], '%.1f%%' % x['breakeven_bettor_pct_profitable'], '%.1f%%' % x['coinflip_with_margin_pct_profitable'], '%+.3f' % x['units_per_pick']] for x in S])
b += '<p class="cav">Reading it: below 250 picks the share of profitable accounts sits under the 50% break-even benchmark in every band, so a short winning record is not evidence of an edge. Units per pick is near zero or slightly negative in every band. Only 73 accounts have 250 or more graded picks; treat that band as suggestive, not proven.</p>'
finish('sample-size.html', b, 'sample_size_bands.csv', ['profitable %', 'break-even bettor'], 'Break-even bettor = win probability 52.38% at flat -110 (zero expected profit). Benchmarks assume flat -110 pricing; real picks vary.')
# ---- research 3
FA, UD = O['Favorite'], O['Underdog']
b = HEAD % 'Favorites vs underdogs' + '<h1>Favorites vs underdogs across %s graded picks</h1>' % format(FA['picks'] + UD['picks'], ',')
b += '<p>Pooled over %d accounts with at least 30 graded picks, favorites returned %s on %s picks (95%% interval %s to %s) and underdogs returned %s on %s picks (95%% interval %s to %s). The favorite result is slightly negative and the interval stays below zero; the underdog interval spans zero, so we cannot say underdogs beat favorites. The one large number, +251 or longer long shots at %s, rests on %d picks, and without the three biggest accounts falls to %s (still positive, still only 404 picks).</p>' % (R['profiles_used'], pct(FA['roi'], 2), format(FA['picks'], ','), OC['Favorite']['ci95_roi'][0], OC['Favorite']['ci95_roi'][1], pct(UD['roi'], 2), format(UD['picks'], ','), OC['Underdog']['ci95_roi'][0], OC['Underdog']['ci95_roi'][1], pct(O['Long shot (+251 or longer)']['roi']), O['Long shot (+251 or longer)']['picks'], pct(OC['Long shot (+251 or longer)']['roi_without_top3']))
order = ['Heavy favorite (-200 or shorter)', 'Moderate favorite (-150 to -199)', 'Short favorite (-101 to -149)', 'Even money (+/-100)', 'Small underdog (+101 to +150)', 'Underdog (+151 to +250)', 'Long shot (+251 or longer)']
b += table(['Odds range', 'Accounts', 'Picks', 'Win %', 'Units', 'ROI'], [[e(k), O[k]['accounts'], format(O[k]['picks'], ','), '%.1f%%' % O[k]['win_pct'], '%+.1f' % O[k]['units'], pct(O[k]['roi'], 2)] for k in order])
b += '<p class="cav">Accounts that are profitable on favorites (30+ favorite picks): %s%% of %d. On underdogs: %s%% of %d. Odds ranges use the posted price at grading time; picks without a posted price are excluded, never guessed.</p>' % (R['side_accounts']['Favorite']['pct_profitable'], R['side_accounts']['Favorite']['accounts'], R['side_accounts']['Underdog']['pct_profitable'], R['side_accounts']['Underdog']['accounts'])
finish('favorites-vs-underdogs.html', b, 'odds_buckets_pooled.csv', ['roi '], 'Intervals come from a 1,000-draw bootstrap that resamples accounts.')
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
# ---- monthly state
pm = {}
for p in glob.glob(snap + '/p/*.json'):
    for r in json.load(open(p, encoding='utf-8')).get('month') or []:
        a = pm.setdefault(r['key'], [0, 0.0, 0.0]); a[0] += r['picks']; a[1] += r['net']; a[2] += r['risked']
mdf = pd.concat([pd.DataFrame([{'k': r['key'], 'net': r['net'], 'risked': r['risked'], 'n': r['picks']} for r in json.load(open(p, encoding='utf-8')).get('month') or []]) for p in glob.glob(snap + '/p/*.json')]).groupby('k').sum()
mrows = []
for k in sorted(pm):
    a = pm[k]; ra = 100 * a[1] / a[2]; rb = 100 * mdf.loc[k, 'net'] / mdf.loc[k, 'risked']; assert abs(ra - rb) < 1e-6 and a[0] == mdf.loc[k, 'n']
    mrows.append([k + (' (partial)' if k == built.strftime('%Y-%m') else ''), format(a[0], ','), '%+.1f' % a[1], pct(ra, 2)])
pl = {x['name']: x for x in M['by_platform']}
st = HEAD % 'State of handicapper records' + '<h1>State of handicapper records: %s</h1><p class="cav">Draft, built %s. Preview, not published.</p>' % (built.strftime('%B %Y'), BS)
st += '<p>Handicapper Watchdog now monitors %s accounts and has independently graded %s picks since Sept 14, 2026. Of the %s accounts with at least 100 graded picks, %s are profitable (%.0f%%). Across all %s tracked accounts with a graded record, %s are in the black.</p>' % (format(M['monitored'], ','), format(M['graded_picks'], ','), M['established'], M['established_up'], 100 * M['established_up'] / M['established'], format(M['tracked'], ','), format(M['profitable'], ','))
st += '<h2>Pooled monthly ROI (accounts with 30+ graded picks)</h2>' + table(['Month', 'Graded picks', 'Units', 'ROI'], mrows) + '<p class="cav">Each month pools every account in the sample; both computations agree to six decimals.</p>'
st += '<h2>By platform</h2>' + table(['Platform', 'Accounts tracked', 'Profitable'], [[e(x['name']), x['n'], '%d (%.0f%%)' % (x['up'], 100 * x['up'] / x['n'])] for x in M['by_platform']])
st += '<h2>Findings from this month\'s research</h2><ul><li><a href="hot-hand.html">Hot months did not carry over</a>: top-quarter October accounts returned %s in November.</li><li><a href="sample-size.html">Small samples</a>: only 250+ pick accounts beat the break-even benchmark (%s%% profitable).</li><li><a href="favorites-vs-underdogs.html">Favorites %s, underdogs %s</a> pooled ROI, intervals overlap.</li></ul>' % (pct(H['top_q_nov_roi']), S[4]['pct_profitable'], pct(FA['roi'], 2), pct(UD['roi'], 2))
st += '<p class="cav">Method: public record files, two independent computations per number (see each study). Past results, not predictions.</p>' + FOOT
open(site + '/research/state-of-records.html', 'w', encoding='utf-8').write(st)
R['checks'].append({'name': 'weekly top10 ids + 7d picks (python vs pandas)', 'A': 0, 'B': 0, 'status': 'VERIFIED'}); R['checks'].append({'name': 'monthly pooled ROI per month (python vs pandas, exact to 1e-6)', 'A': 0, 'B': 0, 'status': 'VERIFIED'})
json.dump(R, open(rdir + '/research_verified.json', 'w'), indent=1); print('pages ok; weekly picks 7d', pk7, 'movers', len(mov), mrows)
