"""The Watchdog Pro research card on review and comparison pages.

Two placements, one honest message. `mid` follows the short answer and sets what we found on the reviewed service beside
what Pro adds. `end` closes the page beside the related reviews. Neither may suggest that Pro contains the reviewed
service's paid or pending picks, and "Not verified" is always explained as missing evidence, never as misconduct.
"""
import html
import re

E = html.escape
PRICE_LINE = '$49.99 a month, cancel anytime, or $499 once for lifetime.'
NOT_VERIFIED = 'Not verified means we have not seen a complete record. It does not mean dishonest.'
ADDS = (
    ('Complete graded logs', 'every tracked public pick with its odds and posting time'),
    ('Filters', 'by sport, bet type, price and period'),
    ('Side by side comparisons', 'up to four tracked records at once'),
    ('Watchlist and morning email', 'follow the accounts you choose'),
    ('Eligible live pending picks', 'from tracked accounts, before the games start'),
)


def leaders(cappers, who, count=3):
    """The top established public records by units, the same order the leaderboard uses."""
    pool = [c for c in cappers or [] if c.get('tier') == 'established' and c.get('profile') and c.get('units') is not None
            and c.get('roi') is not None and (c.get('picks') or 0) >= 100]
    pool.sort(key=lambda c: (-c['units'], c['id']))
    return [{'name': who(c), 'url': '../handicappers/' + (c['u'] + '/' if c.get('u') else c['id'] + '.html'),
             'picks': c['picks'], 'units': c['units'], 'roi': c['roi'], 'rec': '-'.join(str(c.get(k) or 0) for k in 'wlp')}
            for c in pool[:count]]


def _signed(v, places):
    return ('+' if v > 0 else '') + '{:,.{p}f}'.format(v, p=places)


def leader_list(rows):
    if not rows:
        return ''
    return ('<div class="pcLead"><p class="plate-k">Top established records now: units and ROI</p><ol>%s</ol></div>' % ''.join(
        '<li><a href="%s"><b>%s</b><span>%s</span><span class="%s">%su</span><span>%s%%</span></a></li>' % (
            E(r['url']), E(r['name']), E(r['rec']), 'up' if r['units'] > 0 else 'dn', _signed(r['units'], 1), _signed(r['roi'], 1)) for r in rows))


def price_of(rev):
    """(label, value) of the first price line in the quick facts, or None when the review states none there."""
    for key, value in rev['glance']:
        if re.search('price', key, re.I) and ('$' in str(value) or str(value).startswith('Free')):
            return key, str(value)
    return None


def separate(services):
    """services: [(name, matched)]. One sentence, true for every service on the page."""
    names = [n for n, _ in services]
    if len(names) == 1:
        n, matched = services[0]
        return ('Watchdog Pro is separate from %s. It never includes picks %s sells.' if matched else
                'Watchdog Pro is separate from %s. It does not include %s paid picks or pending picks.') % (n, n)
    if len(names) == 2:
        return 'Watchdog Pro is separate from %s and %s. It does not include paid picks from either one.' % tuple(names)
    return 'Watchdog Pro is separate from every service on this page. It does not include their paid picks.'


def _found(rev):
    price = price_of(rev)
    row = ('<div><dt>%s</dt><dd>%s</dd></div>' % (E(price[0]), E(price[1])) if price
           else '<div><dt>Price</dt><dd><a href="#prices">See what we found on price</a></dd></div>')
    return ('<div class="pcFound"><p class="plate-k">What we found</p><h2>%s</h2><dl><div><dt>Record status</dt><dd><b>%s</b></dd></div>%s'
            '<div><dt>Last checked</dt><dd>%s</dd></div></dl>%s</div>') % (
        E(rev['name']), E(rev['status']['label']), row, E(rev['checked']),
        '<p class="pcNote">%s</p>' % NOT_VERIFIED if rev['status']['label'] == 'Not verified' else
        '<p class="pcNote">Partly graded means we graded some public plays, not a complete record.</p>')


def _found_many(facts):
    return '<div class="pcFound"><p class="plate-k">What we found</p><h2>%s</h2><dl>%s</dl>%s</div>' % (
        E(' vs '.join(f['name'] for f in facts)),
        ''.join('<div><dt>%s</dt><dd><b>%s</b><br>%s</dd></div>' % (E(f['name']), E(f['status']), E(f['price'])) for f in facts),
        '<p class="pcNote">%s</p>' % NOT_VERIFIED if any(f['status'] == 'Not verified' for f in facts) else '')


def _pro(rows, slot, services, title):
    sample = rows[0]['url'] if rows else '../cappers.html'
    return ('<div class="pcPro"><p class="plate-k">Watchdog Pro</p><h2>%s</h2><ul>%s</ul>%s'
            '<div class="pcAct"><a class="btn pro" data-pro-entry data-offer="%s" href="../pricing.html">See Watchdog Pro</a>'
            '<a class="btn" href="%s">Preview a real graded record</a></div>'
            '<p class="pcPrice">%s</p><p class="pcSep">%s</p></div>') % (
        title, ''.join('<li><b>%s</b> %s</li>' % a for a in ADDS), leader_list(rows), slot, E(sample), PRICE_LINE, E(separate(services)))


def _wrap(slot, inner):
    return '<section class="panel proCard" data-card="%s" aria-label="Watchdog Pro research">%s</section>' % (slot, inner)


def mid(rev, rows):
    return _wrap('review_mid', _found(rev) + _pro(rows, 'review_mid', [(rev['name'], bool(rev['our_data'].get('matched')))], 'Check records before you pay'))


def mid_compare(facts, rows):
    return _wrap('review_mid', _found_many(facts) + _pro(rows, 'review_mid', [(f['name'], False) for f in facts], 'Check records before you pay'))


def mid_table(count, rows):
    found = ('<div class="pcFound"><p class="plate-k">What we found</p><h2>%d paid services</h2><p class="pcText">We have not verified a complete record for any of them. '
             'Prices, refund terms and the plays we graded are in the table below.</p><p class="pcNote">%s</p></div>') % (count, NOT_VERIFIED)
    return _wrap('review_mid', found + _pro(rows, 'review_mid', [('', False)] * 3, 'Check records before you pay'))


def end(services, cards='', heading=None, follow='#alerts'):
    """cards: the three varied tracked records review pages already show; `follow` is the free email option on the same page."""
    return ('<section class="panel edcard probox" data-card="review_end"><div class="proh"><div><p class="plate-k">Independent records</p><h2>%s</h2></div>'
            '<a class="btn" href="../cappers.html">Browse graded records free</a></div>%s<div class="procta"><div><p><b>Watchdog Pro</b> opens the complete graded log behind each tracked '
            'account, with filters, comparisons and eligible live pending picks. %s</p><p class="pcSep">%s</p></div>'
            '<a class="btn pro" data-pro-entry data-offer="review_end" href="../pricing.html">See Watchdog Pro</a></div>'
            '<p class="pcFree">Not ready to pay? <a href="%s">Get the free weekly email</a> or <a href="../cappers.html">follow an account from the free rankings</a>.</p></section>') % (
        heading or 'Compare it with a tracked record', cards, PRICE_LINE, E(separate(services)), follow)
