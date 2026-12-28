"""Review titles, peer matching and the links between reviews, guides, research and sport pages.

Everything is deterministic: the same content gives the same titles and the same links on every build. Nothing here states a fact
that is not already in content/reviews_v2, and nothing is linked unless this build wrote the page.
"""
import hashlib
import os
import re
from html import escape, unescape

import guide_facts

MIN_PEERS, MAX_PEERS, MIN_INBOUND = 4, 6, 3
TITLE_MAX = 62


def _h(*parts):
    return hashlib.md5('|'.join(parts).encode('utf-8')).hexdigest()


# ---------- titles ----------
# Only the repeated template is replaced. Titles written by hand stay as they are.
_TEMPLATE = re.compile(r'(?i)^(.+?) review 2026: (?:(?:pricing|price|record), (?:record|price), )?(?:is it )?worth it\?$')


def evidence(rev):
    """What a title may promise. Reader reports are customer and forum entries, never seller testimonials."""
    reports = [c for c in rev['customers'] if c['type'] in ('Customer report', 'Forum post', 'Forum allegation')]
    return {'reports': bool(reports), 'negative': any(c.get('tone') == 'Negative' for c in reports),
            'graded': rev['status']['label'] != 'Not verified',
            'tool': bool(re.search(r'(?i)does not sell|not a pick seller', rev['kind'])),
            'sells_picks': not re.search(r'(?i)does not sell|not a pick seller|free (?:betting media )?picks', rev['kind'])}


TITLE_PATTERNS = (  # (what the review must contain, title)
    ('negative+sells_picks', 'Is {n} Legit? Record, Pricing & Complaints (2026)'),
    ('reports+sells_picks', '{n} Review (2026): Record Check, Cost & Bettor Feedback'),
    ('negative+sells_picks', '{n} Picks Review: Pricing, Track Record & Red Flags'),
    ('graded+sells_picks', '{n} Review (2026): Graded Plays, Prices & Refund Terms'),
    ('sells_picks', '{n} Review 2026: Cost, Refund Terms & Track Record'),
    ('negative+tool', 'Is {n} Legit? Pricing, Refunds & Complaints (2026)'),
    ('reports+tool', '{n} Review (2026): Pricing, Refunds & User Feedback'),
    ('tool', '{n} Review (2026): Pricing, Refund Terms & Our Checks'),
)
TITLE_SHORT = ('{n} Review (2026): Prices & Record Check', '{n} Review (2026): Prices & Record', '{n} Review (2026)')


# Titles that ran past 61 characters and were cut in search results: same name first, same promise, fewer words.
TITLE_EXACT = {
    'platinum-vip-sports-picks': 'Platinum VIP Sports Picks Review 2026: Prices & Reports',
    'your-best-handicapper': 'Your Best Handicapper Review 2026: Prices & Buyer Reports',
    'wayne-allyn-root-winningedge': 'Is Wayne Allyn Root Legit? Record, Price & Complaints (2026)',
    'the-jewish-sharp': 'Is The Jewish Sharp Legit? Record, Price & Complaints (2026)',
    'the-cashman-wins': 'Is The Cashman Wins Legit? Record, Price & Complaints (2026)',
    'scott-rickenbach': 'Is Scott Rickenbach Legit? Record, Price & Complaints (2026)',
    'gianni-the-greek': 'Is Gianni the Greek Legit? Record, Price & Complaints (2026)',
    'winning-points': 'Winning Points Picks Review: Price, Track Record & Red Flags',
    'ralph-michaels': 'Ralph Michaels Picks Review: Price, Track Record & Red Flags',
    'kelso-sturgeon': 'Kelso Sturgeon Picks Review: Price, Track Record & Red Flags',
    'sean-higgs': 'Sean Higgs Review (2026): Record, Cost & Bettor Feedback',
    'jimmy-boyd': 'Jimmy Boyd Review (2026): Record, Cost & Bettor Feedback',
    'jack-jones': 'Jack Jones Review (2026): Record, Cost & Bettor Feedback',
    'tony-george': 'Tony George Review (2026): Graded Plays, Prices & Refunds',
    'robert-ferringo': 'Robert Ferringo Review 2026: Cost, Refunds & Track Record',
    'picks-office': 'Picks Office Review 2026: Price, Track Record & Refunds',
    'big-al': 'Big Al McMordie Review 2026: Cost, Refunds & Track Record',
}


def review_title(rev):
    """The name is the one the old title used, so nobody loses the words people already search for."""
    if rev['slug'] in TITLE_EXACT:
        return TITLE_EXACT[rev['slug']]
    m = _TEMPLATE.match(rev['title'])
    if not m:
        return rev['title']
    n, have = m.group(1), evidence(rev)
    fits = [t for need, t in TITLE_PATTERNS if all(have[k] for k in need.split('+'))
            and len(t.format(n=n)) <= TITLE_MAX and not ('Picks Review' in t and n.endswith('Picks'))]
    if fits:
        return fits[int(_h('title', rev['slug']), 16) % len(fits)].format(n=n)
    return next((t.format(n=n) for t in TITLE_SHORT if len(t.format(n=n)) <= TITLE_MAX), TITLE_SHORT[-1].format(n=n))


# ---------- peers ----------
_NETWORKS = {'wagertalk': r'wagertalk|statsalt', 'docs': r"doc'?s sports", 'pregame': r'pregame', 'sportscapping': r'sportscapping|cappers ?picks',
             'dubclub': r'dubclub', 'whop': r'\bwhop\b', 'winible': r'winible', 'vegasinsider': r'vegasinsider', 'pickdawgz': r'pickdawgz',
             'covers': r'\bcovers\b', 'offshoreinsiders': r'offshoreinsiders', 'vegaswinners': r'vegas ?winners'}
_TYPES = (('tools', r'does not sell|research (?:app|tool|subscription)|odds screen|bet tracking|betting tools'),
          ('model', r'\bai\b|model|software|simulation|betting data|projections'),
          ('market', r'marketplace|directory|storefront for|sports tipsters'),
          ('newsletter', r'newsletter|magazine'),
          ('media', r'media|\bfree\b'),
          ('chat', r'discord|telegram|whop|chat|social media|instagram|vip group|text message|ladder'),
          ('phone', r'phone|lock club|consult|celebrity|persona|television|\btv\b'),
          ('roster', r'roster|stable of|team of|experts'),
          ('solo', r'handicapper|bettor|analyst|under (?:his|one)'))
_SPORT = {'football': r'football|\bnfl\b', 'basketball': r'\bnba\b|basketball', 'props': r'\bprops?\b|\bdfs\b|fantasy', 'racing': r'horse racing'}


def _features(rev):
    kind = rev['kind'].lower()
    text = kind + ' ' + rev['dek'].lower()
    types = [k for k, p in _TYPES if re.search(p, kind)] or ['picks']
    return {'type': types[0], 'types': set(types), 'net': {k for k, p in _NETWORKS.items() if re.search(p, text)},
            'sport': {k for k, p in _SPORT.items() if re.search(p, kind)}, 'label': rev['status']['label']}


def _alike(a, b):
    return (3 * len(a['net'] & b['net']) + 3 * (a['type'] == b['type']) + len(a['types'] & b['types'])
            + 2 * len(a['sport'] & b['sport']) + (a['label'] == b['label']))


def match_peers(v2, slugs):
    """Every review gets 4 to 6 related reviews. The curated ones stay first; the rest are the closest match by seller network, kind
    of service, sport and Watchdog status. Every review also ends with at least 3 inbound related links."""
    slugs = sorted(set(slugs))
    feat = {s: _features(v2[s]) for s in v2}
    inbound = dict.fromkeys(slugs, 0)

    def add(s, t):
        v2[s]['related'].append(t)
        inbound[t] += 1

    for s in sorted(v2):
        cur = [x for x in dict.fromkeys(v2[s].get('related') or []) if x != s and x in inbound][:MAX_PEERS]
        v2[s]['related'] = []
        for t in cur:
            add(s, t)
    for s in sorted(v2):
        while len(v2[s]['related']) < MIN_PEERS:
            pool = [t for t in v2 if t != s and t not in v2[s]['related']]
            if not pool:
                break
            add(s, min(pool, key=lambda t: (-_alike(feat[s], feat[t]) + 0.5 * max(0, inbound[t] - MIN_INBOUND), _h(s, t))))
    for t in slugs:
        while inbound[t] < MIN_INBOUND:
            hosts = [s for s in v2 if s != t and t not in v2[s]['related'] and len(v2[s]['related']) < MAX_PEERS]
            if not hosts:
                break
            add(min(hosts, key=lambda s: (-(_alike(feat[s], feat[t]) if t in feat else 0), len(v2[s]['related']), _h(s, t))), t)
    return inbound


# ---------- review page: guides and research ----------
_policy = {}


def policy(rev):
    # How the service handles a losing package: the group it has in content/guarantee_terms.json.
    if not _policy:
        _policy.update({s: e['policy'] for s, e in guide_facts.load()[0].items()})
    return _policy.get(rev['slug'])


def page_heads(site):
    """{'learn/x.html': its h1} for every guide and research page this build wrote and lets into search."""
    out = {}
    for folder in ('learn', 'research'):
        d = os.path.join(site, folder)
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not name.endswith('.html') or name == 'index.html' or name.startswith('weekly-'):
                continue
            with open(os.path.join(d, name), encoding='utf-8') as f:
                html = f.read()
            m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
            if m and 'content="noindex' not in html[:8000]:
                out['%s/%s' % (folder, name)] = unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip()
    return out


def reading_for(rev, heads):
    """Two guides and one research page that answer the next question this review raises."""
    have, feat = evidence(rev), _features(rev)
    first = int(_h('b', rev['slug']), 16) % 2  # half the reviews keep the older guide, so both stay linked
    picks = ['learn/how-to-verify-a-handicapper-record.html' if first and have['sells_picks'] else 'learn/are-sports-handicappers-legit.html']
    if policy(rev) == 'free':
        picks.append('learn/free-sports-picks-vs-paid-picks.html')
    elif policy(rev) == 'credit' and int(_h('c', rev['slug']), 16) % 3:
        picks.append('learn/sports-handicapper-guarantees-explained.html')
    elif have['graded']:
        picks.append('learn/sample-size.html')
    elif feat['type'] in ('tools', 'model'):
        picks.append(('learn/closing-line-value.html', 'learn/units-and-roi.html')[int(_h('g', rev['slug']), 16) % 2])
    elif feat['type'] == 'market':
        picks.append('learn/verified-handicapper-records.html')
    elif have['negative']:
        picks.append(('learn/scam-handicapper-red-flags.html', 'learn/what-bettors-say-about-handicappers.html',
                      'learn/break-even-win-rate.html')[int(_h('g', rev['slug']), 16) % 3])
    else:
        picks.append(('learn/break-even-win-rate.html', 'learn/should-you-pay-for-sports-picks.html', 'learn/free-sports-picks-vs-paid-picks.html')[int(_h('g', rev['slug']), 16) % 3])
    picks.append(('research/do-hot-handicappers-stay-hot.html', 'research/roi-and-sample-size.html', 'research/state-of-records.html')[int(_h('r', rev['slug']), 16) % 3])
    return [(p, heads[p]) for p in picks if p in heads]


# ---------- guides, research and sport pages: links back into the reviews ----------
_MARK = '<!-- review-links -->'
_SPORT_WORDS = {'nfl': r'\bNFL\b', 'ncaaf': r'college football|\bNCAAF\b|\bCFB\b', 'nba': r'\bNBA\b', 'ncaab': r'college basketball|\bNCAAB\b|\bCBB\b',
                'mlb': r'\bMLB\b|baseball', 'nhl': r'\bNHL\b|hockey', 'champions-league': r'soccer|Champions League'}
_SPORT_NAMES = {'nfl': 'NFL', 'nba': 'NBA', 'mlb': 'MLB', 'nhl': 'NHL', 'ncaaf': 'College football', 'ncaab': 'College basketball', 'champions-league': 'Champions League'}
_BUYER_GUIDES = ('learn/free-sports-picks-vs-paid-picks.html', 'learn/sports-handicapper-guarantees-explained.html', 'learn/how-to-verify-a-handicapper-record.html')
_TOPICS = {  # page: (which reviews fit, one line saying why they are listed)
    'learn/scam-handicapper-red-flags.html': ('reports', 'These reviews have the most sourced buyer and forum reports, good and bad.'),
    'learn/what-bettors-say-about-handicappers.html': ('reports', 'These reviews have the most sourced buyer and forum reports, good and bad.'),
    'learn/consumer-disputes.html': ('reports', 'These reviews have the most sourced buyer and forum reports, good and bad.'),
    'learn/sports-handicapper-guarantees-explained.html': ('terms', 'Services whose guarantee pays credit, more picks or free time. Read the exact terms on each review.'),
    'learn/free-sports-picks-vs-paid-picks.html': ('free', 'Services that publish picks free to read.'),
    'learn/how-to-verify-a-handicapper-record.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'learn/closing-line-value.html': ('tools', 'Reviews of betting data, model and odds tools.'),
    'learn/units-and-roi.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'learn/sample-size.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'learn/verified-handicapper-records.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'research/roi-and-sample-size.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'research/state-of-records.html': ('graded', 'Services where we graded some of the plays they posted in public.'),
    'research/tools.html': ('tools', 'Reviews of betting data, model and odds tools.'),
}


def _reviews_for(page, v2):
    def rank(score):
        got = sorted(((score(r), _h(page, s), s) for s, r in v2.items()), key=lambda x: (-x[0], x[1]))
        return [s for n, _t, s in got if n > 0]
    folder, name = page.split('/')
    if folder == 'sports':
        rx = re.compile(_SPORT_WORDS.get(name[:-5], r'$^'))

        def score(r):
            own = '%s %s' % (r['kind'], r['dek'])
            return 6 * len(rx.findall(own)) + min(5, len(rx.findall(' '.join([*r['short_answer'], *r['strengths'], *r['record'], r['our_data']['text']]))))
        return rank(score), 'Pick services whose review covers %s.' % _SPORT_NAMES.get(name[:-5], 'this sport')
    want, why = _TOPICS.get(page, ('mixed', 'What named services charge, promise and can prove.'))
    if want == 'reports':
        return rank(lambda r: sum(c['type'] in ('Customer report', 'Forum post', 'Forum allegation') for c in r['customers']) // 3), why
    if want == 'tools':
        return rank(lambda r: 1 if _features(r)['type'] in ('tools', 'model') else 0), why
    if want == 'terms':
        return rank(lambda r: 1 if policy(r) == 'credit' else 0), why
    if want == 'free':
        return rank(lambda r: 1 if policy(r) == 'free' else 0), why
    if want == 'graded':
        return rank(lambda r: 1 if evidence(r)['graded'] else 0), why
    return rank(lambda r: 1 + evidence(r)['reports']), why


def link_back(site, v2):
    """Adds one short block of review and sport links to every guide, research and sport page. Safe to run twice."""
    n = 0
    guides = [(p, h) for p, h in page_heads(site).items() if p in _BUYER_GUIDES]
    sports = [s for s in _SPORT_NAMES if os.path.isfile(os.path.join(site, 'sports', s + '.html'))]
    live = {s: r for s, r in v2.items() if os.path.isfile(os.path.join(site, 'reviews', s + '.html'))}
    if not live:
        return 0
    for folder in ('learn', 'research', 'sports'):
        d = os.path.join(site, folder)
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            path = os.path.join(d, name)
            if not name.endswith('.html') or name.startswith('weekly-'):
                continue
            with open(path, encoding='utf-8', newline='') as f:
                html = f.read()
            page = folder + '/' + name
            html = re.sub(re.escape(_MARK) + r'.*?' + re.escape(_MARK), '', html, flags=re.S)
            if html.count('</main>') != 1:
                print('review links skipped, no single main:', page)
                continue
            slugs, why = _reviews_for(page, live)
            cards = ''.join('<a class="rel" href="../reviews/%s.html"><div><span>Review</span><b>%s</b><em>%s</em></div></a>' % (
                s, escape(live[s]['name']), escape(live[s]['status']['label'])) for s in slugs[:6 if folder == 'sports' or name == 'index.html' else 3])
            other = ' · '.join('<a href="../sports/%s.html">%s</a>' % (s, _SPORT_NAMES[s]) for s in sports if page != 'sports/%s.html' % s)
            buyer = '<p class="small">Buyer guides: %s</p>' % ' · '.join('<a href="../%s">%s</a>' % (p, escape(h)) for p, h in guides) if folder == 'research' and guides else ''
            block = ('%s<section class="wrap reviewlinks" aria-labelledby="reviewLinks"><h2 id="reviewLinks">Related pick service reviews</h2><p class="muted">%s</p>'
                     '<div class="relrow">%s</div><p class="small"><a href="../reviews/">All pick service reviews</a>%s</p>%s</section>%s') % (
                _MARK, escape(why), cards, ' · Graded records by sport: ' + other if other else '', buyer, _MARK)
            html = html.replace('</main>', block + '</main>', 1)
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(html)
            n += 1
    return n
