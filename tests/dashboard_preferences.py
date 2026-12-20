"""Isolated dashboard regression tests. All preferences and picks are fixtures."""
from datetime import date, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FILES = ('pro-lib.js','style.css','dashboard.html','dashboard.js','analytics.js','dashboard.css')
STUB = """
const ids=['aaaaaaaaaa','bbbbbbbbbb'];
const saved=()=>JSON.parse(localStorage.getItem('prefs')||'null') ||
  {daily:false,min_agree:3,sports:[],rules:{},views:[],screens:[]};
let pending=0, attempts=0, failNext=false;
window.HWD={
 ready:Promise.resolve({api:true,pro:true,signed_in:true}),
 followsNow:async()=>ids,
 board:async()=>({cube:{},ledgers:{},cuts:['2026-09-22','2026-11-21','2026-12-14']}),
 consensus:async()=>({sports:{}}),
 savePrefs:async patch=>{
   if(patch.visit){
     if(location.search==='?offline')throw Error('preferences offline');
     return {...saved(),_status:200};
   }
   pending++; attempts++;
   await new Promise(resolve=>setTimeout(resolve, 180));
   pending--;
   document.body.dataset.completed=String(attempts-pending);
   if(failNext){failNext=false;throw Error('fixture outage');}
   const result={...saved(),...patch};
   localStorage.setItem('prefs',JSON.stringify(result));
   return {...result,_status:200};
 },
 capper:async()=>({ledger:dates.map(d=>({r:'W',pl:1,d,sp:'NBA',mk:'Spread',pk:'Home',m:'Example'}))})
};
"""


def verify(b, files, width, case):
    page=b.new_page(viewport={'width':width,'height':820},service_workers='block')
    page.set_default_timeout(5000)
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    dates=[(date(2026,12,20)-timedelta(days=n)).isoformat() for n in [0,6,7,29,30,89,90,364,365]]
    def route(r):
        f=r.request.url.split('?')[0].split('/')[-1]
        if f=='index.json':
            return r.fulfill(json=dict(meta=dict(built_at='2026-12-20T20:00:00Z',pro=dict(contest=True)),
               cappers=[dict(id=i*10,name='Sample '+i,picks=9,w=9,l=0,p=0,units=9,roi=100)
                        for i in ('a','b')]))
        if f=='pro.js':
            return r.fulfill(body='const dates='+str(dates)+';'+STUB,content_type='application/javascript')
        if f in files:
            return r.fulfill(body=files[f],content_type='text/html' if f.endswith('html')
                             else 'text/css' if f.endswith('css') else 'application/javascript')
        return r.abort()
    page.route('**/*',route)
    try:
        page.goto('https://fixture.invalid/dashboard.html'+
                  ('?offline' if case=='offline' else '')+
                  ('#alerts' if case=='alerts' else '#results'))
        if case in ('rapid_views','rapid_screens'):
            screen=case=='rapid_screens'
            if screen:
                page.evaluate("location.hash='rankings'")
            form,field,action,remove=('sform','sname','data-screen','data-delscreen') if screen else ('vform','vname','data-view','data-delview')
            page.wait_for_selector('#'+form)
            page.evaluate("""([form,field])=>{
              for(const text of ['First','Second','Third']){
                document.getElementById(field).value=text;
                document.getElementById(form).requestSubmit();
              }
            }""",[form,field])
            page.wait_for_selector('body[data-completed="3"]')
            page.reload()
            page.wait_for_selector('#'+form)
            sel='['+action+']'
            assert page.locator(sel).all_text_contents()==['First','Second','Third'], page.locator(sel).all_text_contents()
            page.evaluate("""attr=>{
                const buttons=document.querySelectorAll('['+attr+']');
                buttons[0].click();buttons[2].click();
            }""",remove)
            page.wait_for_selector('body[data-completed="2"]')
            page.reload()
            page.wait_for_selector('#'+form)
            assert page.locator(sel).all_text_contents()==['Second'],page.locator(sel).all_text_contents()
        elif case=='alerts':
            page.wait_for_selector('[data-rule=streak]')
            page.evaluate("""()=>{
              const rows=document.querySelectorAll('[data-rule=streak]');
              rows.forEach((el,i)=>{el.value=String(i+4);el.dispatchEvent(new Event('change',{bubbles:true}));});
              for(const sp of ['NBA','NFL'])document.querySelector('[data-dsport='+sp+']').click();
            }""")
            page.wait_for_selector('body[data-completed="4"]')
            page.reload()
            page.wait_for_selector('[data-rule=streak]')
            assert page.locator('[data-rule=streak]').evaluate_all('els=>els.map(e=>e.value)')==['4','5'],page.evaluate('saved()')
            assert page.locator('[data-dsport][aria-pressed=true]').count()==2
            page.evaluate('failNext=true')
            page.check('#dd')
            page.wait_for_selector('body[data-completed="1"] #dd:enabled')
            assert not page.is_checked('#dd')
            page.check('#dd')
            page.wait_for_selector('body[data-completed="2"] #dd:checked:enabled')
            page.reload()
            assert page.is_checked('#dd')
        elif case=='offline':
            page.wait_for_selector('[data-csv]:enabled')
            assert not page.locator('#vform').count(), 'save form shown without settings'
            assert page.is_visible('#dview [data-reload]')
        else:
            page.wait_for_selector('[data-csv]')
            page.wait_for_selector('#dview .skel',state='detached')
            if not page.is_visible('#f_days'):
                page.click('[data-ftoggle=f]')
            if case=='dates':
                for days,n in [(7,4),(30,8),(90,12),(365,16),(0,18)]:
                    page.select_option('#f_days',str(days))
                    actual=page.locator('.picks tbody tr').count()
                    assert actual==n,(days,actual,n)
            else:
                page.select_option('#f_days','7')
                page.select_option('#f_id','aaaaaaaaaa')
                page.fill('#vname','Week')
                page.click('#vform button')
                page.wait_for_selector('[data-view]')
                page.reload()
                page.click('[data-view]')
                page.wait_for_selector('.picks')
                assert page.input_value('#f_days')=='7' and page.input_value('#f_id')=='aaaaaaaaaa'
                assert page.locator('.picks tbody tr').count()==2
                page.click('[data-delview]')
                page.wait_for_selector('[data-view]',state='detached')
                page.reload()
                page.wait_for_selector('#vform')
                assert not page.locator('[data-view]').count()
        assert not errors,errors
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()


def run(live=False,widths=(320,390,1440)):
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True)
        request=b.new_context().request
        files={}
        for name in FILES:
            if live:
                r=request.get('https://handicapperwatchdog.com/'+name)
                assert r.ok
                files[name]=r.body()
            else:
                files[name]=(ROOT/name).read_bytes()
        failed=[]
        for width in widths:
            for case in ('dates','offline','alerts','views','rapid_views','rapid_screens'):
                try:
                    verify(b,files,width,case)
                    print(width,case,'OK',flush=True)
                except Exception as e:
                    failed.append((width,case,e.__traceback__.tb_next.tb_lineno,str(e)[:125]))
        b.close()
        assert not failed,failed


if __name__=='__main__':
    run()
