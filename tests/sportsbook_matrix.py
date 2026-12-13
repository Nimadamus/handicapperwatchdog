"""Run against generated pages with python tests/sportsbook_matrix.py _site msedge."""
import json
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def verify(browser, url, width, doc):
    context = browser.new_context(viewport={'width': width, 'height': 950}, has_touch=width < 700)
    page = context.new_page()
    page.set_default_timeout(4500)
    page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(url) else r.abort())
    reviews = [b for b in doc['books'] if b['kind'] == 'review']
    for path in ['comparison', 'how-we-score'] + [b['slug'] for b in reviews]:
        page.goto(url + 'sportsbooks/' + path + '/')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, path)
        if path.endswith('-review'):
            assert page.locator('.sb-focus a[href^="https"]').count() == 1
            assert page.locator('#evidence').count() == 1
        if len(sys.argv) > 3 and width in (390, 1440) and path in ('comparison', 'how-we-score', 'fanduel-review'):
            if path == 'fanduel-review':
                page.locator('.sb-focus').evaluate('e=>e.scrollIntoView({block:"center",behavior:"instant"})')
            page.screenshot(path=str(Path(sys.argv[3]) / f'{path}-{width}.png'))
    page.goto(url + 'sportsbooks/comparison/')
    boxes = page.locator('#books input')
    for i in range(len(reviews)-1):
        boxes.nth(i).uncheck()
    assert boxes.last.is_disabled()
    boxes.first.check()
    for i, key in enumerate(doc['compare_keys']):
        page.select_option('#books select', str(i))
        assert page.locator('#books h2:visible').inner_text() == key
        assert page.locator('#books article:visible p').all_text_contents() == [
            b['compare'][key] for b in (reviews[0], reviews[-1])]
    page.click('#books button')
    count = len(reviews) * len(doc['compare_keys'])
    page.wait_for_function(f"document.querySelectorAll('#books article:not([hidden])').length === {count}")
    page.locator('#books article:visible .sb-refs a').first.click()
    page.wait_for_url('**/draftkings-review/#citation-1')
    context.close()
    print(width, 'PASS')


if __name__ == '__main__':
    data = json.loads(Path('content/sportsbooks.json').read_bytes())
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=sys.argv[1])) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}/'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=sys.argv[2])
            for viewport in (320, 390, 768, 1440):
                verify(browser, base, viewport, data)
            page = browser.new_page(java_script_enabled=False)
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base + 'sportsbooks/comparison/')
            assert page.locator('#books article:visible').count() == 60
            assert not page.locator('#books form').is_visible()
            print('static comparison PASS')
            browser.close()
        server.shutdown()
