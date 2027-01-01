"""Parity test: 120 stratified synthetic ledgers; analytics.js (node) vs independent Python re-implementation, plus TMR anStreaks."""
import json, math, os, random, subprocess, sys, statistics, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
TMR = os.path.expanduser('~/tmrfe-watchdog-1204/pro/picks/index.html')
SPORTS = ['NFL', 'NBA', 'MLB', 'NHL', 'NCAAF', 'NCAAB', 'WNBA']
TEAMS = ['Falcons', 'Giants', 'Bears', 'Jets', 'Lions', 'Saints', 'Colts', 'Rams', 'Heat', 'Celtics']
STRATA = [('tiny', 3, 19), ('small', 20, 99), ('mid', 100, 300), ('large', 1000, 1600)]

def mk(seed, n, priced, clv, nsp):
    R = random.Random(seed); rows = []; sports = R.sample(SPORTS, nsp)
    import datetime; d0 = datetime.date(2026, 3, 1)
    for i in range(n):
        d = (d0 + datetime.timedelta(days=int(i * 270 / n))).isoformat()
        a, b = R.sample(TEAMS, 2); m = R.choice(['Spread', 'Total', 'Moneyline'])
        o = R.choice([-110, -110, -105, -120, 120, 150, -180, 210, -250, 300]) if priced else None
        r = R.choices(['W', 'L', 'P'], [.5, .46, .04])[0]
        if o is None: pl = 0; u = 0
        else:
            u = 1; pl = (o / 100 if o > 0 else 100 / -o) if r == 'W' else (-1 if r == 'L' else 0)
        pk = (R.choice(['Over 44.5', 'Under 44.5']) if m == 'Total' else a + (' -3.5' if m == 'Spread' else ' ML'))
        rows.append(dict(d=d, sp=R.choice(sports), m=a + ' @ ' + b, pk=pk, mk=m, o=o, u=u, r=r, pl=round(pl, 4), f=None, lead=None, clv=(R.random() * 2 - 1) if clv else None))
    rows.reverse(); return rows

def build():
    cases = []; k = 0
    for name, lo, hi in STRATA:
        for j in range(30):
            k += 1; R = random.Random(k)
            n = R.randint(lo, hi); priced = j % 5 != 4; clv = j % 3 == 0
            led = mk(k, n, priced, clv, 1 + j % 4)
            ds = sorted(x['d'] for x in led)
            cases.append(dict(id='%s%02d' % (name, j), stratum=name, priced=priced, clv=clv, ledger=led, from_=ds[len(ds) // 4], to=ds[3 * len(ds) // 4]))
    for c in cases: c['from'] = c.pop('from_')
    return cases

def ref(rows_newest_first):
    """independent: plain python, no shared code"""
    asc = sorted(reversed(rows_newest_first), key=lambda x: x['d'])
    return asc

def summ(rows):
    w = sum(1 for x in rows if x['r'] == 'W'); l = sum(1 for x in rows if x['r'] == 'L'); p = sum(1 for x in rows if x['r'] == 'P')
    pls = [x['pl'] for x in rows if x['u'] > 0]
    net = sum(x['pl'] for x in rows if x['r'] in 'WLP'); risked = sum(x['u'] for x in rows if x['u'] > 0)
    gw = sum(x['pl'] for x in rows if x['pl'] > 0); gl = -sum(x['pl'] for x in rows if x['pl'] < 0)
    od = [x['o'] for x in rows if x['o'] is not None]
    thin = bool(risked) and risked < len(rows) and (risked < 5 or risked * 2 < len(rows))
    return dict(picks=len(rows), w=w, l=l, p=p, net=net, gw=gw, gl=gl, od=od,
                roi=(100 * net / risked if (risked and not thin) else None), win=(100 * w / (w + l) if (w + l) else None),
                pf=(gw / gl if gl > 0 else None), big_win=max([x['pl'] for x in rows if x['r'] == 'W' and x['u'] > 0], default=None),
                big_loss=min([x['pl'] for x in rows if x['r'] == 'L' and x['u'] > 0], default=None))

def be(o):
    return 100 / (o + 100) if o > 0 else -o / (100 - o)

def close(a, b, tol=0.02):
    if a is None or b is None: return a is None and b is None
    return abs(a - b) <= tol * max(1, abs(b)) * 0 + tol

def main():
    cases = build(); tmp = os.path.join(HERE, 'out'); os.makedirs(tmp, exist_ok=True)
    inp, out = os.path.join(tmp, 'in.json'), os.path.join(tmp, 'out.json')
    json.dump(cases, open(inp, 'w'))
    r = subprocess.run(['node', os.path.join(HERE, 'harness.js'), inp, out, TMR], capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(2)
    tmr_on = json.loads(r.stdout.strip().splitlines()[-1])['tmr']
    res = {x['id']: x for x in json.load(open(out))}
    P = F = 0; fails = []
    def chk(name, ok, cid):
        nonlocal P, F
        if ok: P += 1
        else: F += 1; fails.append((cid, name))
    strata = {}
    for c in cases:
        x = res[c['id']]; asc = ref(c['ledger']); s = summ(asc); f = x['full']['summary']
        strata[c['stratum']] = strata.get(c['stratum'], 0) + 1
        # 1 sums / formulas
        chk('record', (f['w'], f['l'], f['p'], f['picks']) == (s['w'], s['l'], s['p'], s['picks']), c['id'])
        chk('net', abs(f['net'] - round(s['net'], 2)) <= 0.011, c['id'])
        chk('roi', close(f['roi'], s['roi'], 0.02), c['id'])
        chk('win', close(f['win_pct'], s['win'], 0.06), c['id'])
        chk('pf', (f['profit_factor'] is None and s['pf'] is None) or close(f['profit_factor'], s['pf'], 0.02), c['id'])
        chk('bigs', (f['big_win'] is None) == (s['big_win'] is None) and (s['big_win'] is None or abs(f['big_win'] - s['big_win']) < .011) and (s['big_loss'] is None or abs(f['big_loss'] - s['big_loss']) < .011), c['id'])
        chk('avg_odds', (f['avg_odds'] is None) == (not s['od']) and (not s['od'] or (abs(f['avg_odds']) >= 100 and abs(be(f['avg_odds']) - statistics.mean(map(be, s['od']))) <= 0.002)), c['id'])
        # 2 drawdown / streaks vs python and TMR
        cum = pk = 0; mdd = 0
        for y in asc:
            cum += y['pl']; pk = max(pk, cum); mdd = min(mdd, cum - pk)
        chk('maxdd', abs(x['full']['eq']['max_drawdown'] - mdd) < 0.011, c['id'])
        run = best = worst = 0
        for y in asc:
            if y['r'] == 'W': run = run + 1 if run > 0 else 1
            elif y['r'] == 'L': run = run - 1 if run < 0 else -1
            else: continue
            best = max(best, run); worst = min(worst, run)
        st = x['full']['streaks']; chk('streaks', (st['best'], st['worst'], st['cur']) == (best, worst, run), c['id'])
        if tmr_on and x['tmr']: chk('tmr_streaks', (x['tmr']['best'], x['tmr']['worst'], x['tmr']['cur']) == (st['best'], st['worst'], st['cur']), c['id'])
        # 3 date range
        rg = [y for y in asc if c['from'] <= y['d'] <= c['to']]; sr = summ(rg); fr = x['ranged']['summary']
        chk('range_n', x['nrange'] == len(rg) and fr['picks'] == len(rg) and (fr['w'], fr['l']) == (sr['w'], sr['l']), c['id'])
        chk('range_net', abs(fr['net'] - round(sr['net'], 2)) <= 0.011, c['id'])
        # 4 rolling window length rule
        dec = [y for y in asc if y['r'] in 'WL']; ro = x['full']['rolling']
        chk('rolling', (len(ro['pts']) == 0) if len(dec) < 25 else len(ro['pts']) > 0, c['id'])
        # 5 sanity: no NaN / undefined / negative sample
        flat = json.dumps(x); bad = ('NaN' in flat) or ('undefined' in flat) or ('Infinity' in flat)
        chk('no_nan', not bad, c['id'])
        chk('no_negative_sample', all(v >= 0 for v in (f['picks'], f['w'], f['l'], f['p'], f['unpriced'])) and all(g['picks'] >= 0 for g in x['full']['sport']), c['id'])
        chk('partition', sum(g['picks'] for g in x['full']['sport']) == len(asc) and sum(g['picks'] for g in x['full']['market']) == len(asc), c['id'])
        chk('stake_null', f['stake'] is None, c['id'])
        if not c['priced']: chk('unpriced_roi_units', f['net'] == 0 and f['avg_odds'] is None and f['roi'] is None, c['id'])
    # 6 "not posted" appears in explore.js and capper.js sources / headline
    src = open(os.path.join(ROOT, 'explore.js'), encoding='utf-8').read(); cap = open(os.path.join(ROOT, 'capper.js'), encoding='utf-8').read()
    chk('not_posted_explore', src.count('Not posted') >= 2, 'src'); chk('not_posted_capper', 'Not posted' in cap, 'src')
    print('cases=%d strata=%s tmr_streak_check=%s' % (len(cases), strata, tmr_on))
    print('PASS=%d FAIL=%d' % (P, F))
    for f in fails[:15]: print('FAIL', f)
    sys.exit(1 if F else 0)
main()
