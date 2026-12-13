"""Check the community-specific browser paths on a private, generated build."""
from pathlib import Path
from sportsbook_matrix import Quiet, ThreadingHTTPServer, threading, partial, sync_playwright
import sys
import json

rows = json.loads(Path('content/communities.json').read_bytes())


def exercise(browser, base, width):
    page = browser.new_page(viewport={'width': width, 'height': 930}, has_touch=width < 600)
    page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
    page.set_default_timeout(4000)
    path = base + 'reviews/index.html#'
    page.goto(path + 'communities')
    assert page.locator('.community-owner').first.is_visible()
    assert not page.locator('#revgrid').is_visible()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    if proof:
        page.screenshot(path=str(proof / f'comparison-{width}.png'))
    for i in range(7):
        page.select_option('#community-compare select', str(i))
        assert page.locator('.community-topic:visible').count() == 1
        for j, row in enumerate(rows):
            topic = page.locator('.community-topic:visible>div>div').nth(j)
            assert topic.locator('p').inner_text() == row['sections'][i]['body'][0]
            link = topic.locator('a').last
            href = link.get_attribute('href')
            assert href == f"#community-{row['slug']}-finding-{i+1}"
            if width == 1440 or i == 2:
                link.click()
                page.wait_for_selector(href+':visible')
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert page.locator(href).bounding_box()['y'] >= 50
                page.locator(href+' a').first.click()
                page.wait_for_selector('li:target a')
                assert page.locator('li:target a').get_attribute('href') == row['sources'][row['sections'][i]['references'][0]-1]['url']
                page.locator('.community-review:visible>a').click()
                page.wait_for_selector('#community-compare select')
    page.locator('.community-entry').last.click()
    page.wait_for_selector('#trustmyrecord:visible')
    if proof:
        page.screenshot(path=str(proof / f'ownership-{width}.png'))
    assert 'own product' in page.inner_text('#trustmyrecord .community-owner')
    assert page.locator('.community-review:visible').count()==1
    page.click('#trustmyrecord a[href$="#corrections"]')
    page.wait_for_selector('#corrections')
    page.goto(path + 'pick-services')
    page.wait_for_selector('#revq')
    assert page.locator('#revgrid').is_visible()
    for term, row in zip(('Covers Forum','r/sportsbook','SBR','TrustMyRecord'), rows):
        page.goto(base)
        page.fill('#vq',term)
        page.locator(f'#vlist a[href$="#{row["slug"]}"]').first.click()
        page.wait_for_selector('#'+row['slug']+':visible')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    same_page_search(page)
    print(width,'PASS',flush=True)
    page.close()


def same_page_search(page):
    for query, slug in [('Covers Forum', 'covers-forum'), ('TrustMyRecord', 'trustmyrecord')]:
        page.click('.wd-open')
        page.fill('dialog input', query)
        result = page.locator(f'dialog a[href$="#{slug}"]').first
        result.wait_for()
        if slug == 'trustmyrecord':
            page.locator('dialog input').press('Enter')
        else:
            result.click()
        page.wait_for_selector('#'+slug+':visible')
        assert not page.locator('dialog').is_visible()
        assert page.locator('#'+slug).bounding_box()['y'] >= 50


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    proof = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(folder))) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            base=f'http://127.0.0.1:{server.server_port}/'
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel='msedge')
                for width in (390,1440,320):
                    exercise(b,base,width)
                p=b.new_page(java_script_enabled=False)
                p.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                p.goto(base+'reviews/index.html#communities')
                assert p.locator('.community-review:visible').count()==4
                assert p.locator('.community-topic:visible').count()==7
                print('Static content PASS')
                b.close()
        finally:
            server.shutdown()
