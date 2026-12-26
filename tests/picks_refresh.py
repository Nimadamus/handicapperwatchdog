"""Headless regression for unchanged snapshots, Pacific midnight and disappearing leagues."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = """
let clock = Date.parse('2026-12-31T23:59:00-08:00');
Date.now = () => clock;
const timers = [], nativeTimer = window.setTimeout;
window.setTimeout = (fn, ms, ...args) => {
  if (ms === 300000) return timers.push(fn);
  return nativeTimer(fn, ms, ...args);
};
const picks = [{d:'Dec 31',m:'Old game',pick:'A'},{d:'Jan 1',m:'New game',pick:'B'}];
const player = {w:3,l:1,pct:'75%',units:1};
const sport = {size:4,consensus:picks.map(p=>({...p,n:3,side:p.pick})),
  contestants:[{...player,rank:1,picks},{...player,rank:2,picks:picks.slice(0,1)}]};
const feed = {fetched_at:new Date(clock).toISOString(),sports:{NFL:sport,NBA:sport}};
const entry = {id:'fb5fa6ab1f',name:'Profile',verified:true,cpicks:101,tier:'developing',
  start:new Date(clock+3600000).toISOString(),posted_at:new Date(clock-5000).toISOString()};
const ranked = [{...entry,league:'NFL'},{...entry,league:'NBA'}];
window.HWD = {ready:Promise.resolve({api:true,signed_in:true,pro:true}),
  savePrefs:()=>Promise.resolve({_status:200,min_agree:3,sports:[],screens:[],views:[]}),
  followsNow:()=>Promise.resolve([]),board:()=>Promise.resolve({ledgers:{},cube:{},days:30}),
  consensus:()=>window.down?Promise.reject(Error('paused')):Promise.resolve(feed),
  pending:()=>Promise.resolve({baked_at:new Date(clock).toISOString(),picks:ranked})};
"""


def verify(browser, width, files, case):
    page = browser.new_page(viewport=dict(width=width, height=844), service_workers='block')
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    def serve(route):
        name = route.request.url.split('?')[0].split('/')[-1]
        if name == 'index.json':
            return route.fulfill(json={'meta':{'pro':{'contest':True}},'cappers':[]})
        if name == 'pro.js':
            return route.fulfill(body=FIXTURE, content_type='application/javascript')
        if name in files:
            return route.fulfill(body=files[name], content_type='text/html' if name.endswith('html')
                                 else 'text/css' if name.endswith('css') else 'application/javascript')
        route.abort()
    page.route('**/*', serve)
    try:
        page.goto('https://fixture.invalid/'+('dashboard.html' if case=='dashboard' else 'top-picks.html'))
        if case == 'dashboard':
            page.wait_for_timeout(250)
            assert not errors, errors
            assert 'Old game' in page.inner_text('body'), page.inner_text('body')[-280:]
            assert page.evaluate('timers.length'), 'successful load stopped future refreshes'
            page.evaluate('clock += 300000; window.down=true; timers.shift()()')
            page.wait_for_timeout(100)
            assert 'temporarily unavailable' in page.inner_text('body')
            assert 'Old game' not in page.text_content('body')
            page.evaluate('window.down=false; timers.shift()()')
            page.wait_for_timeout(100)
            assert 'New game' in page.inner_text('body')
            assert 'Old game' not in page.text_content('body')
        elif case == 'midnight':
            page.click('[data-sp=NBA]')
            page.click('#tpBody details:first-of-type summary')
            assert page.locator('#tpBody details').count() == 2
            page.evaluate('clock += 300000; timers.shift()()')
            page.wait_for_timeout(100)
            assert 'Old game' not in page.text_content('#tpBody'), 'prior-day game remained open'
            assert page.locator('#tpBody details[open]').count() == 1
            assert '1 open' in page.inner_text('#tpBody summary')
            assert 'NBA' in page.inner_text('#tpBody h2')
            assert '5 minutes ago' in page.inner_text('#topRoot')
        else:
            page.select_option('#rankedPending select', 'NBA')
            page.evaluate('ranked.pop()')
            page.click('#rankedPending [data-refresh]')
            page.wait_for_timeout(100)
            assert not page.locator('#rankedPending article').count(), 'silently switched to other leagues'
            assert page.input_value('#rankedPending select') == 'NBA'
            page.select_option('#rankedPending select','')
            assert page.locator('#rankedPending article').count() == 1
        assert not errors, errors
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()


def run(live=False):
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        request = b.new_context().request
        files = {}
        for name in ('top-picks.html','top-picks.js','pro-lib.js','ranked-pending.js','style.css','dashboard.html','dashboard.js','analytics.js','dashboard.css'):
            if live:
                r = request.get('https://handicapperwatchdog.com/'+name)
                assert r.ok
                files[name] = r.body()
            else:
                files[name] = (ROOT/name).read_bytes()
        failed = []
        for w in (320,390,1440):
            for case in ('midnight','league','dashboard'):
                try:
                    verify(b,w,files,case)
                    print(w,case,'OK')
                except AssertionError as e:
                    failed.append((w,case,str(e)))
        b.close()
        assert not failed, failed


if __name__ == '__main__':
    run()
