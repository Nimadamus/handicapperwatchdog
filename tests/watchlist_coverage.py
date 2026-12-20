"""Headless dashboard checks with in-memory membership, preferences and histories."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STUB = """
const ids = Array.from({length:100}, (_,i)=>String(i+1).padStart(10,'0'));
let calls = 0, active = 0, peak = 0, fail = location.search === '?fail';
const prefs = {_status:200,min_agree:3,sports:[],views:[],screens:[]};
window.HWD = {
 ready: Promise.resolve({api:true,signed_in:true,pro:true}),
 followsNow: async()=>ids, board: async()=>({ledgers:{},cube:{},days:30}),
 savePrefs: async patch=>{
   if(location.search==='?offline')throw Error('offline');
   if(patch.screens)prefs.screens=patch.screens;
   return prefs;
 },
 capper: async id=>{
   calls++; peak=Math.max(peak,++active);
   await new Promise(r=>setTimeout(r,2));
   active--;
   if(fail && id===ids[0])return {ledger:[]};
   return {ledger:[{r:+id<=60?'W':+id<=90?'L':'P',pl:+id<=60?1.25:+id<=90?-1:0,d:new Date(Date.now()-86400000).toISOString().slice(0,10),
     sp:'NBA',m:'Fixture',pk:'Home',mk:'Spread'}]};
 }
};
"""


def check(browser, files, width, case):
    page = browser.new_page(viewport={'width':width,'height':840},service_workers='block')
    page.set_default_timeout(6500)
    errors = []
    page.on('pageerror',lambda error:errors.append(str(error)))
    def route(r):
        name = r.request.url.split('?')[0].split('/')[-1]
        if name == 'index.json':
            return r.fulfill(json={'meta':{'pro':{'contest':False}},'cappers':[
                dict(id=str(i).zfill(10),name='Player '+str(i),picks=1,w=int(i<=60),l=int(60<i<=90),p=int(i>90),
                     units=1.25 if i<=60 else -1 if i<=90 else 0,roi=125 if i<=60 else -100 if i<=90 else None)
                for i in range(1,101)]})
        if name == 'pro.js':
            return r.fulfill(body=STUB,content_type='application/javascript')
        if name in files:
            return r.fulfill(body=files[name],content_type='text/html' if name.endswith('html')
                             else 'text/css' if name.endswith('css') else 'application/javascript')
        return r.abort()
    page.route('**/*',route)
    try:
        page.goto('https://fixture.invalid/dashboard.html?'+case+'#results')
        page.wait_for_selector('#dview .tbl, #dview .journeyNotice')
        page.wait_for_function("active===0 && calls>0")
        page.wait_for_timeout(120)
        assert not errors,errors
        if case == 'fail':
            assert page.locator('[data-retrylogs]').is_visible(), 'no retry on Results'
            assert page.is_disabled('[data-csv]'), 'partial CSV'
            assert not page.locator('#dview .kp').count(), 'partial totals'
            page.evaluate('fail=false')
            page.evaluate("location.hash='watchlist'")
            page.wait_for_selector('.tiles')
            assert '+43.75u' not in page.inner_text('.tiles')
            page.evaluate("location.hash='results'")
            page.wait_for_selector('[data-csv]')
            page.click('[data-retrylogs]')
            page.wait_for_selector('[data-csv]:enabled')
        assert page.evaluate('peak')<=5
        assert page.evaluate('calls')==(101 if case=='fail' else 100), page.evaluate('calls')
        assert '+45.00u' in page.inner_text('#dview'),page.inner_text('#dview')[:160]
        assert '50.0%' in page.inner_text('#dview .grid.g4')
        page.evaluate("location.hash='watchlist'")
        page.wait_for_selector('.tiles')
        assert page.inner_text('.tiles').count('+45.00u') == 3
        page.evaluate("location.hash='overview'")
        page.wait_for_selector('.grid.mine')
        assert '+45.00u' in page.inner_text('.grid.mine')
        page.evaluate("location.hash='rankings'")
        page.wait_for_selector('#sform, [data-reload]')
        if case=='offline':
            assert not page.locator('#sform').count(), 'saved screens fall back to browser on network failure'
            assert page.locator('#dview [data-reload]').is_visible()
        else:
            if not page.is_visible('#rk_min'):
                page.click('[data-ftoggle="rk"]')
            page.select_option('#rk_min','10')
            page.fill('#sname','My filter')
            page.click('#sform button')
            page.wait_for_selector('[data-screen]')
            page.select_option('#rk_min','50')
            page.click('[data-screen]')
            assert page.input_value('#rk_min') == '10'
            page.click('[data-delscreen]')
            page.wait_for_selector('[data-screen]',state='detached')
        assert not errors,errors
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()


def run(live=False):
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        request = b.new_context().request
        files = {}
        for name in ('pro-lib.js','style.css','dashboard.html','dashboard.js','analytics.js','dashboard.css'):
            if live:
                r = request.get('https://handicapperwatchdog.com/'+name)
                assert r.ok
                files[name] = r.body()
            else:
                files[name] = (ROOT/name).read_bytes()
        failed = []
        for w in (320,390,1440):
            for case in ('full','fail','offline'):
                try:
                    check(b,files,w,case)
                    print(w,case,'OK',flush=True)
                except Exception as e:
                    failed.append((w,case,e.__traceback__.tb_next.tb_lineno,str(e)[:110]))
        b.close()
        assert not failed, failed


if __name__ == '__main__':
    run()
