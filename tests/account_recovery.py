"""Account rendering and recovery using only isolated in-memory responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]


def verify(browser, width, files=root):
    page = browser.new_page(viewport={'width':width, 'height':840}, service_workers='block')
    page.set_default_timeout(6000)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    rows = [dict(id=k, name=k, profile=True, w=3, l=1, picks=4, units=u, roi=r)
            for k,u,r in [('Missing', None, None), ('Zero', 0, 0), ('Gain', 1.5, 37.5)]]
    def route(r):
        name = r.request.url.split('?')[0].split('/')[-1]
        if r.request.method != 'GET':
            return r.abort()
        if name in ['account.html', 'account.js', 'style.css']:
            return r.fulfill(path=files/name)
        if name == 'index.json':
            return r.fulfill(json={'cappers':rows})
        if name == 'pro.js':
            return r.fulfill(content_type='application/javascript', body="""
            let attempt=0, saves=0;
            window.HWD={api:'',returnTo:()=>null,follows:()=>Promise.resolve([]),
              portal:()=>Promise.reject(Error('fixture')),
              digest:()=>++saves===1?Promise.resolve({error:'Unavailable'}):saves===2?
                Promise.resolve({digest:true,digest_reviews:false}):Promise.reject(Error('fixture')),
              followsNow:()=>++attempt===1?Promise.reject(Error('fixture')):Promise.resolve(['Missing','Zero','Gain']),
              ready:Promise.resolve({api:true,signed_in:true,pro:true,follows:3,email:'test@example.com',plan:'monthly'})};
            localStorage.setItem('hwd_since_v1', JSON.stringify({curAt:1,cur:{
              Missing:[2,1,0,2], Zero:[2,1,0,0,true], Gain:[2,1,0,0]}}));""")
        return r.fulfill(status=204)
    page.route('**/*', route)
    page.goto('https://fixture.invalid/account.html')
    page.click('#fw button')
    page.wait_for_selector('#fw li')
    assert 'ROI N/A' in page.inner_text('#fw')
    assert 'ROI 0.0%' in page.inner_text('#fw')
    assert 'ROI +37.5%' in page.inner_text('#fw')
    changes = page.locator('#fw li').all_inner_texts()
    assert [v.split(', ')[-1] for v in changes] == ['N/A','0.00u','N/A'], changes
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.click('#dg')
    assert not page.is_checked('#dg') and 'Unavailable' in page.inner_text('#dgmsg')
    page.click('#dg')
    page.click('#dgr')
    assert page.is_checked('#dg') and not page.is_checked('#dgr')
    page.click('#bill')
    page.wait_for_selector('#acct [role=alert]')
    assert page.is_enabled('#bill')
    assert not errors, errors
    page.close()
    print(width, 'follow recovery and unavailable values passed')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for width in (320, 390, 1440):
            verify(browser, width)
        browser.close()
