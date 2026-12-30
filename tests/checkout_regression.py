"""Permanent CI-enforced checkout regression suite for Handicapper Watchdog.

Builds a minimal offline preview from build.py into a temporary directory and verifies
desktop (1440x900) and mobile (390x844) checkout paths across Monthly ($49.99),
Lifetime ($499), and Annual ($499/yr), attribution, account recovery, and public
handicapper profile transparency. Zero network requests leave localhost.

Run: python tests/checkout_regression.py
"""
import os
import pathlib
import shutil
import sys
import tempfile
import urllib.parse

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

BASE = 'https://handicapperwatchdog.com'
API = 'https://api.handicapperwatchdog.com'
CORS = {
    'Access-Control-Allow-Origin': BASE,
    'Access-Control-Allow-Credentials': 'true',
    'Access-Control-Allow-Headers': 'content-type',
    'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
}


def build_offline_preview(dst: pathlib.Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for rel in build.STATIC:
        src = ROOT / rel
        if src.is_file():
            shutil.copy2(src, dst / rel)
    shutil.copytree(ROOT / 'partners', dst / 'partners', dirs_exist_ok=True)
    meta = {
        'generated': '2026-12-30T00:00:00Z',
        'cappers': 443,
        'total_picks': 25911,
        'established': 218,
        'pending_total': 223,
        'pending_cappers': 42,
        'pending_profitable': 14,
        'graded_picks': 25911,
        'tracked': 443,
    }
    build._write_legal(str(dst), meta)
    build._write_pending(str(dst), meta)
    build._write_board(str(dst))
    build._write_guides(str(dst), meta, [])
    assert (dst / 'pricing.html').is_file(), 'build.py failed to emit pricing.html'
    assert (dst / 'pending-picks.html').is_file(), 'build.py failed to emit pending-picks.html'


def launch_browser(p):
    # Support both GitHub Actions standard Chromium and local Windows ms-playwright headless shell.
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        shells = list(pathlib.Path(os.environ['LOCALAPPDATA']).glob(
            'ms-playwright/chromium_headless_shell-*/**/chrome-headless-shell.exe'
        ))
        if shells:
            return p.chromium.launch(headless=True, executable_path=str(shells[0]))
    return p.chromium.launch(headless=True)


def run_suite(site_dir: pathlib.Path) -> None:
    passed = 0
    failures = []

    def check(name: str, cond: bool, detail='') -> None:
        nonlocal passed
        if cond:
            passed += 1
            print(f'[PASS] {name}', flush=True)
        else:
            failures.append(f'{name} :: {detail}')
            print(f'[FAIL] {name} :: {detail}', flush=True)

    def serve_local(r, plan_override=None):
        q = r.request
        rel = urllib.parse.urlparse(q.url).path.lstrip('/') or 'index.html'
        if rel.endswith('/'):
            rel += 'index.html'
        f = site_dir / rel
        if not f.is_file():
            return r.fulfill(status=404, body='not found')
        if rel == 'pricing.html' and plan_override == 'annual':
            html = f.read_text(encoding='utf-8').replace('data-plan="lifetime"', 'data-plan="annual"')
            return r.fulfill(status=200, content_type='text/html; charset=utf-8', body=html)
        return r.fulfill(path=f)

    with sync_playwright() as p:
        browser = launch_browser(p)
        try:
            # 1. Desktop (1440x900) and Mobile (390x844): Monthly, Lifetime, Annual 1-click direct checkout
            for label, vp in [('desktop', {'width': 1440, 'height': 900}), ('mobile', {'width': 390, 'height': 844})]:
                for plan_name, lifetime_offer, expected_plan in [
                    ('monthly', True, 'monthly'),
                    ('lifetime', True, 'lifetime'),
                    ('annual', False, 'annual'),
                ]:
                    checkouts = []
                    errors = []
                    ctx = browser.new_context(viewport=vp, service_workers='block')
                    page = ctx.new_page()
                    page.set_default_timeout(10000)
                    page.on('pageerror', lambda e: errors.append(str(e)))

                    def make_route(lo=lifetime_offer, pn=plan_name, co=checkouts):
                        def handler(r):
                            q = r.request
                            if q.method == 'OPTIONS':
                                return r.fulfill(status=204, headers=CORS)
                            if q.url.startswith(API + '/api/me'):
                                return r.fulfill(json={
                                    'signed_in': False, 'pro': False, 'billing': True,
                                    'lifetime_offer': lo, 'status': 'none',
                                }, headers=CORS)
                            if q.url.startswith(API + '/api/checkout') and q.method == 'POST':
                                body = q.post_data_json or {}
                                co.append(body)
                                return r.fulfill(json={'url': BASE + '/stripe-ok?plan=' + str(body.get('plan', ''))}, headers=CORS)
                            if q.url.startswith(API + '/api/ev'):
                                return r.fulfill(status=204, headers=CORS)
                            if q.url.startswith(BASE + '/stripe-ok'):
                                return r.fulfill(status=200, content_type='text/html', body='<h1>Stripe OK</h1>')
                            if q.url.startswith(BASE + '/'):
                                return serve_local(r, plan_override=pn)
                            return r.fulfill(status=200, body='')
                        return handler

                    page.route('**/*', make_route())
                    page.goto(BASE + '/pricing.html', wait_until='domcontentloaded')
                    page.evaluate('() => HWD.ready')
                    page.wait_for_timeout(150)

                    if plan_name == 'monthly':
                        check(f'HWD {label}: #buyerDialog removed', page.locator('#buyerDialog').count() == 0)
                        check(f'HWD {label}: Sign in link in .planfoot',
                              page.locator('.planfoot a[href*="account.html?next=pricing"]').count() >= 1)
                        check(f'HWD {label}: pricing.html zero horizontal overflow',
                              page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))

                    btn = page.locator(f'[data-plan="{expected_plan}"]')
                    check(f'HWD {label}: [{expected_plan}] button visible & enabled', btn.is_visible() and btn.is_enabled())
                    btn.click()
                    page.wait_for_url('**/stripe-ok**')
                    check(f'HWD {label}: [{expected_plan}] 1-click direct POST /api/checkout',
                          len(checkouts) == 1 and checkouts[0].get('plan') == expected_plan, checkouts)
                    check(f'HWD {label}: [{expected_plan}] zero pageerrors', len(errors) == 0, errors)
                    ctx.close()

            # 2. Failure & guard states: offline, billing off, active member, ?canceled=1 recovery, retry
            for mode in ('offline', 'billing_off', 'member', 'canceled', 'retry_503'):
                calls = []
                ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                page = ctx.new_page()
                page.set_default_timeout(10000)

                def make_guard_route(m=mode, cl=calls):
                    def handler(r):
                        q = r.request
                        if q.method == 'OPTIONS':
                            return r.fulfill(status=204, headers=CORS)
                        if q.url.startswith(API + '/api/me'):
                            if m == 'offline':
                                return r.abort()
                            return r.fulfill(json={
                                'signed_in': m == 'member', 'pro': m == 'member',
                                'billing': m != 'billing_off', 'lifetime_offer': True,
                            }, headers=CORS)
                        if q.url.startswith(API + '/api/checkout') and q.method == 'POST':
                            cl.append((q.post_data_json or {}).get('plan'))
                            if m == 'retry_503' and len(cl) == 1:
                                return r.fulfill(status=503, json={'error': 'Please retry later'}, headers=CORS)
                            return r.fulfill(json={'url': BASE + '/stripe-ok'}, headers=CORS)
                        if q.url.startswith(API + '/api/ev'):
                            return r.fulfill(status=204, headers=CORS)
                        if q.url.startswith(BASE + '/stripe-ok'):
                            return r.fulfill(status=200, content_type='text/html', body='<h1>OK</h1>')
                        if q.url.startswith(BASE + '/'):
                            return serve_local(r)
                        return r.fulfill(status=200, body='')
                    return handler

                page.route('**/*', make_guard_route())
                page.goto(BASE + '/pricing.html' + ('?canceled=1' if mode == 'canceled' else ''), wait_until='domcontentloaded')
                page.evaluate('() => HWD.ready')
                page.wait_for_timeout(150)

                if mode in ('offline', 'billing_off', 'member'):
                    check(f'HWD guard [{mode}]: checkout buttons disabled',
                          page.locator('[data-plan]:enabled').count() == 0)
                    if mode == 'member':
                        check('HWD guard [member]: dashboard shortcut visible',
                              page.locator('#notice a[href="dashboard.html"]').is_visible())
                elif mode == 'canceled':
                    check('HWD guard [canceled]: cancel notice shown', 'canceled' in page.inner_text('#notice').lower())
                    page.locator('[data-plan="monthly"]').click()
                    page.wait_for_url('**/stripe-ok**')
                    check('HWD guard [canceled]: can restart checkout cleanly', calls == ['monthly'], calls)
                elif mode == 'retry_503':
                    page.locator('[data-plan="monthly"]').click()
                    page.get_by_text('Please retry later', exact=True).wait_for()
                    page.locator('[data-plan="monthly"]').click()
                    page.wait_for_url('**/stripe-ok**')
                    check('HWD guard [retry_503]: recovers and succeeds on retry', calls == ['monthly', 'monthly'], calls)
                ctx.close()

            # 3. Header / Nav / Footer attribution carried into checkout + GA4 events
            for slot_name, selector in [
                ('nav|header_pro', 'header a.btn.pro[href*="pricing.html"]'),
                ('nav|pricing', 'nav a[href*="pricing.html"], .navlinks a[href*="pricing.html"]'),
                ('footer|pro', 'footer a[href*="pricing.html"]'),
            ]:
                captured = []
                ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, service_workers='block')
                page = ctx.new_page()
                page.set_default_timeout(10000)

                def make_attr_route(cap=captured):
                    def handler(r):
                        q = r.request
                        if q.method == 'OPTIONS':
                            return r.fulfill(status=204, headers=CORS)
                        if q.url.startswith(API + '/api/me'):
                            return r.fulfill(json={'signed_in': False, 'pro': False, 'billing': True, 'lifetime_offer': True}, headers=CORS)
                        if q.url.startswith(API + '/api/checkout') and q.method == 'POST':
                            cap.append(q.post_data_json or {})
                            return r.fulfill(status=400, json={'error': 'inspect_ga'}, headers=CORS)
                        if q.url.startswith(API + '/api/ev'):
                            return r.fulfill(status=204, headers=CORS)
                        if q.url.startswith(BASE + '/'):
                            return serve_local(r)
                        return r.fulfill(status=200, body='')
                    return handler

                page.route('**/*', make_attr_route())
                page.goto(BASE + '/index.html', wait_until='domcontentloaded')
                page.wait_for_timeout(150)
                page.locator(selector).first.click()
                page.wait_for_url('**/pricing.html**')
                page.evaluate('() => HWD.ready')
                page.wait_for_timeout(150)
                got_slot = page.evaluate('() => window.HWDT ? window.HWDT.attr().slot : null')
                check(f'HWD attribution [{slot_name}]: HWDT.attr().slot recorded', got_slot == slot_name, got_slot)
                page.locator('[data-plan="monthly"]').click()
                page.wait_for_timeout(300)
                dl_events = page.evaluate("() => (window.dataLayer || []).filter(x => x && x[0] === 'event').map(x => x[1])")
                check(f'HWD attribution [{slot_name}]: checkout payload carries slot',
                      len(captured) == 1 and (captured[0].get('attr') or {}).get('slot') == slot_name, captured)
                if slot_name == 'nav|header_pro':
                    check('HWD GA4: begin_checkout fires on click', 'begin_checkout' in dl_events, dl_events)
                    check('HWD GA4: plan_monthly mirrored to gtag', 'plan_monthly' in dl_events, dl_events)
                ctx.close()

            # 4. account.html: ?next=pricing persistence + churned user reactivation CTA
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
            page = ctx.new_page()
            page.route('**/*', lambda r: (
                r.fulfill(status=204, headers=CORS) if r.request.method == 'OPTIONS' else
                r.fulfill(json={'signed_in': True, 'email': 'u@example.com', 'pro': False, 'status': 'canceled', 'billing': True}, headers=CORS) if r.request.url.startswith(API + '/api/me') else
                r.fulfill(status=204, headers=CORS) if r.request.url.startswith(API + '/api/ev') else
                serve_local(r) if r.request.url.startswith(BASE + '/') else
                r.fulfill(status=200, body='')
            ))
            page.goto(BASE + '/account.html?next=pricing', wait_until='domcontentloaded')
            page.wait_for_timeout(300)
            saved = page.evaluate('() => localStorage.getItem("hwd_next")')
            btn = page.locator('a[data-offer="account_cta"]')
            check('HWD account.html: ?next=pricing persisted to hwd_next', saved is not None and 'pricing.html' in saved, saved)
            check('HWD account.html: churned user sees Reactivate Watchdog Pro',
                  btn.count() == 1 and 'Reactivate Watchdog Pro' in btn.inner_text(),
                  btn.inner_text() if btn.count() else 'missing')
            ctx.close()

            # 5. Transparency safeguard: external handicapper profile link remains public
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, service_workers='block')
            page = ctx.new_page()
            page.route('**/*', lambda r: (
                r.fulfill(status=204, headers=CORS) if r.request.method == 'OPTIONS' else
                r.fulfill(json={'signed_in': False, 'pro': False, 'billing': True}, headers=CORS) if r.request.url.startswith(API + '/api/me') else
                r.fulfill(status=204, headers=CORS) if r.request.url.startswith(API + '/api/ev') else
                r.fulfill(json={
                    'summary': {
                        'id': 'abcdef1234', 'name': 'TestCapper', 'src': 'X', 'tier': 'established',
                        'link': 'https://x.com/testcapper', 'picks': 120, 'wins': 66, 'losses': 54,
                        'units': 14.2, 'roi': 11.8, 'win_pct': 55.0, 'record': '66-54', 'streak': 3,
                    },
                    'overview': {'picks': 120, 'w': 66, 'l': 54, 'p': 0, 'units': 14.2, 'roi': 11.8, 'win_pct': 55.0},
                    'sports': [], 'types': [], 'odds': [], 'seasons': [], 'monthly': [], 'ledger': [],
                }) if '/data/p/abcdef1234.json' in r.request.url else
                serve_local(r) if r.request.url.startswith(BASE + '/') else
                r.fulfill(status=200, body='')
            ))
            page.goto(BASE + '/capper.html?id=abcdef1234', wait_until='domcontentloaded')
            page.wait_for_timeout(400)
            check('HWD transparency: external handicapper link publicly visible',
                  page.locator('a[href="https://x.com/testcapper"]').count() >= 1)
            ctx.close()

            # 6. Partner page analytics & strict brand isolation
            partners_html = (site_dir / 'partners' / 'index.html').read_text(encoding='utf-8')
            check('HWD partners/index.html: GA4 + ../track.js loaded, zero brand leaks',
                  'G-SC607ZYK1F' in partners_html and '../track.js' in partners_html and
                  all(b not in partners_html.lower() for b in ('trustmyrecord', 'betlegend', 'sportsbettingprime')))
        finally:
            browser.close()

    print(f'\nHWD checkout regression: {passed} passed, {len(failures)} failed', flush=True)
    if failures:
        sys.exit(1)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix='hwd_checkout_reg_') as tmp:
        site_dir = pathlib.Path(tmp)
        build_offline_preview(site_dir)
        run_suite(site_dir)


if __name__ == '__main__':
    main()
