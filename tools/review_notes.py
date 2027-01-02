"""Dated evidence amendments. The original checks retain their own dates."""
from pathlib import Path
from html import escape
import json
from urllib.parse import urlsplit

def read(name):
    return json.loads(Path(__file__).with_name(name).read_text('utf8'))

NOTES=read('review_notes.json')


def update(rev):
    n=NOTES.get(rev['slug'])
    if not n:return ''
    rows=[]
    for link in n['links']:
        u=urlsplit(link)
        if u.scheme!='https' or not u.hostname:raise ValueError(link)
        rows.append('<a href="'+escape(link)+'" rel="nofollow noopener">'+escape(u.hostname.removeprefix('www.')+u.path.rstrip('/'))+'</a>')
    sample=n.get('sample')
    excerpt=''
    if sample:
        excerpt=('<p>Watchdog public sample, {start} through {end} · {w} wins, {l} losses, {push} pushes, {net} units at one unit each. '
                 'This limited sample cannot verify a paid history.</p>').format(**{k:escape(str(v)) for k,v in sample.items()})
    return ('<section class="panel edcard prose" id="offer-check" style="overflow-wrap:anywhere"><p class="muted small">January '+('2' if rev['slug'] in ('the-jewish-sharp','pickswise','dimers','linemate','sportsline','bender-wins','oddsjam','dr-bob-sports') else '1')+', 2027 · Offer review</p>'
            '<h2>'+escape(n['headline'])+'</h2><p>'+escape(n['cost'])+'</p><p>'+escape(n['terms'])+'</p>'+excerpt+
            '<details><summary>'+escape(n['question'])+'</summary><p>'+escape(n['answer'])+'</p></details><p>'+escape(n['verdict'])+'</p>'
            '<p class="muted small">Earlier listings below retain their original dates. We did not buy access. Sources and access limits are described above.</p>'
            '<p class="small">'+' · '.join(rows)+' · <a href="../contact.html">Request a correction</a></p></section>')
