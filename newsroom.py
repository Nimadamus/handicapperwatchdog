"""Static news desk. Discovery output is never read here."""
from datetime import date, datetime, timezone
from email.utils import format_datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).parent / 'content'
BASE = 'https://handicapperwatchdog.com/news/'
SOURCES = {'www.justice.gov', 'www.michigan.gov', 'massgaming.com'}


def _d(iso):
    """2026-12-13 -> December 13, 2026 (display only; the machine date stays in datetime=)."""
    try:
        d = date.fromisoformat(str(iso)[:10])
        return '%s %d, %d' % (d.strftime('%B'), d.day, d.year)
    except ValueError:
        return str(iso)


def read_news(root):
    if not (root / 'news-release.json').is_file():
        raise ValueError('Editorial release pending. See docs/news.md')
    raw = (root / 'news.json').read_bytes()
    gate = json.loads((root / 'news-release.json').read_text(encoding='utf8'))
    if sha256(raw.replace(b'\r\n', b'\n')).hexdigest() != gate['approved_sha256']:
        raise ValueError('News copy requires editorial approval')
    rows = json.loads(raw)
    ids = set()
    for row in rows:
        for key in 'id topic area date title record analysis source url checked'.split():
            if not row[key].strip():
                raise ValueError(key)
        url = urlsplit(row['url'])
        if url.scheme != 'https' or url.netloc not in SOURCES or len(url.path) < 5:
            raise ValueError('Primary source required')
        if not re.fullmatch('[a-z][a-z0-9-]+', row['id']) or row['id'] in ids:
            raise ValueError('Invalid news anchor')
        ids.add(row['id'])
        row['published'] = gate['published'][row['id']]
        today = datetime.now(timezone.utc).date()
        record, checked, published = (date.fromisoformat(row[k]) for k in ('date', 'checked', 'published'))
        if not (record <= checked <= today and record <= published <= today):
            raise ValueError('Check news dates')
    if not ids or ids != set(gate['published']):
        raise ValueError('Review publication list')
    return sorted(rows, key=lambda r: (r['published'], r['date']), reverse=True)


def write(site, document, root=ROOT):
    rows = read_news(root)
    folder = Path(site) / 'news'
    folder.mkdir(exist_ok=True)
    channel = ET.Element('rss', version='2.0')
    feed = ET.SubElement(channel, 'channel')
    title = 'Industry news and consumer alerts'
    seo_title = 'Sports Betting News & Consumer Alerts | Watchdog'
    desc = 'Watchdog reporting on sports betting enforcement, regulator actions and consumer protection, sourced directly from official public records.'
    for key, value in [('title', 'Handicapper Watchdog | ' + title), ('link', BASE), ('description', desc)]:
        ET.SubElement(feed, key).text = value
    cards = []
    topics = []
    for raw in rows:
        item = ET.SubElement(feed, 'item')
        link = BASE + '#' + raw['id']
        stamp = datetime.fromisoformat(raw['published']).replace(tzinfo=timezone.utc)
        for key, value in [('title', raw['title']), ('link', link), ('guid', link),
                           ('description', raw['record']), ('pubDate', format_datetime(stamp, usegmt=True))]:
            ET.SubElement(item, key).text = value
        r = {k: escape(v) for k, v in raw.items()}
        if r['topic'] not in topics:
            topics.append(r['topic'])
        extra = ''
        if r['id'] == 'michigan-exclusion':
            extra = '<a href="https://www.michigan.gov/mgcb/resources/legal-vs-illegal-gaming">Michigan license list ↗</a>'
        cards.append(f"""<article id="{r['id']}" data-topic="{r['topic']}">
        <div class="wiremeta"><strong>{r['topic']}</strong> {r['area']}</div>
        <h2><a href="#{r['id']}">{r['title']}</a></h2>
        <small>Watchdog · Published <time datetime="{r['published']}">{_d(r['published'])}</time> · Source checked <time datetime="{r['checked']}">{_d(r['checked'])}</time></small>
        <p>{r['record']}</p>
        <div class="wiretake"><b>Watchdog analysis</b> {r['analysis']}</div>
        <footer>Source · <time datetime="{r['date']}">{_d(r['date'])}</time> <a href="{r['url']}">{r['source']} ↗</a> {extra}</footer>
        </article>""")
    options = ''.join(f'<option>{t}</option>' for t in topics)
    body = f"""<div class="wire"><div class="eyebrow">Handicapper Watchdog / News desk</div>
    <h1>{title}</h1>
    <p>Follow the source, see what changed and check what it means for your bets.</p>
    <div class="wiretools"><label hidden>Coverage <select><option value="">All topics</option>{options}</select></label>
    <span role="status"></span><a href="feed.xml">RSS feed ↗</a></div>
    <div class="wiregrid"><div>{''.join(cards)}</div>
    <aside><h2>Reporting standards</h2><p>These briefs draw on public documents. Each source date belongs to the original record. Analysis reflects Watchdog’s judgment.</p>
    <p>TrustMyRecord operates Watchdog. We accept no paid coverage. We disclose relevant relationships and label allegations separately from findings.</p>
    <a href="../about.html#corrections">Corrections and replies →</a>
    <a href="../contact.html#complaint">Report a consumer issue →</a>
    <a href="../sportsbooks/comparison/">Compare sportsbook policies →</a></aside></div></div>
    <script>
    (() => {{
      const menu = document.querySelector('.wire select');
      const stories = [...document.querySelectorAll('.wire article')];
      function filter() {{
        stories.forEach(s => s.hidden = !!menu.value && s.dataset.topic !== menu.value);
        const count = stories.filter(s => !s.hidden).length;
        document.querySelector('.wire [role=status]').textContent = count === 1 ? '1 brief' : count + ' briefs';
      }}
      menu.parentElement.hidden = false;
      menu.onchange = () => {{
        if (location.hash) history.replaceState(null, '', location.pathname + location.search);
        filter();
      }};
      function reveal() {{
        menu.value = '';
        filter();
        const target = stories.find(s => '#' + s.id === location.hash);
        if (target) target.scrollIntoView();
      }}
      window.addEventListener('hashchange', reveal);
      reveal();
    }})();
    </script>"""
    import publisher
    newest = max(r['published'] for r in rows)
    ld = json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'CollectionPage', 'name': seo_title.split(' | ')[0], 'url': BASE, 'description': desc,
         'dateModified': newest, 'publisher': publisher.ref(),
         'isPartOf': {'@type': 'WebSite', 'name': 'Handicapper Watchdog', 'url': 'https://handicapperwatchdog.com/'}},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'News', 'item': BASE}]},
        {'@type': 'ItemList', 'name': title, 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'name': r['title'], 'url': BASE + '#' + r['id']}
            for i, r in enumerate(rows)]}]}, ensure_ascii=True).replace('<', '\\u003c')
    page = document(1, 'news/', seo_title, desc, BASE, body)
    page = page.replace('</head>', '<link rel="alternate" type="application/rss+xml" href="feed.xml">\n<script type="application/ld+json">' + ld + '</script>\n</head>')
    (folder / 'index.html').write_text(page, encoding='utf8')
    ET.ElementTree(channel).write(folder / 'feed.xml', encoding='utf-8', xml_declaration=True)
    home = Path(site) / 'index.html'
    if home.exists():
        html = home.read_text(encoding='utf8')
        lead = rows[0]
        line = f'<a href="news/">News &amp; alerts</a><a href="news/#{lead["id"]}">{escape(lead["title"])} →</a>'
        home.write_text(re.sub(r'(<div class="wirelead">).*?(</div>)', lambda m: m[1]+line+m[2], html), encoding='utf8')
