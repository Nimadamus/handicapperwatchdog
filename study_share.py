"""The 'Cite or share this study' box and the study share image wiring for the three data studies.
Callers pass numbers they already print on the page; nothing here holds a figure."""
import html as _html
import os
import re
import time
from urllib.parse import urlencode

ROOT = 'https://handicapperwatchdog.com/'
_E = lambda s: _html.escape(str(s), quote=True)

_JS = """<script>
document.querySelectorAll('.citebox [data-copy]').forEach(function (b) {
  b.addEventListener('click', function () {
    var box = b.closest('.citebox'), say = box.querySelector('[role=status]'), t = b.getAttribute('data-copy');
    function ok() { say.textContent = 'Copied.'; setTimeout(function () { say.textContent = ''; }, 2500); }
    function no() { say.textContent = 'Copy failed. Select the text above and copy it.'; }
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(ok, no); else no();
  });
});
</script>"""


def cite_box(finding, study, asof, url):
    cite = '%s Source: Handicapper Watchdog, "%s", %s. %s' % (finding, study, asof, url)
    post = 'https://x.com/intent/post?' + urlencode({'text': finding, 'url': url})
    return ('<section class="citebox" aria-labelledby="citeH"><h2 id="citeH">Cite or share this study</h2>'
            '<blockquote><p>%s</p><footer>Handicapper Watchdog, &ldquo;%s&rdquo;, %s. <span>%s</span></footer></blockquote>'
            '<p class="citebtns"><button class="btn sm" type="button" data-copy="%s">Copy citation</button><button class="btn sm ghost" type="button" data-copy="%s">Copy link</button>'
            '<a class="btn sm ghost" href="%s" target="_blank" rel="noopener">Share on X</a><span role="status" class="muted small"></span></p></section>\n%s') % (
                _E(finding), _E(study), _E(asof), _E(url), _E(cite), _E(url), _E(post), _JS)


def apply(html, site, png, draw, alt, finding, study, asof, url):
    """Put the box under the finding and point og:image and twitter:image at the study card. draw(path) makes the PNG, or is None."""
    html, n = re.subn(r'(<section class="panel edcard answer".*?</section>)', lambda m: m.group(1) + '\n' + cite_box(finding, study, asof, url), html, count=1, flags=re.S)
    if not n:
        raise ValueError('no finding section for the cite box on ' + url)
    image = ROOT + 'og-card.png'
    if draw:
        try:
            os.makedirs(os.path.join(site, 'og'), exist_ok=True)
            draw(os.path.join(site, 'og', png))
            image = ROOT + 'og/' + png
        except Exception as e:  # the page still ships with the site card
            print('study card skipped for %s: %s' % (png, e))
    if 'property="og:image"' not in html:  # the dated snapshot pages ship without share tags
        title = re.search(r'<title>(.*?)</title>', html, re.S).group(1)
        desc = re.search(r'<meta name="description" content="([^"]*)"', html).group(1)
        html = html.replace('</head>', ('<meta property="og:title" content="%s">\n<meta property="og:description" content="%s">\n<meta property="og:type" content="article">\n'
                                        '<meta property="og:url" content="%s">\n<meta property="og:site_name" content="Handicapper Watchdog">\n<meta property="og:image" content="%sog-card.png">\n'
                                        '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n<meta property="og:image:alt" content="">\n'
                                        '<meta name="twitter:card" content="summary_large_image">\n<meta name="twitter:image" content="%sog-card.png">\n</head>') % (title, desc, url, ROOT, ROOT), 1)
    if image != ROOT + 'og-card.png':
        html = html.replace(ROOT + 'og-card.png', image)
    return re.sub(r'(<meta property="og:image:alt" content=")[^"]*', lambda m: m.group(1) + _E(alt), html, count=1)


def state_2027(html, site, cards):
    """Dated snapshot (tools/study_2027/make.py): the numbers are read back from the page's own sentences."""
    m = re.search(r'Of the ([\d,]+) accounts with 100 or more graded picks, ([\d,]+) were ahead', html)
    p = re.search(r'We graded ([\d,]+) public picks', html)
    if not m or not p:
        raise ValueError('2027 study wording changed')
    est, up = (int(x.replace(',', '')) for x in m.groups())
    span = 'games from September 11 through December 27, 2026'
    finding = 'Of %d public handicapper accounts with 100 or more graded picks, %d were ahead (%d%%). The study covers %s picks.' % (est, up, round(100 * up / est), p.group(1))
    draw = cards and (lambda path: cards.study_split(path, '2027 State of Sports Handicapping', p.group(1), 'GRADED PUBLIC PICKS', '%d accounts with 100+ graded picks' % est, up, est - up, 'Sep 11 to Dec 27, 2026'))
    return apply(html, site, 'study-state-2027.png', draw, finding, finding, '2027 State of Sports Handicapping', span, ROOT + 'research/state-of-sports-handicapping-2027.html')


def _day(iso):
    return time.strftime('%B %d, %Y', time.strptime(str(iso)[:10], '%Y-%m-%d')).replace(' 0', ' ')


def legit(html, site, cards, stats, up, est, h1, built_at, url):
    day = _day(built_at)
    finding = 'Handicapper Watchdog has graded %s public picks. Of the %s accounts with at least 100 graded picks, %s were up (%s%%).' % (
        stats['graded'], stats['est'], stats['up'], stats['est_pct'])
    draw = cards and (lambda p: cards.study_split(p, h1, stats['graded'], 'GRADED PICKS', '%s accounts with 100+ graded picks' % stats['est'], up, est - up, 'Data as of ' + day))
    return apply(html, site, 'study-legit.png', draw, finding, finding, h1, 'data as of ' + day, url)


def hot_hand(html, site, cards, hot, cold, n, day, url):
    sg = lambda v: '%+.1f%%' % v
    finding = ('Handicapper accounts that opened above +10%% ROI averaged %s in the first half of their record and %s in the second half. Accounts studied: %s.'
               % (sg(hot['h1']), sg(hot['m2']), '{:,}'.format(n)))
    draw = cards and (lambda p: cards.study_halves(p, 'Do hot handicappers stay hot?', [
        ('HOT START', '%d accounts above +10%%' % hot['n'], hot['h1'], hot['m2']), ('COLD START', '%d accounts below -10%%' % cold['n'], cold['h1'], cold['m2'])],
        'Data as of ' + day))
    alt = 'Average ROI, first half to second half of the record. Hot starts: %s to %s. Cold starts: %s to %s.' % (sg(hot['h1']), sg(hot['m2']), sg(cold['h1']), sg(cold['m2']))
    return apply(html, site, 'study-hot-hand.png', draw, alt, finding, 'Do hot handicappers stay hot?', 'data as of ' + day, url)


def state_of_records(html, site, cards):
    """This page is a dated snapshot shipped as a file, so its numbers are read back from its own sentences."""
    def grab(pattern):
        m = re.search(pattern, html)
        if not m:
            raise ValueError('state of records wording changed: ' + pattern)
        return m.groups()
    h1, = grab(r'<h1>(.*?)</h1>')
    picks, accounts, since, until = grab(r'>([\d,]+) public picks from ([\d,]+) accounts, for games from (\w+ \d+) through (\w+ \d+, \d{4})\.')
    ahead, again, pct = grab(r'([\d,]+) were ahead in October and ([\d,]+) of those were ahead again in November, or (\d+)%')
    b_again, behind, b_pct = grab(r'behind in October did about as well: ([\d,]+) of ([\d,]+) were ahead in November, or (\d+)%')
    if round(100 * int(again) / int(ahead)) != int(pct) or round(100 * int(b_again) / int(behind)) != int(b_pct):
        raise ValueError('state of records percentages do not match their counts')
    finding = 'Of %s handicapper accounts that were ahead in October 2026, %s were ahead again in November (%s%%). Each had at least 20 picks in both months.' % (ahead, again, pct)
    draw = cards and (lambda p: cards.study_shares(p, 'Did October winners keep winning?', pct + '%', 'STAYED AHEAD IN NOVEMBER', [
        ('Ahead in October', int(again), int(ahead)), ('Behind in October', int(b_again), int(behind))], '%s picks, %s through %s' % (picks, since, until)))
    alt = 'Ahead in November: %s of %s accounts that were ahead in October (%s%%), and %s of %s that were behind (%s%%).' % (again, ahead, pct, b_again, behind, b_pct)
    return apply(html, site, 'study-state-of-records.png', draw, alt, finding, h1, 'games from %s through %s' % (since, until), ROOT + 'research/state-of-records.html')
