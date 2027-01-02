"""Review page format v2: renders content/reviews_v2/<slug>.json into reviews/<slug>.html.

Called from build.py (_write_editorial). Board numbers in the copy come only from the public board rows.
"""
import json, math, re, statistics, zlib
from collections import Counter
from html import escape
from urllib.parse import urlsplit

import comparisons
import pro_card
import publisher
import review_links
from tools import review_live


def E(s):
    return escape(str(s), quote=True)


TAG = {'Review summary': 'none', 'Our summary': 'none', 'Price source': 'cust', 'Seller curated': 'seller', 'Seller claim': 'seller', 'Customer report': 'cust', 'Forum allegation': 'alleg',
       'Forum post': 'cust', 'Not found': 'none', 'Verified': 'ver'}


def board_stats(cappers):
    c = [x for x in cappers if (x.get('picks') or 0) >= 100 and x.get('win_pct') is not None]
    return {'established': str(len(c)), 'over60': str(sum(x['win_pct'] >= 60 for x in c)),
            'median_win': '%.1f' % statistics.median(x['win_pct'] for x in c)}


def fill(s, st):
    return re.sub(r'\{\{(\w+)\}\}', lambda m: st[m.group(1)], s)


def paras(items):
    return ''.join('<p>%s</p>' % E(x) for x in items)


def record_table(t):
    """Optional graded play log under the record section (first used on kingcap-sports, 22 Nov 2026)."""
    if not t:
        return ''
    head = ''.join('<th class="l">%s</th>' % E(h) for h in t['head'])
    body = ''.join('<tr>%s</tr>' % ''.join('<td data-k="%s">%s</td>' % (E(h), E(v)) for h, v in zip(t['head'], r)) for r in t['rows'])
    return ('<details class="rtab"><summary>%s (%d plays)</summary><div class="tw"><table class="ptab"><thead><tr>%s</tr></thead>'
            '<tbody>%s</tbody></table></div></details>') % (E(t['caption']), len(t['rows']), head, body)


def tag(kind):
    k = kind.lower()
    if k.startswith(('confirmed', 'win confirmed', 'reported by', 'verified')):
        cls = 'ver'
    elif k.startswith(('contradicted', 'did not match')):
        cls = 'alleg'
    else:
        cls = TAG.get(kind.split(',')[0].split(';')[0], 'seller')
    return '<span class="evt %s">%s</span>' % (cls, E(kind))


# Free weekly email sign up (owner OK 19 Nov 2026): new review pages and graded results. Double opt in by email; never pending picks.
ALERTS = ('<section class="panel edcard" id="alerts"><h2>Get new reviews by email</h2><p class="lede tight">One free email every Monday with the review pages '
          'we published that week. Follow any tracked account from its profile to add its graded results. No picks before a game. Stop any time.</p>'
          '<form class="row hwdsu" data-reviews="1"><input type="email" required placeholder="you@example.com" autocomplete="email" aria-label="Email">'
          '<input name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true">'
          '<button class="btn" type="submit">Email me</button></form><p class="muted small hwdsum" style="margin:8px 0 0"></p></section>'
          '<script>(function(){var f=document.querySelector(".hwdsu");if(!f)return;var A=location.hostname.replace(/^www[.]/,"")==="handicapperwatchdog.com"?"https://api.handicapperwatchdog.com":"";'
          'var m=document.querySelector(".hwdsum"),q=f.querySelector("input[type=email]");'
          # pro.js carries the mistyped address check; it loads only when a reader starts on the form
          'q.addEventListener("focus",function(){if(window.HWD)return;var s=document.createElement("script");s.src="../pro.js";document.body.appendChild(s);},{once:true});'
          'f.addEventListener("submit",function(e){e.preventDefault();if(window.HWD&&HWD.checkEmail&&!HWD.checkEmail(q,m))return;var b=f.querySelector("button");b.disabled=true;'
          'fetch(A+"/api/signup",{method:"POST",credentials:"include",headers:{"content-type":"application/json"},body:JSON.stringify({email:q.value,reviews:true,website:f.website.value})})'
          '.then(function(r){return r.json();}).then(function(d){m.textContent=d.message||d.error||"Something went wrong. Try again.";b.disabled=!!d.ok;if(d.ok&&window.gtag)gtag("event","alerts_signup");})'
          '.catch(function(){b.disabled=false;m.textContent="Could not send. Try again.";});});})();</script>')


# ---------------------------------------------------------------- review page design, Dec 2026
MIN_RECORD = 10         # below this the review text makes no performance claim, so the dashboard shows only how many plays were sampled
MIN_PLAYS = 20          # below this a win rate or return is noise, so the page says "Too few plays" instead of a number
BREAK_EVEN = 110 / 210  # at -110

_I = {
    'bars': '<path d="M4 20V13M10 20V9M16 20V5M22 20V2" stroke-width="3.2"/>',
    'cup': '<path d="M7 3h10v6a5 5 0 0 1-10 0zM7 5H3.5c0 3.5 1.2 5 3.8 5M17 5h3.5c0 3.5-1.2 5-3.8 5M12 14v4M8 21h8M9.5 18h5v3h-5z"/>',
    'target': '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/>',
    'coins': '<ellipse cx="9" cy="6" rx="6" ry="2.6"/><path d="M3 6v5c0 1.4 2.7 2.6 6 2.6M3 11v5c0 1.4 2.7 2.6 6 2.6M15 6v3"/><ellipse cx="15.5" cy="12" rx="5.5" ry="2.4"/><path d="M10 12v6c0 1.3 2.5 2.4 5.5 2.4S21 19.300 21 18v-6M10 15c0 1.300 2.500 2.400 5.500 2.400S21 16.300 21 15"/>',
    'list': '<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 8h.01M11 8h5M8 12h.01M11 12h5M8 16h.01M11 16h5"/>',
    'check': '<circle cx="12" cy="12" r="9.500"/><path d="m7.800 12.300 2.900 2.900 5.600-6"/>',
    'layers': '<path d="m12 3 9 4.700-9 4.700-9-4.700zM3 12l9 4.700 9-4.700M3 16.300 12 21l9-4.700"/>',
    'people': '<circle cx="9" cy="8" r="3.500"/><path d="M2.500 20c.4-4 2.900-6 6.500-6s6.100 2 6.500 6M15.500 4.900a3.500 3.500 0 0 1 0 6.200M17.500 14.400c2.400.700 3.800 2.600 4 5.600"/>',
    'alert': '<path d="M12 3 22 20.500H2zM12 9.500v5M12 17.500v.01"/>',
    'doc': '<path d="M6 2.500h8l4.500 4.500v14.500H6zM14 2.500V7h4.500M9 12h6M9 16h6"/>',
    'quote': '<path d="M4 5h16v11h-9l-4.500 4v-4H4zM8 9h8M8 12h5"/>',
    'tag': '<path d="M3 3h8.500L21 12.500 12.500 21 3 11.500zM7.500 7.500h.01"/>',
    'shield': '<path d="M12 2.500 20 5.500v6c0 5-3.300 8.300-8 10-4.700-1.700-8-5-8-10v-6z"/>',
    'arrow': '<path d="M4 12h15M13 6l6 6-6 6"/>',
    'plus': '<path d="m5 12.500 4.500 4.500L19 7"/>',
    'minus': '<path d="M12 5v9M12 18.500v.01"/>',
}


def icon(name, cls=''):
    return ('<svg class="ic %s" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">%s</svg>') % (cls, _I[name])


def initials(name):
    name = re.sub(r'\s*\([^)]*\)', '', name) or name
    words = [w for w in re.sub(r"[^A-Za-z0-9 ]+", ' ', name.replace("'", '')).split() if w.lower() not in ('the', 'and', 'of')]
    if len(words) == 1:
        caps = re.findall(r'[A-Z0-9]', words[0])
        return (''.join(caps[:3]) if len(caps) > 1 else words[0][:2]).upper()
    return ''.join(w[0] for w in words[:3]).upper()


def logo(slug, name, logos, small=False):
    """The seller's own logo when we hold one, else plain initials. Never an invented mark."""
    m = (logos or {}).get(slug)
    if m:
        size = ' width="%d" height="%d"' % (m['w'], m['h']) if m.get('w') else ''
        return '<span class="rlogo %s%s"><img src="../logos/%s" alt="%s logo"%s%s></span>' % (
            m['bg'], '' if not m.get('w') or m['w'] <= 2.2 * m['h'] else ' wide xw' if m['w'] > 4.5 * m['h'] else ' wide', E(m['file']), E(name), size, ' loading="lazy"' if small else '')
    ini = initials(name)
    return '<span class="rlogo ini n%d" aria-hidden="true"><b>%s</b></span>' % (len(ini), E(ini))


def num(v, places=2):
    return '%+.*f' % (places, v) if round(v, places) else '%.*f' % (places, 0)


def wlp(w, l, p):
    return '%d-%d%s' % (w, l, '-%d' % p if p else '')


def pnl(v):
    return 'up' if v > 0 else 'dn' if v < 0 else 'ev'


def stated(text, name, w, l, p, v):
    """The table rounds each play to a cent, so its sum can sit a cent or two off the total the review states.
    Show the stated total when it is the same record and within three cents; otherwise keep the sum."""
    m = re.search(r'%s%d won, %d lost%s, ([+-]\d+\.\d\d) units' % (re.escape(name + ' ') if name else '', w, l, ', %d push(?:es)?' % p if p else ''), text)
    return float(m.group(1)) if m and abs(float(m.group(1)) - v) < .031 else round(v, 2)


def performance(rev):
    """Numbers for the dashboard. Only two things can feed it: a rebuilt ledger stored with the review, or the plays in
    the review's own graded table. Anything else returns None and the page shows no performance number at all."""
    led = rev.get('ledger')
    if led:
        n = led['w'] + led['l'] + led['p']
        return {'basis': 'reconstructed', 'w': led['w'], 'l': led['l'], 'p': led['p'], 'n': n, 'units': led['units'],
                'roi': '%s%%' % num(100 * led['units'] / led['risked'], 1), 'risked': led['risked'], 'basisnote': led['staking'], 'span': '%s to %s' % (led['since'], led['through']), 'groups': led['seasons'], 'glabel': 'Season',
                'groups2': led.get('sports'), 'curve': led['curve'], 'plays': None, 'be': BREAK_EVEN, 'benote': 'needed at -110 odds'}
    t = rev.get('record_table')
    if not t:
        return None
    h = {k: i for i, k in enumerate(t['head'])}
    rows = [r for r in t['rows'] if 'Counted' not in h or r[h['Counted']].startswith('Yes')]
    when = h.get('Posted', h.get('Date'))
    res = {'won': 'W', 'lost': 'L', 'push': 'P'}
    plays, by, imp = [], {}, []
    for r in rows:
        k, u = res[r[h['Result']].lower()], float(r[h['Units']])
        plays.append((k, u, r[when], r[h['Play']]))
        if 'League' in h:
            g = by.setdefault(r[h['League']], [0, 0, 0, 0.0])
            g['WLP'.index(k)] += 1
            g[3] += u
        o = re.fullmatch(r'([+-])(\d{3,})', r[h['Odds']].strip())
        if o:
            a = float(o.group(2))
            imp.append(a / (a + 100) if o.group(1) == '-' else 100 / (a + 100))
    if len(plays) < MIN_RECORD:
        return None
    c = [sum(x[0] == k for x in plays) for k in 'WLP']
    tot, curve = 0.0, []
    for x in plays:
        tot += x[1]
        curve.append(['%s: %s' % (x[2], x[3]), round(tot, 2)])
    tot = curve[-1][1] = stated(rev['our_data']['text'], '', *c, tot)
    told = ' '.join(rev['record'])
    for k, g in by.items():
        g[3] = stated(told, k, *g)
    roi = 100 * tot / len(plays)
    m = re.search(r'a return of ([+-]\d+\.\d)%', told)
    roi = float(m.group(1)) if m and abs(float(m.group(1)) - roi) < .15 else roi
    full = len(imp) >= .9 * len(plays)
    blind = sum(r[h['Odds']].startswith('not shown') for r in rows)
    note = 'One unit is risked on every play, %s.' % (
        'at the odds shown with it' if not blind else 'graded at -110 because no odds were shown' if blind == len(plays)
        else 'at the odds shown with it. %d of the %d plays showed no odds and %s graded at -110' % (blind, len(plays), 'was' if blind == 1 else 'were'))
    if len(plays) >= MIN_PLAYS:
        note += ' ROI is the units won or lost divided by the %d units risked%s.' % (len(plays), ', pushes included' if c[2] else '')
    return {'basis': 'tracked', 'w': c[0], 'l': c[1], 'p': c[2], 'n': len(plays), 'units': round(tot, 2),
            'roi': '%s%%' % num(roi, 1) if len(plays) >= MIN_PLAYS else None, 'risked': len(plays), 'basisnote': note,
            'span': '%s to %s' % (re.sub(r' \d\d:\d\d [AP]M', '', plays[0][2]), re.sub(r' \d\d:\d\d [AP]M', '', plays[-1][2])),
            'groups': sorted(([k] + v for k, v in by.items()), key=lambda g: -(g[1] + g[2] + g[3])), 'glabel': 'League', 'groups2': None,
            'curve': curve, 'plays': plays, 'be': sum(imp) / len(imp) if full else BREAK_EVEN,
            'benote': 'needed at the odds posted' if full else 'needed at -110 odds'}


def sampled(rev):
    return len((rev.get('record_table') or {'rows': ()})['rows'])


def wilson(w, n, z=1.96):
    p = w / n
    d, m, s = 1 + z * z / n, p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** .5
    return (m - s) / d, (m + s) / d


TONES = (('up', 'Positive'), ('mx', 'Mixed'), ('ev', 'Neutral'), ('dn', 'Negative'))
INDEPENDENT = (('Customer report', 'Customer reports'), ('Forum post', 'Forum posts'), ('Forum allegation', 'Forum allegations, unproven'))


def reports(rev):
    """Entries written by someone other than the seller or us. Testimonials the seller picked and our own notes do not count."""
    return [c for c in rev['customers'] if c['type'] in dict(INDEPENDENT)]


def ribbon(pf):
    what, how = (('Independently reconstructed', 'from results the seller publishes') if pf['basis'] == 'reconstructed'
                 else ('Watchdog tracked sample', 'of plays posted before the start'))
    return '<span><b>%s</b> %s</span><em>%s</em>' % (what, how, E(pf['span']))


def stat_strip(rev, pf):
    def cell(big, label, cls=''):
        return '<li class="%s"><b>%s</b><span>%s</span></li>' % (cls, E(str(big)), E(label))
    if pf:
        few = pf['n'] < MIN_PLAYS
        cells = (cell(wlp(pf['w'], pf['l'], pf['p']), 'Won, lost, push' if pf['p'] else 'Won, lost')
                 + (cell('Too few', 'plays for a win rate', 'na') if few else cell('%.1f%%' % (100 * pf['w'] / (pf['w'] + pf['l'])), 'Win rate'))
                 + cell(num(pf['units']), 'Units', pnl(pf['units']))
                 + (cell(pf['roi'], 'ROI', pnl(pf['units'])) if pf['roi'] else cell('Too few', 'plays for an ROI', 'na'))
                 + cell('{:,}'.format(pf['n']), 'Plays rebuilt' if pf['basis'] == 'reconstructed' else 'Graded plays'))
        rib = ribbon(pf)
    else:
        said = len(reports(rev))
        cells = (cell(len(source_pages(rev)), 'Source pages') + cell(len(rev['claims']), 'Seller claims examined')
                 + (cell(said, 'Customer and forum reports') if said else cell('None', 'Customer reports found', 'na'))
                 + cell(len(rev['pricing']), 'Offers listed')
                 + (cell(sampled(rev), 'Plays sampled, too few to rate') if sampled(rev) else cell('None yet', 'Graded plays', 'na')))
        rib = '<span><b>The evidence behind this review</b> No win rate or ROI is shown because %s.</span>' % (
            'the sample is too small' if sampled(rev) else 'no graded play log is matched')
    return '<section class="strip %s" aria-label="Key numbers"><p class="rib">%s</p><ul>%s</ul></section>' % (pf['basis'] if pf else 'nolog', rib, cells)


def scoreboard(pf):
    """The four headline numbers, each with the one fact needed to read it, then how they were worked out."""
    few = pf['n'] < MIN_PLAYS

    def cell(big, label, sub, cls=''):
        return '<li class="%s"><span class="kl">%s</span><b>%s</b><span class="ks">%s</span></li>' % (cls, E(label), E(big), E(sub))
    none = 'Shown from %d plays' % MIN_PLAYS
    cells = (cell(wlp(pf['w'], pf['l'], pf['p']), 'Record: won, lost, push' if pf['p'] else 'Record: won, lost', '{:,} plays'.format(pf['n']))
             + (cell('Too few plays', 'Win rate', none, 'na') if few
                else cell('%.1f%%' % (100 * pf['w'] / (pf['w'] + pf['l'])), 'Win rate', '%.1f%% %s' % (100 * pf['be'], pf['benote'])))
             + cell(num(pf['units']), 'Units won or lost', 'Before any subscription fee', pnl(pf['units']))
             + (cell(pf['roi'], 'ROI', 'On {:,.0f} units risked'.format(pf['risked']), pnl(pf['units'])) if pf['roi'] else cell('Too few plays', 'ROI', none, 'na')))
    return '<div class="board %s"><p class="rib">%s</p><ul>%s</ul><p class="basis"><b>How this is worked out</b> %s</p></div>' % (
        pf['basis'], ribbon(pf), cells, E(pf['basisnote']))


def host(url):
    u = re.sub(r'^https?://web\.archive\.org/web/[^/]+/', '', url)
    h = re.sub(r'^(www|old|m)\.', '', urlsplit(u if '://' in u else 'https://' + u).hostname or '')
    if h.endswith('photon-reddit.com'):
        return 'Reddit archive'
    return '.'.join(h.split('.')[-2:]) if len(h) > 22 and h.count('.') > 1 and not re.search(r'\.(co|com|org|gov)\.\w\w$', h) else h


def source_pages(rev):
    # Multiple excerpts, text fragments or review IDs can lead to one listing.
    return {s['url'].split('#', 1)[0] for s in rev['sources']}


def evidence(rev):
    """Shown where there is no record to chart: who the reports come from, and which sites the review rests on. Counts only."""
    rep = reports(rev)
    tone = Counter(c['tone'] for c in rep)
    parts = [(c, tone[k], k.lower()) for c, k in TONES if tone[k]]
    kinds = Counter(c['type'] for c in rev['customers'])
    rows = ''.join('<div><dt>%s</dt><dd>%d</dd></div>' % (t, kinds[k])
                   for k, t in INDEPENDENT + (('Seller curated', 'Testimonials picked by the seller, not in the bar'),) if kinds[k])
    said = ('<div class="seg" aria-hidden="true">%s</div><ul class="segk">%s</ul>' % (
        ''.join('<i class="%s" style="flex:%d"></i>' % (c, n) for c, n, _ in parts), ''.join('<li class="%s"><b>%d</b> %s</li>' % x for x in parts))
        if rep else '<p class="read">We found no customer or forum reports to count.</p>') + ('<dl class="rrk">%s</dl>' % rows if rows else '')
    sites = Counter(host(url) for url in sorted(source_pages(rev))).most_common()
    top = sites[:6] if len(sites) > 7 else sites
    rest = sites[len(top):]
    bars = ''.join('<tr><th scope="row">%s</th><td class="bar" aria-hidden="true"><div><i class="src1" style="left:0;width:%.1f%%"></i></div></td><td class="un">%d</td></tr>' % (
        E(h).replace('.', '<wbr>.'), 100 * n / top[0][1], n) for h, n in top)
    if rest:
        bars += '<tr><th scope="row">%d other sites</th><td class="bar"></td><td class="un">%d</td></tr>' % (len(rest), sum(n for _, n in rest))
    people = ('<figure class="chart"><figcaption><b>What people report</b><span>%d customer and forum report%s, by tone</span></figcaption>%s</figure>' % (
        len(rep), '' if len(rep) == 1 else 's', said)) if rep else ''
    return ('<div class="charts">%s<figure class="chart"><figcaption><b>Where the evidence comes from</b><span>%d source pages across %d site%s</span></figcaption>'
            '<table class="gb sites"><tbody>%s</tbody></table>%s</figure></div>') % (
        people, len(source_pages(rev)), len(sites), '' if len(sites) == 1 else 's', bars, '' if rep else said)


def ticks(lo, hi, want=4):
    raw = (hi - lo) / want or 1
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    a, b = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
    return [round(i * step, 4) for i in range(a, b + 1)]


def line_chart(pf):
    pts = pf['curve']
    vals = [0] + [v for _, v in pts]
    tk = ticks(min(vals), max(vals))
    lo, hi, n = tk[0], tk[-1], len(vals) - 1
    y = lambda v: 100 * (hi - v) / (hi - lo)
    xy = ['%.2f,%.2f' % (1000 * i / n, y(v)) for i, v in enumerate(vals)]
    grid = ''.join('<i class="g%s" style="top:%.2f%%"><span>%s</span></i>' % (' z' if not v else '', y(v), ('%+g' % v) if v else '0') for v in tk)
    if pf['basis'] == 'reconstructed':
        yr = [(i + 1, k[:4]) for i, (k, _) in enumerate(pts) if i and k[:4] != pts[i - 1][0][:4]]
        xs = ''.join('<span style="left:%.2f%%">%s</span>' % (100 * i / n, t) for i, t in yr)
        mon = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
        lab = ['%s %s' % (mon[int(k[5:7]) - 1], k[:4]) for k, _ in pts]
        sub = 'Cumulative units at the released lines and rated stakes, by month'
    else:
        xs = ''.join('<span style="left:%.2f%%">%s</span>' % (100 * i / n, t) for i, t in ((0, 'Start'), (n / 2, 'Play %d' % round(n / 2)), (n, 'Play %d' % n)))
        lab = ['Play %d, %s' % (i + 1, k) for i, (k, _) in enumerate(pts)]
        sub = 'Cumulative units, one unit risked on each play, in the order posted'
    data = json.dumps([['Start', 0]] + [[a, v] for a, (_, v) in zip(lab, pts)], ensure_ascii=False)
    tab = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (E(a), num(v)) for a, (_, v) in zip(lab, pts)) if pf['basis'] == 'reconstructed' else ''
    return ('<figure class="chart wide"><figcaption><b>Running total</b><span>%s</span></figcaption>'
            '<div class="plotw"><div class="plot" tabindex="0" role="img" aria-label="Running total in units, ending at %s" data-lo="%s" data-hi="%s" data-line="%s">%s'
            '<svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true"><path class="ar" d="M0,%.2f L%s L1000,%.2f Z"/>'
            '<polyline class="ln" points="%s"/></svg><u class="dot" style="top:%.2f%%"></u><span class="end%s" style="top:%.2f%%">%s</span></div><div class="xax">%s</div></div>%s</figure>') % (
        E(sub), num(pf['units']), lo, hi, E(data), grid, y(0), ' L'.join(xy), y(0), ' '.join(xy), y(vals[-1]), ' low' if y(vals[-1]) < 16 else '', y(vals[-1]), num(vals[-1]), xs,
        '<details class="tview"><summary>Show as a table</summary><div class="scr"><table class="mini"><thead><tr><th>Month</th><th>Running units</th></tr></thead><tbody>%s</tbody></table></div></details>' % tab if tab else '')


def group_bars(groups, label, title, sub):
    """Units by season or league: bars either side of a zero line, every value printed, so no separate table is needed."""
    neg = max([-g[4] for g in groups if g[4] < 0] or [0])
    pos = max([g[4] for g in groups if g[4] > 0] or [0])
    zero = 100 * neg / (neg + pos) if neg + pos else 0
    rows = ''
    for g in groups:
        w = 100 * abs(g[4]) / (neg + pos or 1)
        rows += ('<tr><th scope="row">%s</th><td class="rec">%s</td><td class="bar" aria-hidden="true"><div><i class="%s" style="left:%.2f%%;width:%.2f%%"></i><s style="left:%.2f%%"></s></div></td>'
                 '<td class="un %s">%s</td></tr>') % (E(g[0]), wlp(g[1], g[2], g[3]), pnl(g[4]), zero - w if g[4] < 0 else zero, w, zero, pnl(g[4]), num(g[4]))
    return ('<figure class="chart"><figcaption><b>%s</b><span>%s</span></figcaption><table class="gb"><thead><tr><th>%s</th><th>Record</th><th aria-hidden="true"></th><th>Units</th></tr></thead>'
            '<tbody>%s</tbody></table></figure>') % (E(title), E(sub), E(label), rows)


def rate_range(pf):
    w, n = pf['w'], pf['w'] + pf['l']
    p, (a, b) = w / n, wilson(w, n)
    be = pf['be']
    lo, hi = min(a, be), max(b, be)
    pad = max((hi - lo) * .18, .01)
    lo, hi = max(0, lo - pad), min(1, hi + pad)
    x = lambda v: 100 * (v - lo) / (hi - lo)
    read = ('The whole range sits above break even.' if a > be else 'The whole range sits below break even.' if b < be
            else 'Break even is inside the range, so this sample does not settle whether the plays win.')
    return ('<figure class="chart"><figcaption><b>Win rate and its margin</b><span>95%% range for %s decided plays</span></figcaption>'
            '<div class="rr" role="img" aria-label="Win rate %.1f%%, 95%% range %.1f%% to %.1f%%, break even %.1f%%"><div class="rrt"><i style="left:%.2f%%;width:%.2f%%"></i><s style="left:%.2f%%"></s><u style="left:%.2f%%"></u></div></div>'
            '<dl class="rrk"><div><dt><u></u>Win rate</dt><dd>%.1f%%</dd></div><div><dt><i></i>95%% range</dt><dd>%.1f%% to %.1f%%</dd></div><div><dt><s></s>Break even</dt><dd>%.1f%% <small>%s</small></dd></div></dl>'
            '<p class="read">%s</p></figure>') % ('{:,}'.format(n), 100 * p, 100 * a, 100 * b, 100 * be, x(a), x(b) - x(a), x(be), x(p), 100 * p, 100 * a, 100 * b, 100 * be, pf['benote'], read)


def results_bar(pf):
    seg = ''.join('<i class="%s" style="flex:%d"></i>' % (c, v) for c, v in (('up', pf['w']), ('ev', pf['p']), ('dn', pf['l'])) if v)
    key = ''.join('<li class="%s"><b>%s</b> %s</li>' % (c, '{:,}'.format(v), t) for c, v, t in (('up', pf['w'], 'won'), ('ev', pf['p'], 'pushed'), ('dn', pf['l'], 'lost')))
    last = ''
    if pf['basis'] == 'reconstructed':
        gs = pf['groups']
        best, low = max(gs, key=lambda g: g[4]), min(gs, key=lambda g: g[4])
        now = lambda g: ' <small>in progress</small>' if g is gs[-1] else ''
        last = ('<dl class="rrk"><div><dt>Seasons ahead</dt><dd>%d of %d</dd></div><div><dt>Best season</dt><dd>%s%s, %s units</dd></div><div><dt>Weakest season</dt><dd>%s%s, %s units</dd></div></dl>') % (
            sum(g[4] > 0 for g in gs), len(gs), E(best[0]), now(best), num(best[4]), E(low[0]), now(low), num(low[4]))
    if pf['plays']:
        rec = pf['plays'][-20:]
        last = ('<p class="lastk">%s, oldest to newest</p><ol class="last">%s</ol>') % (
            'Last %d plays' % len(rec) if len(rec) < pf['n'] else 'All %d plays' % len(rec),
            ''.join('<li class="%s" data-tip="%s"><span>%s</span></li>' % ({'W': 'up', 'L': 'dn', 'P': 'ev'}[k], E('%s, %s: %s' % (d, t, num(u))), k) for k, u, d, t in rec))
    return '<figure class="chart"><figcaption><b>Results</b><span>%s plays counted</span></figcaption><div class="seg" aria-hidden="true">%s</div><ul class="segk">%s</ul>%s</figure>' % (
        '{:,}'.format(pf['n']), seg, key, last)


def perf_section(rev, pf):
    g = dict(reversed(rev['glance']))
    key = next((k for pat in ('own figures', 'side figures', 'full public record', 'public record', 'record') for k in g
                if pat in k.lower() and 'watchdog' not in k.lower()), None)
    seller = (('<b>%s</b>%s' % (E(key), lead(g[key]))) if key else '<b>%d advertised claim%s</b><span>See the source named under each claim.</span>' % (len(rev['claims']), '' if len(rev['claims']) == 1 else 's'))
    recon = trk = None
    if pf:
        val = '<b class="big">%s</b><span>%s units, %s</span>' % (wlp(pf['w'], pf['l'], pf['p']), num(pf['units']), E(pf['span']))
        recon, trk = (val, None) if pf['basis'] == 'reconstructed' else (None, val)
    lanes = ''.join('<li class="%s%s"><h3>%s%s</h3><div>%s</div><a href="#%s">%s</a></li>' % (c, '' if on else ' off', icon(i), t, v, a, at) for c, on, i, t, v, a, at in (
        ('l1', True, 'layers', 'Public record and claims', seller, 'claims', 'What they advertise'),
        ('l2', recon, 'doc', 'Independently reconstructed', recon or '<b>No rebuilt play log</b>', 'record', 'What we checked'),
        ('l3', trk or sampled(rev), 'check', 'Watchdog tracked', trk or ('<b>%d sampled plays</b><span>Too few to call a record.</span>' % sampled(rev) if sampled(rev) else '<b>None yet</b>'), 'record' if rev.get('record_table') else 'standards', 'See every play' if rev.get('record_table') else 'How we review')))
    charts = ''
    if pf:
        charts = '<div class="charts">%s</div>'
        if pf['n'] >= MIN_PLAYS:
            gs = [x for x in pf['groups'] if x[1] + x[2] + x[3]]
            inner = line_chart(pf) + results_bar(pf) + rate_range(pf)
            if pf['basis'] == 'reconstructed':
                inner += group_bars(gs, 'Season', 'Units by season', 'A season runs July to June; the last is in progress') + group_bars(pf['groups2'], 'Sport', 'Units by sport', 'Every settled play since %s' % rev['ledger']['since'])
            elif len(gs) > 1:
                inner += group_bars(gs, 'League', 'Units by league', 'One unit risked on each play').replace('class="chart"', 'class="chart wide"', 1)
        else:
            inner = results_bar(pf).replace('class="chart"', 'class="chart wide"', 1)
        charts %= inner
    if not pf or pf['n'] < MIN_PLAYS:
        charts += evidence(rev)
    return ('<section class="panel edcard perf" id="performance"><h2>%s in numbers</h2>%s<ul class="lanes">%s</ul>%s</section>') % (E(rev['name']), scoreboard(pf) if pf else '', lanes, charts)


def lead(v):
    """Bold the opening phrase of a long fact and quieten the rest. The words themselves never change."""
    v = str(v)
    if len(v) <= 40:
        return '<b>%s</b>' % E(v)
    cut = min((m.start() for m in re.finditer(r'(?<!Inc)(?<!St)(?<!Mr)(?<!Jr)\. |; | \((?!\d{4}\))|, (?!Inc|LLC|[A-Z]{2}\b)|: ', v) if 2 <= m.start() <= 64), default=None)
    if cut is None:
        return '<b class="reg">%s</b>' % E(v)
    cut += 1 if v[cut] in '.;,:' else 0
    return '<b>%s</b><span>%s</span>' % (E(v[:cut]), E(v[cut:]))


SPORTS = ('NFL', 'college football', 'NBA', 'college basketball', 'WNBA', 'MLB', 'NHL', 'UFC', 'golf', 'tennis', 'soccer', 'horse racing')


FACT_LINES = 8          # quick facts shown before the fold; the rest open in place


def facts(rev):
    g = [list(x) for x in rev['glance']]
    found = [s for s in SPORTS if re.search(r'(?<![\w])%s(?!\w)' % s, rev['kind'], re.I)]
    if found and not any('sport' in k.lower() for k, _ in g):
        g.insert(min(3, len(g)), ['Sports covered', ', '.join(found)])
    # a longer heading or summary on the left leaves room for more facts; a longer status note takes some away
    room = FACT_LINES + max(0, math.ceil(len(rev['dek']) / 102) - 3) + 2 * (len(rev['h1']) > 32) + 3 - math.ceil(len(rev['status']['note']) / 48)
    rows, used, shown = [], 0, 0
    for k, v in g:
        short = len(str(v)) <= 30
        lines = 1 if short else 1 + math.ceil(len(str(v)) / 50)
        rows.append((lines, '<li class="%s"><span class="k">%s</span><span class="v">%s</span></li>' % ('s' if short else 'lg', E(k), '<b class="reg">%s</b>' % E(v) if k == 'Sports covered' else lead(v))))
    for n, _ in rows:
        if used + n > room and shown and len(rows) - shown > 1:
            break
        used, shown = used + n, shown + 1
    out = '<ul class="facts">%s</ul>' % ''.join(h for _, h in rows[:shown])
    if shown < len(rows):
        out += '<details class="morefacts"><summary>%d more facts</summary><ul class="facts">%s</ul></details>' % (len(rows) - shown, ''.join(h for _, h in rows[shown:]))
    return out


REPORT_GROUPS = (
    ('buyers', 'Customer reports', ('Customer report',)),
    ('forum', 'Forum discussion', ('Forum post', 'Forum allegation')),
    ('seller', 'Seller testimonials', ('Seller curated',)),
    ('notes', 'Research notes', ('Review summary', 'Our summary', 'Not found')),
)


def customer_section(rev):
    groups = {kind: group for group, _, kinds in REPORT_GROUPS for kind in kinds}
    counts = Counter()
    items = []
    for entry in rev['customers']:
        group = groups[entry['type']]
        counts[group] += 1
        tone = entry['tone'] if group in ('buyers', 'forum') else ''
        style = {'Negative': 't-neg', 'Positive': 't-pos'}.get(tone, 't-neu')
        link = ''
        if entry['source'] is not None:
            source = rev['sources'][entry['source']]
            link = ('<p class="small"><a href="%s" rel="nofollow noopener">%s</a>'
                    ' <span class="muted">· %s · checked %s · source %d</span></p>') % (
                        E(source['url']), E(source['title']), E(host(source['url'])), E(source['accessed']), entry['source'] + 1)
        items.append(('<li class="cr %s" data-report="%s"><div class="crh">%s'
                      '<span class="muted small">%s</span></div><p>%s</p>%s</li>') % (
            style, group, tag(entry['type']), E(entry['date'] + (' · ' + tone if tone else '')),
            E(entry['text']), link))
    tabs = [('all', 'All entries', len(items))]
    tabs.extend((key, title, counts[key]) for key, title, _ in REPORT_GROUPS if counts[key])
    buttons = ''.join('<button type="button" data-show="%s" aria-controls="report-list" aria-pressed="%s">%s (%d)</button>' %
                      (key, 'true' if key == 'all' else 'false', title, count) for key, title, count in tabs)
    summary = 'Each entry may summarize multiple posts. We count entries, not verified purchases or unique buyers.'
    if not counts['buyers']:
        summary = 'This review has no separately identified customer report. Forum comments and seller testimonials do not confirm a purchase.'
    return ('<section class="panel edcard" id="customers"><h2>Customer and forum reports</h2>'
            '<p class="lede tight">%s</p><p class="report-note">%s</p>'
            '<div class="report-tabs" role="group" aria-label="Filter review evidence" hidden>%s</div>'
            '<ul class="crs" id="report-list">%s</ul>'
            '<p class="muted small">Allegations remain unverified. <a href="../about.html">How we collect reports</a></p></section>') % (
                E(rev['customers_intro']), summary, buttons, ''.join(items))


# Shown only on reviews whose status is "Not verified": the reader came for a record this service does not have.
RECORDS_CTA = ('<aside class="recordsCta" aria-label="Verified records"><p><b>Want verified records instead?</b> '
               '<a href="../cappers.html">Compare against independently graded leaders <span aria-hidden="true">→</span></a></p>'
               '<a class="recordsPro" data-offer="review_top_bar" href="../pricing.html">What Pro adds</a></aside>')


def buyer_check(rev):
    """The edit date and the price observation are separate events."""
    check = rev.get('buyer_check')
    if not check:
        return ''
    ref = rev['pricing_source']
    source = rev['sources'][ref]
    return (
        '<section class="panel edcard essay" id="buyer-check"><h2>%s</h2>'
        '<p class="muted small">Buyer analysis updated %s · <a href="#source-%d">Price source checked %s</a></p>'
        '<div class="prose"><p>%s</p><p>%s</p>'
        '<p>Confirm today’s price and terms at checkout. <a href="#prices">See the dated package list</a>.</p>'
        '<p><strong>What we could verify</strong> %s <a href="#record">See the evidence</a>.</p>'
        '<p>%s</p></div></section>'
    ) % (E(check['question']), E(check['date']), ref + 1, E(source['accessed']),
         E(check['cost']), E(check['terms']), E(check['limits']), E(check['comparison']))


def render(rev, st, names, document, ctx=None):
    from tools import review_notes
    if rev['slug'] in review_notes.NOTES:
        rev = dict(rev, updated_iso=max(rev['updated_iso'], '2027-01-02'),
                   dek=review_notes.NOTES[rev['slug']]['background'],
                   title=rev['name']+' Review | '+review_notes.NOTES[rev['slug']]['headline'],
                   description=review_notes.NOTES[rev['slug']]['cost'].split('. ')[0].rstrip('.')+'.',
                   pricing_intro='Historical listing from '+rev['checked']+'. See the offer check above for the latest review. '+rev['pricing_intro'])
    ctx = ctx or {}
    logos, labels = ctx.get('logos') or {}, ctx.get('labels') or {}
    url = 'https://handicapperwatchdog.com/reviews/%s.html' % rev['slug']
    src = rev['sources']
    for report in rev['customers']:
        if report['type'] in ('Our summary', 'Not found') and report.get('source') is None:
            continue
        index = report.get('source')
        if (type(index) is not int or not 0 <= index < len(src)
                or not re.fullmatch(r'https?://[^/\s]+(?:/[^\s]*)?', src[index].get('url', ''))
                or not urlsplit(src[index]['url']).hostname or not report['date'].strip()):
            raise ValueError(f"{rev['slug']}: dated reports require a valid public source URL")
    ps = rev['pricing_source']
    price_refs = [ps, *rev.get('pricing_sources', [])]
    if any(type(i) is not int or not 0 <= i < len(src) for i in price_refs):
        raise ValueError(f"{rev['slug']}: invalid pricing citation")
    pf = performance(rev)
    toc = [('answer', 'Short answer'), ('verdict', 'Strengths and concerns'), ('performance', 'Performance'), ('record', 'Track record'), ('prices', 'Prices'),
           ('guarantee', 'Guarantee'), ('claims', 'Their claims'), ('customers', 'Customer and forum reports'), ('conflicts', 'Conflicts of interest'),
           ('before', 'Before you pay'), ('faq', 'FAQ'), ('related', 'Related reviews and research'), ('sources', 'Sources'), ('standards', 'Right of reply')]
    legend = ('<ul class="evkey" aria-label="How to read the labels">'
              '<li class="ver">%s<div><b>Verified</b><span>we checked it ourselves</span></div></li><li class="seller">%s<div><b>Seller claim</b><span>the company says it</span></div></li>'
              '<li class="cust">%s<div><b>Customer report</b><span>a buyer says it</span></div></li><li class="alleg">%s<div><b>Allegation</b><span>an unproven accusation by someone else</span></div></li></ul>') % (
        icon('check'), icon('layers'), icon('people'), icon('alert'))
    graded = rev['status']['label'] != 'Not verified'
    brief = buyer_check(rev)
    hero = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span>'
            '<a href="./">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>%s'
            '<div class="rhero"><div class="rhl"><header class="rhead">%s<div class="rht"><p class="eyebrow">%s</p><h1>%s</h1></div>'
            '<p class="dek">%s</p><p class="byline">By the Handicapper Watchdog review team · Checked %s · <a href="#standards">How we review</a> · <a href="../about.html">Who runs this site</a> · <a href="../contact.html">Right of reply</a></p></header>'
            '%s%s</div><aside class="rhr"><div class="stat%s"><p class="plate-k">Watchdog status</p><p class="plate-v">%s%s</p><p class="note">%s</p></div>'
            '<div class="qf"><h2>Quick facts</h2>%s</div><a class="btn pro cta" href="#%s">%s%s</a></aside></div>') % (
        E(rev['name']), '' if graded or brief else RECORDS_CTA, logo(rev['slug'], rev['name'], logos), E(rev['kind']), E(rev['h1']), E(rev['dek']), E(rev['checked']),
        stat_strip(rev, pf), legend, ' pg' if graded else '', icon('shield'), E(rev['status']['label']), E(rev['status']['note']),
        facts(rev), 'performance' if pf else 'record', 'See the full record' if pf and pf['basis'] == 'reconstructed' else 'See the graded plays' if pf else 'See what we could verify', icon('arrow'))
    first = re.match(r'(.{12,220}?(?<!Inc)(?<!St)(?<!Mr)(?<!Dr)(?<!vs)(?<! [A-Z])[.!?])( .*)?$', rev['short_answer'][0], re.S)
    top = '<p class="sa"><strong>%s</strong>%s</p>' % (E(first.group(1)), E(first.group(2) or '')) if first else '<p class="sa">%s</p>' % E(rev['short_answer'][0])
    answer = '<section class="panel edcard essay answer2" id="answer"><h2>Is %s legit?</h2><p class="sak">%sShort answer</p><div class="prose">%s%s</div></section>' % (
        E(rev['name']), icon('shield'), top, paras(rev['short_answer'][1:]))
    rows = ''.join('<tr><th scope="row">%s</th><td data-k="Price and access">%s</td><td data-k="Refunds and conditions">%s</td></tr>' % tuple(E(x) for x in r) for r in rev['pricing'])
    price_links = ''.join(
        '<li><a href="%s" rel="nofollow noopener">%s</a> · checked %s</li>' %
        (E(src[i]['url']), E(src[i]['title']), E(src[i]['accessed'])) for i in price_refs)
    prices = ('<section class="panel edcard" id="prices"><h2>What it costs</h2><p class="lede tight">%s %s</p>'
              '<div class="tw"><table class="ptab"><thead><tr><th class="l">Plan</th><th class="l">Price and access</th><th class="l">Terms and coverage</th></tr></thead>'
              '<tbody>%s</tbody></table></div><ul class="muted small">%s</ul></section>') % (
        tag('Price source checked ' + src[ps]['accessed']), E(rev['pricing_intro']), rows, price_links)
    guar = '<section class="panel edcard essay" id="guarantee"><h2>Refunds and guarantees</h2><div class="prose">%s</div></section>' % paras(rev['guarantee'])
    crow = ''.join('<li><div>%s%s</div><span class="muted small">%s</span></li>' % (tag(c['status']), ('<q>%s</q>' % E(c['claim'][1:-1])) if c['claim'].count('"') == 2 and c['claim'].startswith('"') and c['claim'].endswith('"') else '<p class="cq">%s</p>' % E(c['claim']), E(c['where'])) for c in rev['claims'])
    claims = ('<section class="panel edcard" id="claims"><h2>What they advertise</h2><p class="lede tight">We checked the claims below against the pages cited for %s on %s unless another date is shown. '
              'The labels distinguish seller statements from findings we could verify.</p><ul class="claims">%s</ul><div class="prose">%s</div></section>') % (
        E(rev['name']), E(rev['checked']), crow, paras(rev['claims_note']))
    od = rev['our_data']
    record = ('<section class="panel edcard essay" id="record"><h2>Track record: what can be verified</h2><div class="prose">%s'
              '<div class="ourdata"><p class="plate-k">Watchdog graded data</p><p><b>%s</b></p>%s</div></div>%s</section>') % (
        paras(rev['record']), E(od['text']), '<p>%s</p>' % E(fill(od['context'], st)) if od.get('context') else '', record_table(rev.get('record_table')))
    customers = customer_section(rev)
    conf = '<section class="panel edcard essay" id="conflicts"><h2>Conflicts of interest</h2><div class="prose">%s</div></section>' % paras(rev['conflicts'])
    verdict = ('<section class="split" id="verdict"><div class="edsec good"><h2>%sStrengths</h2><ul>%s</ul></div>'
               '<div class="edsec bad"><h2>%sConcerns</h2><ul>%s</ul></div></section>') % (
        icon('plus'), ''.join('<li>%s</li>' % E(x) for x in rev['strengths']), icon('minus'), ''.join('<li>%s</li>' % E(x) for x in rev['concerns']))
    cards = review_live.cards(zlib.crc32(rev['slug'].encode()))
    check = ('<section class="panel edcard" id="before"><h2>Before you pay any handicapper</h2><ol class="chk">%s</ol>'
             '<p class="small more"><a href="../learn/scam-handicapper-red-flags.html">Scam red flags</a> · <a href="../learn/break-even-win-rate.html">Break even win rates</a></p></section>') % (
        ''.join('<li>%s</li>' % E(x) for x in rev['checklist']))
    offer_mid = pro_card.mid(rev)
    offer_end = pro_card.end([(rev['name'], bool(rev['our_data'].get('matched')))], cards, 'Compare %s with a tracked record' % E(rev['name']))
    faq = '<section class="panel edcard" id="faq"><h2>Common questions</h2><div class="faqs">%s</div></section>' % ''.join(
        '<details class="faq" open><summary>%s</summary><p>%s</p></details>' % (E(q), E(a)) for q, a in rev['faq'])
    reading = review_links.reading_for(rev, ctx.get('heads') or {})
    rel = '<section class="edsec relsec" id="related"><h2>Related Reviews &amp; Research</h2><div class="relrow">%s</div>%s</section>' % (''.join(
        '<a class="rel" href="%s.html">%s<div><span>Review</span><b>%s</b><em>%s</em></div></a>' % (
            s, logo(s, names.get(s, s), logos, True), E(names.get(s, s)), E(labels.get(s) or '')) for s in rev['related']),
        '<div class="relrow relread">%s</div>' % ''.join(
            '<a class="rel" href="../%s"><div><span>%s</span><b>%s</b></div></a>' % (p, 'Research' if p.startswith('research/') else 'Guide', E(t))
            for p, t in reading) if reading else '')
    versus = comparisons.links_for(rev['slug'], ctx.get('v2') or {})
    if versus:
        rel = rel.replace('</section>', '<div class="relrow relvs">%s</div></section>' % ''.join(
            '<a class="rel vs" href="%s"><div><span>Compare</span><b>%s</b></div></a>' % (f, E(t)) for f, t in versus))
    # Only what this page can show: the date, the number of linked sources and the status printed in the header.
    checkbox = ('<section class="vbox" aria-labelledby="vboxH"><h2 id="vboxH">%sHow this review was checked</h2>'
                '<ul><li><b>%s</b><span>last checked</span></li><li><b><a href="#sources">%d</a></b><span>cited sources, linked and dated</span></li>'
                '<li><b><a href="#record">%s</a></b><span>pick record status</span></li></ul>'
                '<p>Nobody can buy a ranking, favorable coverage or the removal of a finding. Seller claims, customer reports and our own checks are labeled separately.</p>'
                '<p class="vlinks"><a href="../how-we-grade.html">How we grade picks</a><a href="../about.html#standards">Editorial standards</a><a href="../contact.html">Send a correction</a></p></section>') % (
        icon('shield'), E(rev['checked']), len(src), E(rev['status']['label']))
    report_refs = {c['source'] for c in rev['customers'] if c.get('source') is not None}
    source_rows = []
    for i, s in enumerate(src):
        uses = []
        if i in price_refs:
            uses.append('<a href="#prices">Prices</a>')
        if i in report_refs:
            uses.append('<a href="#customers">Feedback</a>')
        source_rows.append('<li id="source-%d"><a href="%s" rel="nofollow noopener">%s</a> '
                           '<span class="muted small">accessed %s%s</span></li>' % (
                               i + 1, E(s['url']), E(s['title']), E(s['accessed']),
                               ''.join(' · ' + use for use in uses)))
    sources = ('<section class="panel edcard srcpanel" id="sources"><h2>Sources</h2>'
               '<ol class="src">%s</ol></section>') % ''.join(source_rows)
    standards = ('<section class="panel edcard" id="standards"><h2 id="corrections">How we review, corrections and right of reply</h2><div class="prose">'
                 '<p>This review of %s includes %d citations. We reviewed the service on %s. %s can reply or send a correction through our '
                 '<a href="../contact.html">contact page</a>; changes are dated here. <a href="how-we-rate.html">How we rate a service</a> · <a href="../about.html">Our standards</a>.</p>'
                 '</div></section>') % (E(rev['name']), len(src), E(rev['checked']), E(rev['name']))
    side = ('<aside class="rside"><nav class="rtoc" aria-label="On this page"><p class="plate-k">On this page</p>%s</nav>'
            '<div class="sidepro"><p class="plate-k">Watchdog Pro</p><p>Is a hot streak typical? Compare recent form against the full history of a tracked account.</p>'
            '<a class="btn pro" data-pro-entry data-offer="review_side" href="../pricing.html">Pro from $49.99/month</a><p style="margin:12px 0 0"><a href="../betting-board.html" style="color:var(--accent2);text-decoration:underline;text-underline-offset:3px">See the betting board</a></p></div></aside>') % ''.join('<a href="#%s">%s</a>' % (a, E(b)) for a, b in toc)
    brief = review_notes.update(rev) + brief
    body = hero + '<div class="rlayout">' + side + '<article class="rmain">' + brief + checkbox + answer + offer_mid + verdict + perf_section(rev, pf) + record + prices + guar + claims + customers + conf + check + ALERTS + faq + rel + offer_end + sources + standards + '</article></div>'
    org = publisher.ref()
    # A review-only analysis does not refresh seller facts used on comparison pages.
    modified = max(rev['updated_iso'], rev.get('buyer_check', {}).get('date', ''))
    ld = {'@context': 'https://schema.org', '@graph': [
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Reviews', 'item': 'https://handicapperwatchdog.com/reviews/'},
            {'@type': 'ListItem', 'position': 3, 'name': rev['name'], 'item': url}]},
        {'@type': 'Article', 'headline': rev['title'], 'description': rev['description'], 'url': url, 'mainEntityOfPage': url,
         'datePublished': rev['checked_iso'], 'dateModified': modified, 'author': org, 'publisher': org,
         'image': 'https://handicapperwatchdog.com/og-card.png',
         'about': {'@type': 'Thing', 'name': rev['name']},
         'citation': list(dict.fromkeys([s['url'] for s in src] + review_notes.NOTES.get(rev['slug'], {}).get('links', [])))}]}
    if rev.get('faq'):   # the same questions and answers shown in the "Common questions" section, word for word
        ld['@graph'].append({'@type': 'FAQPage', 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in rev['faq']]})
    html = document(1, 'reviews/', rev['title'], rev['description'], url, body)
    html = html.replace('</head>', '<link rel="stylesheet" href="../review2.css%s">\n<script src="../review2.js%s" defer></script>\n<script type="application/ld+json">%s</script>\n</head>' % (
        ctx.get('v', ''), ctx.get('v', ''), json.dumps(ld, ensure_ascii=True).replace('<', '\\u003c')), 1)
    return html


