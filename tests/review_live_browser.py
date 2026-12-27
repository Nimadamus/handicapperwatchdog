"""Review and comparison pages with their live numbers loaded late, missing and stale. Usage: review_live_browser.py <site> [every nth page]
The server holds the data file back 900 ms so a box that changes size when it fills is caught both by the layout shift API and by measuring.
Web fonts are blocked here: their own swap moves text by a hair on every page of the site and would hide what this test is about."""
import datetime
import functools
import glob
import http.server
import json
import os
import sys
import threading
import time

from playwright.sync_api import sync_playwright

SITE, STEP = os.path.abspath(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 1
LIVE = json.load(open(os.path.join(SITE, 'data', 'review_live.json'), encoding='utf-8'))
NOW = datetime.datetime.now(datetime.timezone.utc)

MODE = ['live']


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if 'review_live.json' not in self.path:
            return super().do_GET()
        time.sleep(.9)
        data = b'' if MODE[0] == 'missing' else body(3 if MODE[0] == 'stale' else 0).encode()
        self.send_response(404 if MODE[0] == 'missing' else 200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def body(hours):
    at = (NOW - datetime.timedelta(hours=hours)).isoformat(timespec='seconds')
    return json.dumps(dict(LIVE, badge={'n': 1604, 't': 1382, 'at': at}))


OBS = '''window.__s=0;window.__w=[];new PerformanceObserver(l=>l.getEntries().forEach(e=>{__s+=e.value;e.sources.forEach(x=>x.node&&__w.push((x.node.className||x.node.nodeName)+' '+Math.round(performance.now())))})).observe({type:'layout-shift',buffered:true})'''
BOX = '''[...document.querySelectorAll('[data-live]')].map(e=>[e.dataset.live,Math.round(e.getBoundingClientRect().height*10)/10]).concat([['page',document.documentElement.scrollHeight]])'''
sv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=SITE))
threading.Thread(target=sv.serve_forever, daemon=True).start()
B = 'http://localhost:%d/' % sv.server_port
pages = [os.path.basename(f) for f in sorted(glob.glob(SITE + '/reviews/*.html')) if 'review-live.js' in open(f, encoding='utf-8').read()]
fails, worst, seen = [], 0, {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in ((1366, 768), (390, 844), (320, 640)):
        for mode in ('live', 'missing', 'stale'):
            MODE[0] = mode
            todo = pages[::STEP] if mode == 'live' else ['the-jewish-sharp.html', 'index.html'] + [n for n in pages if '-vs-' in n][:1]
            c = b.new_context(viewport={'width': w, 'height': h}, is_mobile=w < 700, has_touch=w < 700)
            c.add_init_script(OBS)

            def route(r):
                u = r.request.url
                if '/api/me' in u:
                    return r.fulfill(json={'ok': True, 'configured': True, 'signed_in': False, 'pro': False}, headers={'access-control-allow-origin': B[:-1], 'access-control-allow-credentials': 'true'})
                if u.startswith((B, 'data:', 'blob:')):
                    return r.continue_()
                r.fulfill(status=204, body='', headers={'access-control-allow-origin': B[:-1], 'access-control-allow-credentials': 'true'})
            c.route('**/*', route)
            for name in todo:
                g, bad = c.new_page(), []
                g.on('console', lambda m: bad.append(m.text[:160]) if m.type == 'error' else None)
                g.on('pageerror', lambda e: bad.append(str(e)[:160]))
                g.goto(B + 'reviews/' + name, wait_until='load')
                before = g.evaluate(BOX)
                early = g.locator('.pcLead ol, .tcards dt:text-is("Picks")').count()
                g.wait_for_timeout(1300)
                after, cls, who = g.evaluate(BOX), g.evaluate('__s'), g.evaluate('__w')
                seen.setdefault((w, mode), []).append(cls)
                tag = '%d %s %s ' % (w, mode, name)
                if early:
                    fails.append(tag + 'filled before the delayed file: test is not measuring the swap')
                if [x for x in before if x[0] != 'page'] != [x for x in after if x[0] != 'page']:
                    fails.append(tag + 'box size %s -> %s' % (before, after))
                if cls:
                    fails.append(tag + 'shift %.4f %s' % (cls, who[:4]))
                bad = [x for x in bad if not (mode == 'missing' and '404' in x)]
                if bad:
                    fails.append(tag + 'console ' + bad[0])
                badge = g.locator('.pendbadge b').first.inner_text()
                if badge != ('1382 Active Pending Picks Tonight' if mode == 'live' else 'Tracked picks before game time'):
                    fails.append(tag + 'badge ' + badge)
                tops, lists = g.locator('[data-live=top]').count(), g.locator('[data-live=top] ol li').count()
                if lists != (0 if mode == 'missing' else tops * 3):
                    fails.append(tag + 'top rows %d for %d boxes' % (lists, tops))
                cards = g.locator('[data-live=cards] a').count()
                if cards != 3 * g.locator('[data-live=cards]').count():
                    fails.append(tag + 'cards %d' % cards)
                if g.evaluate('document.documentElement.scrollWidth>innerWidth'):
                    fails.append(tag + 'sideways scroll')
                for href in set(g.evaluate('[...document.querySelectorAll("[data-live] a, a[data-live]")].map(a=>a.href)')):
                    f = href.split('?')[0].split('#')[0][len(B):]
                    if not os.path.isfile(os.path.join(SITE, f + ('index.html' if not f or f.endswith('/') else ''))):
                        fails.append(tag + 'dead link ' + href)
                g.close()
            c.close()
    b.close()
for k, v in seen.items():
    print(k, len(v), 'pages, highest layout shift', round(max(v), 4))
print('\n'.join(fails[:40]))
print('FAILED %d' % len(fails) if fails else 'PASS')
sys.exit(bool(fails))
