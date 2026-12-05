"""Fetch the PUBLIC sample used by the Pro preview: data/index.json plus data/p/<id>.json for every established account.
Read only GETs of public files. Usage: python tools/pro_sample.py <out_dir> [tier,tier]"""
import json, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
out = sys.argv[1]; tiers = (sys.argv[2] if len(sys.argv) > 2 else 'established').split(',')
B = 'https://handicapperwatchdog.com/data/'
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'HWD-pro-preview-sample/1'}), timeout=60) as r: return r.read()
os.makedirs(out + '/p', exist_ok=True)
raw = get(B + 'index.json'); open(out + '/index.json', 'wb').write(raw)
ids = [c['id'] for c in json.loads(raw)['cappers'] if c['tier'] in tiers and c.get('profile')]
def one(i):
    try: open(f'{out}/p/{i}.json', 'wb').write(get(f'{B}p/{i}.json')); return 1
    except Exception as e: print('miss', i, e); return 0
with ThreadPoolExecutor(4) as ex: n = sum(ex.map(one, ids))
print('fetched', n, 'of', len(ids))
