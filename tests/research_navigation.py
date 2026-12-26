"""Browser checks for the new research navigation on a built site.

Run python tests/research_navigation.py _site [msedge]. Local static files only.
"""
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def exercise(browser, base, site, width, member):
    page = browser.new_page(viewport={"width": width, "height": 880},
                            has_touch=width < 600, is_mobile=width < 600)
    page.set_default_timeout(7000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    requests = []

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == '/api/me':
            return route.fulfill(json={'signed_in': member, 'pro': member})
        if not route.request.url.startswith(base) or route.request.method != 'GET' or path.startswith('/api/'):
            return route.abort()
        requests.append(path)
        return route.continue_()

    page.route('**/*', serve)
    page.goto(base)
    page.wait_for_selector('.coverage')
    expected = 'dashboard.html' if member else 'pricing.html'
    page.wait_for_function("p => Array.from(document.querySelectorAll('[data-pro-entry]')).every(a => a.href.endsWith(p))",
                           arg=expected)
    index = json.loads((site / 'data/index.json').read_bytes())
    assert page.locator('.coverage strong').first.inner_text() == format(index['meta']['graded_picks'], ',')
    assert page.locator('.coverage strong').last.inner_text() == format(index['meta']['established'], ',')
    assert '/data/ids.json' not in requests and '/data/services.json' not in requests
    page.locator('#vq').click()
    page.wait_for_function("() => document.querySelector('#vlist').innerText.includes('Compare sportsbooks')")
    page.fill('#vq', 'FanDuel')
    page.wait_for_selector('#vlist a[href$="/sportsbooks/fanduel-review/"]')
    page.wait_for_function("() => !document.querySelector('#vlist').innerText.includes('Searching')")
    assert requests.count('/data/ids.json') == requests.count('/data/services.json') == 1
    sample = json.loads((site / 'data/ids.json').read_bytes())['ids'][0]
    slug = {c['id']: c.get('u') for c in json.loads((site / 'data/index.json').read_bytes())['cappers']}.get(sample[0])
    PAGE = 'handicappers/%s/' % slug if slug else 'handicappers/' + sample[0] + '.html'
    cases = [('FanDuel', 'sportsbooks/fanduel-review/'), ('draftkngs', 'sportsbooks/draftkings-review/'),
             ('Pickswise', 'reviews/pickswise.html'), ('compare sportsbook', 'sportsbooks/comparison/'),
             ('NFL', 'cappers.html?sport=NFL'), ('#' + sample[0], PAGE),
             ('calculator', '#calculator'), ('CLV', 'learn/closing-line-value.html'),
             ('scam', 'learn/scam-handicapper-red-flags.html'), ('corrections', 'about.html#corrections'),
             ('research reports', 'research/'), ('Watchdog Pro', expected)]
    for query, path in cases:
        page.fill('#vq', query)
        hit = page.locator('#vlist a').first
        assert hit.get_attribute('href') == base + path, (query, hit.get_attribute('href'))
    page.fill('#vq', '<img src=x onerror=alert(1)>')
    assert page.locator('#vlist img').count() == 0
    assert 'No matches' in page.inner_text('#vlist')
    page.fill('#vq', 'compare')
    page.press('#vq', 'ArrowDown')
    page.press('#vq', 'ArrowDown')
    assert page.locator('#vlist [aria-selected=true]').inner_text().startswith('Compare sportsbooks')
    page.press('#vq', 'Enter')
    page.wait_for_url(base + 'sportsbooks/comparison/')
    page.click('.wd-open')
    page.wait_for_selector('.wd-dialog[open] input:focus')
    page.keyboard.press('Escape')
    page.wait_for_selector('.wd-open:focus')
    page.keyboard.press('/')
    page.fill('.wd-form input','calculator')
    page.click('#vlist a[href$="#calculator"]')
    page.wait_for_url(base + '#calculator')
    page.wait_for_selector('#calcOut')
    page.goto(base + PAGE)
    page.click('.wd-open')
    page.fill('.wd-form input','Pickswise')
    page.click('#vlist a[href$="/reviews/pickswise.html"]')
    page.wait_for_url(base + 'reviews/pickswise.html')
    page.click('.wd-open')
    page.fill('.wd-form input','NBA')
    page.click('#vlist a[href$="sport=NBA"]')
    page.wait_for_function("() => document.querySelector('#fSport')?.value === 'NBA'")
    assert not errors, errors
    print('PASS', width, 'member' if member else 'visitor', len(cases), 'search cases and direct navigation')
    page.close()


def main():
    site = Path(sys.argv[1]).resolve()
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/' % server.server_port
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=sys.argv[2] if len(sys.argv) > 2 else None)
            exercise(browser, base, site, 1440, False)
            exercise(browser, base, site, 390, True)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
