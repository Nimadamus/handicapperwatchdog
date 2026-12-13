from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
fixture=dict(meta=dict(tracked=6,built_at='2026-12-13T01:50:00Z'),cappers=[dict(id='259f310b1'+str(i),name='Example'+str(i),profile=True,src='Covers',tier='established',w=170,l=130,p=0,picks=300,units=15,roi=5,win_pct=56.7,last_pick='2026-12-12' if i else '2026-12-05',sports=['NFL'],bs={'NFL':[93,8,8.6,55,'51-42']},r7=dict(picks=77,w=47,l=28,p=2,net=13.97,roi=18.63,win_pct=62.7),streak=2) for i in range(6)])
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome')
 for w in (390,1440):
  q=b.new_page(viewport=dict(width=w,height=840))
  q.set_default_timeout(2500)
  q.clock.set_fixed_time('2026-12-13T02:00:00Z')
  def route(r):
   u=r.request.url.split('?')[0]
   if u.endswith('data/index.json'):return r.fulfill(json=fixture)
   for f in ['cappers.html','app.js','style.css']:
    if u.endswith('/'+f):return r.fulfill(path=root/f)
   return r.fulfill(status=204)
  q.route('**/*',route)
  q.goto('https://local.invalid/cappers.html?sport=NFL&t=r7&min=250')
  q.wait_for_selector('#rows tr.go')
  assert 't=r7' not in q.url and q.input_value('#fTime')=='all'
  assert '30 picks' in q.inner_text('#rankScope') and 'account' in q.text_content('label[for=fMin]')
  assert 'Overall streak' in q.text_content('#head') and 'Today' in q.text_content('#rows')
  q.select_option('#fAct','7')
  assert q.locator('#rows tr.go').count()==6
  q.click('#reset')
  q.select_option('#fTime','r7')
  for x in ['Example1','259f310b11']:
   q.fill('#q',x);q.wait_for_timeout(250)
   assert not q.locator('#rows tr.go').count() and 'View profile' in q.inner_text('#rankScope')
  q.select_option('#fSport','NFL')
  assert q.input_value('#fTime')=='all' and 't=r7' not in q.url
  q.reload();q.wait_for_selector('#rows tr.go')
  assert q.is_disabled('#fTime') and q.input_value('#fTime')=='all'
  q.click('#reset');assert q.is_enabled('#fTime')
  print(w,'ranking filter changes passed')

