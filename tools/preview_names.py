"""Preview only. Maps local build ids to live ids and public names by matching (w,l,p,picks,units,last_pick) against the
public live data/index.json. Output goes OUTSIDE the repo. Used with HWD_PREVIEW_NAMES=1 (default off) and a fixed HWD_MASK_KEY."""
import json, os, sys, urllib.request
OUT = os.path.expanduser('~/hwd_growth_1130/impl/parity/names_overlay.json')
local = json.load(open(os.path.join(os.path.dirname(__file__), '..', '_site', 'data', 'index.json'), encoding='utf-8'))['cappers']
req = urllib.request.Request('https://handicapperwatchdog.com/data/index.json', headers={'User-Agent': 'Mozilla/5.0'})
live = json.load(urllib.request.urlopen(req, timeout=60))['cappers']
key = lambda c: (c['w'], c['l'], c['p'], c['picks'], round(float(c.get('units') or 0), 1), c.get('last_pick'), tuple(c.get('sports') or []), json.dumps(c.get('bs'), sort_keys=True))
by = {}
for c in live: by.setdefault(key(c), []).append(c)
PLAT = {'X': 'x', 'Reddit': 'reddit', 'Covers': 'covers', 'TheRX': 'therx', 'Sportsbook Review': 'sbr', 'Predictem': 'predictem'}
ids, names, amb, miss = {}, {}, 0, 0
for c in local:
    m = by.get(key(c), [])
    if len(m) != 1: amb += len(m) > 1; miss += len(m) == 0; continue
    L = m[0]; ids[c['id']] = L['id']
    if L.get('name') and PLAT.get(L.get('src')):
        h = L['name'].lstrip('@'); h = h[2:] if h.lower().startswith('u/') else h
        names[L['id']] = [PLAT[L['src']], h, L.get('link')]
json.dump({'ids': ids, 'names': names}, open(OUT, 'w'))
print('local', len(local), 'matched', len(ids), 'ambiguous', amb, 'unmatched', miss, 'named', len(names))
