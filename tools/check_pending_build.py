"""Verify the encrypted build without logging individual picks, account names or keys."""
from pathlib import Path
import json,re,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import build
from tools.ranked_pending import stamp,MAX_AGE
def check(site,strict=False):
    meta=json.loads((site/'data/index.json').read_text(encoding='utf8'))['meta']['pro']
    f=site/'data/x/pending.bin'
    if not meta.get('pending_feed'):
        if f.exists() or strict:
            raise ValueError('Fresh ranked export required. Check HWD_EXPORT_TOKEN and source availability.')
        print('::warning::Ranked feed unavailable. No old artifact published.')
        return
    day,blob=f.read_text(encoding='ascii').strip().split('.')
    batch=build.unseal('pending-'+day,blob)
    if strict and batch['source']!='fresh':
        raise ValueError('Release check requires direct source access, not a cache hit.')
    if batch['baked_at']!=meta['pending_baked_at'] or not -60<=time.time()-stamp(batch['baked_at'])<MAX_AGE+1800:
        raise ValueError('Snapshot time is invalid')
    if len(batch['picks'])!=meta['pending_count']:
        raise ValueError('Feed count mismatch')
    for p in batch['picks']:
        if not re.fullmatch(r'[a-f0-9]{10}',str(p.get('id'))) or type(p.get('cpicks')) is not int:
            raise ValueError('Pending row is not tied to a tracked account')
        if not p.get('selection') or not p.get('matchup') or not p.get('league') or not stamp(p['start']) or any(x in p for x in ('slug','post_text','account_id','lead_min')):
            raise ValueError('Unexpected ranked row')
    live=site/'data/x/live.bin'   # the records file behind the live board: sealed, current and able to name every listed account
    if live.exists():
        day,blob=live.read_text(encoding='ascii').strip().split('.')
        known={x.split(' ',2)[1] for x in build.unseal('live-'+day,blob)['rows'].split('\n') if x}
        if {p['id'] for p in batch['picks']}-known:
            raise ValueError('Records file does not cover the board')
    if strict:
        from tools.ranked_pending import FIELDS
        source = build.fetch_pending()
        if not source or source['source']!='fresh' or time.time()-stamp(source['board_baked_at'])>900:
            raise ValueError('No current confirmation from the ranked source')
        current = {(cid,)+tuple(row.get(k) for k in FIELDS if k!='posted_at')
                   for cid,rows in source['by_id'].items() for row in rows}
        if not batch['picks']:
            raise ValueError('No active ranked rows to confirm')
        for row in batch['picks']:
            key = (row['id'],)+tuple(row.get(k) for k in FIELDS if k!='posted_at')
            if key not in current or stamp(row['start'])<=time.time():
                raise ValueError('Ranked row no longer matches the current source')
    print('Ranked feed verified:',batch['source'],len(batch['picks']),'eligible rows')
if __name__=='__main__':check(Path('_site'),'--require-fresh' in sys.argv)
