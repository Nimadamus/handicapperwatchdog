"""Contextual evidence links from three methodology pages. No change to profile eligibility."""
from pathlib import Path
from html import escape

TARGETS = {
    'reviews/how-we-rate.html': (
        'Check what a review can establish',
        ('reviews/the-jewish-sharp.html', 'The Jewish Sharp', 'Compare the public sample with the periods covered by the seller’s claims.'),
        ('reviews/sean-higgs.html', 'Sean Higgs', 'Check whether multiple stores describe the same handicapper and package.'),
        ('reviews/rithmm.html', 'Rithmm', 'Separate published examples from the results of a model configured by a user.')),
    'learn/verified-handicapper-records.html': (
        'Try the same checks on two public records',
        ('handicappers/snowspicks/', 'SnowsPicks on X', 'Check the payouts on the recent moneylines before interpreting the win rate.'),
        ('handicappers/57chevy/', '57chevy on Covers', 'Compare the tracking dates with the latest month and look for a change in returns.'),
        ('reviews/', 'Service reviews', 'Check whether a paid service has been linked to the public account at all.')),
    'how-we-grade.html': (
        'Compare like markets',
        ('sports/nfl.html', 'NFL records', 'Compare sample sizes within football. A season can include many selections from the same game.'),
        ('sports/nba.html', 'NBA records', 'Check the date range. A busy week can dominate a small season sample.'),
        ('cappers.html', 'All graded records', 'Check the full sample before drawing a conclusion from one sport.'))
}


def apply(site):
    root = Path(site)
    for source, (title, *targets) in TARGETS.items():
        path = root / source
        if not path.is_file():
            continue
        html = path.read_text(encoding='utf-8')
        if 'id="editorial-examples"' in html or '</main>' not in html:
            continue
        links = []
        for url, label, note in targets:
            dest = root / (url + 'index.html' if url.endswith('/') else url)
            if not dest.is_file():
                continue
            head = dest.read_text(encoding='utf-8').split('</head>', 1)[0].lower()
            canonical = 'rel="canonical" href="https://handicapperwatchdog.com/' + url + '"'
            if canonical not in head or any(x in head for x in ('noindex', 'hwd-stub', 'http-equiv="refresh"')):
                continue
            links.append('<li><a href="/%s">%s</a> · %s</li>' % (url, escape(label), escape(note)))
        if len(links) < 2:
            continue
        section = '<section class="panel edcard" id="editorial-examples"><h2>%s</h2><ul>%s</ul></section>' % (escape(title), ''.join(links))
        path.write_bytes(html.replace('</main>', section + '</main>', 1).encode('utf-8'))
