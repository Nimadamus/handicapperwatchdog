"""Internal link pass for the SEO preview (HWD_PREVIEW_SEO=1 only). Adds, before the last </main> of a built page:
  sports/<sport>.html     'Largest graded samples in <sport>' : top 25 indexable profiles by picks in that sport (sample sizes shown)
  research/*.html         'Accounts behind these numbers'     : the 12 largest indexable samples
  reviews/<slug>.html     'Tracked record'                    : only when the reviewed name matches a tracked account by name
Only profiles the quality gate marks indexable are linked, and no number is shown that is not in that account's public row.
"""
import os
import re

SPORT_MIN = 10


def _esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _slug(sport):
    return re.sub(r'[^a-z0-9]+', '-', sport.lower()).strip('-') or 'sport'


def _norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def _inject(path, html_block):
    with open(path, encoding='utf-8', newline='') as f:
        h = f.read()
    i = h.rfind('</main>')
    if i < 0 or 'class="edsec seolinks"' in h:
        return False
    nl = '\r\n' if '\r\n' in h[:2000] else '\n'
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(h[:i] + html_block + nl + h[i:])
    return True


def apply(site, index, plan, who):
    ok = [r for r in index if plan.get(r['id'], {}).get('index')]
    stats = {'sports': 0, 'research': 0, 'reviews': 0, 'review_matches': []}
    sports_dir = os.path.join(site, 'sports')
    if os.path.isdir(sports_dir):
        for name in sorted(os.listdir(sports_dir)):
            if not name.endswith('.html'):
                continue
            slug = name[:-5]
            rows = []
            for r in ok:
                for sp, raw in (r.get('bs') or {}).items():
                    if _slug(sp) == slug and isinstance(raw, list) and int(raw[0] or 0) >= SPORT_MIN:
                        rows.append((int(raw[0]), r, sp))
            if len(rows) < 3:
                continue
            rows.sort(key=lambda x: (-x[0], x[1]['id']))
            sport = rows[0][2]
            li = ''.join('<li><a href="../handicappers/%s.html">%s</a> <span class="muted">%s graded %s picks, %s overall</span></li>' % (
                r['id'], _esc(who(r)), f'{n:,}', _esc(sport), f"{r['picks']:,}") for n, r, _ in rows[:25])
            blk = ('<section class="wrap edsec seolinks"><h2>Largest graded samples in %s</h2><p>Accounts with the most graded %s picks, '
                   'by sample size and not by results.</p><ol>%s</ol></section>') % (_esc(sport), _esc(sport), li)
            stats['sports'] += _inject(os.path.join(sports_dir, name), blk)
    rdir = os.path.join(site, 'research')
    if os.path.isdir(rdir):
        top = sorted(ok, key=lambda r: (-r['picks'], r['id']))[:12]
        for name in sorted(os.listdir(rdir)):
            if name.endswith('.html') and name != 'index.html':
                li = ''.join('<li><a href="../handicappers/%s.html">%s</a> <span class="muted">%s graded picks</span></li>' % (
                    r['id'], _esc(who(r)), f"{r['picks']:,}") for r in top)
                blk = ('<section class="wrap edsec seolinks"><h2>Accounts behind these numbers</h2><p>The largest graded samples on the board. '
                       'Open any record to see its sport and month splits and its sample caveat.</p><ul>%s</ul></section>') % li
                stats['research'] += _inject(os.path.join(rdir, name), blk)
    vdir = os.path.join(site, 'reviews')
    byname = {}
    for r in ok:
        byname.setdefault(_norm(who(r)), []).append(r)
    if os.path.isdir(vdir):
        for name in sorted(os.listdir(vdir)):
            if not name.endswith('.html') or name == 'index.html':
                continue
            h = open(os.path.join(vdir, name), encoding='utf-8', errors='replace').read()
            m = re.search(r'<h1[^>]*>(.*?)\s+review', h)
            hit = byname.get(_norm(re.sub(r'<[^>]+>', '', m.group(1)))) if m else None
            if hit and len(hit) == 1:
                r = hit[0]
                blk = ('<section class="wrap edsec seolinks"><h2>Tracked record</h2><p>A public account named %s is tracked by Watchdog: '
                       '<a href="../handicappers/%s.html">%s, %s graded picks</a>. This is a separate public account and may not be the same business as the service reviewed here.</p></section>') % (
                    _esc(who(r)), r['id'], _esc(who(r)), f"{r['picks']:,}")
                if _inject(os.path.join(vdir, name), blk):
                    stats['reviews'] += 1
                    stats['review_matches'].append(name)
    print('seo_links', {k: v for k, v in stats.items()})
    return stats
