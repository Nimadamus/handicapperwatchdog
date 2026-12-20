"""Run against published public markup. Member UI uses only an isolated fixture origin."""
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
SITE = 'https://handicapperwatchdog.com'
FIX = 'https://profile.invalid'
CID = 'fb5fa6ab1f'


def run(live=False):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for width in (390, 1440):
            ctx = browser.new_context(viewport={'width': width, 'height': 840}, service_workers='block')
            page = ctx.new_page()
            errors, checked = [], set()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(8000)
            loc = page.locator
            profile = '/handicappers/' + CID + '.html'
            data = ctx.request.get(SITE + '/data/p/' + CID + '.json').json()
            overview = data['overview']
            results = 'W' * overview['w'] + 'L' * overview['l'] + 'P' * overview['p']
            end = date(2026, 3, 10)
            ledger = [dict(d=str(end - timedelta(days=i)), r=r, pk='Fixture', sp='NFL',
                           mk='Spread', m='Example', o=-110, u=1, pl={'W': .91, 'P': 0, 'L': -1}[r])
                      for i, r in enumerate(results)]

            def route(r):
                path = urlsplit(r.request.url).path
                fixture = r.request.url.startswith(FIX + '/')
                if r.request.method != 'GET' or not (fixture or r.request.url.startswith(SITE + '/')):
                    return r.abort()
                if fixture and path == '/pro.js':
                    return r.fulfill(content_type='application/javascript', body="""
                        window.HWD = {ready: Promise.resolve({pro:true,api:true}),followButton:()=>{},
                            capper: async () => ({ledger:window.fixtureRows})};
                    """)
                if fixture and path.startswith('/data/p/'):
                    return r.fulfill(json=data)
                if path in ('/capper.js', '/explore.js'):
                    source = ROOT / path[1:]
                    if not live:
                        return r.fulfill(path=source)
                    response = r.fetch(url=SITE + path)
                    if response.text().replace('\r\n', '\n') == source.read_text(encoding='utf8'):
                        checked.add(path)
                    return r.fulfill(response=response)
                if fixture:
                    return r.fulfill(response=r.fetch(url=SITE + path))
                return r.continue_()

            page.route('**/*', route)
            def go(url):
                page.goto(url, wait_until='domcontentloaded', timeout=30000)

            ranking = SITE + '/cappers.html?min=1&sort=roi&dir=asc&page=2'
            go(ranking)
            first = loc('#rows tr[data-href]').first
            href = first.get_attribute('data-href')
            first.locator('a').first.click()
            loc('#snav').wait_for()
            title = page.title()
            page.go_back(wait_until='domcontentloaded')
            expect(first).to_have_attribute('data-href', href)
            expect(page).to_have_url(ranking)
            go(SITE + '/' + href + '?id=0000000000#picks')
            loc('#snav').wait_for()
            assert page.title() == title
            expect(loc('#picks')).to_be_visible()
            if width == 390:
                expect(loc('#picks .sectog').first).to_have_attribute('aria-expanded', 'true')
            print('public rankings and canonical profile PASS', width, flush=True)
            page.add_init_script('window.fixtureRows=' + json.dumps(ledger))
            base = FIX + profile + '?ref=test'
            shared = '#explore?from=2026-03-01&per=W&roll=25'
            go(base + shared)
            expect(loc('#ex-out')).to_contain_text('10 graded picks from')
            assert loc('#ex-url').input_value().endswith(shared)
            if width == 390:
                toggle = loc('#explore .sectog').first
                expect(toggle).to_have_attribute('aria-expanded', 'true')
                toggle.click()
                expect(loc('#ex-from')).not_to_be_visible()
                toggle.click()
            for days in (30, 90, 365):
                loc(f'#ex-quick [data-q="{days}"]').click()
                expect(loc('#ex-from')).to_have_value(str(end - timedelta(days=days-1)))
                expect(loc('#ex-out')).to_contain_text(f'{min(days, len(ledger))} graded picks from')
            loc('#ex-to').fill('2026-03-01')
            loc('#ex-from').fill('2026-03-02')
            expect(loc('#ex-out [role=alert]')).to_be_visible()
            loc('#ex-quick [data-q=""]').click()
            expect(loc('#ex-out')).to_contain_text('(all time)')
            link = loc('.unl.owned a')
            assert link.evaluate('a=>a.href') == base + '#picks'
            link.click()
            expect(page).to_have_url(base + '#picks')
            page.reload(wait_until='domcontentloaded')
            expect(loc('#ex-out')).to_contain_text('(all time)')
            go(FIX + profile + '?ref=2#explore?from=2026-02-31&per=W&extra=%')
            expect(loc('#ex-from')).to_have_value('')
            expect(loc('#ex-per .on')).to_have_attribute('data-per', 'W')
            assert not errors, errors
            if live:
                assert checked == {'/capper.js', '/explore.js'}, checked
            print('synthetic ledger PASS', width)
            ctx.close()
        browser.close()


if __name__ == '__main__':
    run()
