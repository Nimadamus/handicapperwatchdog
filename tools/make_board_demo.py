"""One settled game for the public Betting Board demo (29 Dec 2026).

The game is not hand picked: it is the settled game with the most tracked handicappers in the last 90 days of the ledger.
Every pick our graded records hold on it is included, wins and losses, with each handicapper's record in that league as it
stood BEFORE the game's date, so the demo shows what a member would have seen before kickoff and then how it ended.

  python tools/make_board_demo.py <folder of opened ledgers: <profile id>.json> <site index.json> <league> "<Away @ Home>" <date> <start iso>

The folder holds member data, so it lives outside this public repo and is never committed. The output holds one finished game."""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, 'content', 'board-demo.json')


def before(ledger, league, day):
    """[picks, units, roi, win%, W-L(-P)] in one league from games dated before the day. None with no graded pick."""
    rows = [r for r in ledger if r['sp'] == league and (r['d'] or '9') < day and r['r'] in 'WLP' and r['r']]
    if not rows:
        return None
    w, l, p = (sum(r['r'] == x for r in rows) for x in 'WLP')
    net, risk = sum(r['pl'] or 0 for r in rows), sum(r['u'] or 0 for r in rows if r['r'] != 'P')   # same basis as the profile: a push risks nothing
    return [len(rows), round(net, 2), round(100 * net / risk, 1) if risk else None, round(100 * w / (w + l), 1) if w + l else None,
            '%d-%d' % (w, l) + ('-%d' % p if p else '')]


def build(folder, index, league, matchup, day, start):
    ctx, picks, finals = {c['id']: c for c in index['cappers']}, [], set()
    for name in sorted(os.listdir(folder)):
        cid = name[:-5]
        c = ctx.get(cid)
        if not name.endswith('.json') or not c:
            continue
        with open(os.path.join(folder, name), encoding='utf-8') as f:
            ledger = json.load(f)['ledger']
        for r in ledger:
            if r['m'] != matchup or r['d'] != day or r['sp'] != league:
                continue
            finals.add(r['f'])
            picks.append({'id': cid, 'name': c.get('name'), 'u': c.get('u'), 'src': c.get('src'), 'league': league, 'matchup': matchup,
                          'start': start, 'bet_type': r['mk'], 'selection': r['pk'].replace('\u2212', '-'), 'odds': r['o'], 'line': None,
                          'units': r['u'], 'lead': r['lead'], 'sport': before(ledger, league, day), 'r': r['r'], 'pl': r['pl']})
    if len(finals) != 1:
        raise SystemExit('the final is not the same on every row: %s' % finals)
    picks.sort(key=lambda p: (-(p['sport'][1] if p['sport'] else -1e9), p['id']))
    away, home = matchup.split(' @ ')
    return {'league': league, 'matchup': matchup, 'day': day, 'start': start, 'final': dict(zip((away, home), map(int, finals.pop().split('-')))),
            'accounts': len({p['id'] for p in picks}), 'picks': picks}


if __name__ == '__main__':
    folder, idx, league, matchup, day, start = sys.argv[1:7]
    with open(idx, encoding='utf-8') as f:
        d = build(folder, json.load(f), league, matchup, day, start)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
    w = sum(p['r'] == 'W' for p in d['picks'])
    print('board demo: %d picks, %d accounts, %d won, %d bytes' % (len(d['picks']), d['accounts'], w, os.path.getsize(OUT)))
