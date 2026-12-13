"""Headless, local preview checks. Pass site path and screenshot output directory."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys
from playwright.sync_api import sync_playwright


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


site, output = map(Path, sys.argv[1:])
assert (site / 'research/tools.html').exists()
server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(site)))
Thread(target=server.serve_forever, daemon=True).start()
base = 'http://127.0.0.1:%d/' % server.server_port
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge',headless=True)
    for width in (390,1440,320,768):
        p=browser.new_page(viewport={'width':width,'height':950})
        p.set_default_timeout(5000)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) and r.request.method=='GET' else r.abort())
        p.goto(base+'research/')
        p.click('a[href="tools.html"]')
        for name,expected in [('value','$1.55'),('fees','$75.00'),('prices','Book B'),('exposure','$125.00'),('drawdown','$60.00'),('evidence','58.00%'),('history','30 days')]:
            p.click('#lab nav a[href="#'+name+'"]')
            p.locator('.results').get_by_text(expected,exact=False).first.wait_for()
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),(name,width)
            assert p.evaluate('[...document.querySelectorAll("#lab .results,#lab table")].every(x=>x.scrollWidth<=x.clientWidth+1)'),(name,width)
            if width in (390,1440):
                p.screenshot(path=output/f'{name}-{width}.png',full_page=True)
        p.fill('#lab input','zzzzzzzzzx')
        assert 'No match' in p.inner_text('.results')
        p.fill('#lab input','')
        assert p.locator('#lab table').count()==2
        assert not errors, errors
        print(width,'passed')
        p.close()
    p=browser.new_page()
    p.set_default_timeout(5000)
    p.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
    p.goto(base)
    p.fill('#vq','expected value')
    p.locator('#vlist a[href$="tools.html#value"]').first.click()
    p.locator('#lab input').nth(1).fill('0')
    assert 'American odds' in p.inner_text('.results')
    p.click('#lab button')
    assert '$1.55' in p.inner_text('.results')
    p.click('#lab a[href="#drawdown"]')
    p.fill('#lab textarea','1,,2')
    assert 'results up to' in p.inner_text('.results')
    p.goto(base+'research/tools.html#history')
    p.wait_for_selector('#lab table')
    print('Search, reset, deep links and invalid inputs passed')
    browser.close()
server.shutdown()
