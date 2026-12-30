"""Public production smoke test. Abort every write before it reaches the network."""
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

SITE = 'https://handicapperwatchdog.com'
API = 'api.handicapperwatchdog.com'


def check(browser, width, plan, price):
    context = browser.new_context(viewport={'width': width, 'height': 844}, service_workers='block')
    attempts = []
    page = context.new_page()

    def intercept(route):
        req = route.request
        u = urlsplit(req.url)
        if req.method in ('GET', 'HEAD', 'OPTIONS'):
            return route.continue_()
        if req.method == 'POST' and u.hostname == API and u.path == '/api/checkout':
            attempts.append(req.post_data_json.get('plan'))
            return route.fulfill(json={'error': 'Test checkout intercepted'}, headers={
                'Access-Control-Allow-Origin': SITE, 'Access-Control-Allow-Credentials': 'true'})
        return route.abort()

    context.route('**/*', intercept)
    try:
        page.goto(SITE + '/pricing.html', wait_until='domcontentloaded')
        button = page.locator('[data-plan="' + plan + '"]')
        expect(button).to_be_enabled(timeout=15000)
        expect(button).to_contain_text(price)
        expect(page.locator('#buyerDialog')).to_have_count(0)
        box = button.bounding_box()
        assert box and box['x'] >= 0 and box['x'] + box['width'] <= width + 1
        for attempt in range(1, 3):
            with page.expect_request(lambda r: r.method == 'POST' and urlsplit(r.url).path == '/api/checkout'):
                button.click()
            expect(page.locator('#notice')).to_contain_text('Test checkout intercepted')
            expect(button).to_be_enabled()
            assert attempts == [plan] * attempt, attempts
        print('PASS', width, plan, 'checkout request and retry', flush=True)
    finally:
        context.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for viewport in (390, 1440):
            for plan, price in [('monthly', '$49.99'), ('lifetime', '$499')]:
                check(browser, viewport, plan, price)
        browser.close()
