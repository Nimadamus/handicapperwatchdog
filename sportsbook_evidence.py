"""Render dated evidence from the same review files as the directory."""
from html import escape as e
from datetime import date
from urllib.parse import urlsplit


def validate_edition(book):
    """Reject a stale bibliography, loose findings or a mismatched review summary."""
    checked = date.fromisoformat(book['checked_iso'])
    if book['checked'] != checked.strftime('%d %b %Y'):
        raise ValueError('Inconsistent review date')
    sources = book['sources']
    if not sources or len({s['url'] for s in sources}) != len(sources):
        raise ValueError('Missing or duplicate source')
    for source in sources:
        url = urlsplit(source['url'])
        if source['checked'] != book['checked_iso'] or url.scheme != 'https' or not url.hostname:
            raise ValueError('Stale or invalid source')

    def require(refs):
        if not refs or any(type(n) is not int or not 1 <= n <= len(sources) for n in refs):
            raise ValueError('Unattributed claim in ' + book['slug'])

    for section in book['sections']:
        require(section['references'])
        if section['basis'] not in ('Regulator record', 'Published evidence', 'Editorial assessment'):
            raise ValueError('Unknown evidence type')
    if book.get('kind') == 'review':
        for key in book['compare']:
            if key != 'Editorial score':
                require(book['references'][key])
        if book['dek'] != book['compare'][book['focus']]:
            raise ValueError('Review summary diverges from comparison')
        for section in book['sections']:
            key = section['title']
            if key in book['compare'] and (section['body'] != [book['compare'][key]]
                                          or section['references'] != book['references'][key]):
                raise ValueError('Inconsistent comparison claim')


def assessment(book, checked):
    topic = book['focus']
    heading = {
        'draftkings-review': 'How much of your limit remains?',
        'fanduel-review': 'When should you follow up?',
        'bet365-review': 'Where will the money go?',
        'fanatics-review': 'Can you withdraw the same way?',
        'betmgm-review': 'Does a limit travel with you?',
        'caesars-review': 'What should you save?',
    }[book['slug']]
    advice = book['compare']['Consumer checkpoint']
    sources = [book['sources'][n - 1] for n in book['references'][topic]]
    title = sources[0]['title']
    return f"""<section class="sb-focus panel">
    <div><div class="eyebrow">Watchdog assessment</div><h2>{e(heading)}</h2>
    <p>{e(advice)}</p><a href="../comparison/#books">Compare sportsbooks &rarr;</a></div>
    <div><b>{e(topic)}</b><small>Review notes · {e(checked)}</small>
    <p>{e(book['compare'][topic])}</p>
    <a rel="noopener" href="{e(sources[0]['url'])}">{e(title)}</a>
    <a href="#evidence">All sources</a></div></section>"""


def findings_grid(book):
    """Each finding as a card: what kind of evidence it is, the finding, and the named source it came from."""
    links, cards = [], []
    for i, section in enumerate(book['sections'], 1):
        title = e(section['title'])
        links.append(f'<a href="#finding-{i}">{title}</a>')
        basis = section.get('basis') or ''
        tone = {'Regulator record': 'reg', 'Editorial assessment': 'ed'}.get(basis, 'pub')
        text = ''.join(f'<p>{e(p)}</p>' for p in section['body'])
        refs = ''.join(
            f'<li><a href="{e(book["sources"][n - 1]["url"])}" rel="noopener noreferrer">{e(book["sources"][n - 1]["title"])}</a>'
            f'<a class="sb-n" href="#citation-{n}">Source {n}</a></li>'
            for n in section.get('references', []))
        cards.append(
            f'<section class="sb-find" id="finding-{i}"><span class="sb-basis {tone}">{e(basis)}</span><h2>{title}</h2>'
            f'{text}<ul class="sb-src">{refs}</ul></section>')
    return ''.join(links), '<div class="sb-findings">' + ''.join(cards) + '</div>'


def score_needs(doc):
    """What is still missing before any number is published, straight from the scoring weights."""
    rows = ''.join(
        f'<li><b>{e(w["label"])}</b><span>{w["weight"]}% of a score</span><p>{e(w["needs"])}</p></li>' for w in doc['weights'])
    return ('<section class="panel sb-needs"><div class="eyebrow">Not measured yet</div><h2>What a score would still need</h2>'
            '<p class="muted">The findings above are dated statements from regulators and operators. None of them is a test. '
            'A number is published only once each category below has this evidence.</p>'
            f'<ul>{rows}</ul><p><a href="../how-we-score/">How a score would be built</a> · <a href="../comparison/">Compare sportsbooks</a></p></section>')


def matrix(doc, reviews):
    keys = doc['compare_keys']
    if len(set(keys)) != len(keys) or len(reviews) != len({b['slug'] for b in reviews}):
        raise ValueError('Duplicate comparison entry')
    controls, rows = [], []
    for i, b in enumerate(reviews):
        if set(b['compare']) != set(keys) or not all(v.strip() for v in b['compare'].values()):
            raise ValueError('Incomplete comparison for ' + b['slug'])
        if b['compare']['Editorial score'] != 'Not scored':
            raise ValueError('Numeric ratings require a reviewed scoring protocol')
        controls.append(f'<label><input type="checkbox" checked value="{i}">{e(b["name"])}</label>')
    options = ''.join(f'<option value="{i}">{e(key)}</option>' for i, key in enumerate(keys))
    for j, key in enumerate(keys):
        cells = []
        for i, b in enumerate(reviews):
            url = '../' + e(b['slug']) + '/'
            date = e(b.get('checked') or doc['checked'])
            refs = b['references'][key]
            evidence = ''.join(
                f'<a href="{url}#citation-{n}" aria-label="{e(b["name"])} · {e(b["sources"][n-1]["title"])}">Source {n}</a>'
                for n in refs)
            if key == 'Editorial score':
                evidence = '<a href="../how-we-score/">Methodology</a>'
            elif key == 'Consumer checkpoint':
                evidence = '<span>Watchdog advice</span>' + evidence
            cells.append(f"""<article data-book="{i}"><h3><a href="{url}">{e(b['name'])}</a></h3>
                <p>{e(b['compare'][key])}</p><div class="sb-refs">{evidence}<small>{date}</small></div></article>""")
        rows.append(f'<section data-topic="{j}"><h2>{e(key)}</h2><div>{"".join(cells)}</div></section>')
    return f"""<div id="books" class="sb-matrix">
    <form hidden class="panel"><fieldset><legend>Choose sportsbooks</legend>{''.join(controls)}</fieldset>
    <div><label>Compare by <select><option value="">All topics</option>{options}</select></label>
    <button type="reset">Show all</button><output aria-live="polite"></output></div></form>
    {''.join(rows)}</div><script defer src="../../sportsbook-comparison.js"></script>"""
