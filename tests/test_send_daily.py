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

# a whole scheduled run against a pretend API: nothing new is never sent, a failure is reported, the public log stays clean
import contextlib, io
def run(fail=False):
    posts, out = [], io.StringIO()
    accts = [{'id': 'acct_full1', 'follows': [], 'sports': ['NFL'], 'min_agree': 13, 'rules': {}, 'unsub': 'https://u/secret'},
             {'id': 'acct_empty', 'follows': [], 'sports': ['NHL'], 'min_agree': 13, 'rules': {}, 'unsub': 'https://u/secret'}]
    S.D.get = lambda u, h=None: {'accounts': accts} if '/daily/list' in u else {'cappers': []}
    def post(u, b, h):
        posts.append((u, b))
        if fail: raise OSError('refused')
    S.D.post, S.wait_for, S.still_open = post, (lambda now: 0), (lambda d, t: True)
    S.sealed = lambda *a: dict(cons, fetched_at=dt.datetime.now(dt.timezone.utc).isoformat())
    os.environ.update(ALERTS_TOKEN='t', HWD_PRO_KEY='k', GITHUB_ACTIONS='true'); sys.argv = ['x', '--scheduled']
    code = None
    with contextlib.redirect_stdout(out):
        try: S.main()
        except SystemExit as e: code = e.code
    return posts, out.getvalue() + str(code or ''), code
posts, log, code = run()
assert [b['id'] for _, b in posts] == ['acct_full1'] and posts[0][0].endswith('/api/daily/send') and not code, posts
assert log == 'finished\n', log
posts, log, code = run(fail=True)
assert code and 'acct' not in log and 'secret' not in log, log
sys.argv = ['x', '--dry-run']
try: S.main(); raise AssertionError('dry run allowed in a public log')
except SystemExit as e: assert 'public' in e.code
print('send_daily: ok')
