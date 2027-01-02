"""Buyer Reports pages. OFF unless HWD_BUYER_REPORTS=1; with it off nothing here runs and no page changes.

apply(site, document) runs after the sitemap is written: it adds the Buyer reports section to every review page, writes
/reviews/submit/ and /reviews/request/ (both noindex, never in the sitemap) and data/services.json.

Approved reports come from HWD_BUYER_REPORTS_FEED (the public feed URL, or a file for previews). The feed is treated as
untrusted: every field is checked against a fixed list again, every word is escaped, and anything unexpected drops the
report. If the feed cannot be read, pages are built with no buyer reports at all.
"""
import html as _html
import json
import os
import re
import urllib.request
from datetime import date

E = lambda s: _html.escape(str(s), quote=True)
HERE = os.path.dirname(os.path.abspath(__file__))
V = '?v=1227a'
BASE = 'https://handicapperwatchdog.com/'

PURCHASE = {'active': 'Current paying customer', 'canceled': 'Paid, then canceled', 'trial': 'Used a free trial or free plan', 'tried': 'Tried to buy or cancel and could not'}
TOPICS = (('record', 'Record Transparency', 'Were wins, losses and prices easy to check?'),
          ('pricing', 'Pricing & Billing', 'Did you pay what the page said you would pay?'),
          ('cancel', 'Cancellation & Refund', 'Could you cancel, and were refund rules followed?'),
          ('support', 'Customer Support', 'Did a person answer, and did it help?'),
          ('overall', 'Overall Experience', 'Taking everything together.'))
MARKS = {'good': 'Good', 'mixed': 'Mixed', 'poor': 'Poor', 'na': 'Did not use'}
CONNECTION = {'none': 'No connection', 'affiliate': 'Affiliate or referral partner', 'staff': 'Owner, employee or contractor', 'competitor': 'Works for a competing service',
              'free': 'Received free access or payment', 'other': 'Other commercial connection'}
# The seven kinds of evidence. The wording is the same everywhere a label appears.
EVIDENCE = (
    ('firsthand', 'cust', 'First-hand report, unverified', 'A person told us about their own purchase. We removed private details. We did not confirm the purchase.'),
    ('evidence', 'ver', 'Purchase evidence reviewed', 'The same, and we looked at redacted proof of a purchase. This checks the purchase only. It does not confirm the rest of the report, the seller\'s honesty or any results.'),
    ('seller', 'seller', 'Testimonial chosen by the seller', 'Praise the seller picked and published. Sellers rarely show the complaints.'),
    ('outside', 'none', 'Outside report', 'Something posted elsewhere, such as an app store or forum. We link the source and the date we checked it.'),
    ('reply', 'seller', 'Seller\'s reply', 'The seller\'s own answer, printed as their statement and not as our finding.'),
    ('finding', 'ver', 'Watchdog finding', 'Something our team checked against a document, a price page or graded picks.'),
    ('allegation', 'alleg', 'Unresolved allegation', 'A serious claim nobody has proved. It stays marked this way until evidence settles it.'),
)
LABEL = {k: (cls, name) for k, cls, name, _ in EVIDENCE}
RELABEL = {'Customer report': 'outside', 'Forum post': 'outside', 'Seller curated': 'seller', 'Forum allegation': 'allegation'}
MONTHS = 'January February March April May June July August September October November December'.split()


def on():
    return os.environ.get('HWD_BUYER_REPORTS') == '1'


def _text(value, limit, need=False):
    if not isinstance(value, str) or len(value) > limit or (need and not value.strip()):
        raise ValueError('text')
    return value.strip()


def _day(value):
    return date.fromisoformat(_text(value, 10, True)).isoformat()


def clean(raw, slugs):
    """One public report rebuilt from a fixed list, or an exception. Keys that are not on the list are never copied."""
    if raw['label'] not in ('firsthand', 'evidence', 'allegation') or raw['service'] not in slugs or raw['purchase'] not in PURCHASE or raw['connection'] not in CONNECTION:
        raise ValueError('choice')
    if not re.fullmatch(r'[A-Za-z0-9_-]{4,40}', raw['id']) or not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', raw['month']):
        raise ValueError('id or month')
    ratings = {k: raw['ratings'][k] for k, _, _ in TOPICS}
    if any(v not in MARKS for v in ratings.values()) or not isinstance(raw['disputed'], bool):
        raise ValueError('rating')
    reply = raw.get('reply')
    return {'id': raw['id'], 'service': raw['service'], 'label': raw['label'], 'name': _text(raw['name'], 40, True), 'month': raw['month'], 'purchase': raw['purchase'],
            'price': _text(raw.get('price') or '', 60), 'plan': _text(raw.get('plan') or '', 80), 'ratings': ratings,
            'notes': {k: _text(raw['notes'][k], 400) for k, _, _ in TOPICS if raw['notes'].get(k)}, 'story': _text(raw['story'], 2200, True), 'connection': raw['connection'],
            'published': _day(raw['published']), 'disputed': raw['disputed'], 'reply': {'text': _text(reply['text'], 3000, True), 'date': _day(reply['date'])} if reply else None,
            'corrections': [{'text': _text(c['text'], 1000, True), 'date': _day(c['date'])} for c in raw.get('corrections') or []]}


def load(slugs, where=None):
    """{slug: [reports, newest first]}. Any trouble reading the feed gives no reports, never stale or partial private data."""
    where = os.environ.get('HWD_BUYER_REPORTS_FEED', '') if where is None else where
    if not where:
        return {}
    try:
        if where.startswith('https://') or where.startswith('http://localhost:'):
            with urllib.request.urlopen(urllib.request.Request(where, headers={'user-agent': 'hwd-build'}), timeout=20) as r:
                raw = json.loads(r.read(20_000_000))
        else:
            with open(where, encoding='utf-8') as f:
                raw = json.load(f)
        rows = raw['reports']
        assert isinstance(rows, list)
    except Exception as e:
        print('buyer reports: feed not readable (%s), none shown' % type(e).__name__)
        return {}
    out = {}
    for row in rows:
        try:
            r = clean(row, slugs)
        except Exception:
            print('buyer reports: one report left out, it did not match the public format')
            continue
        out.setdefault(r['service'], []).append(r)
    for v in out.values():
        v.sort(key=lambda r: r['published'], reverse=True)
    return out


def badge(kind):
    cls, name = LABEL[kind]
    return '<span class="evt %s">%s</span>' % (cls, E(name))


def _long(day):
    d = date.fromisoformat(day)
    return '%s %d, %d' % (MONTHS[d.month - 1][:3], d.day, d.year)


# The same words on the form page and on the privacy page, so the two can never disagree.
KEEP = '''<table class="br-keep"><thead><tr><th>What</th><th>Who sees it</th><th>How long we keep it</th></tr></thead><tbody>
<tr><td>Your report</td><td>Our moderators, then the public if approved</td><td>Undecided: up to 90 days. Turned down: 30 days. Approved: until withdrawn or removed</td></tr>
<tr><td>Private email</td><td>Our moderators only</td><td>Up to 30 days after a decision, and 120 days at most</td></tr>
<tr><td>Proof of purchase</td><td>Our moderators only</td><td>Deleted at the decision, 14 days at most</td></tr>
<tr><td>Review requests</td><td>Our moderators only</td><td>180 days</td></tr>
<tr><td>Log of our own decisions</td><td>Our moderators only</td><td>2 years, without your report text or email</td></tr></tbody></table>
<p>Reports, emails and proof are encrypted in storage. We keep a scrambled code of your connection for up to 30 days to stop spam and repeat reports. The two form pages have no advertising or analytics tags. When something new arrives, our own mailbox gets the reference, the service name and a link to the private queue. It never gets your words, your email or your proof. Withdrawing deletes your report, email and proof. A published report leaves the site at its next update, normally within the hour.</p>'''
PRIVACY_MARK = '<p class="muted small">Domain registration checked'
PRIVACY = '''<h2 id="buyer-reports">Buyer Reports and review requests</h2>
<p>You can <a href="reviews/submit/">send a Buyer Report</a> or <a href="reviews/request/">ask us to review a service</a> without an account. Both start private. A person reads every report before anything is published, and we never share proof of purchase or tell a seller who wrote a report. An email is optional and is never published.</p>
''' + KEEP + '''
<p>To check, answer or withdraw a report, use your reference and private key on the <a href="reviews/submit/#status">report page</a>.</p>
'''


def add_to_privacy(page):
    if page.count(PRIVACY_MARK) != 1:
        raise ValueError('the privacy page has no place for the Buyer Reports paragraph')
    page = page.replace(PRIVACY_MARK, PRIVACY + PRIVACY_MARK)
    return page.replace('</head>', '<link rel="stylesheet" href="reports.css%s">\n</head>' % V, 1)


def _lines(text):
    return ''.join('<p>%s</p>' % E(p).replace('\n', '<br>') for p in re.split(r'\n{2,}', text))


def card(r):
    y, m = r['month'].split('-')
    facts = [PURCHASE[r['purchase']], 'Experience in %s %s' % (MONTHS[int(m) - 1], y)]
    if r['plan']:
        facts.append(r['plan'])
    if r['price']:
        facts.append('Paid about ' + r['price'])
    marks = ''.join('<li><span>%s</span><b class="m-%s">%s</b>%s</li>' % (E(name), r['ratings'][k], MARKS[r['ratings'][k]], '<p>%s</p>' % E(r['notes'][k]) if r['notes'].get(k) else '')
                    for k, name, _ in TOPICS)
    extra = ''
    if r['connection'] != 'none':
        extra += '<p class="br-tie"><b>Commercial connection disclosed:</b> %s.</p>' % E(CONNECTION[r['connection']])
    if r['label'] == 'evidence':
        extra += '<p class="br-fine">We reviewed redacted proof of purchase, then deleted it. It verifies the purchase only, not the rest of this report.</p>'
    if r['disputed']:
        extra += '<p class="br-tie"><b>Disputed.</b> This report is being reviewed again.</p>'
    for c in r['corrections']:
        extra += '<p class="br-fine"><b>Corrected %s:</b> %s</p>' % (_long(c['date']), E(c['text']))
    if r['reply']:
        extra += '<div class="br-reply">%s<span class="br-when">%s</span>%s</div>' % (badge('reply'), _long(r['reply']['date']), _lines(r['reply']['text']))
    return ('<li class="br" id="report-%s"><div class="br-top">%s<b class="br-name">%s</b><span class="br-when">Published %s</span></div>'
            '<p class="br-facts">%s</p><div class="br-story">%s</div><ul class="br-marks">%s</ul>%s</li>') % (
        E(r['id']), badge(r['label']), E(r['name']), _long(r['published']), E(' · '.join(facts)), _lines(r['story']), marks, extra)


def section(slug, name, reports):
    if reports:
        n = len(reports)
        lede = '%d approved %s sent to Watchdog. %s one person\'s experience. We do not average them into a score.' % (n, 'report' if n == 1 else 'reports', 'It is' if n == 1 else 'Each is')
        body = '<ul class="brs">%s</ul>' % ''.join(card(r) for r in reports)
    else:
        lede, body = 'No approved buyer reports for %s yet. That says nothing good or bad about the service.' % E(name), ''
    return ('<section class="panel edcard" id="buyer-reports"><h2>Buyer reports sent to Watchdog</h2><p class="lede tight">%s</p>%s'
            '<div class="br-ask"><div><b>Did you pay for %s?</b><span>Good or bad, tell us what happened. We read every report before anything appears here.</span></div>'
            '<a class="btn" href="submit/#service=%s">Submit a Buyer Report</a></div>'
            '<p class="muted small"><a href="submit/#labels">What the labels mean</a> · <a href="submit/#seller">Reply as the seller</a> · <a href="request/">Request a different review</a></p></section>') % (
        lede, body, E(name), E(slug))


def add_to_review(page, slug, name, reports):
    anchor = '<section class="panel edcard essay" id="conflicts">'
    if page.count(anchor) != 1 or 'id="buyer-reports"' in page:
        raise ValueError(slug + ': no single place for the buyer reports section')
    start, end = page.index('<section class="panel edcard" id="customers">'), page.index(anchor)
    seen = page[start:end]
    for old, kind in RELABEL.items():
        seen = re.sub(r'<span class="evt [a-z]+">%s</span>' % re.escape(old), lambda m: badge(kind), seen)
    page = page[:start] + seen + section(slug, name, reports) + page[end:]
    page = page.replace('<a href="#conflicts">', '<a href="#buyer-reports">Buyer reports</a><a href="#conflicts">', 1)
    return page.replace('</head>', '<link rel="stylesheet" href="../reports.css%s">\n</head>' % V, 1)


def _options(rows, first=''):
    return ('<option value="">%s</option>' % E(first) if first else '') + ''.join('<option value="%s">%s</option>' % (E(k), E(v)) for k, v in rows)


CRUMB = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Home</a><span aria-hidden="true">/</span><a href="../">Reviews</a>'
         '<span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>')
TRAP = '<div class="hp" aria-hidden="true"><label for="%s">Leave this empty</label><input id="%s" name="website" tabindex="-1" autocomplete="off"></div>'
NOSCRIPT = '<noscript><p class="br-warn">This form needs JavaScript. You can also use our <a href="../../contact.html">contact page</a>.</p></noscript>'


def submit_page(services):
    topics = ''.join(
        '<fieldset class="br-topic"><legend>%s</legend><p>%s</p><div class="br-seg">%s</div>'
        '<label class="br-sr" for="n-%s">Note on %s (optional)</label><input id="n-%s" data-note="%s" maxlength="300" placeholder="Add a detail (optional)" autocomplete="off"></fieldset>' % (
            E(name), E(hint), ''.join('<label><input type="radio" name="r-%s" value="%s"%s><span>%s</span></label>' % (k, m, ' required' if m == 'good' else '', t)
                                      for m, t in MARKS.items() if not (k == 'overall' and m == 'na')), k, E(name), k, k)
        for k, name, hint in TOPICS)
    labels = ''.join('<li>%s<p>%s</p></li>' % (badge(k), E(why)) for k, _, _, why in EVIDENCE)
    return CRUMB % 'Submit a Buyer Report' + '''
<div class="pagehead"><div><div class="eyebrow">Consumer reports</div><h1>Submit a Buyer Report</h1>
<p class="muted">Paid for picks, a betting app or a capper's channel? Tell other buyers what happened. Good and bad reports get the same check.</p></div></div>
<ol class="br-steps"><li><b>1. You write it</b><span>About five minutes. No account needed.</span></li><li><b>2. We read it</b><span>A person checks every report. Nothing posts by itself.</span></li><li><b>3. It is labeled</b><span>Readers see what we checked and what we did not.</span></li></ol>
<nav class="br-jump" aria-label="On this page"><a href="#report">Write a report</a><a href="#status">Check a report</a><a href="#labels">What labels mean</a><a href="#rules">Rules</a><a href="#privacy">Your privacy</a><a href="#seller">Sellers</a></nav>
<section class="panel edcard" id="report">''' + NOSCRIPT + '''
<form id="brf" class="br-form" novalidate>
<h2>What you bought</h2>
<div class="br-grid">
<div class="fld"><label for="b-service">Service or seller</label><select id="b-service" required>''' + _options(services, 'Choose a service') + '''</select><p class="br-hint">Not listed? <a href="../request/">Request a review</a>.</p></div>
<div class="fld"><label for="b-purchase">Your purchase</label><select id="b-purchase" required>''' + _options(PURCHASE.items(), 'Choose one') + '''</select></div>
<div class="fld"><label for="b-month">Month it happened</label><input id="b-month" type="month" min="2015-01" required placeholder="YYYY-MM"></div>
<div class="fld"><label for="b-price">About what you paid (optional)</label><input id="b-price" maxlength="40" placeholder="$49.99 a month" autocomplete="off"></div>
<div class="fld br-wide"><label for="b-plan">Plan (optional)</label><input id="b-plan" maxlength="60" placeholder="Monthly all sports" autocomplete="off"></div>
</div>
<h2>How it went</h2>
<div class="br-topics">''' + topics + '''</div>
<div class="fld"><label for="b-story">What happened, in your own words</label><textarea id="b-story" maxlength="2000" required placeholder="What was promised, what you paid for, and what you got. Dates and amounts help."></textarea><p class="br-hint"><span id="b-count">0</span> of 2,000 characters. At least 40. Leave out private details and the paid picks themselves.</p></div>
<h2>About you</h2>
<div class="br-grid">
<div class="fld"><label for="b-name">Public name (optional)</label><input id="b-name" maxlength="24" placeholder="Anonymous buyer" autocomplete="off"><p class="br-hint">Shown with the report. A nickname is fine.</p></div>
<div class="fld"><label for="b-contact">Private email (optional)</label><input id="b-contact" type="email" maxlength="254" autocomplete="email" placeholder="you@example.com"><p class="br-hint">Only for a question about this report. Never shown, sold or given to the seller.</p></div>
<div class="fld br-wide"><label for="b-connection">Any business connection to this service or a competitor?</label><select id="b-connection" required>''' + _options(CONNECTION.items(), 'Choose one') + '''</select><p class="br-hint">Disclosed connections are shown with the report. Owners and staff should use <a href="#seller">the seller route</a>.</p></div>
</div>
<h2>Proof of purchase (optional)</h2>
<div class="br-warn" id="b-redact"><b>Cover private details first.</b> Hide card numbers, bank details, passwords, home address, order links and any paid picks. We need only the service name, the amount and the date.</div>
<div class="fld"><label for="b-proof">Picture of a receipt, PNG or JPG</label><input id="b-proof" type="file" accept="image/png,image/jpeg" aria-describedby="b-redact"></div>
<div id="b-shot" hidden><canvas id="b-canvas" role="img" aria-label="Preview of the picture you chose"></canvas><p class="br-hint">Drag over anything private to black it out. The covered parts are removed from the picture before it leaves your device, along with its location data.</p>
<div class="br-row"><button type="button" class="btn ghost" id="b-undo">Undo last cover</button><button type="button" class="btn ghost" id="b-drop">Remove picture</button></div>
<label class="case-consent"><input type="checkbox" id="b-redacted"><span>I covered card numbers, passwords, addresses and paid picks.</span></label></div>
<p class="br-hint">Proof is private. It is never published and never shown to the seller. We delete it when we decide, and after 14 days at the latest.</p>
<h2>Before you send</h2>
<label class="case-consent"><input type="checkbox" id="b-truth"><span>This is my own first-hand experience and it is true as far as I know.</span></label>
<label class="case-consent"><input type="checkbox" id="b-rules"><span>I read the <a href="#rules">rules</a> and <a href="#privacy">privacy notes</a>. Watchdog may publish this report after review, with private details removed.</span></label>
''' + TRAP % ('b-web', 'b-web') + '''
<div class="br-row"><button class="btn" type="submit">Send for review</button></div>
<p id="b-out" class="cfout" role="status" aria-live="polite"></p>
</form>
<div id="b-done" hidden tabindex="-1"><h2>Report received</h2><p>It is private while a person reads it. Nothing has been published.</p>
<dl class="br-keys"><dt>Reference</dt><dd id="b-ref"></dd><dt>Private key</dt><dd id="b-key"></dd></dl>
<p class="br-warn"><b>Save both now.</b> They are the only way to check, answer or withdraw this report. We cannot recover the key.</p>
<div class="br-row"><button class="btn" type="button" id="b-save">Save as a text file</button><a class="btn ghost" href="#status">Check this report</a></div></div>
</section>
<section class="panel edcard" id="status"><h2>Check, answer or withdraw a report</h2>
<form id="bsf" class="br-form" novalidate><div class="br-grid"><div class="fld"><label for="s-ref">Reference</label><input id="s-ref" maxlength="20" placeholder="BR-" autocomplete="off" spellcheck="false"></div>
<div class="fld"><label for="s-key">Private key</label><input id="s-key" maxlength="64" autocomplete="off" spellcheck="false"></div></div>
<div class="br-row"><button class="btn" type="submit">Check status</button></div><p id="s-out" class="cfout" role="status" aria-live="polite"></p></form>
<div id="s-box" hidden><p id="s-state"></p><ul id="s-thread" class="br-thread"></ul>
<form id="s-answer" class="br-form" hidden novalidate><div class="fld"><label for="s-text">Your answer</label><textarea id="s-text" maxlength="1000"></textarea></div><div class="br-row"><button class="btn" type="submit">Send answer</button></div></form>
<div class="br-row"><button class="btn ghost" type="button" id="s-withdraw">Withdraw and delete this report</button></div></div></section>
<section class="panel edcard" id="labels"><h2>What the labels mean</h2><p class="lede tight">Seven kinds of evidence appear in our reviews. They are never mixed together and never averaged into stars.</p><ul class="br-labels">''' + labels + '''</ul></section>
<section class="panel edcard essay" id="rules"><h2>Rules for reports</h2><div class="prose"><ul>
<li>Write about your own purchase, trial, cancellation or support experience.</li>
<li>Leave out private people, phone numbers, addresses, links and paid picks. We remove them, and we turn down reports we cannot clean up.</li>
<li>Threats, slurs and personal attacks are turned down.</li>
<li>One report for one experience. Copies are blocked.</li>
<li>Praise and complaints pass the same checks. No seller can pay to change, hide or add a report.</li>
<li>We may shorten a report or remove private details. We do not change what you meant, and corrections made after publishing are dated on the report.</li></ul></div></section>
<section class="panel edcard essay" id="privacy"><h2>Your privacy</h2><div class="prose">''' + KEEP + '''</div></section>
<section class="panel edcard essay" id="seller"><h2>Are you the seller?</h2><div class="prose"><p>You have a right of reply on any report about your service. Send it through our <a href="../../contact.html">contact page</a> from an address at your own domain and name the review page. After we confirm who you are, your answer appears under the report, labeled as the seller\'s reply.</p>
<p>You can dispute a fact and send a document that shows otherwise. The report is marked as disputed while we look again. We never tell a seller who wrote a report, and we never share proof of purchase.</p></div></section>
<script src="../../pro.js" defer></script><script src="../../reports.js''' + V + '''" defer></script>'''


def request_page():
    return CRUMB % 'Request a Handicapper Review' + '''
<div class="pagehead"><div><div class="eyebrow">Consumer reports</div><h1>Request a Handicapper Review</h1>
<p class="muted">Thinking about paying for someone we have not covered? Tell us who, and what you want checked first.</p></div></div>
<section class="panel edcard" id="request">''' + NOSCRIPT + '''
<form id="rqf" class="br-form" novalidate>
<div class="br-grid">
<div class="fld"><label for="q-name">Service or handicapper</label><input id="q-name" maxlength="80" required autocomplete="off"></div>
<div class="fld"><label for="q-link">Website or profile (optional)</label><input id="q-link" type="url" maxlength="200" placeholder="https://" autocomplete="off"></div>
<div class="fld br-wide"><label for="q-sells">What they sell (optional)</label><input id="q-sells" maxlength="80" placeholder="NFL picks on Telegram, $99 a month" autocomplete="off"></div></div>
<div class="fld"><label for="q-why">What should we check?</label><textarea id="q-why" maxlength="1000" required placeholder="A record you cannot confirm, a refund promise, a price that keeps changing."></textarea></div>
<div class="br-grid"><div class="fld"><label for="q-connection">Any business connection to them?</label><select id="q-connection" required>''' + _options(CONNECTION.items(), 'Choose one') + '''</select></div>
<div class="fld"><label for="q-contact">Private email (optional)</label><input id="q-contact" type="email" maxlength="254" autocomplete="email" placeholder="you@example.com"><p class="br-hint">Only for a question about this request.</p></div></div>
''' + TRAP % ('q-web', 'q-web') + '''
<div class="br-row"><button class="btn" type="submit">Send request</button></div><p id="q-out" class="cfout" role="status" aria-live="polite"></p></form>
<div id="q-done" hidden tabindex="-1"><h2>Request received</h2><p>Reference <b id="q-ref"></b>. It stays private. A request does not create a page, and it is not a complaint or a finding about anyone.</p><p><a href="../">Browse the reviews we have</a></p></div>
</section>
<section class="panel edcard essay"><h2>How we choose</h2><div class="prose"><p>We look at how many people ask, whether money is being charged now, and whether there is enough public evidence to be fair. We do not take payment to review, skip or favor anyone. Requests are deleted after 180 days.</p><p>Already paid? <a href="../submit/">Submit a Buyer Report</a> instead.</p></div></section>
<script src="../../pro.js" defer></script><script src="../../reports.js''' + V + '''" defer></script>'''


def names_from(folder):
    out = {}
    for fn in sorted(os.listdir(folder)):
        if fn.endswith('.json'):
            with open(os.path.join(folder, fn), encoding='utf-8') as f:
                r = json.load(f)
            out[r['slug']] = r['name']
    return out


def _private(page):
    """No analytics on a page where people type private details."""
    page = re.sub(r'<script async src="https://www\.googletagmanager\.com[^>]*></script>\s*', '', page)
    page = re.sub(r'<script>window\.dataLayer=.*?</script>\s*', '', page, flags=re.S)
    page = re.sub(r'<script src="[^"]*track\.js[^"]*"[^>]*></script>\s*', '', page)
    if re.search(r'googletagmanager|gtag\(|track\.js', page):
        raise ValueError('an analytics tag is still on a private form page')
    return page


def apply(site, document, names):
    """names: {slug: service name} for every review page."""
    if not on():
        return 0
    rdir = os.path.join(site, 'reviews')
    services = sorted(((s, n) for s, n in names.items() if os.path.isfile(os.path.join(rdir, s + '.html'))), key=lambda x: x[1].lower())
    reports = load({s for s, _ in services})
    for slug, name in services:
        path = os.path.join(rdir, slug + '.html')
        with open(path, encoding='utf-8') as f:
            page = f.read()
        page = add_to_review(page, slug, name, reports.get(slug, []))
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(page)
    for folder, title, desc, body in (
            ('submit', 'Submit a Buyer Report | Handicapper Watchdog', 'Tell other buyers what happened when you paid for picks. Every report is read by a person before it is published.', submit_page(services)),
            ('request', 'Request a Handicapper Review | Handicapper Watchdog', 'Ask Handicapper Watchdog to review a pick seller or betting app we have not covered.', request_page())):
        os.makedirs(os.path.join(rdir, folder), exist_ok=True)
        page = document(2, 'reviews/', title, desc, BASE + 'reviews/%s/' % folder, body, 'noindex,follow')
        page = _private(page).replace('</head>', '<link rel="stylesheet" href="../../review2.css%s">\n<link rel="stylesheet" href="../../reports.css%s">\n</head>' % (V, V), 1)
        with open(os.path.join(rdir, folder, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(page)
    path = os.path.join(site, 'privacy.html')
    with open(path, encoding='utf-8') as f:
        page = add_to_privacy(f.read())
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    for name in ('reports.js', 'reports.css'):
        with open(os.path.join(HERE, name), encoding='utf-8') as f, open(os.path.join(site, name), 'w', encoding='utf-8', newline='\n') as g:
            g.write(f.read())
    os.makedirs(os.path.join(site, 'data'), exist_ok=True)
    # Preserve the sportsbook search entries generated by build.py alongside the form's pairs.
    path = os.path.join(site, 'data', 'services.json')
    payload = {'services': services}
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            index = json.load(f)
        books = ([r for r in index if r.get('kind') == 'Sportsbook review']
                 if isinstance(index, list) else index.get('sportsbooks'))
        if books:
            payload['sportsbooks'] = books
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, separators=(',', ':'))
    shown = sum(len(v) for v in reports.values())
    print('buyer reports: section on %d reviews, %d approved reports shown' % (len(services), shown))
    return shown
