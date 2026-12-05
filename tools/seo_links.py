"""Internal link pass for the SEO preview (HWD_PREVIEW_SEO=1 only). Adds, before the last </main> of a built page:
  sports/<sport>.html     'Largest graded samples in <sport>' : top 25 indexable profiles by picks in that sport (sample sizes shown)
  research/*.html         'Accounts behind these numbers'     : the 12 largest indexable samples
  reviews/<slug>.html     'Tracked record'                    : only when the reviewed name matches a tracked account by name
Only profiles the quality gate marks indexable are linked, and no number is shown that is not in that account's public row.
"""
import html
import os
import re

SPORT_MIN = 10


def _esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _slug(sport):
    return re.sub(r'[^a-z0-9]+', '-', sport.lower()).strip('-') or 'sport'


def _norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


_STOP = {'sports', 'picks', 'pick', 'pix', 'vip', 'the', 'sport', 'betting', 'handicapper', 'review', 'expert', 'experts', 'capper', 'wins', 'win', 'plays', 'service'}


def match_key(name):
    """Normalised identity of a review name or a tracked account name/handle: unescape, drop @ and u/,
    drop generic words, then drop one generic suffix glued to a handle (MachinesPicks, DubClub_win).
    Two names match only when these keys are equal, and only when exactly one account has the key."""
    import html
    s = html.unescape(str(name or '')).lower().replace("'", '')
    s = re.sub(r'^(u/|@)', '', s.strip())
    k = ''.join(t for t in re.findall(r'[a-z0-9]+', s) if t not in _STOP)
    for suf in ('picks', 'pix', 'sports', 'wins', 'win', 'vip'):
        if k.endswith(suf) and len(k) - len(suf) >= 5:
            k = k[:-len(suf)]
            break
    return k


def _num(v, d=1):
    try:
        return ('%.' + str(d) + 'f') % float(v)
    except (TypeError, ValueError):
        return ''


def _units(v):
    try:
        return '%+.2f' % float(v)
    except (TypeError, ValueError):
        return ''


def _win(site, cid, key):
    import json
    try:
        with open(os.path.join(site, 'data', 'p', cid + '.json'), encoding='utf-8') as f:
            return (json.load(f).get('windows') or {}).get(key) or {}
    except (OSError, ValueError):
        return {}


def _win_cell(w):
    n = w.get('picks') if w else None
    if not n:
        return 'none'
    return '%s picks, %s units' % (f'{int(n):,}', _units(w.get('net')))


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


def _footers(site):
    """One 'Rankings and research' row before </footer> on every built page: sport ranking pages and the research pages that exist."""
    sp = os.path.join(site, 'sports')
    rs = os.path.join(site, 'research')
    names = {'nfl': 'NFL', 'nba': 'NBA', 'mlb': 'MLB', 'nhl': 'NHL', 'ncaaf': 'NCAAF', 'ncaab': 'NCAAB'}
    links = []
    if os.path.isdir(sp):
        for n in sorted(os.listdir(sp)):
            if n.endswith('.html') and n != 'index.html':
                links.append('<a href="/sports/%s">%s rankings</a>' % (n, names.get(n[:-5], n[:-5].upper())))
    if os.path.isdir(rs):
        for n in sorted(os.listdir(rs)):
            if n.endswith('.html') and n != 'index.html' and not n.startswith('weekly-'):
                links.append('<a href="/research/%s">%s</a>' % (n, n[:-5].replace('-', ' ').capitalize()))
    if not links:
        return 0
    row = '<p class="seofoot small">Rankings and research: ' + ' &middot; '.join(links) + '</p>'
    done = 0
    for root, _d, files in os.walk(site):
        for fn in files:
            if not fn.endswith('.html'):
                continue
            path = os.path.join(root, fn)
            with open(path, encoding='utf-8', newline='') as f:
                h = f.read()
            i = h.rfind('</footer>')
            if i < 0 or 'class="seofoot' in h:
                continue
            nl = '\r\n' if '\r\n' in h[:2000] else '\n'
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(h[:i] + row + nl + h[i:])
            done += 1
    return done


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
                        rows.append((int(raw[0]), r, sp, raw))
            if len(rows) < 3:
                continue
            rows.sort(key=lambda x: (-x[0], x[1]['id']))
            sport = rows[0][2]
            top = rows[:25]
            top.sort(key=lambda x: (-float(x[3][1] or 0), x[1]['id']))
            body, div = [], False
            for n, r, sp, raw in top:
                if float(raw[1] or 0) < 0 and not div and body:
                    body.append('<tr class="divider"><td colspan="7"><strong>Down money below this line.</strong> The accounts under it are behind on units in %s.</td></tr>' % _esc(sport))
                    div = True
                w = _win(site, r['id'], 'r90')
                r30 = r.get('r30') or {}
                body.append('<tr><td class="l"><a href="../handicappers/%s.html">%s</a></td><td>%s</td><td>%s</td><td>%s%%</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                    r['id'], _esc(who(r)), f'{n:,}', _esc(raw[4]) if len(raw) > 4 else '', _num(raw[3], 1), _units(raw[1]),
                    _win_cell(r30), _win_cell(w)))
            up = sum(1 for x in top if float(x[3][1] or 0) >= 0)
            blk = ('<section class="wrap edsec seolinks"><h2>The %d largest graded %s samples</h2><p>These are the %d accounts with the most graded %s picks, '
                   'ordered here by %s units. %d of them are up money in this sport and %d are down. Sample sizes come first because a short record proves little. '
                   'The last 30 and 90 day columns cover every sport the account posts, not only %s, so read them as current activity, not as a %s form guide.</p>'
                   '<div class="tw"><table class="mini"><thead><tr><th class="l">Account</th><th>%s picks</th><th>Record</th><th>Win %%</th><th>Units</th>'
                   '<th>Last 30 days, all sports</th><th>Last 90 days, all sports</th></tr></thead><tbody>%s</tbody></table></div></section>') % (
                len(top), _esc(sport), len(top), _esc(sport), _esc(sport), up, len(top) - up, _esc(sport), _esc(sport), _esc(sport), ''.join(body))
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
    for r in index:
        if not os.path.exists(os.path.join(site, 'handicappers', r['id'] + '.html')):
            continue
        k = match_key(who(r))
        if len(k) >= 5:
            byname.setdefault(k, []).append(r)
    stats['profile_links'] = 0
    stats['all_matches'] = []
    if os.path.isdir(vdir):
        for name in sorted(os.listdir(vdir)):
            if not name.endswith('.html') or name in ('index.html', 'how-we-rate.html'):
                continue
            h = open(os.path.join(vdir, name), encoding='utf-8', errors='replace').read()
            m = re.search(r'<h1[^>]*>(.*?)\s+review', h)
            hit = byname.get(match_key(re.sub(r'<[^>]+>', '', m.group(1)))) if m else None
            if hit and len(hit) == 1:
                r = hit[0]
                rn = re.sub(r'<[^>]+>', '', m.group(1))
                blk = ('<section class="wrap edsec seolinks"><h2>Tracked record</h2><p>A public account named %s is tracked by Watchdog: '
                       '<a href="../handicappers/%s.html">%s, %s graded picks</a>. This is a separate public account and may not be the same business as the service reviewed here.</p></section>') % (
                    _esc(who(r)), r['id'], _esc(who(r)), f"{r['picks']:,}")
                if _inject(os.path.join(vdir, name), blk):
                    stats['reviews'] += 1
                    stats['review_matches'].append('%s -> %s (%s graded picks, indexable=%s)' % (name, r['id'], r['picks'], bool(plan.get(r['id'], {}).get('index'))))
                pp = os.path.join(site, 'handicappers', r['id'] + '.html')
                if os.path.exists(pp):
                    pb = ('<section class="wrap edsec seolinks"><h2>Related review</h2><p>We also publish a '
                          '<a href="../reviews/%s">review of %s</a>, covering prices, refunds and how its record is verified. '
                          'The review is about the service; this page is about the tracked account, which may not be the same business.</p></section>') % (name, _esc(html.unescape(rn)))
                    if _inject(pp, pb):
                        stats['profile_links'] += 1
    stats['footers'] = _footers(site)
    print('seo_links', {k: v for k, v in stats.items()})
    return stats
