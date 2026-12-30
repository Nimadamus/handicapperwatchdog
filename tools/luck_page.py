"""/luck-calculator.html: is a claimed record luck or skill. The math is in luck_calculator.js; the page needs no account and sends nothing."""
import html
import json
import os

URL = 'https://handicapperwatchdog.com/luck-calculator.html'
TITLE = 'Is Your Capper Lucky or Good? Free Calculator | Watchdog'
DESC = 'Type in a handicapper\'s wins, losses and odds. See how often luck alone does that well, the real ROI range and the bet size needed to cover the fee.'
LIVE = '<!--luck:live-->'
FAQ = (
    ('How does the calculator tell luck from skill?',
     'It asks how often a picker with no skill would match this record or beat it. At minus 110 that picker wins half the time, like a coin flip. '
     'The answer is the exact binomial probability, not an estimate. For other odds the no skill win rate is the price with a standard book margin taken out.'),
    ('What does a 5% result mean?',
     'It means 1 in 20 pickers with no skill would do this well. It does not mean there is a 95% chance the capper is good. '
     'Thousands of people post picks, so some of them will always have a great record by luck alone.'),
    ('How many picks do you need to trust a record?',
     'Usually several hundred. Going 60-40 looks great, but at minus 110 the range for its real ROI still includes losing money. '
     'The same win rate over 500 picks is much harder to explain by luck.'),
    ('What is the real ROI range?',
     'It is the 95% confidence range for the win rate, turned into return per dollar at the odds you typed. '
     'It treats every pick as the same bet size at the average odds. Mixed odds make the true range wider.'),
    ('How is the break even bet size worked out?',
     'Monthly fee divided by picks per month, divided by ROI. If a service costs $100 a month, posts 60 picks and returns 5%, you need about $34 on every pick just to get the fee back.'),
    ('Can I trust the record a capper gives me?',
     'Only if someone else graded it and nothing was deleted. This tool takes the record as typed. A record that left out losing picks will look skilled when it is not.'),
)


def _e(s):
    return html.escape(s, quote=True)


def _schema(org):
    return '<script type="application/ld+json">%s</script>' % json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'WebApplication', '@id': URL + '#app', 'name': 'Is Your Capper Lucky or Actually Good?', 'url': URL, 'description': DESC,
         'applicationCategory': 'UtilitiesApplication', 'operatingSystem': 'Any', 'browserRequirements': 'Requires JavaScript', 'isAccessibleForFree': True,
         'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'USD'}, 'publisher': org},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Luck calculator', 'item': URL}]},
        {'@type': 'FAQPage', '@id': URL + '#faq', 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in FAQ]}]}).replace('<', '\\u003c')


def _box(key, label, value, mode='numeric'):
    return '<label for="lk-%s">%s<input id="lk-%s" name="%s" inputmode="%s" autocomplete="off" maxlength="7" value="%s"></label>' % (key, label, key, key, mode, value)


def write(site, document, org):
    body = '''<div class="luck"><nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Luck calculator</span></nav>
<div class="eyebrow">Free calculator</div>
<h1>Is your capper lucky or actually good?</h1>
<p class="dek">Type in the record they claim. You get the exact chance that luck alone does that well, what they might really return, and what you must bet to cover the fee.</p>
<div class="luckbox"><form id="luckForm" novalidate autocomplete="off">
<div class="pair">''' + _box('wins', 'Wins', 60) + _box('losses', 'Losses', 40) + '''</div>
<div class="try"><span>Try</span><button type="button" data-rec="14-6">14-6</button><button type="button" data-rec="60-40">60-40</button><button type="button" data-rec="275-225">275-225</button></div>
<div class="pair">''' + _box('odds', 'Average odds', '-110', 'text') + _box('month', 'Picks a month', 60) + '''</div>
<div>''' + _box('fee', 'Monthly fee in dollars', 100, 'decimal') + '''<input type="range" id="lk-slide" min="0" max="500" step="5" value="100" aria-label="Monthly fee, $0 to $500"></div>
<p id="luckErr" role="alert"></p>
<p class="private">Nothing you type leaves this page.</p>
</form>
<section id="luckOut" data-tone="mid" aria-label="Your result">
<div aria-live="polite"><h2 id="lkHead">Your result</h2><p id="lkWhy"></p></div>
<div class="luckplot"><svg id="luckPlot" viewBox="0 0 560 204" role="img" aria-label="Chance of each win total for a picker with no skill"></svg><p id="luckTip"></p></div>
<dl class="luckout">
<div><dt>Chance luck alone does this well or better</dt><dd class="v" id="lkTail"></dd><dd class="n" id="lkOne"></dd></div>
<div><dt>Real ROI, 95% confidence range</dt><dd class="v" id="lkRoi"></dd><dd class="n" id="lkRoiNote"></dd></div>
<div><dt>Bet needed to cover the fee</dt><dd class="v" id="lkBet"></dd><dd class="n" id="lkBetNote"></dd></div>
</dl><p id="lkRate"></p>
<noscript><p>This calculator needs JavaScript. The <a href="learn/sample-size.html">sample size guide</a> explains the same math.</p></noscript>
</section></div>
<section class="luckcta" aria-labelledby="luckGo"><div><h2 id="luckGo">Stop guessing. Check the record.</h2><p>''' + LIVE + '''</p></div>
<div class="go"><a class="btn pro" data-offer="luck_calc" data-pro-entry href="pricing.html">Unlock Watchdog Pro</a><a class="btn ghost" data-offer="luck_calc_board" href="betting-board.html">Preview the betting board</a><a class="btn ghost" href="cappers.html">See graded records</a></div></section>
<section class="luckfaq" aria-labelledby="luckQ"><h2 id="luckQ">Common questions</h2>''' + ''.join('<h3>%s</h3><p>%s</p>' % (_e(q), _e(a)) for q, a in FAQ) + '''
<p class="next">Read next: <a href="learn/sample-size.html">How big a sample needs to be</a>, <a href="learn/break-even-win-rate.html">break even win rates</a> and <a href="research/roi-and-sample-size.html">what real records show</a>.</p></section>
</div>''' + _schema(org) + '<script src="research_math.js"></script><script src="luck_calculator.js"></script>'
    page = document(0, 'luck-calculator.html', TITLE, DESC, URL, body).replace('</head>', '<link rel="stylesheet" href="luck_calculator.css"></head>', 1)
    with open(os.path.join(site, 'luck-calculator.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)


def finish(site, established, meta):
    """Live counts, filled in after the sitemap so a changing number never makes the page look newly edited."""
    path = os.path.join(site, 'luck-calculator.html')
    if not os.path.isfile(path):
        return False
    pro = meta.get('pro') or {}
    ready = int(pro.get('pending_count') or 0) if pro.get('pending_feed') else 0
    text = '{:,} independently graded records with 100 or more results are free to check. '.format(established)
    # a thin slate (a few picks late at night) is not a number worth printing
    text += 'Watchdog Pro unlocks {}live pending picks from tracked accounts'.format('{:,} '.format(ready) if ready >= 25 else '')
    text += ' and the full pick logs. $49.99 a month, or $499 once for lifetime access.'
    if os.environ.get('HWD_LIFETIME') != '1':
        text = text.replace('$499 once for lifetime access', '$499 a year')
    with open(path, encoding='utf-8') as f:
        page = f.read()
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page.replace(LIVE, text))
    return True
