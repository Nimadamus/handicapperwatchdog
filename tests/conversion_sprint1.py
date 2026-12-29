"""Browser checks for conversion sprint 1. Usage: python tests/conversion_sprint1.py <built site folder>

Serves the built folder locally, answers /api/me as a signed out visitor, and runs in Chromium and WebKit.
Nothing outside the folder is contacted."""
import functools
import http.server
import json
import os
import sys
import threading
import urllib.parse

from playwright.sync_api import sync_playwright

SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else '_site')
ME = {'grade_until': None, 'can_cancel': False, 'feedback_recorded': False, 'signed_in': False, 'email': None, 'pro': False,
      'reason': 'no subscription', 'plan': None, 'lifetime': False, 'lifetime_offer': True, 'status': None, 'period_end': None,
      'cancel_at_period_end': False, 'alerts': False, 'digest': False, 'digest_reviews': False, 'follows': 0,
      'payment_failed': False, 'billing': True}
WIDTHS = (375, 390, 430, 1440)


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def load(path):
    with open(os.path.join(SITE, path), encoding='utf-8') as f:
        return json.load(f)


def page_of(c):
    return 'handicappers/%s/' % c['u'] if c.get('u') else 'handicappers/%s.html' % c['id']


def leaders():
    rows = [c for c in load('data/index.json')['cappers'] if c.get('tier') == 'established' and c.get('name')]
    rows.sort(key=lambda c: -(c.get('units') or 0))
    return rows


def main():
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=SITE))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/' % server.server_port
    rows = leaders()
    top = next(c for c in rows if c['picks'] > 14)
    longest = max(rows, key=lambda c: len(c['name']))
    sample = load('data/sample.json')
    assert sample['summary']['units'] > 0 and sample['summary']['tier'] == 'established', 'preview must be a winning established account'
    pages = ['', 'pricing.html', 'pricing.html?profile=' + top['id'], 'pending-picks.html', 'the-board.html', 'reviews/wagertalk.html',
             'cappers.html', page_of(top), page_of(longest), page_of(rows[-1])]
    failed = []

    def check(ok, label):
        if not ok:
            failed.append(label)
            print('FAIL', label)

    with sync_playwright() as p:
        for engine in ('chromium', 'webkit'):
            browser = getattr(p, engine).launch()
            for width in WIDTHS:
                phone = width < 700
                ctx = browser.new_context(viewport={'width': width, 'height': 844 if phone else 900}, is_mobile=phone, has_touch=phone)

                def route(r):
                    url = r.request.url
                    if '/api/me' in url:
                        return r.fulfill(json=ME)
                    # The page policy upgrades requests to https, and WebKit applies that to 127.0.0.1 too: answer those from disk.
                    if url.startswith(base.replace('http:', 'https:', 1)) and 'track.js' not in url:
                        name = urllib.parse.unquote(urllib.parse.urlsplit(url).path).lstrip('/')
                        name = name + 'index.html' if not name or name.endswith('/') else name
                        file = os.path.join(SITE, name)
                        return r.fulfill(path=file) if os.path.isfile(file) else r.fulfill(status=404, body='')
                    if url.startswith(base) and 'track.js' not in url:
                        return r.continue_()
                    if url.startswith(('data:', 'blob:')):
                        return r.continue_()
                    kind = r.request.resource_type
                    return r.fulfill(status=200, body='', content_type='text/css' if kind == 'stylesheet' else 'text/javascript')
                ctx.route('**/*', route)

                def visit(path):
                    page = ctx.new_page()
                    page.errors = []
                    page.on('console', lambda m: page.errors.append(m.text) if m.type == 'error' else None)
                    page.on('pageerror', lambda e: page.errors.append(str(e)))
                    response = page.goto(base + path, wait_until='load')
                    page.wait_for_timeout(900)
                    check(response.status == 200, '%s %s %s status %s' % (engine, width, path, response.status))
                    return page

                for path in pages:
                    tag = '%s %d /%s' % (engine, width, path)
                    page = visit(path)
                    wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                    check(wide <= 0, tag + ' sideways overflow %s' % wide)
                    check(page.evaluate('innerWidth') == width, tag + ' layout is wider than the phone')
                    check(not page.errors, tag + ' console: ' + ' | '.join(page.errors)[:300])
                    if phone:
                        menu = page.locator('.navbtn').bounding_box()
                        check(menu['x'] + menu['width'] <= width - 4, tag + ' Menu button touches the edge')
                        check(menu['width'] >= 44 and menu['height'] >= 44, tag + ' Menu button %dx%d' % (menu['width'], menu['height']))
                    page.close()

                tag = '%s %d ' % (engine, width)
                fold = 844 if phone else 900
                page = visit('pricing.html?profile=' + top['id'])
                page.wait_for_selector('#settledPreview article')
                button = page.locator('[data-plan=monthly]').bounding_box()
                check(button['y'] + button['height'] <= fold, tag + 'Subscribe ends at %d' % (button['y'] + button['height']))
                text = page.locator('#settledPreview').inner_text()
                check(top['name'] in text and '{:,}'.format(top['picks']) in text, tag + 'chosen account missing from preview')
                check(page.locator('body').inner_text().lower().count('covers contest picks are currently unavailable') <= 1, tag + 'contest note repeated')
                page.locator('[data-plan=monthly]').click()
                page.wait_for_selector('#buyerDialog[open] #buyerEmail', timeout=3000)
                check(page.locator('#buyerEmail').is_visible(), tag + 'email field hidden in checkout dialog')
                for typed, want in (('sam@gmail.con', 'sam@gmail.com'), ('sam@yahoo.con', 'sam@yahoo.com'), ('sam@icloud.con', 'sam@icloud.com')):
                    page.fill('#buyerEmail', typed)
                    page.wait_for_selector('#emailHint:not([hidden])', timeout=3000)
                    check(want in page.locator('#emailHint').inner_text(), tag + typed + ' not caught')
                page.click('#emailHint button')
                check(page.input_value('#buyerEmail') == 'sam@icloud.com' and page.locator('#emailHint').is_hidden(), tag + 'typo fix button')
                page.fill('#buyerEmail', 'sam@gmail.com')
                page.wait_for_timeout(900)
                check(page.locator('#emailHint').is_hidden(), tag + 'correct address flagged')
                page.close()

                page = visit('pricing.html')
                page.wait_for_selector('#settledPreview article')
                text = page.locator('#settledPreview').inner_text() + page.locator('#pvBody').inner_text()
                check(sample['summary']['name'] in text and '+%.2f' % sample['summary']['units'] in text, tag + 'default preview')
                ld = [json.loads(x) for x in page.locator('script[type="application/ld+json"]').all_text_contents()]
                kinds = json.dumps(ld)
                check(all('"%s"' % k in kinds for k in ('Product', 'Offer', 'FAQPage')), tag + 'pricing schema')
                check('49.99' in kinds and '499' in kinds, tag + 'schema prices')
                page.close()

                page = visit('reviews/wagertalk.html')
                box = page.locator('.recordsCta').bounding_box()
                check(box['y'] + box['height'] <= fold, tag + 'review callout below the fold')
                check(page.locator('.recordsCta a').evaluate_all('a => a.map(x => x.getAttribute("href"))') == ['../cappers.html', '../pricing.html'], tag + 'review links')
                page.close()

                page = visit(page_of(top))
                page.wait_for_selector('#lockedPicks', state='attached')
                check(3 <= page.locator('#lockedPicks .lockrow').count() <= 5, tag + 'locked rows')
                check('#11 to #{:,}'.format(top['picks']) in page.locator('#lockedPicks').text_content(), tag + 'locked rows heading')
                check(page.locator('#lockedPicks .lockrows').inner_text().strip() == '', tag + 'locked rows must hold no data')
                if phone:
                    page.wait_for_timeout(600)
                    check(page.locator('#lockedPicks').is_visible(), tag + 'locked rows hidden on the phone')
                    small = page.evaluate('''() => [...document.querySelectorAll('main button, main a.btn, main summary, main .lfbar input, main .lfbar select, header button')]
                        .filter(e => e.offsetParent && e.getBoundingClientRect().height < 43.5)
                        .map(e => e.textContent.trim().slice(0, 40) + ' ' + Math.round(e.getBoundingClientRect().height))''')
                    check(not small, tag + 'controls under 44px: %s' % small)
                if not phone:
                    page.locator('.unl details').evaluate_all('d => d.forEach(x => { x.open = true; })')
                    cta = page.locator('.unl [data-offer=profile_history]').first.bounding_box()
                    check(cta and cta['y'] + cta['height'] <= fold, tag + 'unlock button below the fold with previews open: %s' % cta)
                page.close()

                page = visit('pending-picks.html')
                check(page.locator('#pendingCta').is_visible() and page.locator('#pendingCta').inner_text() == 'Unlock Watchdog Pro', tag + 'pending button')
                check(page.locator('.lockrow').count() >= 3, tag + 'pending rows')
                page.close()

                page = visit('')
                page.fill('#vq', 'WagerTalk')
                page.wait_for_selector('#vlist a[href*="reviews/wagertalk.html"]', timeout=9000)
                check(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), tag + 'search overflow')
                menus = page.locator('#sitenav > a, #sitenav > .dd > a').all_text_contents()
                page.close()
                page = visit('pricing.html')
                same = page.locator('#sitenav > a, #sitenav > .dd > a').all_text_contents()
                clean = lambda x: [t.strip() for t in x if 'Sign' not in t and 'ccount' not in t and 'ashboard' not in t]
                check(clean(menus) == clean(same), tag + 'menus differ %s / %s' % (clean(menus), clean(same)))
                page.close()
                ctx.close()
                print('checked', engine, width)
            browser.close()
    server.shutdown()
    print('%d problem(s)' % len(failed))
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()
