"""Checks for sprint 2 (retention, readable addresses, search files).
Usage: HWD_PRO_KEY=<key the folder was built with> python tests/retention_sprint2.py <built site folder> [screenshot folder]

Files first (leaks, index gate, slugs, stubs, sitemap, llms.txt), then a browser pass in Chromium and WebKit against
backend/dev.mjs: the real API handler with a fake Stripe. Nothing outside this computer is contacted."""
import datetime
import glob
import json
import os
import re
import socket
import subprocess
import sys
import urllib.parse

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tools')]
import retention  # noqa: E402

SITE = os.path.abspath(sys.argv[1])
SHOTS = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None
WIDTHS = (375, 390, 430, 1440)
HOST = 'https://handicapperwatchdog.com/'
failed, passed = [], [0]


def check(ok, label):
    if ok:
        passed[0] += 1
    else:
        failed.append(label)
        print('FAIL', label[:400], flush=True)


def text(path):
    with open(os.path.join(SITE, path), encoding='utf-8') as f:
        return f.read()


def load(path):
    return json.loads(text(path))


INDEX = load('data/index.json')
ROWS = INDEX['cappers']


def page_of(c):
    return 'handicappers/%s/' % c['u'] if c.get('u') else 'handicappers/%s.html' % c['id']


def unseal(name, label):
    import build
    return build.unseal(label + '-' + text('data/x/' + name).split('.')[0], text('data/x/' + name).split('.')[1])


def files():
    pending = unseal('pending.bin', 'pending')['picks']
    check(len(pending) > 0, 'the sealed feed is empty: nothing to test')
    print('sealed pending picks', len(pending), 'on', len({p['id'] for p in pending}), 'accounts')
    # 1. No free file carries a pending pick, or a split that Pro pays for.
    names = {p['matchup'] for p in pending}
    scanned = 0
    for path in glob.glob(os.path.join(SITE, '**', '*'), recursive=True):
        rel = os.path.relpath(path, SITE).replace('\\', '/')
        if not os.path.isfile(path) or not rel.endswith(('.html', '.json', '.js', '.txt', '.xml', '.svg')):
            continue
        with open(path, encoding='utf-8') as f:
            body = f.read()
        scanned += 1
        if not rel.endswith('.html') or 'name="hwd-stub"' not in body[:4000]:
            hit = [m for m in names if m in body]
            if hit:   # the same teams met before: a finished game with a result is part of the free graded log
                rest = json.dumps({k: v for k, v in json.loads(body).items() if k != 'ledger'}) if rel.startswith('data/p/') else re.sub(r'<tr>(?:(?!</tr>).)*<td>(?:Win|Loss|Push)</td>(?:(?!</tr>).)*</tr>', '', body, flags=re.S)
                hit = [m for m in hit if m in rest]
            check(not hit, 'pending matchup in a public file: %s %s' % (rel, hit[:2]))
        if rel.startswith('data/p/'):
            prof = json.loads(body)
            check(not [k for k in retention.GATED_KEYS if prof.get(k)], 'gated split in ' + rel)
            check(len(prof.get('ledger') or []) <= 10, 'more than 10 picks in ' + rel)
            check(all(x.get('r') in ('W', 'L', 'P') for x in prof.get('ledger') or []), 'ungraded pick in ' + rel)
            check(set(prof.get('pend') or {}) <= {'n', 't', 'at'}, 'badge carries more than a count in ' + rel)
    print('public files scanned', scanned)

    # 2. Badge counts equal the sealed feed, on top profiles only, never zero.
    real = {}
    for p in pending:
        real[p['id']] = real.get(p['id'], 0) + 1
    top = retention.badge_ids(ROWS)
    badged = []
    for c in ROWS:
        prof = load('data/p/%s.json' % c['id']) if os.path.isfile(os.path.join(SITE, 'data/p/%s.json' % c['id'])) else {}
        if prof.get('pend'):
            badged.append(c)
            check(c['id'] in top and prof['pend']['n'] == real.get(c['id']) and prof['pend']['n'] >= prof['pend']['t'], 'badge count wrong ' + c['id'])
    check(sorted(c['id'] for c in badged) == sorted(i for i in top if real.get(i)), 'badges are not exactly the top 50 with real picks')
    print('badged profiles', [(c.get('name'), load('data/p/%s.json' % c['id'])['pend']) for c in badged])

    # 3. Readable addresses, a stub at every old one, and the 200 pick gate.
    sitemap = re.findall(r'<loc>(.*?)</loc>', text('sitemap.xml'))
    listed = {u[len(HOST):] for u in sitemap}
    check(len(listed) == len(sitemap), 'repeated address in the sitemap')
    check(not [u for u in listed if re.search(r'handicappers/[0-9a-f]{10}\.html', u)], 'old address in the sitemap')
    slugs = [c['u'] for c in ROWS if c.get('u')]
    check(len(slugs) == len(set(slugs)), 'two accounts share an address')
    indexed = 0
    for c in ROWS:
        rel = page_of(c)
        html = text(rel + 'index.html' if rel.endswith('/') else rel)
        if c.get('u'):
            old = text('handicappers/%s.html' % c['id'])
            want = HOST + rel
            check('name="hwd-stub"' in old and 'rel="canonical" href="%s"' % want in old and re.search(r'http-equiv="refresh" content="0; ?url=[^"]*%s"' % re.escape(c['u'] + '/'), old), 'stub wrong for ' + c['id'])
            check('rel="canonical" href="%s"' % want in html, 'canonical wrong on ' + rel)
        thin = bool(re.search(r'name="robots" content="noindex, ?follow', html))
        indexed += not thin
        check(thin == (rel not in listed), 'sitemap and robots disagree on ' + rel)
        if not thin:
            check(c['picks'] >= 200, '%s indexed on %s picks' % (rel, c['picks']))
        elif c['picks'] >= 200 and (datetime.date.today() - datetime.date.fromisoformat(c['last_pick'][:10])).days < 45:  # older than that is the quiet account gate
            check(False, '%s has %s picks and is not indexed' % (rel, c['picks']))
    print('profiles', len(ROWS), 'readable', len(slugs), 'indexed', indexed, 'sitemap', len(sitemap))

    # 4. llms.txt: the numbers are the index's own and every link opens.
    llms = text('llms.txt')
    check(llms.startswith('# Handicapper Watchdog') and '\n> ' in llms, 'llms.txt shape')
    links = re.findall(r'\]\((https://[^)]+)\)', llms)
    for u in links:
        if u.startswith(HOST):
            rel = urllib.parse.urlsplit(u).path.lstrip('/')
            rel = rel + 'index.html' if rel.endswith('/') or not rel else rel
            check(os.path.isfile(os.path.join(SITE, rel)), 'llms.txt link does not open: ' + u)
    check('{:,}'.format(sum(c['picks'] for c in ROWS)) in llms, 'llms.txt graded total differs from the index')
    print('llms.txt links', len(links))
    return badged, pending


def browser_pass(badged, pending):
    global CONTEST
    import build
    CONTEST = build.seal_daily('consensus', {'fetched_at': '2026-01-01T00:00:00+00:00', 'sports': {}})
    snow = next((c for c in ROWS if c.get('u') == 'snowspicks'), None)
    hot = badged[0] if badged else None
    ahead = next(c for c in ROWS if c.get('tier') == 'established' and c['units'] > 0 and c.get('u'))
    behind = next(c for c in ROWS if c['picks'] >= 200 and c['units'] < 0 and c.get('u'))
    thin = next(c for c in ROWS if 0 < c['picks'] < 20 and c.get('u'))
    chosen = [c for c in (snow, hot, ahead, behind, thin) if c]
    with sync_playwright() as p:
        for engine in os.environ.get('HWD_TEST_ENGINES', 'chromium webkit').split():
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            env = {k: v for k, v in os.environ.items() if not k.startswith(('STRIPE_', 'BREVO_', 'MAIL_'))}
            env.update(HWD_DEV_ROOT=SITE, HWD_DEV_LIFETIME='1')
            # One server per engine: the API limits how many checkouts one address may start.
            api = subprocess.Popen(['node', 'backend/dev.mjs', str(port)], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                assert b'dev server' in api.stdout.readline()
                b = getattr(p, engine).launch()
                for width in WIDTHS:
                    run(b, engine, width, 'http://localhost:%d/' % port, snow or ahead, hot, behind, chosen, pending)
                    print(engine, width, 'done,', len(failed), 'failed so far', flush=True)
                b.close()
            finally:
                api.kill()


def session(b, engine, width, base):
    """One visitor's browser on the test server, with the checks every page gets. Shared with sprint 3."""
    phone, tag = width < 700, '%s %d ' % (engine, width)
    ctx = b.new_context(viewport={'width': width, 'height': 844 if phone else 900}, is_mobile=phone, has_touch=phone,
                        device_scale_factor=2 if phone else 1)
    asked, jar = [], {}

    def route(r):
        url = r.request.url
        path = urllib.parse.urlsplit(url).path
        if path == '/api/pro/key' or path.startswith('/data/x/'):
            asked.append(path)
        if not url.startswith(base):
            if url.startswith(('data:', 'blob:')):
                return r.continue_()
            kind = r.request.resource_type
            return r.fulfill(status=200, body='', content_type='text/css' if kind == 'stylesheet' else 'text/javascript')
        if engine == 'webkit' and path.startswith(('/api/', '/__stripe/')):
            # The session cookie is Secure. WebKit drops it on plain http, so carry it here the way https would.
            head = dict(r.request.headers)
            if jar:
                head['cookie'] = '; '.join('%s=%s' % kv for kv in jar.items())
            got = r.fetch(headers=head, max_redirects=0)
            for h in got.headers_array:
                if h['name'].lower() == 'set-cookie':
                    k, v = h['value'].split(';')[0].split('=', 1)
                    jar[k] = v
            if 300 <= got.status < 400:   # the page after a redirect would skip this handler
                return r.fulfill(status=200, content_type='text/html', body='<script>location.replace(%s)</script>' % json.dumps(got.headers['location']))
            return r.fulfill(response=got)
        if path == '/data/x/consensus.bin' and not os.path.isfile(os.path.join(SITE, 'data/x/consensus.bin')):
            return r.fulfill(status=200, body=CONTEST)   # a preview build has no contest feed
        if path == '/track.js':
            return r.fulfill(status=200, body='', content_type='text/javascript')
        file = os.path.join(SITE, urllib.parse.unquote(path).lstrip('/'))
        if os.path.isdir(file):
            file = os.path.join(file, 'index.html')
        if engine == 'webkit' and file.endswith('.html') and os.path.isfile(file):
            # WebKit applies the page policy's https upgrade to localhost as well; the test server is plain http.
            with open(file, encoding='utf-8') as f:
                return r.fulfill(status=200, content_type='text/html; charset=utf-8', body=f.read().replace('upgrade-insecure-requests', ''))
        return r.continue_()
    ctx.route('**/*', route)

    def visit(path, wait=700):
        page = ctx.new_page()
        page.errors = []
        page.on('console', lambda m: page.errors.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        page.goto(base + path, wait_until='load')
        page.wait_for_timeout(wait)
        return page

    def sane(page, path):
        wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
        check(wide <= 0 and page.evaluate('innerWidth') == width, tag + path + ' sideways overflow %s' % wide)
        check(not page.errors, tag + path + ' console: ' + ' | '.join(page.errors)[:300])

    def shot(page, name, full=False):
        if SHOTS and engine == 'chromium' and width in (390, 1440):
            page.screenshot(path=os.path.join(SHOTS, '%s-%s.png' % (name, width)), full_page=full)

    def to(page, sel):
        page.locator(sel).first.evaluate("e=>window.scrollTo({top:e.getBoundingClientRect().top+scrollY-90,behavior:'instant'})")
        page.wait_for_timeout(350)

    def buy():
        """The real checkout handler with the fake Stripe. Ends on the new member's dashboard."""
        page = visit('pricing.html')
        page.fill('#buyerEmail', 'member%d@example.com' % width)
        page.click('[data-plan=monthly]')
        page.wait_for_url('**/__stripe/**')
        page.click('form button')
        page.wait_for_url('**/betting-board.html?welcome=1', timeout=15000)   # members land on the board first
        page.click('#bbWelcome a[href*="dashboard"]')
        page.wait_for_url('**/dashboard.html*', timeout=15000)
        page.wait_for_timeout(1500)
        return page
    return ctx, asked, visit, sane, shot, to, buy


def run(b, engine, width, base, main, hot, behind, chosen, pending):
    phone, tag = width < 700, '%s %d ' % (engine, width)
    ctx, asked, visit, sane, shot, to, buy = session(b, engine, width, base)

    # Signed out: records are open, splits and pending picks are not.
    for path in ['', 'pricing.html', 'account.html', 'cappers.html', 'top-picks.html', 'reviews/', 'reviews/wagertalk.html', 'pending-picks.html', 'handicappers/'] + [page_of(c) for c in chosen]:
        page = visit(path)
        sane(page, '/' + path)
        body = page.inner_text('body')
        check(not [1 for q in pending if q['matchup'] in body], tag + path + ' shows a pending pick to a visitor')
        if path == 'pricing.html':
            check(page.locator('#tmr').is_visible(), tag + 'no Trust My Record panel on pricing')
            shot(page, '08-pricing', True)
        page.close()
    check(not asked, tag + 'a visitor page asked for Pro data: %s' % asked[:3])

    page = visit(page_of(main))
    check(page.locator('#explore-lock').count() == 1, tag + 'no Pro lock on the profile')
    check(page.locator('#lrows tr').count() <= 10, tag + 'more than 10 picks for a visitor')
    check(page.evaluate("location.pathname") == '/' + page_of(main), tag + 'address changed')
    shot(page, '01-snowspicks-free')
    more = page.locator('#explore button:has-text("Show")')
    if phone and more.count() and not page.locator('#explore-lock').is_visible():
        more.first.click()
    check(page.locator('#explore-lock').is_visible(), tag + 'the Pro lock cannot be opened')
    to(page, '#explore-lock')
    shot(page, '02-snowspicks-pro-lock')
    to(page, '#graded-badge')
    code = page.input_value('#gradedCode')
    check('href="%s%s"' % (HOST, page_of(main)) in code and 'nofollow' not in code and 'badge.svg' in code, tag + 'badge code')
    shot(page, '05-graded-by-badge')
    # In page links keep the reader on the page although the page sits two folders deep.
    jump = page.evaluate("()=>[...document.querySelectorAll('a[href*=\"#\"]')].filter(a=>a.offsetParent&&a.getAttribute('href')[0]==='#').map(a=>new URL(a.href).pathname)")
    check(all(j == '/' + page_of(main) for j in jump), tag + 'in page links leave the page: %s' % sorted(set(jump))[:3])
    page.close()
    page = visit(page_of(behind))
    check(page.locator('#graded-badge').count() == 0, tag + 'losing record offers the badge')
    check(page.locator('.pendbadge').count() == (1 if load('data/p/%s.json' % behind['id']).get('pend') else 0), tag + 'badge without picks')
    page.close()
    if hot:
        page = visit(page_of(hot))
        pend = load('data/p/%s.json' % hot['id'])['pend']
        want = retention.badge_text(pend['n'], pend['t'])
        check(page.locator('.pendbadge').count() == 1 and want in page.locator('.pendbadge').inner_text(), tag + 'live badge missing: ' + want)
        check('pricing' in page.locator('.pendbadge').get_attribute('href'), tag + 'visitor badge does not go to pricing')
        shot(page, '03-live-pending-badge')
        page.close()
    page = visit('reviews/wagertalk.html')
    check(page.locator('.pendbadge').count() == 1, tag + 'review badge missing')
    shot(page, '07-review-badge')
    page.close()

    # The old address still opens the profile.
    page = ctx.new_page()
    page.goto(base + 'handicappers/%s.html' % main['id'], wait_until='load')
    page.wait_for_url('**/' + page_of(main), timeout=8000)
    page.wait_for_selector('h1.idc')
    page.close()

    # A buyer: real checkout handler, fake Stripe, then the pages a member sees first.
    page = buy()
    check(page.locator('a[href*="rankedPending"]').count() >= 1, tag + 'dashboard does not point a new member to pending picks')
    lead = page.locator('.pendlead')
    check(lead.count() == 1 and str(len(pending)) in lead.inner_text() and lead.bounding_box()['y'] < 500, tag + 'pending picks do not lead the dashboard')
    sane(page, 'member dashboard')
    shot(page, '04a-member-dashboard')
    page.close()
    page = visit('top-picks.html#rankedPending', 1200)
    page.wait_for_selector('#rankedPending article', timeout=10000)
    shown = page.locator('#rankedPending article').count()
    left = sum(1 for q in pending if q['start'] > page.evaluate('new Date().toISOString()'))
    check(shown == left > 0, tag + 'member sees %d of %d pending picks' % (shown, left))
    sane(page, 'member picks')
    to(page, '#rankedPending')
    shot(page, '04-member-pending-picks')
    page.close()
    page = visit(page_of(main), 1500)
    page.wait_for_function("!document.querySelector('#explore-lock')", timeout=10000)
    check(page.locator('#explore-lock').count() == 0, tag + 'member still sees the lock')
    sane(page, 'member profile')
    shot(page, '06-member-profile-splits', True)
    page.close()
    page = visit('account.html', 1200)
    sane(page, 'member account')
    shot(page, '09-account')
    page.close()

    ctx.close()


if __name__ == '__main__':
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
    os.chdir(ROOT)
    found = files()
    if '--files' not in sys.argv:
        browser_pass(*found)
    print('passed', passed[0], 'failed', len(failed))
    sys.exit(1 if failed else 0)
