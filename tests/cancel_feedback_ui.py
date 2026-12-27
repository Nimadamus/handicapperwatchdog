from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome')
 for width in (390,1440):
  page=b.new_page(viewport=dict(width=width,height=844))
  page.set_default_timeout(3000)
  errors=[]; posts=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  def route(r):
   u=r.request.url.split('?')[0]
   for f in ['account.html','style.css','account.js']:
    if u.endswith('/'+f):return r.fulfill(path=root/f)
   if u.endswith('/pro.js'):
    return r.fulfill(content_type='application/javascript',body="""window.HWD={api:'',ready:Promise.resolve({api:true,can_cancel:true,signed_in:true,pro:true,plan:'monthly',period_end:1900000000,feedback_recorded:location.hash==='#answered'})}""")
   if u.endswith('/api/cancel'):
    posts.append(r.request.post_data_json)
    return r.fulfill(json={'ok':True,'period_end':1900000000})
   return r.fulfill(status=204)
  page.route('**/*',route)
  for reason in ('','other','answered'):
   page.goto('https://local.invalid/account.html?case='+reason+'#'+reason)
   page.get_by_text('Cancel subscription',exact=True).click()
   assert page.locator('#bill').is_enabled()
   if reason=='answered':assert page.locator('[name=exitReason]').count()==0
   else:
    assert page.locator('[name=exitReason]').count()==6
    assert page.locator('#exitNote').is_hidden()
    assert page.locator('#stopForm [type=submit]').is_enabled()
    if reason:
     page.locator('.exitChips label',has_text='Other').click()
     page.fill('#exitNote','Example')
   assert page.locator('#stopForm').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
   page.click('#stopForm [type=submit]')
   page.get_by_text('Renewal is off',exact=False).wait_for()
   assert posts[-1]==({'reason':'other','comment':'Example'} if reason=='other' else {'reason':'','comment':''})
  assert not errors,errors
  print('Watchdog',width,'passed')
  page.close()

