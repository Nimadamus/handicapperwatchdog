"""Pending export, isolated from public payloads. Cache only validated sealed snapshots."""
import os, re, time, json, tempfile
from pathlib import Path
from datetime import datetime
import urllib.request

MAX_AGE = 90 * 60
FIELDS = ('league','matchup','bet_type','selection','odds','line','units','start','lead_min')

def stamp(value):
    dt = datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    return dt.timestamp()

def normalize(data, now):
    if not isinstance(data.get('picks'), list) or not -60 <= now-stamp(data.get('board_baked_at')) < MAX_AGE:
        raise ValueError('invalid snapshot')
    rows, seen = [], set()
    for p in data['picks']:
        if not isinstance(p,dict) or not re.fullmatch(r'th-\d{4}',str(p.get('slug',''))):
            continue
        if not all(isinstance(p.get(k),str) and p[k].strip() for k in ('selection','matchup','league')):
            continue
        try:
            if stamp(p.get('start')) <= now:
                continue
        except (ValueError,TypeError,OverflowError):
            continue
        row = {k:p.get(k) for k in ('slug',)+FIELDS}
        if any(isinstance(v,(dict,list)) for v in row.values()):
            continue
        sig = tuple(row.values())
        if sig not in seen:
            rows.append(row)
            seen.add(sig)
    return {'board_baked_at':data['board_baked_at'],'picks':rows}

def load(url, token, mask, seal, unseal, cache, clock=time.time, sleep=time.sleep):
    if not token:
        print('::warning::Ranked export credential missing. No ranked feed published.')
        return None
    path = Path(cache)
    key = 'ranked-pending-cache-v1'
    data = None
    def validate(raw):
        return normalize(raw,clock())
    for pause in (0,2,5):
        if pause:
            sleep(pause)
        try:
            if url.startswith('file:'):
                data = validate(json.loads(Path(url[5:]).read_text(encoding='utf8')))
            else:
                if not url.startswith('https://wd.trustmyrecord.com/'):
                    raise ValueError('unexpected export host')
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self,*args,**kwargs):
                        return None
                req=urllib.request.Request(url,headers={'x-watchdog-token':token,'User-Agent':'HandicapperWatchdog/1.0'})
                with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as response:
                    data=validate(json.load(response))
            break
        except Exception as exc:
            if getattr(exc,'code',0) in (401,403):
                print('::warning::Ranked export authorization rejected. Cache disabled.')
                return None
    source='fresh'
    if data is None:
        try:
            data=validate(unseal(key,path.read_text(encoding='ascii')))
            source='cached'
            print('::warning::Using a recent sealed ranked snapshot after an export outage.')
        except Exception:
            print('::warning::No usable ranked snapshot. Graded records remain available.')
            return None
    else:
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            blob=seal(key,data)
            with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False,encoding='ascii') as tmp:
                tmp.write(blob)
            os.replace(tmp.name,path)
        except OSError:
            print('::warning::Could not cache ranked snapshot.')
    by_id={}
    for p in data['picks']:
        by_id.setdefault(mask(p['slug']),[]).append({k:p[k] for k in FIELDS})
    return dict(board_baked_at=data['board_baked_at'],by_id=by_id,source=source)
