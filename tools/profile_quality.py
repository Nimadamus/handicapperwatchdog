"""Quality gate for profile pages: which accounts may be indexable (HWD_PREVIEW_SEO=1 only; the default build never imports this).

Hard gates (all must hold), then a 0-100 score. A profile is indexable when gates pass and score >= PROMOTE.
Hysteresis: an account that was indexable last build stays indexable until its score falls below DEMOTE (or a gate fails),
so a profile near the line does not flip in and out of the index. Stale accounts fail the freshness gate and drop out by themselves.

  evaluate(r, pub, name, today, prior=False) -> dict(index, score, gates, parts, words)
  plan(index, load_pub, who, today, state=None) -> {id: decision}
CLI: python tools/profile_quality.py <index.json> <p_dir> [--today YYYY-MM-DD]   prints the threshold tables and distribution.
"""
import json
import math
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile_seo  # noqa: E402

def _stage_min():
    """min_picks of the current stage in tools/seo_rollout.json, only when that file says enabled (off by default)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'seo_rollout.json'), encoding='utf-8') as f:
            c = json.load(f)
        return int(c['stages'][int(c['current'])]['min_picks']) if c.get('enabled') else None
    except (OSError, ValueError, KeyError, IndexError):
        return None


MIN_PICKS = int(os.environ.get('HWD_SEO_MIN_PICKS') or _stage_min() or 75)  # hard gate: graded picks (stage set in seo_rollout.json: 200 now, then 100, 75, 50)
STALE_DAYS = 45         # hard gate: last graded pick no older than this
PROMOTE, DEMOTE = 70, 60
WEIGHTS = {'sample': 35, 'breadth': 15, 'fresh': 20, 'name': 10, 'prose': 10, 'accuracy': 10}


def _days(r, today):
    try:
        return (today - datetime.strptime(r['last_pick'][:10], '%Y-%m-%d').date()).days
    except (KeyError, TypeError, ValueError):
        return None


def evaluate(r, pub, name, today, prior=False, words=None):
    n = r.get('picks') or 0
    age = _days(r, today)
    has_pub = bool(pub) and bool(pub.get('detail'))
    gates = {
        'name_resolved': bool(name) and not str(name).startswith('#'),
        'min_picks': n >= MIN_PICKS,
        'fresh': age is not None and age <= STALE_DAYS,
        'detail_data': has_pub,
        'reconciled': has_pub and pub.get('reconciled') is not False,
    }
    sports = [x for x in (pub or {}).get('sports') or [] if (x.get('picks') or 0) >= 10]
    months = [x for x in (pub or {}).get('month') or [] if (x.get('picks') or 0) >= 10]
    if words is None and has_pub and r.get('name'):
        words = profile_seo.block(r, pub, name)['prose_words']
    words = words or 0
    s_sample = 35 if n >= 300 else 28 if n >= 100 else 20 if n >= 50 else 12 if n >= 30 else 6 if n >= 20 else 0
    s_breadth = (8 if len(sports) >= 3 else 5 if len(sports) == 2 else 2 if len(sports) == 1 else 0) + (7 if len(months) >= 3 else 4 if len(months) == 2 else 0)
    s_fresh = 0 if age is None else 20 if age <= 14 else 14 if age <= 30 else 6 if age <= 60 else 0
    s_name = 10 if gates['name_resolved'] else 0
    s_prose = 10 if words >= 200 else 6 if words >= 120 else 0
    s_acc = 10 if gates['reconciled'] and (pub or {}).get('status') in ('active', 'quiet') else 0
    parts = {'sample': s_sample, 'breadth': s_breadth, 'fresh': s_fresh, 'name': s_name, 'prose': s_prose, 'accuracy': s_acc}
    score = sum(parts.values())
    ok = all(gates.values())
    index = ok and (score >= (DEMOTE if prior else PROMOTE))
    return {'index': index, 'score': score, 'gates': gates, 'parts': parts, 'words': words, 'age': age,
            'failed': [k for k, v in gates.items() if not v]}


def plan(index, load_pub, who, today, state=None):
    state = state or {}
    out = {}
    for r in index:
        pub = load_pub(r['id']) if (r.get('picks') or 0) >= 20 else {}
        out[r['id']] = evaluate(r, pub, who(r), today, prior=bool(state.get(r['id'])))
    return out


def save_state(decisions, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({k: bool(v['index']) for k, v in decisions.items() if v['index']}, f, separators=(',', ':'), sort_keys=True)


def _table(rows, head):
    w = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    f = ' | '.join('%%-%ds' % x for x in w)
    return '\n'.join([f % tuple(head), '-+-'.join('-' * x for x in w)] + [f % tuple(map(str, r)) for r in rows])


def main():
    a = sys.argv[1:]
    idx_path, pdir = a[0], a[1]
    today = date.fromisoformat(a[a.index('--today') + 1]) if '--today' in a else date.today()
    rows = json.load(open(idx_path, encoding='utf-8'))['cappers']

    def load(cid):
        try:
            return json.load(open(os.path.join(pdir, cid + '.json'), encoding='utf-8'))
        except (OSError, ValueError):
            return {}
    who = lambda r: r.get('name') or '#' + r['id'][:6].upper()
    dec = plan(rows, load, who, today)
    print('profiles evaluated: %d  (today %s)' % (len(rows), today))
    named = [r for r in rows if not who(r).startswith('#')]
    print('name resolved: %d' % len(named))
    tbl = []
    for t in (20, 30, 50, 75, 100, 150, 200, 300):
        base = [r for r in rows if r['picks'] >= t]
        row = [t, len(base)]
        for lim in (14, 30, 45, 90):
            row.append(sum(1 for r in base if (_days(r, today) or 9999) <= lim and not who(r).startswith('#')))
        gated = sum(1 for r in base if dec[r['id']]['index'])
        row.append(gated)
        tbl.append(row)
    print('\nProfiles by minimum graded picks (named accounts, last pick within N days); last column = passes full gate+score:')
    print(_table(tbl, ['picks>=', 'all', 'fresh<=14d', '<=30d', '<=45d', '<=90d', 'gate+score']))
    print('\nCurrent production rule (picks>=100, named): %d' % sum(1 for r in rows if r['picks'] >= 100 and not who(r).startswith('#')))
    sc = [d['score'] for r in rows for d in [dec[r['id']]] if r['picks'] >= 20]
    bins = [(0, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]
    print('\nScore distribution (accounts with >=20 picks, n=%d):' % len(sc))
    print(_table([['%d-%d' % (lo, hi - 1), sum(1 for s in sc if lo <= s < hi)] for lo, hi in bins], ['score', 'accounts']))
    fails = {}
    for r in rows:
        if r['picks'] >= MIN_PICKS:
            for k in dec[r['id']]['failed']:
                fails[k] = fails.get(k, 0) + 1
    print('\nHard gate failures among accounts with >=%d picks: %s' % (MIN_PICKS, fails))
    wd = sorted(d['words'] for r in rows if r['picks'] >= 20 for d in [dec[r['id']]] if d['words'])
    if wd:
        print('Unique prose words (n=%d): min %d, median %d, max %d' % (len(wd), wd[0], wd[len(wd) // 2], wd[-1]))
    print('\nRule used (MIN_PICKS=%d, fresh<=%dd, score>=%d, demote<%d): %d profiles indexable' % (
        MIN_PICKS, STALE_DAYS, PROMOTE, DEMOTE, sum(1 for d in dec.values() if d['index'])))


if __name__ == '__main__':
    main()
