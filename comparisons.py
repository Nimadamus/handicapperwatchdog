"""Head to head pages: reviews/<a>-vs-<b>.html, built only from content/reviews_v2/<slug>.json.
Every price, term, record note and graded number is the text already sourced on that review. Sentences here only join those
fields or count from them. A missing field stops the page instead of being filled in."""
import html as _html
import json
import os
import re

import pro_card
import publisher

PAIRS = (('docs-sports', 'wagertalk'), ('pickswise', 'betql'), ('stu-feiner', 'brandon-lang'), ('dubclub', 'juice-reel'),
         ('juice-reel', 'rithmm'), ('covers-expert-picks', 'pickswise'), ('wunderdog', 'docs-sports'), ('vegasinsider-expert-picks', 'pregame'),
         ('action-network-pro', 'betql'), ('action-network-pro', 'pickswise'), ('covers-expert-picks', 'vegasinsider-expert-picks'), ('wagertalk', 'pregame'),
         ('vegas-dave', 'stu-feiner'), ('docs-sports', 'big-al'), ('wunderdog', 'brandon-lang'), ('rithmm', 'betql'))
SHORT = {'covers-expert-picks': 'Covers', 'vegasinsider-expert-picks': 'VegasInsider', 'pregame': 'Pregame', 'wunderdog': 'Wunderdog',
         'action-network-pro': 'Action Network', 'vegas-dave': 'Vegas Dave', 'big-al': 'Big Al'}
PUBLISHED = '2026-12-24'
TITLE_MAX = 62
ROOT = 'https://handicapperwatchdog.com/'
_SAMPLE = re.compile(r'(\d+) plays? posted before the start, (.+?) to (.+?): (\d+) won, (\d+) lost(?:, (\d+) push\w*)?, ([+-][\d.]+) units$')


def E(s):
    return _html.escape(str(s), quote=True)


def stop(s):
    s = s.strip()
    return s if s[-1] in '.!?' or s.endswith(('."', '.)')) else s + '.'


def name(r):
    return SHORT.get(r['slug'], r['name'])


def filename(a, b):
    return '%s-vs-%s.html' % (a, b)


def built(v2):
    return [(v2[a], v2[b]) for a, b in PAIRS if a in v2 and b in v2]


def links_for(slug, v2):
    """(file, label) of every comparison page a review is part of."""
    return [(filename(a['slug'], b['slug']), '%s vs %s' % (name(a), name(b))) for a, b in built(v2) if slug in (a['slug'], b['slug'])]


def _first(g, *keys):
    return next((g[k] for k in keys if g.get(k)), None)


def _sample(text):
    """'3 plays posted before the start, X to Y: 0 won, 3 lost, -3.00 units' as a short record, plus the count."""
    m = _SAMPLE.match(text or '')
    if not m:
        return None
    n, d1, d2, w, l, p, u = m.groups()
    rec = '%s-%s%s' % (w, l, '-' + p if p else '')
    return {'n': int(n), 'rec': rec, 'units': u, 'when': d1 if d1 == d2 else '%s to %s' % (d1, d2)}


def facts(r):
    g = dict(r['glance'])
    price = _first(g, 'Price range seen', 'Price')
    # The two free sites have no terms line at the top of the review; their pricing table states it.
    terms = _first(g, 'Guarantee', 'Refunds') or r['pricing'][0][2]
    record = _first(g, 'Full public record') or ("Seller's own archive. NFL line: " + g["Seller's own NFL line"] if g.get("Seller's own NFL line") else None)
    if not record:
        # Rithmm: the review states the missing record as its first concern, not in the box at the top.
        record = next((c.split('. ')[0] for c in r['concerns'] if re.match(r'No public,? graded record', c)), None)
    label = r['status']['label']
    if not (price and terms and record) or label not in ('Not verified', 'Partly graded'):
        raise ValueError('comparison fields missing or a new status on ' + r['slug'])
    raw = g.get('Watchdog graded sample')
    s = _sample(raw)
    if raw and not s and not raw.startswith('None'):
        raise ValueError('graded sample not understood on %s: %s' % (r['slug'], raw))
    graded = [('%d play%s, %s: %s, %s units' % (s['n'], '' if s['n'] == 1 else 's', s['when'], s['rec'], s['units'])) if s else raw or g['Watchdog graded record']]
    for key, lead in (('NBA best bets we graded', 'NBA best bets'), ('Free picks we graded', 'Free picks')):
        if g.get(key):
            graded.append(lead + ', ' + re.sub(r'(\d+) wins, (\d+) losses', r'\1-\2', g[key]))
    # Vegas Dave has no price page today. The review gives the range reported at an earlier date, and that date has to stay with it.
    old = re.match(r'No current price page\. \$[\d,]+ to \$[\d,]+ as reported in (\w+ \d{4})', price)
    if price.startswith('No current') and not old:
        raise ValueError('price line not understood on ' + r['slug'])
    amounts = [float(x.replace(',', '')) for x in re.findall(r'\$(\d[\d,]*(?:\.\d+)?)', price)]
    return {'r': r, 'slug': r['slug'], 'name': name(r), 'kind': r['kind'], 'price': price, 'terms': terms, 'record': record, 'status': label,
            'graded': graded, 'sample': s, 'free': price.startswith('Free.'), 'reported': old.group(1) if old else None, 'lo': min(amounts or [0]), 'hi': max(amounts or [0]),
            'checked': r['checked'], 'iso': r.get('updated_iso') or r['checked_iso']}


def _usd(v):
    return '${:,.0f}'.format(v) if v == int(v) else '${:,.2f}'.format(v)


def _cost(a, b):
    if a['free'] and b['free']:
        return 'Both are free to read. We found no paid picks tier at either one.'
    if a['free'] or b['free']:
        f, p = (a, b) if a['free'] else (b, a)
        return '%s is free to read. Prices we saw for %s ran from %s to %s.' % (f['name'], p['name'], _usd(p['lo']), _usd(p['hi']))
    if a['reported'] or b['reported']:
        old, now = (a, b) if a['reported'] else (b, a)
        return 'We found no current price page for %s. The range reported in %s was %s to %s. Prices we saw for %s ran from %s to %s.' % (
            old['name'], old['reported'], _usd(old['lo']), _usd(old['hi']), now['name'], _usd(now['lo']), _usd(now['hi']))
    return ('Prices we saw ran from %s to %s for %s, and from %s to %s for %s. The plans differ in length, so compare what each price buys.' % (
        _usd(a['lo']), _usd(a['hi']), a['name'], _usd(b['lo']), _usd(b['hi']), b['name']))


def _proof(a, b):
    parts = []
    for x in (a, b):
        s = x['sample']
        parts.append('We graded %d public play%s posted under the %s name: %s, %s units.' % (s['n'], '' if s['n'] == 1 else 's', x['name'], s['rec'], s['units'])
                     if s else 'We have no graded sample of posted plays for %s.' % x['name'])
        parts += ['We also graded a second %s sample. %s.' % (x['name'], t) for t in x['graded'][1:]]
    tail = ' A sample is not a full record.' if a['sample'] or b['sample'] else ''
    return ' '.join(parts) + tail


def _both(a, b, key):
    return '%s: %s %s: %s' % (a['name'], stop(a[key]), b['name'], stop(b[key]))


def title_of(a, b):
    tail = 'Free Picks & Record Check' if a['free'] and b['free'] else 'Pricing & Record Check'
    for t in ('%s vs %s (%s): %s' % (a['name'], b['name'], PUBLISHED[:4], tail), '%s vs %s: %s' % (a['name'], b['name'], tail), '%s vs %s' % (a['name'], b['name'])):
        if len(t) <= TITLE_MAX:
            return t
    raise ValueError('title too long: ' + t)


def grid(v2, heading='Head-to-Head Comparisons'):
    """The link grid shown on /reviews/ and on the paid services table."""
    cards = ''
    for ra, rb in built(v2):
        a, b = facts(ra), facts(rb)
        line = ('Both free' if a['free'] and b['free'] else ' · '.join('%s %s' % (x['name'], 'free' if x['free'] else 'no current price page' if x['reported'] else 'from ' + _usd(x['lo'])) for x in (a, b)))
        cards += ('<a class="featcard" href="%s"><span class="arr" aria-hidden="true">&rarr;</span><p><b>%s vs %s</b><br>%s</p></a>' % (
            filename(a['slug'], b['slug']), E(a['name']), E(b['name']), E(line)))
    return ('<section class="vsgrid" id="head-to-head" aria-labelledby="vsgridH"><h2 id="vsgridH">%s</h2><p class="muted">Two services, one table: price, refund terms, public record and the plays we graded.</p>'
            '<div class="featgrid">%s</div></section>' % (heading, cards)) if cards else ''


def page(ra, rb, v2, document, logo, logos, version, leaders=()):
    a, b = facts(ra), facts(rb)
    A, B = E(a['name']), E(b['name'])
    pair = '%s vs %s' % (a['name'], b['name'])
    url = ROOT + 'reviews/' + filename(a['slug'], b['slug'])
    free = a['free'] and b['free']
    desc = '%s side by side: %s, refund terms, the public record we found and the plays we graded. Checked %s.' % (
        pair, 'free picks' if free else 'prices seen', max((a, b), key=lambda x: x['r']['checked_iso'])['checked'])
    answer = _cost(a, b) + ' We have not verified a complete record for either one, so we do not name a winner.'
    rows = [('Business model', 'kind'), ('Price range seen', 'price'), ('Guarantee or refund policy', 'terms'), ('Public record found', 'record'), ('Record status', 'status')]
    table = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (h, E(a[k]), E(b[k])) for h, k in rows)
    table += '<tr><th scope="row">Watchdog graded plays</th>%s</tr>' % ''.join('<td>%s</td>' % '<br>'.join(re.sub(r'\b(\d+(?:-\d+)+)\b', r'<span class="nb">\1</span>', E(t)) for t in x['graded']) for x in (a, b))
    table += '<tr><th scope="row">Last checked</th>%s</tr>' % ''.join('<td>%s</td>' % E(x['checked']) for x in (a, b))
    table += '<tr><th scope="row">Full review</th>%s</tr>' % ''.join('<td><a href="%s.html">%s review</a></td>' % (x['slug'], E(x['name'])) for x in (a, b))
    heads = ''.join('<th scope="col"><a href="%s.html">%s<b>%s</b></a></th>' % (x['slug'], logo(x['slug'], x['r']['name'], logos, True), E(x['name'])) for x in (a, b))
    diffs = [('What it is', '%s: %s %s: %s' % (a['name'], stop(a['kind']), b['name'], stop(b['kind']))), ('Cost', _cost(a, b)),
             ('If the picks lose', _both(a, b, 'terms')), ('Proof', _proof(a, b))]
    who = ''.join('<section class="panel edcard vswho"><h3>Looking at %s?</h3><ul><li><b>In its favor.</b> %s</li><li><b>Watch for.</b> %s</li><li><b>Check first.</b> %s</li></ul>'
                  '<p><a href="%s.html">Read the full %s review</a></p></section>' % (
                      E(x['name']), E(x['r']['strengths'][0]), E(x['r']['concerns'][1]), E(x['r']['checklist'][0]), x['slug'], E(x['name'])) for x in (a, b))
    dates = 'Read on %s.' % a['checked'] if a['checked'] == b['checked'] else '%s was read on %s and %s on %s.' % (a['name'], a['checked'], b['name'], b['checked'])
    faq = [('How much do %s and %s cost?' % (a['name'], b['name']), _both(a, b, 'price') + ' ' + dates + ' Prices can change.'),
           ('Can you get your money back from %s or %s?' % (a['name'], b['name']), _both(a, b, 'terms')),
           ('Does %s or %s have a verified record?' % (a['name'], b['name']), 'We have not verified a complete record for either one. ' + _both(a, b, 'record')),
           ('Which is better, %s or %s?' % (a['name'], b['name']),
            'We do not name a winner without a full record to compare. Before you %s, ask for every pick from the last 12 months with its line, odds and release time, and count units, not wins.' % ('follow either one' if free else 'pay'))]
    org = publisher.ref()
    ld = json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'Article', 'headline': pair, 'description': desc, 'mainEntityOfPage': url, 'datePublished': PUBLISHED,
         'dateModified': max(PUBLISHED, a['iso'], b['iso']), 'author': org, 'publisher': org},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': ROOT},
            {'@type': 'ListItem', 'position': 2, 'name': 'Reviews', 'item': ROOT + 'reviews/'},
            {'@type': 'ListItem', 'position': 3, 'name': pair, 'item': url}]},
        {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': t}} for q, t in faq]}]},
        ensure_ascii=True).replace('<', '\\u003c')
    here = filename(a['slug'], b['slug'])
    more = ''.join('<a class="rel" href="%s"><span>Compare</span><b>%s</b></a>' % (filename(x['slug'], y['slug']), E('%s vs %s' % (name(x), name(y))))
                   for x, y in sorted((p for p in built(v2) if filename(p[0]['slug'], p[1]['slug']) != here),
                                      key=lambda p: not {p[0]['slug'], p[1]['slug']} & {a['slug'], b['slug']})[:3])
    body = """<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>
<div class="pagehead"><div><div class="eyebrow">Head to head</div><h1>%s</h1>
<p class="sportanswer">%s</p>
<p class="muted">Every line comes from our two reviews, where the sources are linked. %s Prices and terms can change.</p></div></div>
<div class="edstack">
%s
<section class="panel vspanel"><table class="vs"><caption class="sronly">%s compared</caption><thead><tr><td></td>%s</tr></thead><tbody>%s</tbody></table></section>
<section class="panel edcard"><h2>Key differences</h2><ul class="vsdiff">%s</ul></section>
<section><h2 class="vsh">Who should check what</h2><div class="vspair">%s</div></section>
<section class="panel edcard"><h2>Common questions</h2><div class="faqs">%s</div></section>
<section class="edsec"><h2>More comparisons</h2><div class="relrow">%s</div></section>
%s
</div>
<p class="muted small"><a href="compare-paid-pick-services.html">All paid services in one table</a> · <a href="./">All reviews</a> · <a href="../how-we-grade.html">How a record is graded</a> · <a href="../cappers.html">Free rankings</a>. 21+. Gambling problem? Call 1 800 GAMBLER.</p>
<script type="application/ld+json">%s</script>""" % (
        E(pair), E(pair), E(answer), E(dates), pro_card.mid_compare((a, b), leaders), E(pair), heads, table, ''.join('<li><b>%s.</b> %s</li>' % (E(h), E(t)) for h, t in diffs), who,
        ''.join('<details class="faq"><summary>%s</summary><p>%s</p></details>' % (E(q), E(t)) for q, t in faq), more,
        pro_card.end([(a['name'], False), (b['name'], False)], heading='Compare them with a tracked record', follow='#fmail'), ld)
    return document(1, 'reviews/', title_of(a, b), desc, url, body).replace('</head>', '<link rel="stylesheet" href="../review2.css%s">\n</head>' % version, 1)


def write(folder, v2, document, logo, logos, version, leaders=()):
    out = []
    for ra, rb in built(v2):
        html = page(ra, rb, v2, document, logo, logos, version, leaders)
        with open(os.path.join(folder, filename(ra['slug'], rb['slug'])), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)
        out.append(html)
    return out
