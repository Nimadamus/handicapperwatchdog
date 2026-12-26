"""python tests/luck_calculator_browser.py <built site> [screenshot folder]. Chromium and WebKit, headless."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json
import re
import struct
import sys
from playwright.sync_api import sync_playwright


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


site = Path(sys.argv[1]).resolve()
shots = Path(sys.argv[2]) if len(sys.argv) > 2 else None
raw = (site / 'luck-calculator.html').read_text(encoding='utf-8')
assert 'luck:live' not in raw and re.search(r'[\d,]+ independently graded records', raw)
assert '$499 a year' not in raw and 'free trial' not in raw.lower() and '\u2014' not in raw and '\u2013' not in raw
graph = [g for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', raw, re.S) for g in json.loads(x).get('@graph', [])]
kinds = [g['@type'] for g in graph]
assert kinds.count('WebApplication') == 1 and kinds.count('FAQPage') == 1, kinds
image = re.search(r'property="og:image" content="https://handicapperwatchdog.com/(og/[^"]+)"', raw).group(1)
assert struct.unpack('>II', (site / image).read_bytes()[16:24]) == (1200, 630) and 'og-card' not in image
assert 'luck-calculator.html' in (site / 'sitemap.xml').read_text(encoding='utf-8')
assert 'luck-calculator.html' in (site / 'llms.txt').read_text(encoding='utf-8')
server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(site)))
Thread(target=server.serve_forever, daemon=True).start()
base = 'http://127.0.0.1:%d/' % server.server_port
with sync_playwright() as pw:
    for kind in (pw.chromium, pw.webkit):
        browser = kind.launch(headless=True)
        for width in (375, 390, 430, 1440):
            p = browser.new_page(viewport={'width': width, 'height': 900})
            p.set_default_timeout(8000)
            errors, asked = [], []
            p.on('pageerror', lambda e: errors.append(str(e)))
            p.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            p.on('request', lambda r: asked.append(r.url))
            # WebKit applies upgrade-insecure-requests to a local http address; everything else in the policy stays on
            p.route('**/luck-calculator.html', lambda r: r.fulfill(status=200, content_type='text/html; charset=utf-8', body=raw.replace('upgrade-insecure-requests', '')))
            p.goto(base + 'luck-calculator.html', wait_until='networkidle')
            fits = lambda: p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            text = lambda i: p.inner_text('#' + i)
            assert text('lkTail') == '2.8%' and text('lkRoi') == '\u22124.2% to +31.8%' and text('lkBet') == '$12 a pick', (text('lkTail'), text('lkRoi'), text('lkBet'))
            if shots:
                p.screenshot(path=str(shots / ('luck-%s-%d.png' % (kind.name, width))), full_page=True)
            before = len(asked)
            p.click('[data-rec="14-6"]')
            assert text('lkHead') == 'Promising, not proven' and text('lkTail') == '5.8%'
            p.click('[data-rec="275-225"]')
            assert text('lkTail') == '1.4%' and text('lkBet') == '$34 a pick'
            p.fill('#lk-fee', '0')
            assert '$' not in text('lkBet'), text('lkBet')
            p.fill('#lk-wins', '45'); p.fill('#lk-losses', '55')
            assert text('lkHead') == 'Not a winning record'
            for bad in ('', 'abc', '-4', '99999', '1.5', '<b>1'):
                p.fill('#lk-wins', bad)
                assert text('luckErr') and p.get_attribute('#lk-wins', 'aria-invalid') == 'true', bad
                assert fits(), (width, bad)
            p.fill('#lk-wins', '6000'); p.fill('#lk-losses', '4000'); p.fill('#lk-odds', '+150'); p.fill('#lk-fee', '500')
            assert not text('luckErr') and text('lkTail') == 'Under 0.01%'
            shown = p.evaluate('document.querySelector(".luck").innerText')
            assert 'NaN' not in shown and 'Infinity' not in shown and 'undefined' not in shown
            off = p.evaluate('[...document.querySelectorAll(".luck *")].map(e=>[e.id||e.className.baseVal||e.tagName,e.getBoundingClientRect()]).filter(([n,r])=>r.width&&(r.right>innerWidth+1||r.left<-1)).map(([n,r])=>[n,r.left,r.right])')
            assert fits() and not off, (width, off)
            small = p.evaluate('[...document.querySelectorAll(".luck input,.luck button,.luck .btn")].filter(e=>e.getBoundingClientRect().height<44).map(e=>e.id||e.innerText)')
            assert not small, small
            assert asked[before:] == [], asked[before:]
            assert not any('picks' in u and u.endswith('.json') for u in asked), asked
            assert [a.split('/')[-1] for a in p.eval_on_selector_all('.luckcta a', 'a=>a.map(x=>x.href)')] == ['cappers.html', 'pricing.html']
            assert not errors, errors
            p.close()
            print(kind.name, width, 'ok')
        browser.close()
server.shutdown()
print('luck calculator browser tests ok')
