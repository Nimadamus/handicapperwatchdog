"""Pending export, isolated from public payloads. Only a snapshot fetched in this build is ever published."""
import math, re, time, json
from pathlib import Path
from datetime import datetime, timezone
import urllib.request

MAX_AGE = 90 * 60
FIELDS = ('league','matchup','bet_type','selection','odds','line','units','start','posted_at')
# Keys the Watchdog export sends for one pick. A pick carrying anything else is dropped, so a new private field can never ride along.
SOURCE = ('slug','league','matchup','bet_type','selection','odds','line','units','start','lead_min')

def stamp(value):
    dt = datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    return dt.timestamp()

def normalize(data, now):
    """The same open picks the TMR Pro Board shows: unflagged by the Watchdog, not started, one row per handicapper and bet.
    Prices are as posted by the handicapper. Nothing here compares them with a sportsbook, and the page says so."""
    if data.get('schema') not in (None,1) or not isinstance(data.get('picks'), list) or not -60 <= now-stamp(data.get('board_baked_at')) < MAX_AGE:
        raise ValueError('invalid snapshot')
    rows, seen = [], set()
    for p in data['picks']:
        if not isinstance(p,dict) or set(p)-set(SOURCE) or not re.fullmatch(r'th-\d{4}',str(p.get('slug',''))):
            continue
        if not all(isinstance(p.get(k),str) and p[k].strip() for k in ('selection','matchup','league','bet_type')):
            continue
        try:
            start,lead,odds,line,units=stamp(p.get('start')),p.get('lead_min'),p.get('odds'),p.get('line'),p.get('units')
            if start<=now:continue
            if odds is not None and (type(odds) not in (int,float) or not 100<=abs(odds)<100000):continue
            if line is not None and (type(line) not in (int,float) or not math.isfinite(line)):continue
            if units is not None and (type(units) not in (int,float) or not 0<units<=1000):continue
            if lead is not None and (type(lead) not in (int,float) or not math.isfinite(lead)):continue
            if any(len(p[k])>150 or re.search(r'https?://|@\w|[<>]',p[k],re.I) for k in ('league','matchup','selection','bet_type')):
                continue
        except (ValueError,TypeError,OverflowError):
            continue
        row = {k:p.get(k) for k in ('slug',)+FIELDS}
        row['posted_at'] = None if lead is None else datetime.fromtimestamp(min(start-lead*60,now),timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sig = tuple(str(p.get(k)).strip().lower() for k in ('slug','league','matchup','bet_type','selection','line','start'))
        if sig not in seen:
            rows.append(row)
            seen.add(sig)
    if len(rows)!=len(data['picks']):
        print('Pending export rows not published (invalid, duplicate or started):',len(data['picks'])-len(rows))
    return {'board_baked_at':data['board_baked_at'],'picks':rows}

def load(url, token, mask, seal, unseal, cache, clock=time.time, sleep=time.sleep):
    if not token:
        print('::warning::Ranked export credential missing. No ranked feed published.')
        return None
    path = Path(cache)
    key = 'ranked-pending-cache-v2'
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
            if getattr(exc,'code',0) in (401,403,503) or (isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError)):
                print('::warning::Ranked export unavailable or unverified. No ranked feed published.')
                return None
    if data is None:
        # Never publish an older snapshot: a pick removed or edited at the source must not stay visible through an outage.
        print('::warning::Ranked export unavailable. No ranked feed published. Graded records remain available.')
        return None
    source='fresh'
    try:
        if path.exists():path.unlink()
    except OSError:
        pass
    by_id={}
    for p in data['picks']:
        by_id.setdefault(mask(p['slug']),[]).append({k:p[k] for k in FIELDS})
    return dict(board_baked_at=data['board_baked_at'],by_id=by_id,source=source)
