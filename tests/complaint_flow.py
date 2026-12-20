"""Run from the repo root against a local build. No live email or external services."""
import os
from pathlib import Path
import socket
import subprocess
import sys
from playwright.sync_api import sync_playwright


def verify_navigation(page, base):
    page.goto(base + 'contact.html?from=help')
    page.select_option('#cft', label='Billing or cancellation')
    page.fill('#cfm', 'General draft')
    page.evaluate("location.hash='complaint'")
    page.wait_for_selector('#case-details')
    assert not page.input_value('#cfm')
    page.fill('#cfm', 'Private report draft')
    page.go_back()
    page.wait_for_selector('#case-details', state='hidden')
    assert page.input_value('#cft') == 'Billing or cancellation'
    assert page.input_value('#cfm') == 'General draft'
    page.go_forward()
    page.wait_for_selector('#case-details')
    assert page.input_value('#cfm') == 'Private report draft'
    page.select_option('#cft', value='Complaint follow-up')
    assert page.url == base + 'contact.html?from=help#follow-up'
    page.select_option('#cft', label='Sign in problem')
    assert page.url == base + 'contact.html?from=help'
    assert page.input_value('#cfm') == 'General draft'


def verify(browser, base, width):
    context = browser.new_context(viewport={'width': width, 'height': 920}, has_touch=width < 600)
    page = context.new_page()
    page.set_default_timeout(4500)
    posted = []
    def local(route):
        request = route.request
        if not request.url.startswith(base):
            return route.abort()
        if request.url == base + 'api/contact':
            posted.append(request.post_data_json)
        route.continue_()
    context.route('**/*', local)
    verify_navigation(page, base)
    page.goto(base + 'contact.html#complaint')
    page.wait_for_selector('#case-details')
    page.wait_for_timeout(400)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert page.locator('#cfe').bounding_box()['y'] >= 60
    if len(sys.argv)>1:
        page.screenshot(path=str(Path(sys.argv[1])/f'complaint-{width}.png'))
    send = page.locator('#cf button[type=submit]')
    def fill():
        page.fill('#cfe', 'fixture@example.com')
        page.fill('#case-name', 'Example test service')
        page.select_option('#case-kind',label='Grading or record')
        page.fill('#case-goal', 'Correct the record')
        page.fill('#case-proof', 'Sample public rule')
        page.fill('#cfm', 'Local fixture <img src=x> disputed result')
        page.check('#case-consent')
    fill()
    page.fill('#cfm','https://example.com/account.html?login=private')
    send.click()
    page.wait_for_selector('#cfout.err')
    assert not posted
    page.fill('#cfm','Local fixture <img src=x> disputed result')
    send.click()
    page.wait_for_selector('#case-review')
    assert not posted and not page.locator('#case-review img').count()
    page.click('#case-edit')
    page.fill('#case-proof','Edited evidence')
    send.click()
    assert not posted
    assert 'Edited evidence' in page.inner_text('#case-review')
    page.route('**/api/contact',lambda r:r.fulfill(status=503,json={'error':'Temporary failure'}),times=1)
    send.click()
    page.wait_for_selector('#cfout.err')
    assert page.input_value('#case-proof')=='Edited evidence'
    send.click()
    page.wait_for_selector('#cfout.ok')
    assert len(posted)==1 and posted[0]['topic']=='Consumer complaint'
    ref=page.inner_text('#cfout').split('follow-up: ')[1].split('.')[0]
    assert ref and not page.input_value('#cfm')
    assert page.url == base + 'contact.html'
    with page.expect_download() as download:
        page.click('#receipt-save')
    text = download.value.path().read_text()
    assert ref in text and 'fixture@example.com' not in text and 'Edited evidence' not in text
    page.click('#receipt-update')
    assert page.input_value('#case-ref') == ref
    fill()
    page.fill('#case-ref',ref)
    page.select_option('#case-stage',label='Business reply')
    send.click()
    send.click()
    page.wait_for_selector('#cfout.ok')
    assert ref in page.inner_text('#receipt-ids') and 'Update reference' in page.inner_text('#receipt-ids')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert len(posted)==2 and ref in posted[1]['message'] and 'Business reply' in posted[1]['message']
    mails=page.evaluate("fetch('/api/dev/mails').then(r=>r.json()).then(x=>x.mails)")
    assert ref in mails[-4]['text'] and 'Edited evidence' in mails[-4]['text']
    assert ref in mails[-2]['text'] and 'Sample public rule' in mails[-2]['text']
    assert 'Edited evidence' not in mails[-3]['text']
    assert 'Edited evidence' not in mails[-1]['text'] and 'disputed result' not in mails[-1]['text']
    if width==390:
        page.goto(base+'contact.html')
        page.fill('#cfe','fixture@example.com')
        page.fill('#cfm','Test support message')
        send.click()
        page.wait_for_selector('#cfout.ok')
        assert posted[-1]['message']=='Test support message'
    context.close()
    print(width,'PASS',flush=True)


if __name__=='__main__':
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    origin=f'http://localhost:{port}/'
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','TMP','TEMP')}
    env['HWD_DEV_BIND']='127.0.0.1'
    server=subprocess.Popen(['node','backend/dev.mjs',str(port)],env=env,stdout=subprocess.PIPE)
    try:
        assert origin.rstrip('/').encode() in server.stdout.readline()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge')
            for width in (390,1440):
                verify(browser,origin,width)
            browser.close()
    finally:
        server.terminate()
        server.wait()
