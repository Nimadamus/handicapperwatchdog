"""Offline checkout race conditions and cached returns at phone and desktop sizes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from checkout_regression import BASE, API, CORS, build_offline_preview, launch_browser


def exercise(browser, root, width):
    page = browser.new_page(viewport=dict(width=width, height=844), service_workers='block')
    page.set_default_timeout(8000)
    me, checkout, requests = [], [], []

    def serve(r):
        req = r.request
        if req.method == 'OPTIONS':
            return r.fulfill(status=204, headers=CORS)
        if req.url.startswith(API + '/api/me'):
            me.append(r)
            return
        if req.url.startswith(API + '/api/checkout'):
            checkout.append(req.post_data_json['plan'])
            requests.append(r)
            return
        if req.url.startswith(API):
            return r.fulfill(status=204, headers=CORS)
        f = (root / urlsplit(req.url).path.lstrip('/')).resolve()
        if req.url.startswith(BASE + '/') and f.is_relative_to(root) and f.is_file():
            return r.fulfill(path=f)
        return r.abort()

    def respond(active=False, billing=True):
        page.wait_for_load_state('load')
        assert me
        me.pop(0).fulfill(json=dict(signed_in=active, pro=active, billing=billing, lifetime_offer=True), headers=CORS)

    page.route('**/*', serve)
    page.goto(BASE + '/pricing.html')
    month = page.locator('[data-plan=monthly]')
    life = page.locator('[data-plan=lifetime]')
    compare = page.locator('#compareAfterPreview')
    life.click()
    expect(month).to_be_disabled()
    month.evaluate('b=>b.click()')
    assert not checkout
    with page.expect_request(API + '/api/checkout'):
        respond()
    expect(life).to_be_disabled()
    assert checkout == ['lifetime']
    requests.pop().fulfill(headers=CORS, json={'url': BASE + '/pricing.html#mock-stripe'})
    page.wait_for_url('**/pricing.html#mock-stripe')
    with page.expect_navigation():
        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
    respond()
    expect(month).to_be_enabled()
    expect(life).to_be_enabled()
    expect(compare).to_be_visible()
    assert compare.evaluate('el=>el.getBoundingClientRect().right<=innerWidth && el.getBoundingClientRect().left>=0')
    compare.click()
    expect(month).to_be_in_viewport()
    for active, billing in [(True, True), (False, False)]:
        page.goto(BASE + '/pricing.html')
        month.click()
        respond(active, billing)
        expect(compare).to_be_hidden()
        expect(month).to_be_disabled()
        expect(life).to_be_disabled()
        if active:
            expect(page.locator('#notice a[href="dashboard.html"]')).to_be_visible()
        else:
            expect(page.locator('#planNote')).to_contain_text('unavailable')
        assert checkout == ['lifetime']
    page.context.close()
    print(width, 'first selection, cached restore, compare CTA, member and unavailable passed')


def activation(browser, root, width):
    page = browser.new_page(viewport=dict(width=width, height=844), service_workers='block')
    outcomes = [False, True]
    orders = []
    active = False

    def serve(r):
        nonlocal active
        req = r.request
        if req.method == 'OPTIONS':
            return r.fulfill(status=204, headers=CORS)
        if req.url.startswith(API + '/api/checkout/complete?'):
            active = outcomes.pop(0)
            return r.fulfill(status=200 if active else 503, json=dict(pro=active, plan='monthly'), headers=CORS)
        if req.url.startswith(API + '/api/checkout'):
            orders.append(req.method)
            return r.abort()
        if req.url.startswith(API + '/api/me'):
            return r.fulfill(json=dict(pro=active, signed_in=active, billing=True), headers=CORS)
        if req.url.startswith(API + '/api/pro/board'):
            return r.fulfill(json={'picks': []}, headers=CORS)
        if req.url.startswith(API + '/api/follows'):
            return r.fulfill(json={'ids': []}, headers=CORS)
        if req.url.startswith(API):
            return r.fulfill(status=204, headers=CORS)
        f = (root / urlsplit(req.url).path.lstrip('/')).resolve()
        if req.url.startswith(BASE + '/') and f.is_relative_to(root) and f.is_file():
            return r.fulfill(path=f)
        return r.abort()

    page.route('**/*', serve)
    url = BASE + '/account.html?session_id=cs_test_offline'
    page.goto(url)
    expect(page.locator('body')).to_contain_text('Please do not pay again')
    expect(page.locator('a[href="dashboard.html?welcome=1"]').first).to_be_visible()
    assert 'session_id' not in page.url
    page.goto(url)
    welcome = page.locator('#bbWelcome')
    expect(welcome).to_be_visible(timeout=15000)
    expect(welcome.locator('a[href="cappers.html"]')).to_be_visible()
    expect(welcome.locator('a[href="dashboard.html?welcome=1"]')).to_be_visible()
    expect(page.locator('#bbPublic')).to_be_hidden()
    expect(page.locator('#bbBoard .bb-empty')).to_be_visible()
    expect(page.locator('#bbBoard')).not_to_contain_text('did not load')
    assert not outcomes and not orders and 'session_id' not in page.url
    page.context.close()
    print(width, 'unconfirmed access, confirmed activation and empty board watchlist paths passed')



if __name__ == '__main__':
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp).resolve()
        build_offline_preview(root)
        browser = launch_browser(pw)
        for width in [390, 1440, 320]:
            exercise(browser, root, width)
            activation(browser, root, width)
        browser.close()
