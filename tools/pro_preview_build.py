"""Assemble the Pro preview (impl-pro-1205). Never part of the production build.
Usage: python tools/pro_preview_build.py <sample_dir> <out_dir> [--pending]
Copies static files + real public sample data, injects the preview-only mock session (pro-mock.js).
--pending also writes pending-mock.json (FICTIONAL games, mock:true) and enables HWD_PENDING_REVIEW. Without it no pending file exists."""
import json, os, shutil, sys, re, glob
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
sample, out = os.path.abspath(args[0]), os.path.abspath(args[1])
pending = '--pending' in sys.argv
if os.path.isdir(out): shutil.rmtree(out)
os.makedirs(out + '/data/p')
COPY = ['style.css', 'home.css', 'app.js', 'pro.js', 'track.js', 'pricing.js', 'compare.js', 'pro-lib.js', 'pro-board.js', 'pro-desk.js', 'pro-board.css', 'pro-mock.js', 'favicon.svg', 'favicon.ico']
for f in COPY:
    if os.path.exists(os.path.join(root, f)): shutil.copy(os.path.join(root, f), out)
if pending: shutil.copy(os.path.join(root, 'pro-pending.js'), out)
inj = '<script src="pro-mock.js"></script>' + ('<script>window.HWD_PENDING_REVIEW=true;</script><script src="pro-pending.js"></script>' if pending else '')
b = open(os.path.join(root, 'pro-board.html'), encoding='utf-8').read()
assert '<!--PREVIEW_MOCK-->' in b
# pending-review script must load after pro-board.js, mock before it
mock_only = '<script src="pro-mock.js"></script>'
b = b.replace('<!--PREVIEW_MOCK-->', mock_only)
if pending: b = b.replace('<script src="pro-board.js"></script>', '<script src="pro-board.js"></script><script>window.HWD_PENDING_REVIEW=true;</script><script src="pro-pending.js"></script>')
open(out + '/pro-board.html', 'w', encoding='utf-8').write(b)
c = open(os.path.join(root, 'compare.html'), encoding='utf-8').read()
c = c.replace('<script src="compare.js"></script>', mock_only + '<script src="compare.js"></script>')
open(out + '/compare.html', 'w', encoding='utf-8').write(c)
shutil.copy(sample + '/index.json', out + '/data/index.json')
for f in glob.glob(sample + '/p/*.json'): shutil.copy(f, out + '/data/p/')
b = {}
for f in glob.glob(sample + '/p/*.json'):
    j = json.load(open(f, encoding='utf-8')); b[os.path.basename(f)[:-5]] = [r for r in (j.get('ledger') or []) if r.get('r') in ('W', 'L', 'P')]
json.dump(b, open(out + '/data/ledgers_preview.json', 'w'), separators=(',', ':'))
if pending:
    idx = json.load(open(sample + '/index.json', encoding='utf-8'))['cappers']
    est = [c for c in idx if c.get('tier') == 'established' and c.get('src') in ('X', 'Covers', 'Reddit', 'TheRX')]
    est.sort(key=lambda c: -(c.get('units') or 0))
    small = [c for c in idx if c.get('tier') == 'small' and c.get('src') == 'X'][0]
    nonlist = [c for c in idx if c.get('src') is None][:1]
    AS = '2026-12-05T18:00:00Z'
    def pk(i, cap, lg, mu, bt, sel, line, odds, start, posted, src='https://x.com/mock/status/%d', conf=0.97, **kw):
        d = dict(id='mock-%02d' % i, capper=cap['id'], league=lg, matchup=mu, bet_type=bt, selection=sel, line=line, odds=odds, units=1.0, start=start, posted_at=posted, source_post=src % i if '%d' in src else src, parse_confidence=conf, mock=True)
        d.update(kw); return d
    g1, g2, g3 = 'Mockville Foxes @ Testburg Owls', 'Sampleton Hawks @ Demo City Bears', 'Fictional Rams @ Placeholder Jets'
    A, B, C, D = est[0], est[1], est[2], est[3]
    picks = [
        pk(1, A, 'NFL', g1, 'spread', 'Testburg Owls', -3.5, -110, '2026-12-06T21:00:00Z', '2026-12-05T15:00:00Z'),
        pk(2, B, 'NFL', g1, 'spread', 'Testburg Owls', -3.0, -108, '2026-12-06T21:00:00Z', '2026-12-05T16:10:00Z'),
        pk(3, C, 'NFL', g1, 'total', 'Over', 44.5, -110, '2026-12-06T21:00:00Z', '2026-12-05T14:30:00Z'),
        pk(4, D, 'NBA', g2, 'total', 'Under', 221.5, -110, '2026-12-05T23:30:00Z', '2026-12-05T13:00:00Z'),
        pk(5, A, 'NBA', g2, 'spread', 'Demo City Bears', -2.5, -110, '2026-12-05T23:30:00Z', '2026-12-05T13:05:00Z'),
        pk(6, B, 'NBA', g2, 'spread', 'Demo City Bears', -2.5, -112, '2026-12-05T23:30:00Z', '2026-12-05T13:20:00Z'),
        # deliberately bad rows, each must be rejected
        pk(7, A, 'NFL', g3, 'spread', 'Fictional Rams', 6.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T10:00:00Z', conf=0.62),
        pk(8, B, 'NHL', 'Mock Stars @ Test Wings', 'moneyline', 'Test Wings', None, -130, '2026-12-05T15:00:00Z', '2026-12-05T09:00:00Z'),
        pk(9, C, 'NFL', g3, 'total', 'Over', 40.5, -110, '2026-12-06T18:00:00Z', '2026-12-03T08:00:00Z'),
        pk(10, D, 'NFL', g3, 'total', 'Under', 40.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z', src='https://t.me/mockchannel/10'),
        pk(11, A, 'NFL', g3, 'moneyline', 'Fictional Rams', None, 99999, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z'),
        pk(12, B, 'NFL', g3, 'spread', 'Placeholder Jets', -3.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z', held_for_review=True),
        pk(13, C, 'NFL', g3, 'spread', 'Placeholder Jets', -3.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z', screenshot='img/mock.png'),
        pk(14, small, 'NFL', g3, 'spread', 'Placeholder Jets', -3.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z'),
        pk(15, A, 'NFL', g1, 'moneyline', 'Testburg Owls', None, -170, '2026-12-06T21:00:00Z', '2026-12-05T15:05:00Z'),
        pk(16, C, 'NFL', g3, 'spread', 'Placeholder Jets', 55.5, -110, '2026-12-06T18:00:00Z', '2026-12-05T11:00:00Z'),
    ]
    json.dump({'mock': True, 'note': 'FICTIONAL games for design review. Not real picks. Preview only.', 'as_of': AS, 'picks': picks}, open(out + '/pending-mock.json', 'w'), indent=1)
print('built', out, 'pending' if pending else 'default', len(os.listdir(out + '/data/p')), 'profiles')
