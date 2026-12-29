from playwright.sync_api import sync_playwright
from pathlib import Path
import sys,os,urllib.parse
base='https://handicapperwatchdog.com'
api='https://api.handicapperwatchdog.com'
headers={'Access-Control-Allow-Origin':base,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'content-type','Access-Control-Allow-Methods':'POST, GET, OPTIONS'}
local=True
assert len(sys.argv)==2 and Path(sys.argv[1]).resolve().is_relative_to(Path('_preview').resolve())
second='lifetime' if 'data-plan="lifetime"' in (Path(sys.argv[1])/'pricing.html').read_text(encoding='utf8') else 'annual'
def route(r):
 q=r.request
 if q.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
 if q.url==api+'/api/checkout' and q.method=='POST':
  calls.append(q.post_data_json['plan'])
  if mode=='fail' and len(calls)==1:return r.abort()
  if mode=='busy' and len(calls)==1:return r.fulfill(status=503,json={'error':'Please retry later'},headers=headers)
  return r.fulfill(json={'url':base+'/mock-done'},headers=headers)
 if q.method!='GET':return r.abort()
 if q.url==base+'/mock-done':return r.fulfill(body='OK')
 if q.url==api+'/api/me':
  if mode=='offline':return r.abort()
  if local:return r.fulfill(json={'lifetime_offer':True,'billing':mode!='off','pro':mode=='member','signed_in':mode=='member'},headers=headers)
  return r.continue_()
 if q.url.startswith(base+'/'):
  if not local:return r.continue_()
  name=Path(urllib.parse.urlparse(q.url).path).name
  f=Path(sys.argv[1])/name
  if name=='pricing.js' and mode=='tracking':
   return r.fulfill(content_type='application/javascript',body="window.gtag=function(){throw Error('analytics disabled')};\n"+f.read_text(encoding='utf8'))
  if f.is_file():return r.fulfill(path=f)
 return r.abort()
with sync_playwright() as p:
 exe=next(Path(os.environ['LOCALAPPDATA']).glob('ms-playwright/chromium_headless_shell-*/**/chrome-headless-shell.exe'))
 b=p.chromium.launch(headless=True,executable_path=str(exe))
 for w in [390,1440]:
  for mode in (['monthly',second,'fail','offline','off','member','tracking','busy','back'] if local else ['monthly',second]):
   calls=[]
   t=b.new_page(viewport={'width':w,'height':844},service_workers='block')
   t.set_default_timeout(5000)
   t.route('**/*',route)
   errors=[]
   t.on('pageerror',lambda e:errors.append(str(e)))
   t.goto(base+'/pricing.html'+('?canceled=1' if mode=='back' else ''),wait_until='domcontentloaded')
   t.evaluate('()=>HWD.ready.then(s=>[s.api,s.billing])')
   plan=second if mode==second else 'monthly'
   btn=t.locator('[data-plan='+plan+']')
   print(w,mode,t.url,btn.inner_text(),round(btn.bounding_box()['y']),flush=True)
   if mode in ('off','member'):
    assert t.locator('[data-plan]:enabled').count()==0
    if mode=='member':assert t.locator('#notice a[href="dashboard.html"]').is_visible()
   else:
    if local and mode=='monthly':
      assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
    if mode=='back':assert 'canceled' in t.inner_text('#notice')
    btn.click()
    assert not calls
    t.wait_for_selector('#buyerDialog[open] #buyerEmail')
    t.fill('#buyerEmail','qa@example.com')
    t.locator('#buyDlgGo').click()
    if mode=='busy':
     t.get_by_text('Please retry later',exact=True).wait_for()
     btn.click()
     t.locator('#buyDlgGo').click()
    if mode=='fail':
     t.get_by_text('Checkout did not open.',exact=False).wait_for()
     btn.click()
     t.locator('#buyDlgGo').click()
    t.wait_for_url('**/mock-done')
    assert calls==[plan]*(2 if mode in ('fail','busy') else 1),calls
   assert not errors,errors
   t.close()
 b.close()
