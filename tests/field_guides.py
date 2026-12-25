"""Run against a local, built preview with python tests/field_guides.py SITE."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
import sys
from playwright.sync_api import sync_playwright


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


site = Path(sys.argv[1]).resolve()
assert (site / 'learn/index.html').exists()
server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(site)))
Thread(target=server.serve_forever, daemon=True).start()
base = 'http://127.0.0.1:%d/' % server.server_port
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    for width in [390, 1440, 320, 768]:
        page = browser.new_page(viewport={'width': width, 'height': 920})
        page.set_default_timeout(5000)
        page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
        page.goto(base + 'learn/')
        links = page.locator('.fieldmenu a').evaluate_all('a=>a.map(x=>x.href)')
        assert len(set(links)) == 7
        assert page.locator('.featcard').count() == 15
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'guides-{width}.png')
        for url in links:
            page.goto(url)
            assert page.locator('#practice').count() == 1
            page.locator('#practice summary').click()
            assert page.locator('#practice details p').is_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), url
            for target in page.locator('#practice a').evaluate_all('a=>a.map(x=>x.href)'):
                if target.startswith(base):
                    assert (site / urlsplit(target).path.lstrip('/')).exists(), target
                else:
                    assert target.startswith('https://')
            if url.endswith('consumer-disputes.html'):
                page.screenshot(path=f'dispute-guide-{width}.png')
        page.goto(base)
        page.fill('#vq', 'consumer rights')
        page.locator('#vlist a[href$="learn/consumer-disputes.html"]').first.click()
        page.wait_for_selector('#practice')
        page.close()
        print(width, 'passed')
    browser.close()
server.shutdown()
