"""Simulated record changes against the quality gate (no build, read only).  python tools/seo_gate_sim.py <index.json> <p_dir> [--today YYYY-MM-DD] [--state <tmp state file>]
Proves: accounts promote by themselves as records grow, demote when stale or when reconciliation fails, and hysteresis keeps accounts near the line stable."""
import copy
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile_quality as pq  # noqa: E402


def main():
    idx = json.load(open(sys.argv[1], encoding='utf-8'))['cappers']
    pdir = sys.argv[2]
    today = datetime.strptime(sys.argv[sys.argv.index('--today') + 1], '%Y-%m-%d').date() if '--today' in sys.argv else date.today()
    cache = {}

    def load(cid):
        if cid not in cache:
            try:
                cache[cid] = json.load(open(os.path.join(pdir, cid + '.json'), encoding='utf-8'))
            except OSError:
                cache[cid] = {}
        return cache[cid]
    who = lambda r: r.get('name') or '#' + r['id'][:6].upper()
    out = []
    P = out.append
    state_path = os.path.join(tempfile.mkdtemp(), 'seo_index_state.json')
    base = pq.plan(idx, load, who, today, {})
    pq.save_state(base, state_path)
    state = json.load(open(state_path, encoding='utf-8'))
    n0 = sum(1 for d in base.values() if d['index'])
    P('BASE today=%s MIN_PICKS=%d promote>=%d demote<%d: %d indexable; state file round trip keeps %d' % (today, pq.MIN_PICKS, pq.PROMOTE, pq.DEMOTE, n0, len(state)))
    # T1 growth: accounts below the pick floor whose every other gate holds
    cand = []
    for r in idx:
        n = r.get('picks') or 0
        if 50 <= n < pq.MIN_PICKS and (pq.evaluate(r, load(r['id']), who(r), today)['failed'] == ['min_picks']):
            cand.append(r)
    for grow_to in (pq.MIN_PICKS, 100, 300):
        up = 0
        for r in cand:
            r2 = copy.deepcopy(r)
            r2['picks'] = max(r2['picks'], grow_to)
            if pq.evaluate(r2, load(r['id']), who(r2), today)['index']:
                up += 1
        P('T1 growth: %d accounts blocked only by the pick floor; if each reaches %d graded picks, %d become indexable on their own (the rest stay out on score)' % (len(cand), grow_to, up))
    # T2 staleness
    for days in (30, 46, 90):
        t = today + timedelta(days=days)
        now = pq.plan(idx, load, who, t, state)
        P('T2 stale: %d days with no new picks: %d of the %d indexable accounts remain (those that posted in the last 45 days)' % (days, sum(1 for d in now.values() if d['index']), n0))
    # T3 hysteresis
    t = today + timedelta(days=20)
    with_state = pq.plan(idx, load, who, t, state)
    no_state = pq.plan(idx, load, who, t, {})
    keep = [i for i, d in with_state.items() if d['index'] and not no_state[i]['index']]
    P('T3 hysteresis at +20 days: %d accounts sit between demote and promote; kept because they were indexable, %d; a fresh gate without memory would have dropped them' % (len(keep), len(keep)))
    # T4 reconciliation failure
    ids = [i for i, d in base.items() if d['index']][:25]
    bad = 0
    for i in ids:
        p2 = copy.deepcopy(load(i))
        p2['reconciled'] = False
        r = next(x for x in idx if x['id'] == i)
        if not pq.evaluate(r, p2, who(r), today, prior=True)['index']:
            bad += 1
    P('T4 reconciliation failure: %d of %d indexable accounts are dropped at once when their ledger stops reconciling' % (bad, len(ids)))
    # T5 stages
    for m in (100, 75, 50):
        pq.MIN_PICKS = m
        P('T5 stage min_picks=%d: %d indexable' % (m, sum(1 for d in pq.plan(idx, load, who, today, {}).values() if d['index'])))
    print('\n'.join(out))


if __name__ == '__main__':
    main()
