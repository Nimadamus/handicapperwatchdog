"""Buyer Reports from first click to public feed, in a real browser against backend/dev.mjs.
Usage: buyer_reports_browser.py <site built with HWD_BUYER_REPORTS=1> [folder for pictures] [file for the public feed]
All people and reports here are samples. Everything runs on this computer with keys that exist only in dev.mjs."""
import base64
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE, SHOTS, FEED = os.path.abspath(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else '', sys.argv[3] if len(sys.argv) > 3 else ''
SLUG = os.environ.get('HWD_SAMPLE_SERVICE') or json.load(open(SITE + '/data/services.json', encoding='utf-8'))['services'][0][0]
MODKEY = 'dev_only_moderator_key_000'
SECRETS = ['sample.buyer@example.com', 'sample.requester@example.com', 'We only need the month', 'It was the November charge', 'HONEYPOTSTORY', 'PENDINGONLY', 'REJECTEDSTORY']
STORY = ('SAMPLE TEXT, not a real customer. I paid for one month after seeing the price on the site. The charge matched the page. '
         'I canceled from the account screen and no second charge came. I could not find a full list of past picks with prices.')
fails, done = [], []


def check(name, ok, detail=''):
    (done if ok else fails).append(name)
    if not ok:
        print('FAIL', name, detail)


s = socket.socket()
s.bind(('127.0.0.1', 0))
PORT = s.getsockname()[1]
s.close()
B = 'http://localhost:%d' % PORT
env = dict(os.environ, HWD_PRO_KEY='fixture_key_for_local_tests_only', HWD_DEV_REPORTS='1', HWD_DEV_ROOT=SITE)
srv = subprocess.Popen(['node', os.path.join(ROOT, 'backend', 'dev.mjs'), str(PORT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=0x08000000 if os.name == 'nt' else 0)
ip = [0]


def api(path, body=None, **headers):
    ip[0] += 1
    h = {'origin': B, 'content-type': 'application/json', 'cf-connecting-ip': '10.1.0.%d' % ip[0], **{k.replace('_', '-'): v for k, v in headers.items()}}
    try:
        with urllib.request.urlopen(urllib.request.Request(B + path, None if body is None else json.dumps(body).encode(), h), timeout=20) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


def feed():
    return json.loads(api('/api/reports/public')[1])['reports']


def sample(**over):
    b = {'website': '', 'service': SLUG, 'purchase': 'active', 'month': '2026-11', 'price': '$9.99 a week', 'plan': 'Weekly', 'connection': 'none', 'name': 'Sample buyer 2', 'contact': '', 'truth': True, 'rules': True,
         'ratings': {'record': 'mixed', 'pricing': 'good', 'cancel': 'na', 'support': 'good', 'overall': 'good'}, 'notes': {'support': 'SAMPLE: a person answered the same day.'},
         'story': 'SAMPLE TEXT, not a real customer. The app was easy to use and the price was the one I saw before I paid. Support answered my question the same day.'}
    b.update(over)
    return b


def receipt():
    im = Image.new('RGB', (900, 520), 'white')
    d = ImageDraw.Draw(im)
    f = ImageFont.load_default(34)
    for i, t in enumerate(('SAMPLE RECEIPT', 'Service: weekly plan', 'Date: Nov 14, 2026', 'Amount: $9.99')):
        d.text((50, 40 + i * 70), t, fill='#222', font=f)
    d.rectangle((40, 360, 860, 460), fill=(255, 0, 0))      # the "card number": must be gone from what we receive
    d.text((60, 390), 'CARD 0000 0000 0000 0000', fill='white', font=f)
    ex = Image.Exif()
    ex[0x010E] = 'SECRETEXIF'
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=92, exif=ex)
    return out.getvalue()


def shot(g, name, sel=None):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    p = os.path.join(SHOTS, name + '.png')
    if sel:
        g.locator(sel).first.screenshot(path=p)
    else:
        g.evaluate("document.querySelectorAll('header').forEach(e=>e.style.position='static')")   # a sticky bar lands mid picture in a full page shot
        g.screenshot(path=p, full_page=True)


def fits(g, name):
    over = g.evaluate('document.documentElement.scrollWidth-innerWidth')
    check(name + ' fits', over <= 0, over)


def until(g, js):
    """The moderator page forbids eval, which wait_for_function needs, so ask again until it is true."""
    for _ in range(100):
        if g.evaluate(js):
            return
        g.wait_for_timeout(80)
    raise AssertionError('never true: ' + js)


def watch(c, noise):
    # WebKit upgrades localhost to https, as the page's own policy asks, so answer those from the plain server
    c.route(re.compile(r'^https://localhost'), lambda r: r.fulfill(response=r.fetch(url=r.request.url.replace('https:', 'http:', 1))))
    c.route(re.compile(r'^https?://(?!localhost)'), lambda r: r.continue_() if 'fonts.g' in r.request.url else r.fulfill(status=200, body=''))

    def page():
        g = c.new_page()
        g.on('pageerror', lambda e: noise.append('error ' + str(e)))
        g.on('console', lambda m: noise.append(m.text) if m.type == 'error' and 'status of 4' not in m.text else None)
        g.on('dialog', lambda d: (noise.append('dialog'), d.dismiss()))
        return g
    return page


def fill(g, proof=True, story=STORY, name='Sample buyer 1'):
    g.goto(B + '/reviews/submit/#service=' + SLUG)
    g.wait_for_load_state('load')
    check('service is preselected', g.input_value('#b-service') == SLUG)
    g.select_option('#b-purchase', 'canceled')
    g.fill('#b-month', '2026-11')
    g.fill('#b-price', '$9.99 a week')
    g.fill('#b-plan', 'Weekly')
    for k, v in (('record', 'poor'), ('pricing', 'good'), ('cancel', 'good'), ('support', 'na'), ('overall', 'mixed')):
        g.locator('input[name=r-%s][value=%s]' % (k, v)).locator('..').click()
    g.fill('#n-record', 'SAMPLE: only a few plays listed, no prices.')
    g.fill('#b-story', story)
    g.fill('#b-name', name)
    g.fill('#b-contact', SECRETS[0])
    g.select_option('#b-connection', 'none')
    if proof:
        g.set_input_files('#b-proof', {'name': 'secret-file-name.jpg', 'mimeType': 'image/jpeg', 'buffer': receipt()})
        g.wait_for_selector('#b-shot:not([hidden])')
        g.locator('#b-canvas').scroll_into_view_if_needed()
        g.evaluate("document.getElementById('b-canvas').scrollIntoView({block:'center'})")
        r = g.locator('#b-canvas').bounding_box()
        k = r['width'] / 900
        g.mouse.move(r['x'] + 30 * k, r['y'] + 350 * k)
        g.mouse.down()
        g.mouse.move(r['x'] + 400 * k, r['y'] + 420 * k)
        g.mouse.move(r['x'] + 872 * k, r['y'] + 472 * k)
        g.mouse.up()
    g.check('#b-truth')
    g.check('#b-rules')


try:
    for _ in range(80):
        try:
            urllib.request.urlopen(B + '/data/services.json', timeout=2).read()
            break
        except OSError:
            time.sleep(.1)
    with sync_playwright() as p:
        # ---------- forms at three widths, two engines ----------
        for eng, w, h in (('chromium', 1440, 900), ('webkit', 390, 844), ('chromium', 320, 640)):
            tag, noise = {1440: 'desktop-1440', 390: 'phone-390', 320: 'phone-320'}[w], []
            b = getattr(p, eng).launch()
            new = watch(b.new_context(viewport={'width': w, 'height': h}, is_mobile=w < 700, has_touch=w < 700), noise)
            g = new()
            g.goto(B + '/reviews/submit/')
            check(tag + ' picture box starts hidden', not g.locator('#b-shot').is_visible() and not g.locator('#b-done').is_visible() and not g.locator('#s-box').is_visible())
            check(tag + ' trap is out of sight', g.locator('#b-web').bounding_box()['x'] < 0)
            g.click('#brf button[type=submit]')
            check(tag + ' empty form is stopped', 'Choose the service' in g.inner_text('#b-out'))
            small = g.evaluate("[...document.querySelectorAll('main .btn,.br-form select,.br-form input:not([type=radio]):not([type=checkbox]):not([tabindex]),.br-seg label')].filter(e=>e.offsetParent&&e.getBoundingClientRect().height<43).map(e=>e.id||e.textContent)")
            check(tag + ' touch targets', not small, small)
            unnamed = g.evaluate("[...document.querySelectorAll('.br-form input,.br-form select,.br-form textarea')].filter(e=>!e.labels||!e.labels.length).map(e=>e.id)")
            check(tag + ' every field has a label', not unnamed, unnamed)
            fits(g, tag + ' submit')
            fill(g)
            g.click('#brf button[type=submit]')
            check(tag + ' uncovered picture is stopped', 'Cover private details' in g.inner_text('#b-out'))
            g.check('#b-redacted')
            g.evaluate("document.getElementById('b-out').textContent='';document.querySelectorAll('[aria-invalid]').forEach(e=>e.removeAttribute('aria-invalid'));document.activeElement.blur();scrollTo(0,0)")
            fits(g, tag + ' filled form')
            if w != 320:
                shot(g, 'submit-form-' + tag)
            r = new()
            r.goto(B + '/reviews/request/')
            for i, v in (('q-name', 'Sample Picks Club' + ('' if w == 1440 else ' %d' % w)), ('q-link', 'https://example.com/sample'), ('q-sells', 'NFL picks, $99 a month'), ('q-why', 'SAMPLE: the page shows a win rate and no list of picks.'), ('q-contact', SECRETS[1])):
                r.fill('#' + i, v)
            r.select_option('#q-connection', 'none')
            fits(r, tag + ' request')
            if w != 320:
                shot(r, 'request-review-' + tag)
            if w != 1440:
                check(tag + ' no console errors', not noise, noise)
                b.close()
                continue

            # ---------- the whole life of a report, desktop ----------
            r.click('#rqf button[type=submit]')
            r.wait_for_selector('#q-done:not([hidden])')
            check('request gets a reference', r.inner_text('#q-ref').startswith('RQ-'))
            sent = []
            g.on('request', lambda q: sent.append(q.post_data or '') if q.url.endswith('/api/reports') else None)
            g.click('#brf button[type=submit]')
            g.wait_for_selector('#b-done:not([hidden])')
            ref, key = g.inner_text('#b-ref'), g.inner_text('#b-key')
            check('receipt', ref.startswith('BR-') and len(key) >= 20, ref)
            shot(g, 'receipt-' + tag, '#b-done')
            raw = base64.b64decode(json.loads(sent[0])['proof'])
            im = Image.open(io.BytesIO(raw)).convert('RGB')
            px = [im.getpixel((x, y)) for x in range(45, 856, 30) for y in (365, 410, 455)]
            check('covered pixels never leave the device', max(max(q) for q in px) < 40, max(px))
            check('no file name or picture details sent', b'SECRETEXIF' not in raw and 'secret-file-name' not in sent[0])
            check('nothing public while pending', feed() == [])
            code, text = api('/api/reports/status', {'ref': ref, 'key': 'x' * len(key)})
            check('wrong key learns nothing', code >= 400 and 'SAMPLE' not in text, text)

            # more rows for the queue: good, risky, bot, script text, staff
            check('good report accepted', api('/api/reports', sample())[0] == 200)
            check('bot trap says ok', api('/api/reports', sample(website='http://spam.example', story='HONEYPOTSTORY ' * 5))[0] == 200)
            api('/api/reports', sample(name='Sample buyer 3', connection='competitor', ratings={'record': 'poor', 'pricing': 'poor', 'cancel': 'poor', 'support': 'poor', 'overall': 'poor'}, notes={},
                                       story='SAMPLE TEXT PENDINGONLY, not a real customer. Call me on 415 555 0100 or write to someone@example.com and I will show you what happened with my plan.'))
            api('/api/reports', sample(name='<b>x</b>', story='SAMPLE TEXT REJECTEDSTORY <img src=x onerror=alert(1)> <script>alert(2)</script> not a real customer, a test of unsafe text.'))
            n, code, text = 0, 200, ''
            while code == 200 and n < 9:
                code, text = api('/api/reports', sample(name='Loop', story='SAMPLE loop number %d written only to reach the limit for one sender.' % n), cf_connecting_ip='10.9.9.9')
                n += 1
            check('one sender is slowed down', code == 429 and n <= 4, (n, code))
            check('other site is refused', api('/api/reports', sample(), origin='https://evil.example')[0] in (400, 403))

            # moderator
            check('queue is closed without a key', api('/api/admin/reports/list')[0] == 401 and api('/api/admin/reports/item?id=' + ref)[0] == 401 and api('/api/admin/reports/proof?id=' + ref)[0] == 401)
            m = new()
            m.goto(B + '/api/admin/reports')
            m.fill('#key', 'wrong key wrong key wrong key')
            m.click('#login button')
            until(m, "document.getElementById('say').textContent")
            check('wrong moderator key', not m.locator('#desk').is_visible())
            m.fill('#key', MODKEY)
            m.click('#login button')
            m.wait_for_selector('#desk:not([hidden])')
            check('bot report was not stored', 'HONEYPOTSTORY' not in json.dumps(m.evaluate("fetch('/api/admin/reports/list').then(r=>r.json())")))

            def openrow(tab, text):
                m.locator('#tabs button', has_text=tab).first.click()
                m.locator('#rows button', has_text=text).first.click()
                until(m, "document.getElementById('item').innerText.includes('%s')" % text)

            def say():
                until(m, "document.getElementById('say').className")
                return m.inner_text('#say')
            openrow('Pending', ref)
            check('private box shows the contact', SECRETS[0] in m.inner_text('#item .private'))
            m.locator('.act', has_text='Ask the buyer').locator('textarea').fill('We only need the month of the charge. Which one was it?')
            m.click('text="Send question"')
            check('question sent', say() == 'Saved.', m.inner_text('#say'))
            g.click('#bsf button[type=submit]')
            g.wait_for_selector('#s-answer:not([hidden])')
            check('buyer sees the question', 'We only need the month' in g.inner_text('#s-thread'))
            g.fill('#s-text', 'It was the November charge.')
            shot(g, 'buyer-status-' + tag, '#status')
            g.click('#s-answer button')
            until(g, "document.getElementById('s-out').textContent==='Answer sent.'")
            m.click('#refresh')
            until(m, "document.getElementById('say').textContent==='Up to date.'")
            openrow('Pending', ref)
            m.click('text="Open the picture"')
            until(m, "(document.querySelector('img.proof')||{}).naturalWidth>0")
            seen = m.evaluate("fetch('/api/admin/reports/proof?id=%s').then(r=>r.arrayBuffer()).then(b=>[...new Uint8Array(b)])" % ref)
            check('stored picture is clean', b'SECRETEXIF' not in bytes(seen))
            m.evaluate('scrollTo(0,0)')
            fits(m, 'queue')
            shot(m, 'moderation-queue-' + tag)
            m.set_viewport_size({'width': 390, 'height': 844})
            fits(m, 'queue on a phone')
            shot(m, 'moderation-queue-phone-390')
            m.set_viewport_size({'width': 1440, 'height': 900})
            card = m.locator('.act', has_text='Public label')
            check('evidence label needs matched proof', 'Purchase evidence reviewed' not in card.inner_text())
            m.click('text="It matches"')
            until(m, "document.getElementById('item').innerText.includes('Proof matched, picture deleted')")
            check('picture is gone after the decision', m.evaluate("fetch('/api/admin/reports/proof?id=%s').then(r=>r.status)" % ref) == 404)
            card = m.locator('.act', has_text='Public label')
            card.locator('select').select_option('evidence')
            card.locator('button').click()
            until(m, "document.getElementById('say').className==='bad'")
            check('approval needs the tick', feed() == [])
            card.locator('input[type=checkbox]').check()
            card.locator('button').click()
            until(m, "document.getElementById('say').className==='ok'")
            check('approved report is public', [x['id'] for x in feed()] and feed()[0]['label'] == 'evidence', feed())
            r2 = m.locator('.act', has_text='right of reply')
            r2.locator('textarea').fill("SAMPLE REPLY, not a real seller statement. We list every plan price before checkout and we are adding a full pick history.")
            r2.locator('input[type=checkbox]').check()
            r2.locator('button').click()
            until(m, "document.getElementById('item').innerText.includes('Seller\\'s reply, public')")
            # second report, good experience, no proof
            ids = {next((w for w in ('PENDINGONLY', 'REJECTEDSTORY') if w in x['story']), x['name']): x['id'] for x in m.evaluate(
                "fetch('/api/admin/reports/list').then(r=>r.json()).then(d=>Promise.all(d.rows.map(x=>fetch('/api/admin/reports/item?id='+x.id).then(r=>r.json()))))")}
            openrow('Pending', ids['Sample buyer 2'])
            card = m.locator('.act', has_text='Public label')
            card.locator('select').select_option('firsthand')
            card.locator('input[type=checkbox]').check()
            card.locator('button').click()
            until(m, "document.getElementById('say').className==='ok'")
            # a phone number and an email in the text stop an approval
            openrow('Pending', ids['PENDINGONLY'])
            card = m.locator('.act', has_text='Public label')
            card.locator('select').select_option('firsthand')
            card.locator('input[type=checkbox]').check()
            card.locator('button').click()
            until(m, "document.getElementById('say').className==='bad'")
            check('text with private details cannot be approved', len(feed()) == 2, m.inner_text('#say'))
            # unsafe text stays text, then is rejected
            openrow('Pending', ids['REJECTEDSTORY'])
            check('unsafe text is shown as text', m.locator('#item img, #item script').count() == 0)
            rej = m.locator('.act', has_text='Reason, shown to the buyer')
            rej.locator('select').select_option('abuse')
            rej.locator('button').click()
            until(m, "document.getElementById('item').innerText.includes('Rejected')")

            # what the public can reach
            rows = feed()
            check('two approved reports are public', len(rows) == 2, len(rows))
            want = {'connection', 'corrections', 'disputed', 'id', 'label', 'month', 'name', 'notes', 'plan', 'price', 'published', 'purchase', 'ratings', 'reply', 'service', 'story'}
            check('only public fields', all(set(x) == want for x in rows))
            public = json.dumps(rows)
            for path in ('/api/me', '/api/reports', '/api/review-requests', '/api/reports/status', '/api/reports/public?all=1&state=pending', '/api/reports/public/' + ref, '/reviews/' + SLUG + '.html', '/reviews/', '/sitemap.xml', '/data/services.json', '/data/index.json', '/reviews/submit/'):
                public += api(path)[1]
            leaked = [x for x in SECRETS + [ref, key, MODKEY, 'dev_only_reports_key'] if x in public]
            check('no private or pending words anywhere public', not leaked, leaked)
            check('request made no page', not os.path.exists(SITE + '/reviews/sample-picks-club.html') and api('/reviews/sample-picks-club.html')[0] == 404)
            if FEED:
                json.dump({'reports': rows}, open(FEED, 'w', encoding='utf-8'), indent=1)

            # withdraw
            g.click('#bsf button[type=submit]')
            until(g, "document.getElementById('s-state').textContent.includes('Approved')")
            g.click('#s-withdraw')
            check('withdraw asks twice', len(feed()) == 2)
            g.click('#s-withdraw')
            until(g, "document.getElementById('s-out').textContent.startsWith('Deleted')")
            left = m.evaluate("fetch('/api/admin/reports/item?id=%s').then(r=>r.status)" % ref)
            check('withdrawn report leaves the feed and the queue', len(feed()) == 1 and left == 404, left)
            m.click('#out')
            m.wait_for_selector('#login:not([hidden])')
            check('signed out queue is closed', m.evaluate("fetch('/api/admin/reports/list').then(r=>r.status)") == 401)
            check(tag + ' no console errors', not noise, noise)
            b.close()
finally:
    srv.kill()
print('%d passed, %d failed' % (len(done), len(fails)))
sys.exit(bool(fails))
