"""Worked cases embedded in existing educational pages."""
from html import escape as e
import json
from pathlib import Path


def extend(articles):
    lessons = json.loads((Path(__file__).parent / 'content/field-guides.json').read_text(encoding='utf8'))
    existing = {a['slug']: a for a in articles}
    links = []
    for lesson in lessons:
        slug = lesson['slug']
        chapters = lesson.get('chapters')
        if chapters:
            if slug in existing:
                raise ValueError('Duplicate guide ' + slug)
            article = dict(slug=slug, eyebrow='Consumer guide', h1=lesson['title'],
                           title=lesson['title'] + ' | Handicapper Watchdog',
                           description=lesson['opening'], dek=lesson['label'], answer=lesson['opening'],
                           sections=[dict(h=h, html=f'<p>{e(p)}</p><p>{e(q)}</p>') for h,p,q in chapters])
            articles.append(article)
            existing[slug] = article
        else:
            article = existing[slug]
        article['updated'] = '2026-12-13'
        article['case'] = render(lesson)
        href = slug + '.html' + ('' if chapters else '#practice')
        links.append(f'<a href="{href}">{e(lesson["label"])} <span aria-hidden="true">→</span></a>')
    return ('<section class="fieldmenu" aria-labelledby="tasks"><h2 id="tasks">What do you need to check?</h2>'
            '<div>' + ''.join(links) + '</div></section>')


def render(row):
    refs = ''.join(f'<a href="{e(url)}">{e(label)} ↗</a>' for label, url in row['links'])
    heading = 'Work through an example' if row.get('chapters') else e(row['title'])
    opening = '' if row.get('chapters') else '<p>' + e(row['opening']) + '</p>'
    return f"""<section id="practice" class="panel edcard essay fieldcase">
    <div class="eyebrow">Practice case · Illustrative numbers</div>
    <h2>{heading}</h2><div class="prose">{opening}
    <p>{e(row['example'])}</p><p>{e(row['action'])}</p>
    <details class="faq"><summary>{e(row['question'])}</summary><p>{e(row['answer'])}</p></details>
    <div class="fieldrefs"><strong>Sources and next steps · Checked 13 Dec 2026</strong>{refs}</div>
    <a href="../about.html#corrections">Request a correction</a></div></section>"""
