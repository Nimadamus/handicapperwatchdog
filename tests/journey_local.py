from pathlib import Path
import os,sys,json,subprocess,secrets,socket,urllib.parse
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root))
import build
build.PRO_KEY=secrets.token_hex(32).encode()
out=root/'_preview'/'release-evidence'
assert out.resolve()==Path('C:/Users/BL/hwd-95-1217/_preview/release-evidence')
out.mkdir(exist_ok=True)
cid='259f310b1f'
def run(browser,v,w,case):
 site=root/'_preview'/('sales1217' if v=='before' else 'release-audit')
 with socket.socket() as sock:
  sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base='http://localhost:'+str(port)
 env={k:x for k,x in os.environ.items() if not k.startswith(('HWD_','STRIPE_','BREVO_','MAIL_'))}
 env.update(HWD_DEV_ROOT=str(site),HWD_PRO_KEY=build.PRO_KEY.decode())
 proc=subprocess.Popen(['node','backend/dev.mjs',str(port)],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 t=browser.new_page(viewport={'width':w,'height':844 if w<600 else 940},service_workers='block')
 events=[];errors=[];calls=[]
 try:
  assert b'dev server' in proc.stdout.readline()
  p=json.loads((site/'data/p'/f'{cid}.json').read_text(encoding='utf8'))
  board=build.seal_daily('board',{'ledgers':{cid:p['ledger']},'cube':{},'days':90},gz=True)
  t.on('pageerror',lambda e:errors.append(str(e)[:120]))
  t.set_default_timeout(8000)
  mixed = bool(os.getenv('HWD_OLD_PRO'))
  previous = subprocess.check_output(['git','show','fc962c3:pro.js'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) if mixed else None
  def route(r):
   q=r.request
   if not q.url.startswith(base+'/'):return r.abort()
   path=urllib.parse.urlparse(q.url).path
   if mixed and path=='/pro.js':
    return r.fulfill(content_type='application/javascript',body=previous)
   if path=='/track.js':
    txt=(site/'track.js').read_text(encoding='utf8')
    return r.fulfill(content_type='application/javascript',body=txt.replace("  var page =", "  API = location.origin; var page ="))
   if case in ('guest','free','ended'):
    if path=='/api/me':
     return r.fulfill(json={'signed_in':case!='guest','pro':False,'billing':True,'status':'canceled' if case=='ended' else None})
    if path.startswith('/data/x/') or path=='/api/pro/key':calls.append('private')
   if path=='/api/ev':events.append(json.loads(q.post_data)['e'])
   if path=='/api/checkout/complete':
    calls.append('complete')
    if case=='disconnect':return r.abort()
    if case=='pending':return r.fulfill(json={'pro':False})
   if path=='/data/x/board.bin':
    calls.append('board')
    if case=='board' and calls.count('board')==1:return r.abort()
    return r.fulfill(body=board)
   if path=='/data/x/consensus.bin':
    if '/top-picks.html' not in t.url or 'outage' not in calls:return r.fulfill(status=404,body='Unavailable')
    import datetime
    data={'fetched_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sports':{'NFL':{'consensus':[],'size':100,'contestants':[]}}}
    return r.fulfill(body=build.seal_daily('consensus',data))
   if path=='/data/x/'+cid+'.bin':
    # First response is incomplete. Retry uses test-only rows matching public W/L/P totals.
    calls.append('log')
    rows=p['ledger'] if calls.count('log')<=2 else [dict(p['ledger'][0],r=k,pk='Fixture only',pl={'W':1,'L':-1,'P':0}[k]) for k in 'WLP' for _ in range(p['overview'][k.lower()])]
    return r.fulfill(body=build.seal_daily('capper:'+cid,{'ledger':rows}))
   return r.continue_()
  t.route('**/*',route)
  def shot(key):
   t.wait_for_timeout(270)
   assert t.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),key
   if not mixed:t.screenshot(path=out/f'{v}-{key}-{w}.png')
  def go(path):t.goto(base+path,wait_until='domcontentloaded')
  if case in ('guest','free','ended'):
   for path,selector in [('/dashboard.html','.gate'),('/top-picks.html','[data-sample=contest]'),('/handicappers/'+cid+'.html','[data-sample=profile]')]:
    go(path); t.wait_for_selector(selector)
    t.wait_for_timeout(200)
    assert not calls and not errors,(calls,errors)
    assert not t.locator('[data-onbx],#dview,[data-anrange]').count()
    assert t.locator('[data-result]').count()<=10 and 'Fixture only' not in t.inner_text('body')
   print(v,w,case,'PASS dashboard, contest, profile',flush=True)
   return
  if case=='normal':
   for key,url in [('home','/index.html'),('review','/reviews/the-jewish-sharp.html'),('sport','/sports/nba.html')]:
    go(url)
    if key!='home':
     t.locator('.procta' if key=='review' else '.sportoffer').first.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    shot(key)
   for key,url in [('rankings','/cappers.html'),('contest','/top-picks.html')]:
    go(url)
    if v=='after':
     t.click('[data-sample="'+key+'"] summary')
     if key=='rankings':
      t.wait_for_selector('.sampleRows strong')
      a=t.inner_text('.sampleRows');t.click('[data-window=r30]');assert t.inner_text('.sampleRows')!=a
    else:t.wait_for_timeout(400)
    shot(key)
   go('/handicappers/'+cid+'.html')
   t.wait_for_selector('.unl a[href*="pricing"]')
   if v=='after':
    t.click('[data-sample=profile] summary');t.click('[data-outcome=L]')
    assert not t.locator('[data-result=W]:visible').count()
   t.locator('.unl').first.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
   if v=='after':
    assert not calls and 'Fixture only' not in t.inner_text('body')
    assert t.locator('[data-result]').count()<=10
   shot('profile')
   t.locator('.unl a[href*="pricing"]').first.click()
  else:go('/pricing.html')
  if case=='normal':shot('pricing')
  t.fill('#buyerEmail','hwdqa@example.com')
  t.click('[data-plan='+('monthly' if w<600 else 'annual')+']')
  t.wait_for_url('**/__stripe/**')
  t.click('form button')
  if case in ['disconnect','pending']:
   t.get_by_text('Check your Pro access',exact=True).wait_for()
   assert len(calls)==1
   shot(case)
  else:
   t.wait_for_url('**/betting-board.html?welcome=1')   # a new member lands on the board; the setup steps are one link away
   t.wait_for_selector('#bbWelcome a[href*="dashboard"]')
   go('/dashboard.html?welcome=1')
   if case=='board':
    t.wait_for_selector('[data-reload]');shot(case)
    if v=='after':
     t.click('[data-reload]');t.wait_for_selector('[data-onbx]')
     if not mixed: assert 'dashboard_ready' in events and 'dashboard_error' in events
   else:
    t.wait_for_selector('[data-onbx]')
    shot('welcome')
    if v=='after':
     assert 'badlands' in t.inner_text('#donb')
     assert '30-day ROI' in t.inner_text('#donb')
     t.click('#donb [data-follow]')
     t.get_by_text('Your watchlist is ready',exact=True).wait_for()
     shot('saved')
     t.click('#donb [data-analyze]')
     t.get_by_text('Retry full history',exact=True).wait_for()
     shot('incomplete')
     if not mixed: assert 'history_open' in events and 'history_ready' not in events
     if not mixed: assert 'history_error' in events
     t.get_by_text('Retry full history',exact=True).click()
     t.wait_for_selector('[data-anrange]')
     t.wait_for_timeout(350)
     assert calls.count('log')==3 and (mixed or events.count('history_ready')==1)
     go('/handicappers/'+cid+'.html')
     t.get_by_text('Your full history is open',exact=True).wait_for()
     assert not t.locator('.unl a[href*="pricing"]').count()
     assert '1,118' in t.inner_text('#lhead')
     shot('member-profile')
     go('/top-picks.html')
     t.get_by_text('Open contest picks are temporarily unavailable.',exact=True).wait_for()
     shot('contest-outage')
     calls.append('outage')
     t.reload()
     t.wait_for_selector('#tpBody')
     assert 'NFL consensus' in t.inner_text('#tpBody')
     go('/pricing.html')
     t.wait_for_selector('#notice a[href="dashboard.html"]')
     assert t.locator('[data-plan]:enabled').count()==0
     go('/dashboard.html#watchlist');t.get_by_text('badlands',exact=True).first.wait_for()
     if not mixed: assert all(events.count(k)==1 for k in ['journey_visit','pricing_visit','offer_visit','checkout_created','activation_ok','dashboard_ready','watch_saved','welcome_seen']),events
   assert t.evaluate('()=>HWD.ready.then(s=>s.pro)') is True
   if case=='normal':
    go('/account.html')
    t.click('[aria-controls=stopForm]')
    t.locator('#stopForm').evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    shot('account')
    if v=='after':
     t.click('#stopForm button[type=submit]')
     t.get_by_text('Renewal is off',exact=False).wait_for()
     go('/dashboard.html')
     assert t.evaluate('()=>HWD.ready.then(s=>s.pro && s.cancel_at_period_end)') is True
     go('/handicappers/'+cid+'.html')
     t.get_by_text('Your full history is open',exact=True).wait_for()
     go('/account.html')
     t.click('#out')
     t.wait_for_function("()=>!document.getElementById('out')")
     go('/dashboard.html')
     assert t.evaluate('()=>HWD.ready.then(s=>!s.pro && !s.signed_in)')
     assert 'Fixture only' not in t.inner_text('body')
     go('/handicappers/'+cid+'.html')
     t.wait_for_selector('[data-sample=profile]')
     assert 'Fixture only' not in t.inner_text('body')
     assert t.locator('[data-result]').count()<=10
  assert not errors,errors
  print(v,w,case,'PASS',','.join(events),flush=True)
 except Exception:
  print(t.url.split('?')[0],t.locator('body').inner_text()[:460],errors,events,flush=True)
  raise
 finally:
  proc.terminate();proc.wait();t.close()
with sync_playwright() as pw:
 exe=next(Path(os.environ['LOCALAPPDATA']).glob('ms-playwright/chromium_headless_shell-*/**/chrome-headless-shell.exe'))
 browser=pw.chromium.launch(headless=True,executable_path=str(exe))
 for v in sys.argv[1:] or ['before','after']:
  for w in [390,1440] if not os.getenv('NARROW_HWD') else [340,768]:
   for case in ['guest','free','ended'] if os.getenv('HWD_ACCESS_CHECK') else ['normal'] if os.getenv('NARROW_HWD') else (['normal','board','disconnect','pending'] if v=='after' else ['normal','board']):
    run(browser,v,w,case)
 browser.close()

