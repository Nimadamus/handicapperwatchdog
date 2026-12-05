"""Fetch public HWD data (index + profile JSONs) into a local snapshot. Read only, polite (4 threads)."""
import json, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
OUT = sys.argv[1]; MIN = int(sys.argv[2]) if len(sys.argv) > 2 else 30
H = {'User-Agent': 'HandicapperWatchdog-research/1.0 (+https://handicapperwatchdog.com)'}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60).read()
os.makedirs(OUT + '/p', exist_ok=True)
raw = get('https://handicapperwatchdog.com/data/index.json')
open(OUT + '/index.json', 'wb').write(raw)
idx = json.loads(raw)
ids = [c['id'] for c in idx['cappers'] if c.get('profile') and c['picks'] >= MIN]
print(len(ids), 'profiles to fetch')
def one(i):
    f = f'{OUT}/p/{i}.json'
    if os.path.exists(f): return 0
    try: open(f, 'wb').write(get(f'https://handicapperwatchdog.com/data/p/{i}.json')); return 0
    except Exception as e: return 1
with ThreadPoolExecutor(4) as ex: bad = sum(ex.map(one, ids))
print('failed', bad)
