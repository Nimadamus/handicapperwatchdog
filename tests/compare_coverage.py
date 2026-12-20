"""Compare and analytics checks. Only public frontend assets can be fetched."""
import csv
import io
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
IDS = ['aaaaaaaaaa','bbbbbbbbbb']
SUMMARY = dict(w=2,l=1,p=1,picks=4,net=2,units=2,roi=66.67,win_pct=66.7)
INDEX = dict(meta=dict(built_at='2026-12-20T12:00:00Z',pro=dict(contest=False)),
             cappers=[dict(SUMMARY,id=i,name=n,profile=True) for i,n in zip(IDS,['Alpha','Bravo'])])
STUB = """
const create = URL.createObjectURL.bind(URL);
URL.createObjectURL = blob=>{window.downloaded=blob.text();return create(blob);};
document.addEventListener('click',e=>{if(e.target.download)e.preventDefault();},true);
const ledger = [['2026-12-20','W',2],['2026-12-19','L',-1],['2026-11-21','P',0],['2026-09-01','W',1]]
 .map(([d,r,pl])=>({d,r,pl,sp:r==='P'?'NBA':'NFL',mk:r==='L'?'First half spread':'Spread',m:'A @ B',pk:'A +3',f:'1-2',o:100,u:1}));
const mode=location.search,count={};window.HWD={ready:Promise.resolve({api:true,signed_in:!mode.includes('visitor'),pro:!mode.includes('visitor')}),
 savePrefs:async()=>({_status:200,min_agree:3,sports:[],views:[],screens:[]}),
 followsNow:async()=>[],board:async()=>({cube:{},ledgers:{}}),
 capper:async id=>{
   count[id]=(count[id]||0)+1;
   if(id==='aaaaaaaaaa' && count[id]===1){
     if(location.pathname.includes('dashboard') && !mode.includes('nav'))throw Error('fixture outage');
     if(mode.includes('returns'))return {ledger:ledger.map(x=>({...x,pl:0}))};
     if(mode.includes('wrong'))return {ledger:ledger.map(x=>({...x,r:'W'}))};
     if(mode.includes('partial'))return {ledger:ledger.slice(0,1)};
   }
   return {ledger};
 }};
"""


def check(b, files, width, case):
    page = b.new_page(viewport=dict(width=width,height=844),service_workers='block')
    page.set_default_timeout(4000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def serve(r):
        f = r.request.url.split('?')[0].split('/')[-1]
        if f=='index.json':
            return r.fulfill(json=INDEX)
        if f.endswith('.json'):
            return r.fulfill(json=dict(gated=True,detail=True,overview=SUMMARY,summary=SUMMARY,
                sport_detail={'NFL':{'overall':SUMMARY},'NBA':{'overall':SUMMARY}},
                windows={'r7':dict(w=1,l=1,p=0,picks=2,net=1)},
                ledger=[dict(d='2026-12-20',r='W',pl=2,sp='NFL',mk='Spread',m='A @ B',pk='A +3')]))
        if f=='pro.js':
            return r.fulfill(body=STUB,content_type='application/javascript')
        if f in files:
            return r.fulfill(body=files[f],content_type='text/html' if f.endswith('html')
                             else 'text/css' if f.endswith('css') else 'application/javascript')
        r.abort()
    page.route('**/*',serve)
    try:
        if case=='combined':
            page.goto('https://fixture.invalid/dashboard.html?nav=1#analytics/'+IDS[0])
            page.click('[data-anrange="30"]')
            page.click('[data-ansp="NFL"]')
            page.click('[data-anmk="First half spread"]')
            assert 'market=First+half+spread' in page.url
            page.reload()
            page.wait_for_selector('.anstats')
            assert '-1.00u' in page.inner_text('.anstats').replace('−','-')
            for key,value in [('range','30'),('sp','NFL'),('mk','First half spread')]:
                assert page.get_attribute('[data-an'+key+'="'+value+'"]','aria-pressed')=='true'
            page.click('[data-ansp="NBA"]')
            assert 'market=' not in page.url and 'sport=NBA' in page.url
        elif case=='stale':
            page.goto('https://fixture.invalid/dashboard.html?nav=1#analytics/'+IDS[0]+'?sport=Retired')
            page.wait_for_selector('[data-anreset]')
            assert not page.locator('.anstats').count()
            page.click('[data-anreset]')
            page.wait_for_selector('.anstats')
            assert 'sport=' not in page.url
        elif case=='missing':
            page.goto('https://fixture.invalid/dashboard.html?nav=1#analytics/cccccccccc')
            page.wait_for_function("document.querySelector('#dview')?.innerText.length>5")
            assert not page.locator('.anhead').count(), 'different handicapper displayed'
            assert 'unavailable' in page.inner_text('#dview').lower()
            assert page.evaluate('Object.keys(count).length')==0
        elif case=='implicit':
            page.goto('https://fixture.invalid/dashboard.html?nav=1#analytics')
            page.wait_for_selector('.anstats')
            assert page.url.endswith('#analytics/'+IDS[0])
            page.fill('#anq','Bravo')
            page.click('#sugg [data-analyze]')
            page.wait_for_function("location.hash.endsWith('bbbbbbbbbb')")
            page.go_back()
            page.wait_for_function("document.querySelector('.anhead')?.innerText.includes('Alpha')")
        elif case=='switch':
            page.goto('https://fixture.invalid/dashboard.html?nav=1#analytics/'+IDS[0])
            page.click('[data-anrange="30"]')
            page.fill('#anq','Bravo')
            page.click('#sugg [data-analyze]')
            page.wait_for_selector('[data-anrange]')
            assert 'Bravo' in page.inner_text('.anhead')
            page.go_back()
            page.wait_for_selector('.anhead')
            assert 'Alpha' in page.inner_text('.anhead')
            assert '3 graded picks' in page.inner_text('.anstats')
            page.reload()
            page.wait_for_selector('.anstats')
            assert '3 graded picks' in page.inner_text('.anstats')
            page.go_forward()
            page.wait_for_selector('.anstats')
            assert 'Bravo' in page.inner_text('.anhead')
        elif case=='shared':
            page.goto('https://fixture.invalid/compare.html?src=nav&ids=CCCCCCCCCC,AAAAAAAAAA,bbbbbbbbbb&p=30#cmp')
            page.wait_for_selector('.cmpt')
            assert 'src=nav' in page.url and page.url.endswith('#cmp')
            assert page.locator('[data-rm]').count()==2
            assert 'unavailable' in page.inner_text('#cmp').lower()
            page.click('#seg [data-p="90"]')
            page.click('[data-rm="bbbbbbbbbb"]')
            assert page.locator('[data-rm]').count()==1
            page.go_back()
            page.wait_for_selector('[data-rm="bbbbbbbbbb"]')
            assert 'p=90' in page.url
            page.go_back()
            assert 'p=30' in page.url
            page.go_forward()
            page.reload()
            page.wait_for_selector('.cmpt')
            assert page.locator('[data-rm]').count()==2
            assert 'p=90' in page.url and 'src=nav' in page.url and page.url.endswith('#cmp')
        elif case=='analytics':
            page.goto('https://fixture.invalid/dashboard.html#analytics/'+IDS[0])
            page.wait_for_selector('.wins .win')
            first = page.locator('.wins .win').first.inner_text()
            assert '+1.00u' in first,first
            page.click('.journeyNotice [data-analyze]')
            page.wait_for_selector('[data-anrange]')
            page.click('[data-anrange="30"]')
            assert '+1.00u' in page.inner_text('.anstats')
            assert '3 graded picks' in page.inner_text('.anstats')
        else:
            page.goto('https://fixture.invalid/compare.html?ids='+','.join(IDS)+'&p=30&case='+case)
            if case=='visitor':
                page.wait_for_selector('#cmp a[href="pricing.html"]')
                assert page.evaluate('Object.keys(count).length')==0
                return
            page.wait_for_selector('.cmpt')
            def cell(row, col=1):
                return page.locator('.cmpt tbody tr').nth(row).locator('td').nth(col).inner_text()
            if case!='chart':
                assert cell(1)=='n/a',cell(1)
                assert cell(1,2).startswith('3')
                assert page.is_disabled('#cmpcsv')
                page.click('#cmpretry')
                page.wait_for_selector('#cmpcsv:enabled')
                assert page.evaluate('count.bbbbbbbbbb')==1
            assert cell(0)=='1-1-1' and cell(2)=='+1.00' and cell(3)=='+50.0%'
            page.click('#cmpcsv')
            cells=list(csv.reader(io.StringIO(page.evaluate('window.downloaded'))))
            assert cells[1][1:]==['1-1-1','1-1-1']
            assert cells[2][1:]==['3','3'] and cells[3][1:]==['1','1']
            svg=page.locator('.cchart svg')
            svg.evaluate("""s=>{
              const p=s.createSVGPoint();p.x=s.viewBox.baseVal.width-8;p.y=70;
              const v=p.matrixTransform(s.getScreenCTM());
              s.dispatchEvent(new PointerEvent('pointermove',{clientX:v.x,clientY:v.y}));
            }""")
            assert 'Dec 20, 2026' in page.inner_text('#ct'),page.inner_text('#ct')
            page.click('#seg [data-p=""]')
            assert cell(0)=='2-1-1'
            page.click('#seg [data-p="90"]')
            assert cell(0)=='1-1-1'
        assert not errors,errors
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()


def run(live=False,widths=(320,390,1440)):
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True)
        request=b.new_context().request
        files={}
        for name in ('pro-lib.js','style.css','dashboard.html','dashboard.js','analytics.js','dashboard.css','compare.html','compare.js'):
            if live:
                response=request.get('https://handicapperwatchdog.com/'+name)
                assert response.ok
                files[name]=response.body()
            else:
                files[name]=(ROOT/name).read_bytes()
        failed=[]
        for width in widths:
            for case in ['partial','wrong','returns','chart','analytics','visitor','switch','missing','shared','combined','stale','implicit']:
                try:
                    check(b,files,width,case)
                    print(width,case,'OK',flush=True)
                except Exception as e:
                    failed.append((width,case,e.__traceback__.tb_next.tb_lineno,str(e)[:145]))
        b.close()
        assert not failed,failed


if __name__=='__main__':
    run()
