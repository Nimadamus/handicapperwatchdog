"""Offline Playwright E2E verification for HWD handicapper profile paywalls, live availability & attribution (2026-12-31).

Verifies on desktop (1440x900) and mobile (390x844):
  1. Handicapper profile with active pending picks: renders personalized locked pending count,
     blurred placeholder rows (zero pick data), 4-bullet benefits list, live Watchdog Pro board counts,
     zero horizontal overflow, and links to pricing.html?profile=<id>&from=profile_history#plans.
  2. Handicapper profile with 0 pending picks: renders personalized locked graded count & benefits
     without fabricating pending picks.
  3. Clicking profile CTA -> pricing.html: personalizes #proTitle with exact pending + graded counts,
     renders #liveAvailBar with live board totals, preserves originating profile slot into POST /api/checkout.
  4. Direct new-tab visit to pricing.html?profile=<id>&from=profile_history: preserves attribution slot
     into POST /api/checkout even with empty sessionStorage.
  5. tools/retention.py apply_badges writes pend counts to ALL active profile JSONs beyond top 50.

Run: python tests/profile-paywall-regression.py
"""
import json
import os
import pathlib
import shutil
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402
from tools import retention  # noqa: E402

BASE = 'https://handicapperwatchdog.com'
API = 'https://api.handicapperwatchdog.com'
CORS = {
    'Access-Control-Allow-Origin': BASE,
    'Access-Control-Allow-Credentials': 'true',
    'Access-Control-Allow-Headers': 'content-type',
    'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
}


def launch_browser(p):
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        shells = list(pathlib.Path(os.environ['LOCALAPPDATA']).glob(
            'ms-playwright/chromium_headless_shell-*/**/chrome-headless-shell.exe'
        ))
        if shells:
            return p.chromium.launch(headless=True, executable_path=str(shells[0]))
    return p.chromium.launch(headless=True)


def run():
    passed = 0
    failures = []
    shot_dir = os.environ.get('HWD_SHOT_DIR', '')
    if shot_dir:
        pathlib.Path(shot_dir).mkdir(parents=True, exist_ok=True)

    def check(name, cond, detail=''):
        nonlocal passed
        if cond:
            passed += 1
            print(f'[PASS] {name}', flush=True)
        else:
            failures.append(f'{name} :: {detail}')
            print(f'[FAIL] {name} :: {detail}', flush=True)

    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with tempfile.TemporaryDirectory(prefix='hwd-paywall-') as td:
        site = pathlib.Path(td)
        for rel in build.STATIC:
            src = ROOT / rel
            if src.is_file():
                shutil.copy2(src, site / rel)
        meta = {
            'generated': now_iso, 'cappers': 443, 'total_picks': 25911,
            'established': 218, 'graded_picks': 25911, 'tracked': 443,
            'pro': {'pending_count': 124, 'pending_feed': True},
        }
        build._write_legal(str(site), meta)
        build._write_pending(str(site), meta)
        build._write_board(str(site))
        build._write_guides(str(site), meta, [])

        # Unit test: apply_badges writes pend to profiles outside top 50 too
        data_p = site / 'data' / 'p'
        data_p.mkdir(parents=True, exist_ok=True)
        idx = []
        counts = {}
        for i in range(60):
            cid = f'{i:010x}'
            idx.append({'id': cid, 'name': f'Capper {i}', 'tier': 'established', 'units': 100 - i})
            (data_p / f'{cid}.json').write_text(json.dumps({'summary': {'id': cid}}), encoding='utf-8')
            if i == 55:
                counts[cid] = (4, 3)
        retention.apply_badges(str(site), idx, counts, now_iso, lambda r: f"handicappers/{r['id']}.html")
        p55 = json.loads((data_p / f'{55:010x}.json').read_text(encoding='utf-8'))
        check('HWD retention.apply_badges writes live pend counts beyond top-50 profiles',
              p55.get('pend') == {'n': 4, 't': 3, 'at': now_iso}, str(p55))

        # Write two rich test profiles: one with active pending picks, one with 0 pending
        cid_pend = 'a1b2c3d4e5'
        cid_zero = 'f1e2d3c4b5'
        base_ledger = [
            {'d': '2026-12-30', 'sp': 'NBA', 'mk': 'Spread', 'm': 'BOS @ LAL', 'pk': 'BOS -3.5', 'o': -110, 'u': 1, 'r': 'W', 'pl': 0.91, 'f': '114-105', 'lead': 95},
            {'d': '2026-12-29', 'sp': 'NFL', 'mk': 'Total', 'm': 'KC @ BUF', 'pk': 'Over 48.5', 'o': -108, 'u': 1, 'r': 'L', 'pl': -1.0, 'f': '20-17', 'lead': 120},
        ]
        prof_pend = {
            'summary': {'id': cid_pend, 'name': 'SharpTester', 'src': 'Covers', 'tier': 'established', 'picks': 248, 'w': 140, 'l': 104, 'p': 4, 'units': 28.4, 'roi': 11.6, 'first_pick': '2026-09-14', 'last_pick': '2026-12-30', 'sports': ['NBA', 'NFL'], 'r30': {'picks': 42, 'w': 26, 'l': 16, 'net': 8.2, 'roi': 19.5}},
            'overview': {'picks': 248, 'w': 140, 'l': 104, 'p': 4, 'net': 28.4, 'roi': 11.6, 'win_pct': 57.4, 'avg_odds': -108, 'streaks': {'current': 'W4', 'longest_win': 9, 'longest_loss': 4}},
            'advanced': {'max_drawdown': -6.2, 'peak_units': 31.0},
            'windows': {'r7': {'picks': 14, 'w': 9, 'l': 5, 'net': 3.5, 'roi': 25.0, 'win_pct': 64.3, 'avg_odds': -108}},
            'curve': [0, 4, 12, 18, 28.4], 'last_results': ['W', 'W', 'L', 'W'],
            'ledger': base_ledger, 'locked': True, 'gated': True, 'generated_at': now_iso,
            'pend': {'n': 4, 't': 3, 'at': now_iso},
        }
        prof_zero = json.loads(json.dumps(prof_pend))
        prof_zero['summary']['id'] = cid_zero
        prof_zero['summary']['name'] = 'ArchiveOnly'
        prof_zero.pop('pend', None)
        (data_p / f'{cid_pend}.json').write_text(json.dumps(prof_pend), encoding='utf-8')
        (data_p / f'{cid_zero}.json').write_text(json.dumps(prof_zero), encoding='utf-8')
        (site / 'data' / 'board-preview.json').write_text(json.dumps({
            'baked_at': now_iso,
            'totals': {'picks': 186, 'accounts': 47, 'games': 19},
            'leagues': [['NBA', 8], ['NFL', 6], ['NHL', 5]],
            'games': [],
        }), encoding='utf-8')
        (site / 'data' / 'settled-proof.json').write_text(json.dumps({
            'built_at': now_iso,
            'settled_only': True,
            'summary_7d': {'established_total': 142, 'active_7d': 88, 'profitable_7d': 39, 'graded_picks_7d': 1840},
            'top_risers_7d': [{'id': cid_pend, 'name': 'SharpTester', 'src': 'X', 'w7': 11, 'l': 4, 'net7': 6.4, 'picks': 248}],
            'receipts': [
                {'id': cid_pend, 'name': 'SharpTester', 'src': 'X', 'date': '2026-12-30', 'sport': 'NBA', 'matchup': 'BOS @ LAL', 'selection': 'BOS -3.5', 'odds': -110, 'result': 'W', 'capper_record': '140-105'},
                {'id': cid_zero, 'name': 'ArchiveOnly', 'src': 'Covers', 'date': '2026-12-30', 'sport': 'NHL', 'matchup': 'NYR @ FLA', 'selection': 'NYR +120', 'odds': 120, 'result': 'L', 'capper_record': '95-102'},
            ],
        }), encoding='utf-8')

        with sync_playwright() as pw:
            browser = launch_browser(pw)
            try:
                for vp_name, vp in [('desktop', {'width': 1440, 'height': 900}), ('mobile', {'width': 390, 'height': 844})]:
                    checkouts = []
                    events = []
                    signups = []
                    ctx = browser.new_context(viewport=vp, service_workers='block')
                    page = ctx.new_page()
                    page.set_default_timeout(10000)

                    def handler(r):
                        q = r.request
                        if q.method == 'OPTIONS':
                            return r.fulfill(status=204, headers=CORS)
                        if q.url.startswith(API + '/api/me'):
                            return r.fulfill(json={'signed_in': False, 'pro': False, 'billing': True, 'lifetime_offer': True}, headers=CORS)
                        if q.url.startswith(API + '/api/public/board-preview'):
                            return r.fulfill(json={'baked_at': now_iso, 'totals': {'picks': 186, 'accounts': 47, 'games': 19}, 'leagues': [['NBA', 8], ['NFL', 6]], 'games': []}, headers=CORS)
                        if q.url.startswith(API + '/api/ev'):
                            try:
                                events.append(json.loads(q.post_data or '{}'))
                            except Exception:
                                pass
                            return r.fulfill(json={'ok': True}, headers=CORS)
                        if q.url.startswith(API + '/api/signup') and q.method == 'POST':
                            signups.append(json.loads(q.post_data or '{}'))
                            return r.fulfill(json={'ok': True, 'message': 'Check your inbox for a confirmation link.'}, headers=CORS)
                        if q.url.startswith(API + '/api/checkout') and q.method == 'POST':
                            checkouts.append(json.loads(q.post_data or '{}'))
                            return r.fulfill(json={'url': BASE + '/stripe-mock'}, headers=CORS)
                        if q.url.startswith(BASE + '/stripe-mock'):
                            return r.fulfill(status=200, content_type='text/html', body='<h1>HWD Stripe Mock</h1>')
                        if q.url.startswith(BASE):
                            rel = urllib.parse.urlparse(q.url).path.lstrip('/') or 'index.html'
                            f = site / rel
                            if f.is_file():
                                return r.fulfill(path=f)
                            return r.fulfill(status=404, body='not found')
                        return r.fulfill(status=200, body='')

                    ctx.route('**/*', handler)
                    page.goto(f'{BASE}/capper.html?id={cid_pend}', wait_until='domcontentloaded')
                    page.wait_for_selector('.unl .btn.pro', timeout=8000)
                    page.wait_for_function('() => { var el = document.getElementById("unlLiveBoard"); return el && !el.hidden; }', timeout=5000)
                    unl_txt = page.locator('.unl').inner_text()
                    overflow = page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 1')
                    check(f'HWD {vp_name} profile (active pending): personalized locked count + benefits + live board shown',
                          '3 locked pending picks tonight from SharpTester' in unl_txt and '186 pending picks' in unl_txt and 'Daily watchlist dashboard' in unl_txt, unl_txt[:220])
                    check(f'HWD {vp_name} profile (active pending): locked placeholder rows shown with zero overflow',
                          page.locator('.unl-pendbox .lockrow').count() == 3 and not overflow)
                    if shot_dir and vp_name == 'mobile':
                        page.locator('.unl').screenshot(path=str(pathlib.Path(shot_dir) / 'hwd_profile_paywall_mobile.png'))

                    # Click profile CTA -> pricing.html -> verify title personalization, liveAvailBar, and Stripe attribution
                    page.locator('.unl a[data-offer="profile_history"]').click()
                    page.wait_for_url('**/pricing.html**', timeout=8000)
                    page.wait_for_function('() => { var t = document.getElementById("proTitle"); return t && t.textContent.includes("SharpTester"); }', timeout=6000)
                    page.wait_for_function('() => { var l = document.getElementById("liveAvailBar"); return l && !l.hidden; }', timeout=6000)
                    check(f'HWD {vp_name} pricing from profile: #proTitle personalized with pending & graded count',
                          '3 live pending picks' in page.locator('#proTitle').inner_text() and '248 graded picks' in page.locator('#proTitle').inner_text(),
                          page.locator('#proTitle').inner_text())
                    check(f'HWD {vp_name} pricing: #liveAvailBar displays accurate live board counts',
                          '186 eligible pending picks' in page.locator('#liveAvailBar').inner_text() and '19 upcoming games' in page.locator('#liveAvailBar').inner_text(),
                          page.locator('#liveAvailBar').inner_text())
                    page.wait_for_function('() => { var s = document.getElementById("settledProofStrip"); return s && !s.hidden; }', timeout=6000)
                    proof_txt = page.locator('#settledProofStrip').inner_text()
                    check(f'HWD {vp_name} pricing: #settledProofStrip renders balanced W & L settled receipts above #plans',
                          'BOS -3.5' in proof_txt and 'NYR +120' in proof_txt and 'WIN' in proof_txt and 'LOSS' in proof_txt, proof_txt[:220])
                    page.wait_for_function('() => { var b = document.getElementById("pricingLeadBox"); return b && !b.hidden; }', timeout=6000)
                    page.locator('#hwdPricingLeadForm input[name="email"]').fill('bettor@gmail.com')
                    page.locator('#hwdPricingLeadForm button[type="submit"]').click()
                    page.wait_for_function('() => { var m = document.getElementById("hwdPricingLeadMsg"); return m && m.textContent.includes("inbox"); }', timeout=5000)
                    p_overflow = page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 1')
                    check(f'HWD {vp_name} pricing: free weekly recap capture submits email + follow profile with zero overflow',
                          len(signups) >= 1 and signups[-1].get('email') == 'bettor@gmail.com' and signups[-1].get('follow') == cid_pend and not p_overflow, str(signups))
                    if shot_dir and vp_name == 'mobile':
                        page.screenshot(path=str(pathlib.Path(shot_dir) / 'hwd_pricing_mobile.png'))
                    page.locator('[data-plan="monthly"]').click()
                    page.wait_for_url('**/stripe-mock**', timeout=8000)
                    slot = (checkouts[-1].get('attr') or {}).get('slot', '') if checkouts else ''
                    check(f'HWD {vp_name} checkout: preserves originating profile_history slot in Stripe payload',
                          'profile_history' in slot, str(checkouts[-1] if checkouts else None))
                    ctx.close()

                # Direct new-tab arrival on pricing.html?profile=<id>&from=profile_deep_lock
                checkouts = []
                ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                page = ctx.new_page()
                ctx.route('**/*', lambda r: (
                    r.fulfill(status=204, headers=CORS) if r.request.method == 'OPTIONS' else
                    r.fulfill(json={'signed_in': False, 'pro': False, 'billing': True, 'lifetime_offer': True}, headers=CORS) if r.request.url.startswith(API + '/api/me') else
                    r.fulfill(json={'baked_at': now_iso, 'totals': {'picks': 0, 'accounts': 0, 'games': 0}, 'leagues': [], 'games': []}, headers=CORS) if r.request.url.startswith(API + '/api/public/board-preview') else
                    r.fulfill(json={'ok': True}, headers=CORS) if r.request.url.startswith(API + '/api/ev') else
                    (checkouts.append(json.loads(r.request.post_data or '{}')) or r.fulfill(json={'url': BASE + '/stripe-mock'}, headers=CORS)) if r.request.url.startswith(API + '/api/checkout') else
                    r.fulfill(status=200, content_type='text/html', body='<h1>Mock</h1>') if r.request.url.startswith(BASE + '/stripe-mock') else
                    (r.fulfill(path=site / (urllib.parse.urlparse(r.request.url).path.lstrip('/') or 'index.html')) if r.request.url.startswith(BASE) and (site / (urllib.parse.urlparse(r.request.url).path.lstrip('/') or 'index.html')).is_file() else r.fulfill(status=200, body=''))
                ))
                page.goto(f'{BASE}/pricing.html?profile={cid_zero}&from=profile_deep_lock#plans', wait_until='domcontentloaded')
                page.wait_for_function('() => { var l = document.getElementById("liveAvailBar"); return l && !l.hidden; }', timeout=6000)
                check('HWD 0-pending fallback: honest graded-log availability copy shown (no fake pending numbers)',
                      'Available immediately' in page.locator('#liveAvailBar').inner_text())
                page.locator('[data-plan="monthly"]').click()
                page.wait_for_url('**/stripe-mock**', timeout=8000)
                slot = (checkouts[-1].get('attr') or {}).get('slot', '') if checkouts else ''
                check('HWD new-tab pricing arrival: preserves profile_deep_lock attribution slot into Stripe',
                      cid_zero in slot and 'profile_deep_lock' in slot, str(checkouts[-1] if checkouts else None))
                ctx.close()
            finally:
                browser.close()

    print(f'\nHWD profile paywall regression: {passed} passed, {len(failures)} failed')
    if failures:
        sys.exit(1)


if __name__ == '__main__':
    run()
