"""Live numbers for the review and comparison pages, kept out of their HTML.

The pages used to carry the pending pick total, the top three records and three tracked profile cards, so all of them changed
on every half hourly build. Those numbers now live in data/review_live.json and review-live.js places them in boxes that
already have the right height. The HTML holds one sentence per box that is true on any day, with or without the script.
"""
import json
import os
import re

SCRIPT = '<script src="../review-live.js?v=1227a" defer></script>'
BADGE = ('<p class="pendline"><a class="pendbadge" data-live="badge" data-offer="review_pending_badge" href="../pricing.html?src=review_badge"><b>Tracked picks before game time</b>'
         '<span>Unlock with Pro</span></a> <span class="muted small">across every tracked handicapper, not a pick from this service.</span></p>')
TOP = ('<div class="pcLead" data-live="top"><p class="plate-k">Top established records now: units and ROI</p><div class="pcWait"><p>The free leaderboard ranks '
       'every established record by units and ROI, and it updates as games are graded.</p><a href="../cappers.html">Open the free leaderboard</a></div></div>')
_CARD = '<a href="../%s"><span>%s</span><b>%s</b><dl><div><dt>Shows</dt><dd>%s</dd></div></dl></a>'
_CARDS = ''.join(_CARD % c for c in (
    ('cappers.html', 'Free rankings', 'Every tracked account', 'Units and ROI'),
    ('how-we-grade.html', 'Method', 'How a record is graded', 'Rules and sources'),
    ('research/', 'Research', 'What the records show', 'Our own studies')))


def cards(seed):
    """Three boxes. `seed` never changes for a review, so each review keeps its own slice of the tracked accounts."""
    return '<div class="tcards" data-live="cards" data-seed="%d">%s</div>' % (seed, _CARDS)


def _url(c):
    return 'handicappers/' + (c['u'] + '/' if c.get('u') else c['id'] + '.html')


def snapshot(cappers, who, counts, at):
    ok = [c for c in cappers or [] if c.get('profile') and c.get('units') is not None and c.get('roi') is not None]
    top = sorted((c for c in ok if c.get('tier') == 'established' and (c.get('picks') or 0) >= 100), key=lambda c: (-c['units'], c['id']))[:3]
    pool = sorted((c for c in ok if (c.get('picks') or 0) >= 250 and not c.get('basic')), key=lambda c: (-c['picks'], c['id']))[:90]
    n, t = sum(v[0] for v in counts.values()), sum(v[1] for v in counts.values())
    sign = lambda v: '{:+,.1f}'.format(v) if round(v, 1) else '0.0'
    return {'badge': {'n': n, 't': t, 'at': at} if n > 0 and at else None,
            'top': [[who(c), _url(c), '-'.join(str(c.get(k) or 0) for k in 'wlp'), sign(c['units']), sign(c['roi'])] for c in top],
            'pool': [[who(c), _url(c), '{:,}'.format(c['picks']), sign(c['units']), sign(c['roi'])] for c in pool]}


def write(site, cappers, who, counts, at):
    """Runs after the sitemap is written. Returns the number of pages that carry the badge line."""
    with open(os.path.join(site, 'data', 'review_live.json'), 'w', encoding='utf-8') as f:
        json.dump(snapshot(cappers, who, counts or {}, at), f, separators=(',', ':'))
    folder, done = os.path.join(site, 'reviews'), 0
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        path = os.path.join(folder, name)
        if not name.endswith('.html'):
            continue
        with open(path, encoding='utf-8', newline='') as f:
            html = f.read()
        if 'http-equiv="refresh"' in html or 'pendbadge' in html:
            continue
        html, k = re.subn(r'(</h1>(?:\s*<p[^>]*>.*?</p>)?)', lambda m: m.group(1) + BADGE, html, count=1, flags=re.S)
        if k:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(html.replace('</head>', SCRIPT + '\n</head>', 1))
            done += 1
    return done
