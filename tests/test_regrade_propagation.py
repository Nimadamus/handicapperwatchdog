"""python tests/test_regrade_propagation.py   A corrected grade or a void reaches every published view of an account, and
old research never overrides the current record. Runs the real build on made up accounts, offline, in a temp folder."""
import base64, gzip, hashlib, json, os, sys, tempfile

os.environ.update(HWD_PRO_KEY='test-pro-key', HWD_MASK_KEY='test-mask-key', HWD_OPEN_PICKS='0', HWD_NAMES='0')
for k in ('HWD_EXPORT_TOKEN', 'HWD_PENDING_FEED', 'HWD_BOARD', 'HWD_CONV', 'HWD_PREVIEW_SEO', 'HWD_PREVIEW_EMBED', 'HWD_PREVIEW_NAMES'):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import build as B
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def history(results):
    """results oldest first; returned newest first, as the tracker lists it."""
    return [{'game': '2026-11-%02dT20:00:00Z' % (i + 1), 'posted': '2026-11-%02dT10:00:00Z' % (i + 1), 'sport': 'NFL' if i % 2 else 'NBA',
             'matchup': 'A at B', 'pick': 'A -3', 'market': 'spread', 'odds': -110, 'risk': 1.1, 'result': r,
             'pl': {'won': 1.0, 'lost': -1.1, 'push': 0.0}[r]} for i, r in enumerate(results)][::-1]


def research(results):
    h = history(results)
    a = B.agg(h)
    return {'history': h, 'generated_at': '2026-12-01T00:00:00Z', 'overview': dict(a, streaks=B.streaks(h[::-1]))}


def row(slug, results):
    a = B.agg(history(results))
    sports = {}
    for sp in ('NFL', 'NBA'):
        s = B.agg([h for h in history(results) if h['sport'] == sp])
        sports[sp] = {'record': '%d-%d-%d' % (s['w'], s['l'], s['p']), 'graded': s['picks'], 'units': s['net'], 'win_rate': s['win_pct']}
    return {'slug': slug, 'source': 'x', 'record': '%d-%d-%d' % (a['w'], a['l'], a['p']), 'graded': a['picks'], 'units': a['net'],
            'win_rate': a['win_pct'], 'by_sport': sports, 'last_pick_at': '2026-11-%02dT10:00:00Z' % len(results),
            'streak': (lambda c: int(c[1:]) * (1 if c[0] == 'W' else -1))(B.streaks(history(results)[::-1])['current'])}


OLD = ['won'] * 8 + ['lost'] * 4
REGRADED = ['won'] * 7 + ['lost'] * 5          # one win corrected to a loss
VOIDED = REGRADED[1:]                          # then one win voided
SWAPPED = ['lost'] + VOIDED[1:-1] + ['won']      # two corrections that leave the totals unchanged
FILLER = ['won', 'lost']
state = {'board': OLD, 'research': OLD}
tmp = tempfile.mkdtemp()
B.SITE, B.CACHE = os.path.join(tmp, 'site'), os.path.join(tmp, 'cache', 'profiles')
# Freeze the fixture's build date. Its historical November picks must be in range.
B.BUILD_AT = B.datetime.fromisoformat('2026-12-01T00:00:00+00:00')
B.BUILD_DAY = B.BUILD_AT.astimezone(B.PT).date()
B.get = lambda url: ''
B.live_stats = lambda: None
B.stamp_public_pages = lambda site: None                      # editorial pages are not what this checks
B.extract = lambda html, var: {'handicappers': [row('target', state['board'])] + [row('f%d' % i, FILLER) for i in range(120)]}
B.fetch_research = lambda slug: research(state['research'] if slug == 'target' else FILLER)
B.time.sleep = lambda s: None
ID = B.mask('target')


def sealed(name, label):
    text = open(os.path.join(B.SITE, 'data', 'x', name), encoding='utf-8').read().strip()
    day, text = text.split('.', 1)   # sealed with a daily key
    label += '-' + day
    raw = base64.b64decode(text)
    data = AESGCM(B.pro_key(label)).decrypt(raw[:12], raw[12:], None)
    return json.loads(gzip.decompress(data) if data[:2] == b'\x1f\x8b' else data)


def built(board, res):
    state.update(board=board, research=res)
    B.main()
    index = json.load(open(os.path.join(B.SITE, 'data', 'index.json'), encoding='utf-8'))
    s = next(c for c in index['cappers'] if c['id'] == ID)
    prof = json.load(open(os.path.join(B.SITE, 'data', 'p', ID + '.json'), encoding='utf-8'))
    return s, prof, sealed('board.bin', 'board')['cube']


def check_published(board, res):
    s, prof, cube = built(board, res)
    want = B.agg(history(board))
    rec = (want['w'], want['l'], want['p'])
    assert (s['w'], s['l'], s['p'], s['picks']) == rec + (want['picks'],), s
    assert abs(s['units'] - want['net']) < 0.01 and not s.get('basic'), s
    assert prof['detail'] and (prof['overview']['w'], prof['overview']['l'], prof['overview']['p']) == rec
    for part in (prof['sports'] if prof.get('sports') else [], prof.get('markets') or []):
        assert not part or sum(r['w'] for r in part) == want['w'], part
    assert sum(d['overall']['w'] for d in prof['sport_detail'].values()) == want['w']
    assert sum(d['overall']['l'] for d in prof['sport_detail'].values()) == want['l']
    assert abs(prof['curve'][-1] - want['net']) < 0.01
    k = cube[ID]['k'].values()                                       # dashboard rankings and watchlist windows
    assert (sum(a[0] for a in k), sum(a[1] for a in k)) == (want['w'], want['l'])
    ledger = sealed(ID + '.bin', 'capper:' + ID)['ledger']           # Pro pick log
    cut = B.window_cut(30)                                           # one "Last 30 days" on profile, rankings and dashboard
    d30 = [r for r in ledger if r['d'] >= cut]
    n30 = round(sum(float(r['pl']) for r in d30), 2)
    assert prof['summary']['r30']['picks'] == s['r30']['picks'] == len(d30) and abs(s['r30']['net'] - n30) < 0.01, (s['r30'], n30)
    assert abs(sum(a[11] for a in cube[ID]['k'].values()) - n30) < 0.01
    assert [sum(r['r'] == c for r in ledger) for c in 'WLP'] == list(rec)


def check_held(board, res):
    s, prof, cube = built(board, res)
    want = B.agg(history(board))
    assert (s['w'], s['l'], s['p'], s['picks']) == (want['w'], want['l'], want['p'], want['picks']), s
    assert sum(v[0] for v in s['bs'].values()) <= want['picks']
    assert s['basic'] == 1 and prof['detail'] is False and prof['reason'] == 'updating', prof
    assert ID not in cube and not os.path.exists(os.path.join(B.SITE, 'data', 'x', ID + '.bin'))


check_published(OLD, OLD)
check_held(REGRADED, OLD)          # correction on the board, research not rebuilt yet: no old breakdown anywhere
check_published(REGRADED, REGRADED)  # read again on the very next build, no waiting for the daily refresh
check_held(VOIDED, REGRADED)       # a void must not be undone by research that still counts the pick
check_published(VOIDED, VOIDED)
check_held(SWAPPED, VOIDED)        # same totals, different grades: still held until read again
check_published(SWAPPED, SWAPPED)
print('regrade propagation: ok')

# Same builder and masked public IDs, independent of the contest source.
from pathlib import Path
from tools.check_pending_build import check as verify_ranked
slug = 'th-1003'
B.extract = lambda html, var: {'handicappers': [row(slug, OLD)] + [row('f%d' % i, FILLER) for i in range(120)]}
B.fetch_research = lambda key: research(OLD if key == slug else FILLER)
export = Path(tmp) / 'export.json'
now = B.datetime.now(B.timezone.utc)
item = dict(slug=slug, league='NFL', matchup='Fixture only', selection='SealedMarker', start=(now+B.timedelta(hours=2)).isoformat())
export.write_text(json.dumps(dict(board_baked_at=now.isoformat(), picks=[item, dict(item,slug='th-9999')])))
B.EXPORT_URL, B.EXPORT_TOKEN = 'file:'+str(export), 'fixture'
os.environ['HWD_PENDING_FEED']='1'
for expected in ('fresh','cached'):
    B.main()
    site=Path(B.SITE)
    verify_ranked(site, expected=='fresh')
    batch=sealed('pending.bin','pending')
    assert batch['source']==expected and len(batch['picks'])==1
    assert batch['picks'][0]['id']==B.mask(slug) and 'slug' not in batch['picks'][0]
    assert all(b'SealedMarker' not in f.read_bytes() for f in site.rglob('*') if f.is_file())
    export.write_text('unavailable')
print('ranked build isolation: ok')
