"""python tests/test_send_daily.py   (no network, sends nothing)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import send_daily as S

for d, today, want in [('Dec 7', '2026-12-07', True), ('Dec 6', '2026-12-07', False), ('Dec 10', '2026-12-07', True), ('Jan 2', '2026-12-30', True),
                       ('Dec 31', '2027-01-01', False), ('Sep 9', '2026-10-01', False), ('Feb 29', '2028-02-28', True), ('Tonight', '2026-12-07', True)]:
    assert S.still_open(d, today) is want, (d, today)
cons = {'sports': {'NFL': {'size': 100, 'consensus': [
    {'d': 'Dec 6', 'm': 'A vs B', 'side': 'A', 'n': 40, 'line': -3}, {'d': 'Dec 7', 'm': 'DAL vs SEA', 'side': 'SEA', 'n': 31, 'line': 6.5},
    {'d': 'Dec 7', 'm': 'DAL vs SEA', 'side': 'Under', 'n': 4, 'line': 51.5}, {'d': 'Dec 7', 'm': 'DAL vs SEA', 'side': 'DAL', 'n': 12, 'line': -6.5}]}}}
assert S.contest_part(cons, ['NFL', 'NBA'], 13, '2026-12-07') == 'NFL\n  SEA +6.5, DAL vs SEA: 31 of 100, 12 on the other side'
assert S.contest_part(cons, ['NFL'], 5, '2026-12-09') == ''
c = {'id': 'abcdef123', 'name': 'X', 'streak': -4}
row = {'d': '2026-12-06', 'r': 'L', 'pk': 'SEA \u22123', 'o': -110, 'm': 'DAL @ SEA', 'pl': -1}
t = S.account_part(c, [row, dict(row, d='2026-12-05'), dict(row, r=None)], {'streak': 4}, '2026-12-06')
assert 'Streak alert: 4 losses in a row' in t and t.count('Lost:') == 1 and 'SEA -3 (-110)' in t, t
assert 'Streak' not in S.account_part(c, [row], {'streak': 5}, '2026-12-06')
assert S.account_part(c, [row], {'results': False, 'streak': 5}, '2026-12-06') is None
assert S.account_part(c, [dict(row, d='2026-12-05')], {'streak': 1}, '2026-12-06') is None
import datetime as dt
from zoneinfo import ZoneInfo
PT = ZoneInfo('America/Los_Angeles')
for hm, want in [((7, 29), None), ((7, 30), 1800), ((7, 59), 60), ((8, 0), 0), ((10, 59), 0), ((11, 0), None), ((20, 0), None)]:
    assert S.wait_for(dt.datetime(2026, 12, 8, *hm, tzinfo=PT)) == want, hm
for d in ((2026, 12, 8), (2027, 7, 8)):   # the backup cron reaches the window in winter and in summer time
    cron = [(h, m) for h in (14, 15, 16, 17) for m in (35, 55)] + [(18, 15), (18, 35)]
    hits = [S.wait_for(dt.datetime(*d, h, m, tzinfo=dt.timezone.utc).astimezone(PT)) for h, m in cron]
    assert sum(x is not None for x in hits) >= 5, (d, hits)

# pending counts: fresh feed only, started games never counted, nothing but counts and names, both versions escaped
import time
NOW = dt.datetime(2026, 12, 26, 8, 0, tzinfo=PT).timestamp()
iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace('+00:00', 'Z')
pick = lambda i, h: {'id': i, 'start': iso(NOW + h * 3600), 'selection': 'SECRETSIDE -3', 'matchup': 'SECRETGAME', 'odds': -110}
feed = lambda age=0: {'baked_at': iso(NOW - age), 'picks': [pick('f1', 3), pick('f1', 40), pick('f1', -1), pick('w1', 5), pick('lose', 5), pick('small', 5)]}
idx = {c['id']: c for c in [{'id': 'f1', 'name': 'A <b>&', 'tier': 'established', 'units': -9, 'picks': 200}, {'id': 'w1', 'name': 'Winner', 'tier': 'established', 'units': 30, 'picks': 300},
                            {'id': 'lose', 'name': 'Loser', 'tier': 'established', 'units': -30, 'picks': 300}, {'id': 'small', 'name': 'Smallsample', 'tier': 'small', 'units': 5, 'picks': 9}]}
for age in (5401, 86400, -900):
    try: S.pending_feed(feed(age), NOW); raise SystemExit('a feed %s seconds old was used' % age)
    except ValueError: pass
P = S.pending_feed(feed(5000), NOW)
assert P['counts'] == {'f1': [2, 1], 'w1': [1, 1], 'lose': [1, 1], 'small': [1, 1]}, P
acct = {'id': 'a', 'follows': ['f1', 'gone', 'f1'], 'unsub': 'https://u/x?a=1&k=daily'}
text, page = S.mail_for(acct, idx, lambda i: [], None, '2026-12-26', '2026-12-25', P)
assert 'Accounts you follow: 2 live pending picks, 1 starting today' in text and '  A <b>&: 2 pending, 1 today' in text, text
assert 'Top profitable accounts, 100 or more graded picks each: 1 live pending pick, 1 starting today' in text, text
for v in (text, page):
    assert 'Loser' not in v and 'Smallsample' not in v and 'SECRET' not in v and '-110' not in v and 'pending-picks.html?show=profitable' in v
assert 'A &lt;b&gt;&amp;:' in page and '<b>' not in page and 'https://u/x?a=1&amp;k=daily' in page
assert not any(ch in text + page for ch in '\u2013\u2014') and 'Claude' not in text
assert S.mail_for(dict(acct, follows=[]), idx, lambda i: [], None, '2026-12-26', '2026-12-25', None) is None
assert S.mail_for(dict(acct, follows=[]), idx, lambda i: [], None, '2026-12-26', '2026-12-25', dict(P, counts={'lose': [1, 1]})) is None

# a whole scheduled run against a pretend API: nothing new is never sent, a failure is reported, the public log stays clean
import contextlib, io
def run(fail=False, old=False):
    posts, out = [], io.StringIO()
    accts = [{'id': 'acct_full1', 'follows': [], 'sports': ['NFL'], 'min_agree': 13, 'rules': {}, 'unsub': 'https://u/secret'},
             {'id': 'acct_empty', 'follows': [], 'sports': ['NHL'], 'min_agree': 13, 'rules': {}, 'unsub': 'https://u/secret'}]
    S.D.get = lambda u, h=None: {'accounts': accts} if '/daily/list' in u else {'cappers': []}
    def post(u, b, h):
        posts.append((u, b))
        if fail: raise OSError('refused')
    S.D.post, S.wait_for, S.still_open = post, (lambda now: 0), (lambda d, t: True)
    S.sealed = lambda secret, what, *a: (dict(cons, fetched_at=dt.datetime.now(dt.timezone.utc).isoformat()) if what == 'consensus'
                                         else {'baked_at': iso(time.time() - (9999 if old else 60)), 'picks': []})
    os.environ.update(ALERTS_TOKEN='t', HWD_PRO_KEY='k', GITHUB_ACTIONS='true'); sys.argv = ['x', '--scheduled']
    code = None
    with contextlib.redirect_stdout(out):
        try: S.main()
        except SystemExit as e: code = e.code
    return posts, out.getvalue() + str(code or ''), code
posts, log, code = run()
assert [b['id'] for _, b in posts] == ['acct_full1'] and posts[0][0].endswith('/api/daily/send') and not code, posts
assert log == 'finished\n', log
assert posts[0][1]['html'].startswith('<!doctype html>') and posts[0][1]['text']
posts, log, code = run(old=True)
assert len(posts) == 1 and log == 'pending pick counts left out: ValueError\nfinished\n', log
posts, log, code = run(fail=True)
assert code and 'acct' not in log and 'secret' not in log, log
sys.argv = ['x', '--dry-run']
try: S.main(); raise AssertionError('dry run allowed in a public log')
except SystemExit as e: assert 'public' in e.code
print('send_daily: ok')
