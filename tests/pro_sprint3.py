"""Sprint 3 (26 Dec 2026): pending pick filters and the Pro morning email, on a built site with the real API and a fake Stripe.

  HWD_PRO_KEY=<build key> python tests/pro_sprint3.py <built site> [screenshot folder]
Every expected row and count is worked out here from the sealed feed, not read from the page.
"""
import datetime, json, os, re, socket, subprocess, sys, time, urllib.request
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools')]
import retention_sprint2 as B
import send_daily as S
from playwright.sync_api import sync_playwright

check, WIDTHS = B.check, (375, 390, 430, 1440)
KEEP = {'all': lambda p: True, 'established': lambda p: p['cpicks'] >= 100, 'profitable': lambda p: p['cpicks'] >= 100 and p['cu'] > 0}
KEYS = {'time': lambda p: 0, 'units': lambda p: -p['cu'] if p['cu'] is not None else 1e9, 'roi': lambda p: -p['croi'] if p['croi'] is not None else 1e9}


def want(pending, show, sort, league=''):
    now = time.time()
    rows = [p for p in pending if S.R.stamp(p['start']) > now and KEEP[show](p) and (not league or p['league'] == league)]
    return sorted(rows, key=lambda p: (KEYS[sort](p), S.R.stamp(p['start'])))


def shown(page):
    return page.evaluate("()=>[...document.querySelectorAll('#rankedPending article')].map(a=>[a.querySelector('b').textContent,a.querySelector('span').textContent,a.querySelector('a').getAttribute('href')])")


def same(page, tag, pending, show, sort, league=''):
    rows, got = want(pending, show, sort, league), shown(page)
    path = lambda p: 'handicappers/' + (p['u'] + '/' if p.get('u') else p['id'] + '.html')
    check(len(got) == len(rows), tag + '%s %s %s: %d rows, expected %d' % (show, sort, league, len(got), len(rows)))
    check(sorted((g[0], g[2]) for g in got) == sorted((p['matchup'], path(p)) for p in rows), tag + '%s %s %s: other picks than expected' % (show, sort, league))
    at = {}
    for p in rows:
        at.setdefault((p['matchup'], path(p)), []).append((KEYS[sort](p), S.R.stamp(p['start'])))
    order = [min(at.get((g[0], g[2]), [(0, 0)]))[0] if sort != 'time' else min(at.get((g[0], g[2]), [(0, 0)]))[1] for g in got]
    check(order == sorted(order), tag + '%s %s %s: wrong order' % (show, sort, league))


def visitor(b, engine, width, base, pending):
    tag = '%s %d visitor ' % (engine, width)
    ctx, asked, visit, sane, shot, to, buy = B.session(b, engine, width, base)
    for path in ('pending-picks.html', 'pending-picks.html?show=profitable&sort=units', 'top-picks.html?show=profitable', 'pricing.html', 'account.html'):
        page = visit(path)
        sane(page, path)
        body = page.content()
        check(not [1 for q in pending if q['matchup'] in body], tag + path + ' carries a pending pick')
        check(page.locator('#rankedPending article').count() == 0 and page.locator('.rpShow').count() == 0, tag + path + ' shows the board')
        if path.startswith('pending'):
            check(page.locator('.lockpanel').is_visible() and page.inner_text('#pendingCta') == 'Unlock Watchdog Pro', tag + 'lock is gone')
            if '?' not in path:
                shot(page, 'S3-05-visitor-still-locked')
        page.close()
    check(not asked, tag + 'asked for Pro data %s' % asked[:3])
    ctx.close()


def member(b, engine, width, base, pending):
    tag = '%s %d ' % (engine, width)
    ctx, asked, visit, sane, shot, to, buy = B.session(b, engine, width, base)
    page = buy()
    sane(page, 'dashboard')
    page.close()
    page = visit('pending-picks.html')
    page.wait_for_selector('#rankedPending article', timeout=10000)
    check(not page.locator('.lockpanel').is_visible(), tag + 'member still sees the lock')
    same(page, tag, pending, 'all', 'time')
    for show in KEEP:
        n = page.locator('[data-show=%s] b' % show).inner_text().replace(',', '')
        check(int(n) == len(want(pending, show, 'time')), tag + show + ' count on the button is ' + n)
    small = page.evaluate("()=>[...document.querySelectorAll('.rpShow button,.rpBar button,.rpBar select')].map(e=>e.getBoundingClientRect().height)")
    check(min(small) >= 44, tag + 'control under 44px: %s' % small)
    to(page, '#rankedPending')
    shot(page, 'S3-01-all-tracked')
    for show in ('established', 'profitable'):
        page.click('[data-show=%s]' % show)
        check(page.get_attribute('[data-show=%s]' % show, 'aria-pressed') == 'true' and page.locator('.rpShow [aria-pressed=true]').count() == 1, tag + 'pressed state')
        check(page.evaluate('document.activeElement.dataset.show') == show, tag + 'keyboard focus lost')
        for sort in KEYS:
            page.select_option('[data-sort]', sort)
            same(page, tag, pending, show, sort)
            sane(page, 'board %s %s' % (show, sort))
        page.select_option('[data-sort]', 'units')
        to(page, '#rankedPending')
        shot(page, 'S3-02-established' if show == 'established' else 'S3-03-profitable-by-units')
    low = page.evaluate("()=>[...document.querySelectorAll('#rankedPending article')].filter(a=>/small sample|-\\d[\\d.,]* units|No graded/.test(a.textContent)).length")
    check(low == 0, tag + '%d losing or small sample accounts under Profitable' % low)
    league = want(pending, 'profitable', 'units')[0]['league'] if want(pending, 'profitable', 'units') else pending[0]['league']
    page.locator('#rankedPending select').first.select_option(league)
    same(page, tag, pending, 'profitable', 'units', league)
    page.close()
    page = visit('pending-picks.html')   # the choice is remembered, the sport is not
    page.wait_for_selector('#rankedPending [data-sort]', timeout=10000)
    same(page, tag, pending, 'profitable', 'units')
    page.close()
    page = visit('top-picks.html?show=all&sort=roi#rankedPending', 1200)   # a link decides over the remembered choice
    page.wait_for_selector('#rankedPending article', timeout=10000)
    same(page, tag, pending, 'all', 'roi')
    sane(page, 'top picks')
    page.close()
    page = visit('dashboard.html#settings', 1500)
    sane(page, 'dashboard settings')
    page.close()
    ctx.close()


def post(url, body, head):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST', headers={'content-type': 'application/json', **head})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def email(base, pending):
    """The whole morning run against the local API: listed by default, mailed once, off means off, no pick in it."""
    head = {'x-alerts-token': 'dev_alerts_token'}
    day = str(datetime.datetime.now(S.ZoneInfo('America/Los_Angeles')).date())
    due = S.D.get(base + 'api/daily/list?day=' + day, head)['accounts']
    check(len(due) == len(WIDTHS), 'members listed: %d' % len(due))
    check(not [1 for a in due if 'email' in a or '@' in json.dumps(a)], 'an address left the API')
    feed = B.unseal('pending.bin', 'pending')
    now = time.time()
    pend = S.pending_feed(feed, now)
    by_id = {c['id']: c for c in B.ROWS}
    live = want(pending, 'all', 'time')
    count = lambda ids: (sum(p['id'] in ids for p in live), sum(p['id'] in ids and S.R.stamp(p['start']) < S.R.tonight_end(now) for p in live))
    follows = list(dict.fromkeys(p['id'] for p in live))[:3]
    top = [c['id'] for c in sorted((c for c in B.ROWS if c['picks'] >= 100 and c['units'] > 0), key=lambda c: -c['units'])[:50]]
    for i, a in enumerate(due):
        a = dict(a, follows=follows)
        got = S.mail_for(a, by_id, lambda i: [], None, day, day, pend)
        check(bool(got), 'no email although picks are pending')
        text, page = got
        if not i:
            check('Accounts you follow: ' + S.tally(*count(set(follows))) in text, 'followed counts wrong')
            check('graded picks each: ' + S.tally(*count(set(top))) in text, 'leader counts wrong')
            for p in pending:
                for v in (p['matchup'], p['selection']):
                    check(len(v) < 6 or v not in text and S.html.escape(v) not in page, 'a pick is in the email')
            print(text)
            if B.SHOTS:
                # The picture shows the 8 AM send: the same board, with the clock moved to the next one.
                eight = datetime.datetime.fromtimestamp(now, S.ZoneInfo('America/Los_Angeles')).replace(hour=8, minute=0, second=0, microsecond=0)
                eight += datetime.timedelta(days=eight.timestamp() < now)
                later = S.pending_feed(dict(feed, baked_at=eight.isoformat()), eight.timestamp())
                open(os.path.join(B.SHOTS, 'S3-email.html'), 'w', encoding='utf-8').write(S.mail_for(a, by_id, lambda i: [], None, str(eight.date()), str(eight.date()), later)[1])
        body = {'day': day, 'id': a['id'], 'text': text, 'html': page}
        first, second = (post(base + 'api/daily/send', body, head) for _ in (0, 1))
        check(first.get('sent') is True and second.get('sent') is False, 'dedupe: %s %s' % (first, second))
    mails = [m for m in json.load(urllib.request.urlopen(base + 'api/dev/mails'))['mails'] if 'daily summary' in m['subject']]
    check(len(mails) == len({m['to'] for m in mails}) == len(due) and all(m.get('html') for m in mails), 'mails sent: %d' % len(mails))
    check(all(m['text'].count('Handicapper Watchdog\n1 Test Street, PO Box 0') == 1 and m['html'].count('Handicapper Watchdog<br>1 Test Street, PO Box 0') == 1 for m in mails), 'mailing address in every footer')
    check(not S.D.get(base + 'api/daily/list?day=' + day, head)['accounts'], 'listed again after sending')


def main():
    if B.SHOTS:
        os.makedirs(B.SHOTS, exist_ok=True)
    os.chdir(B.ROOT)
    import build
    B.CONTEST = build.seal_daily('consensus', {'fetched_at': '2026-01-01T00:00:00+00:00', 'sports': {}})
    pending = B.files()[1]
    with sync_playwright() as p:
        for engine in os.environ.get('HWD_TEST_ENGINES', 'chromium webkit').split():
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            env = {k: v for k, v in os.environ.items() if not k.startswith(('STRIPE_', 'BREVO_', 'MAIL_'))}
            env.update(HWD_DEV_ROOT=B.SITE, HWD_DEV_LIFETIME='1', HWD_DEV_MORNING='default')
            api = subprocess.Popen(['node', 'backend/dev.mjs', str(port)], cwd=B.ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                assert b'dev server' in api.stdout.readline()
                base = 'http://localhost:%d/' % port
                b = getattr(p, engine).launch()
                for width in WIDTHS:
                    visitor(b, engine, width, base, pending)
                    member(b, engine, width, base, pending)
                    print(engine, width, 'done,', len(B.failed), 'failed so far', flush=True)
                email(base, pending)
                b.close()
            finally:
                api.kill()
        if B.SHOTS:
            b = p.chromium.launch()
            for width in (390, 1440):
                page = b.new_page(viewport={'width': width, 'height': 900}, device_scale_factor=2 if width < 700 else 1)
                page.goto('file:///' + os.path.join(os.path.abspath(B.SHOTS), 'S3-email.html').replace(os.sep, '/'))
                check(page.evaluate('document.documentElement.scrollWidth') <= width, 'email wider than %d' % width)
                page.screenshot(path=os.path.join(B.SHOTS, 'S3-04-morning-email-%d.png' % width), full_page=True)
            b.close()
    print('passed', B.passed[0], 'failed', len(B.failed))
    sys.exit(1 if B.failed else 0)


if __name__ == '__main__':
    main()
