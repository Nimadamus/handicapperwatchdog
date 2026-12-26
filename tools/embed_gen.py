"""Write embed/d/<id>.json (one tiny public JSON per tracked profile) from data/index.json. No private fields; ids are the public masked ids.
usage: embed_gen.py <site_dir>   (reads <site_dir>/data/index.json, writes <site_dir>/embed/d/*.json)"""
import json, os, sys
from datetime import datetime, timezone
try:
    from zoneinfo import ZoneInfo
    PT = ZoneInfo('America/Los_Angeles')
except Exception:
    PT = timezone.utc
site = sys.argv[1]
idx = json.load(open(os.path.join(site, 'data/index.json'), encoding='utf-8'))
built = datetime.fromisoformat(idx['meta']['built_at']).astimezone(PT).strftime('%b %d, %Y %I:%M %p')
out = os.path.join(site, 'embed/d'); os.makedirs(out, exist_ok=True); n = 0
for c in idx['cappers']:
    if not c.get('profile') or c['picks'] < 20: continue  # file count: Pages caps at 20,000 files
    d = {'id': c['id'], 'u': c.get('u'), 'name': c.get('name'), 'src': c.get('src'), 'w': c['w'], 'l': c['l'], 'p': c['p'], 'picks': c['picks'],
         'units': c['units'], 'roi': c['roi'], 'win_pct': c['win_pct'], 'tier': c['tier'], 'asof': built}
    json.dump(d, open(os.path.join(out, c['id'] + '.json'), 'w'), separators=(',', ':')); n += 1
print('wrote', n)
