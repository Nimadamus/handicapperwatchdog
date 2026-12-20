"""Headless navigation regressions against public markup with isolated search feeds."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

SITE = 'https://handicapperwatchdog.com'
SCRIPT = Path(__file__).resolve().parents[1] / 'site-search.js'


def run(live=False):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for width in (390, 1440):
            ctx = browser.new_context(viewport={'width': width, 'height': 850},
                                      has_touch=width == 390, service_workers='block')
            page = ctx.new_page()
            page.set_default_timeout(6500)
            held, scripts, errors = [], [], []
            page.on('pageerror', lambda e: errors.append(str(e)))

            def route(r):
                url = r.request.url.split('?')[0]
                if not url.startswith(SITE + '/') or r.request.method != 'GET':
                    return r.abort()
                if url == SITE + '/site-search.js':
                    if live:
                        response = r.fetch()
                        scripts.append(response.text().replace('\r\n', '\n') == SCRIPT.read_text(encoding='utf8'))
                        return r.fulfill(response=response)
                    return r.fulfill(path=SCRIPT)
                if url == SITE + '/data/ids.json':
                    return held.append(r)
                if url == SITE + '/data/services.json':
                    return r.fulfill(json=[])
                return r.continue_()

            page.route('**/*', route)
            loc = page.locator
            url = SITE + '/research/tools.html#fees'
            page.goto(url, wait_until='domcontentloaded', timeout=30000)
            trigger = loc('.wd-open')
            expect(trigger).to_be_visible()
            expect(loc('a[href$="#fees"][aria-current=page]')).to_be_visible()
            loc('.params input').first.fill('17')
            loc('a.skip').focus()
            page.keyboard.press('Enter')
            expect(loc('main')).to_be_focused()
            expect(page).to_have_url(url)
            expect(loc('.params input').first).to_have_value('17')
            menu = loc('#navtoggle')
            if width == 390:
                menu.focus()
                page.keyboard.press('Space')
                page.keyboard.press('Tab')
                expect(loc('#sitenav a').first).to_be_focused()
                page.keyboard.press('Escape')
                expect(menu).to_be_focused()
                expect(menu).not_to_be_checked()
                loc('.navbtn').tap()
                expect(menu).to_be_checked()
                page.set_viewport_size({'width': 1200, 'height': 850})
                expect(menu).not_to_be_checked()
                page.set_viewport_size({'width': width, 'height': 850})
                loc('.navbtn').tap()
                trigger.focus()
                expect(menu).not_to_be_checked()
            page.keyboard.press('/')
            q = loc('.wd-form input[name=q]')
            expect(q).to_be_focused()
            q.fill('pricing')
            q.press('Enter')
            expect(loc('.wd-note')).to_have_text('Searching…')
            loc('.wd-head button').click()
            expect(trigger).to_be_focused()
            trigger.click()
            expect(q).to_be_focused()
            held.pop().fulfill(json={'sports': ['NFL'], 'ids': []})
            expect(loc('.wd-note')).to_contain_text('match')
            page.wait_for_timeout(350)
            expect(page).to_have_url(url)
            q.press('Escape')
            expect(trigger).to_be_focused()
            trigger.click()
            q.fill('bankroll risk')
            q.press('ArrowDown')
            expect(q).to_have_attribute('aria-activedescendant', 'wd-option-0')
            q.press('Enter')
            expect(page).to_have_url(url.replace('#fees', '#exposure'))
            expect(loc('.wd-dialog')).not_to_be_visible()
            page.goto(SITE + '/', wait_until='domcontentloaded', timeout=30000)
            q = loc('#vsearch input[name=q]')
            expect(loc('#vlist')).to_have_attribute('role', 'listbox')
            q.fill('nfl')
            expect(loc('.wd-note')).to_have_text('Searching…')
            held.pop().fulfill(status=503, body='')
            expect(loc('.wd-note')).to_contain_text('Records unavailable')
            q.press('Tab')
            q.focus()
            expect(loc('.wd-note')).to_have_text('Searching…')
            q.press('Enter')
            q.fill('nflx')
            q.fill('nfl')
            held.pop().fulfill(json={'sports': ['NFL'], 'ids': []})
            expect(loc('#vlist a').first).to_have_attribute('href', SITE + '/cappers.html?sport=NFL')
            page.wait_for_timeout(350)
            expect(page).to_have_url(SITE + '/')
            q.press('ArrowUp')
            q.press('Escape')
            expect(q).to_have_attribute('aria-expanded', 'false')
            assert not errors, errors
            if live:
                assert scripts == [True, True], scripts
            print('PASS', width, 'published' if live else 'local script')
            ctx.close()
        browser.close()


if __name__ == '__main__':
    run()
