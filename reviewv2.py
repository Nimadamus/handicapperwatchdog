"""Review page format v2: renders content/reviews_v2/<slug>.json into reviews/<slug>.html.

Called from build.py (_write_editorial). Board numbers in the copy come only from the public board rows.
"""
import json, math, re, statistics, zlib
from html import escape


def E(s):
    return escape(str(s), quote=True)


TAG = {'Seller curated': 'seller', 'Seller claim': 'seller', 'Customer report': 'cust', 'Forum allegation': 'alleg',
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
          'var m=document.querySelector(".hwdsum");f.addEventListener("submit",function(e){e.preventDefault();var b=f.querySelector("button");b.disabled=true;'
          'fetch(A+"/api/signup",{method:"POST",credentials:"include",headers:{"content-type":"application/json"},body:JSON.stringify({email:f.querySelector("input[type=email]").value,reviews:true,website:f.website.value})})'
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
            m['bg'], ' wide' if m.get('w') and m['w'] > 2.2 * m['h'] else '', E(m['file']), E(name), size, ' loading="lazy"' if small else '')
    ini = initials(name)
    return '<span class="rlogo ini n%d" aria-hidden="true"><b>%s</b>%s</span>' % (len(ini), E(ini), '' if small else '<i>%s</i>' % E(re.sub(r'\s*\([^)]*\)', '', name) or name))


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
                'roi': led['roi_label'], 'span': '%s to %s' % (led['since'], led['through']), 'groups': led['seasons'], 'glabel': 'Season',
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
    return {'basis': 'tracked', 'w': c[0], 'l': c[1], 'p': c[2], 'n': len(plays), 'units': round(tot, 2),
            'roi': '%s%%' % num(roi, 1) if len(plays) >= MIN_PLAYS else None,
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


def stat_strip(rev, pf):
    def cell(ic, big, label, cls=''):
        return '<li class="%s">%s<div><b>%s</b><span>%s</span></div></li>' % (cls, icon(ic), E(big), E(label))
    if pf:
        few = pf['n'] < MIN_PLAYS
        rate = None if few else '%.1f%%' % (100 * pf['w'] / (pf['w'] + pf['l']))
        cells = (cell('bars', '{:,}'.format(pf['n']), 'Plays rebuilt' if pf['basis'] == 'reconstructed' else 'Graded plays')
                 + cell('list', wlp(pf['w'], pf['l'], pf['p']), 'Won, lost, push' if pf['p'] else 'Won, lost')
                 + cell('cup', num(pf['units']), 'Units', pnl(pf['units']))
                 + cell('target', rate or 'Too few', 'Win rate' if rate else 'plays for a win rate', '' if rate else 'na')
                 + cell('coins', pf['roi'] or 'Too few', 'ROI' if pf['roi'] else 'plays for an ROI', pnl(pf['units']) if pf['roi'] else 'na'))
        rib = ('<b>Independently reconstructed</b> from results the seller publishes' if pf['basis'] == 'reconstructed'
               else '<b>Watchdog tracked sample</b> of plays posted before the start')
        rib += '<em>%s</em>' % E(pf['span'])
    else:
        cells = (cell('doc', len(rev['sources']), 'Sources read') + cell('quote', len(rev['claims']), 'Seller claims quoted')
                 + cell('people', len(rev['customers']), 'Customer and forum entries') + cell('tag', len(rev['pricing']), 'Offers listed')
                 + (cell('bars', sampled(rev), 'Plays sampled, too few to rate') if sampled(rev) else cell('bars', 'None yet', 'Graded plays', 'na')))
        rib = '<b>No performance numbers</b> %s. The evidence behind this review:' % ('because the sample is too small' if sampled(rev) else 'because no graded play log is matched')
    return '<section class="strip %s" aria-label="Key numbers"><p class="rib">%s</p><ul>%s</ul></section>' % (pf['basis'] if pf else 'nolog', rib, cells)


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
        sub = 'Cumulative units at the released lines, by month'
    else:
        xs = ''.join('<span style="left:%.2f%%">%s</span>' % (100 * i / n, t) for i, t in ((0, 'Start'), (n / 2, 'Play %d' % round(n / 2)), (n, 'Play %d' % n)))
        lab = ['Play %d, %s' % (i + 1, k) for i, (k, _) in enumerate(pts)]
        sub = 'Cumulative units at one unit a play, in the order posted'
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
    seller = (('<b>%s</b>%s' % (E(key), lead(g[key]))) if key else '<b>%d advertised claim%s</b><span>Quoted with the page each one came from.</span>' % (len(rev['claims']), '' if len(rev['claims']) == 1 else 's'))
    recon = trk = None
    if pf:
        val = '<b class="big">%s</b><span>%s units, %s</span>' % (wlp(pf['w'], pf['l'], pf['p']), num(pf['units']), E(pf['span']))
        recon, trk = (val, None) if pf['basis'] == 'reconstructed' else (None, val)
    lanes = ''.join('<li class="%s%s"><h3>%s%s</h3><div>%s</div><a href="#%s">%s</a></li>' % (c, '' if on else ' off', icon(i), t, v, a, at) for c, on, i, t, v, a, at in (
        ('l1', True, 'layers', 'Seller published', seller, 'claims', 'What they advertise'),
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
                inner += group_bars(gs, 'League', 'Units by league', 'One unit a play').replace('class="chart"', 'class="chart wide"', 1)
        else:
            inner = results_bar(pf).replace('class="chart"', 'class="chart wide"', 1)
        charts %= inner
    return ('<section class="panel edcard perf" id="performance"><h2>%s in numbers</h2><ul class="lanes">%s</ul>%s</section>') % (E(rev['name']), lanes, charts)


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


def facts(rev):
    g = [list(x) for x in rev['glance']]
    found = [s for s in SPORTS if re.search(r'(?<![\w])%s(?!\w)' % s, rev['kind'], re.I)]
    if found and not any('sport' in k.lower() for k, _ in g):
        g.insert(min(3, len(g)), ['Sports covered', ', '.join(found)])
    # "graded sample" answers the question buyers ask, so it is never folded away
    rows, used, shown = [], 0, 0
    for k, v in g:
        short = len(str(v)) <= 30
        lines = 1 if short else 1 + math.ceil(len(str(v)) / 50)
        rows.append((lines, '<li class="%s"><span class="k">%s</span><span class="v">%s</span></li>' % ('s' if short else 'lg', E(k), '<b class="reg">%s</b>' % E(v) if k == 'Sports covered' else lead(v))))
    for n, _ in rows:
        if used + n > 15 and len(rows) - shown > 1:
            break
        used, shown = used + n, shown + 1
    out = '<ul class="facts">%s</ul>' % ''.join(h for _, h in rows[:shown])
    if shown < len(rows):
        out += '<details class="morefacts"><summary>%d more facts</summary><ul class="facts">%s</ul></details>' % (len(rows) - shown, ''.join(h for _, h in rows[shown:]))
    return out


def tracked_cards(slug, cappers, who):
    """Three established board records, a different slice on each review. Board numbers only."""
    pool = sorted((c for c in cappers or [] if (c.get('picks') or 0) >= 250 and c.get('roi') is not None and c.get('units') is not None and c.get('profile') and not c.get('basic')),
                  key=lambda c: (-c['picks'], c['id']))[:90]
    if len(pool) < 3:
        return ''
    at = zlib.crc32(slug.encode()) % len(pool)
    pick = [pool[(at + i * (len(pool) // 3)) % len(pool)] for i in range(3)]
    return '<div class="tcards">%s</div>' % ''.join(
        '<a href="../handicappers/%s.html"><span>Tracked profile</span><b>%s</b><dl><div><dt>Picks</dt><dd>%s</dd></div><div><dt>Units</dt><dd class="%s">%s</dd></div><div><dt>ROI</dt><dd class="%s">%s%%</dd></div></dl></a>' % (
            E(c['id']), E(who(c)), '{:,}'.format(c['picks']), pnl(c['units']), num(c['units'], 1), pnl(c['roi']), num(c['roi'], 1)) for c in pick)


def render(rev, st, names, document, ctx=None):
    ctx = ctx or {}
    logos, labels = ctx.get('logos') or {}, ctx.get('labels') or {}
    url = 'https://handicapperwatchdog.com/reviews/%s.html' % rev['slug']
    src = rev['sources']
    ps = rev.get('pricing_source', 1)
    pf = performance(rev)
    toc = [('answer', 'Short answer'), ('verdict', 'Strengths and concerns'), ('performance', 'Performance'), ('record', 'Track record'), ('prices', 'Prices'),
           ('guarantee', 'Guarantee'), ('claims', 'Their claims'), ('customers', 'What customers say'), ('conflicts', 'Conflicts of interest'),
           ('before', 'Before you pay'), ('faq', 'FAQ'), ('sources', 'Sources'), ('standards', 'Right of reply')]
    legend = ('<ul class="evkey" aria-label="How to read the labels">'
              '<li class="ver">%s<div><b>Verified</b><span>we checked it ourselves</span></div></li><li class="seller">%s<div><b>Seller claim</b><span>the company says it</span></div></li>'
              '<li class="cust">%s<div><b>Customer report</b><span>a buyer says it</span></div></li><li class="alleg">%s<div><b>Allegation</b><span>an unproven accusation by someone else</span></div></li></ul>') % (
        icon('check'), icon('layers'), icon('people'), icon('alert'))
    graded = rev['status']['label'] != 'Not verified'
    hero = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span>'
            '<a href="index.html">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>'
            '<div class="rhero"><div class="rhl"><header class="rhead">%s<div class="rht"><p class="eyebrow">%s</p><h1>%s</h1>'
            '<p class="chips"><a class="chip st%s" href="#standards">%s%s</a><a class="chip" href="how-we-rate.html">Watchdog rating: <b>not scored</b></a></p>'
            '<p class="dek">%s</p><p class="byline">By the Handicapper Watchdog review team · Checked %s · <a href="#standards">How we review</a> · <a href="../about.html">Who runs this site</a> · <a href="../contact.html">Right of reply</a></p></div></header>'
            '%s%s</div><aside class="rhr"><div class="stat%s"><span class="nv" aria-hidden="true">%s</span><div><p class="plate-v">%s</p><p class="plate-k">Watchdog status</p></div><p class="note">%s</p></div>'
            '<div class="qf"><h2>%sQuick facts</h2>%s</div><a class="btn pro cta" href="#%s">%s%s%s</a></aside></div>') % (
        E(rev['name']), logo(rev['slug'], rev['name'], logos), E(rev['kind']), E(rev['h1']), ' pg' if graded else '', icon('shield'), E(rev['status']['label']), E(rev['dek']), E(rev['checked']),
        stat_strip(rev, pf), legend, ' pg' if graded else '', 'PG' if graded else 'NV', E(rev['status']['label']), E(rev['status']['note']),
        icon('list'), facts(rev), 'performance' if pf else 'record', icon('bars'), 'See the full record' if pf and pf['basis'] == 'reconstructed' else 'See the graded plays' if pf else 'See what we could verify', icon('arrow'))
    first = re.match(r'(.{12,220}?(?<!Inc)(?<!St)(?<!Mr)(?<!Dr)(?<!vs)(?<! [A-Z])[.!?])( .*)?$', rev['short_answer'][0], re.S)
    top = '<p class="sa"><strong>%s</strong>%s</p>' % (E(first.group(1)), E(first.group(2) or '')) if first else '<p class="sa">%s</p>' % E(rev['short_answer'][0])
    answer = '<section class="panel edcard essay answer2" id="answer"><h2>Is %s legit?</h2><p class="sak">%sShort answer</p><div class="prose">%s%s</div></section>' % (
        E(rev['name']), icon('shield'), top, paras(rev['short_answer'][1:]))
    rows = ''.join('<tr><th scope="row">%s</th><td data-k="Packages">%s</td><td data-k="If it loses">%s</td></tr>' % tuple(E(x) for x in r) for r in rev['pricing'])
    prices = ('<section class="panel edcard" id="prices"><h2>What it costs</h2><p class="lede tight">%s %s</p>'
              '<div class="tw"><table class="ptab"><thead><tr><th class="l">Plan</th><th class="l">Packages</th><th class="l">If it loses</th></tr></thead>'
              '<tbody>%s</tbody></table></div><p class="muted small">Source: <a href="%s" rel="nofollow noopener">%s</a>, checked %s.</p></section>') % (
        tag('Verified'), E(rev['pricing_intro']), rows, E(src[ps]['url']), E(src[ps]['title']), E(src[ps]['accessed']))
    guar = '<section class="panel edcard essay" id="guarantee"><h2>How the guarantee really works</h2><div class="prose">%s</div></section>' % paras(rev['guarantee'])
    crow = ''.join('<li><div>%s%s</div><span class="muted small">%s</span></li>' % (tag(c['status']), ('<q>%s</q>' % E(c['claim'][1:-1])) if c['claim'].count('"') == 2 and c['claim'].startswith('"') and c['claim'].endswith('"') else '<p class="cq">%s</p>' % E(c['claim']), E(c['where'])) for c in rev['claims'])
    claims = ('<section class="panel edcard" id="claims"><h2>What they advertise</h2><p class="lede tight">What %s says about itself, quoted from the page named under each claim (checked %s unless a date is shown). '
              'A quote here is not a finding that it is true.</p><ul class="claims">%s</ul><div class="prose">%s</div></section>') % (
        E(rev['name']), E(rev['checked']), crow, paras(rev['claims_note']))
    od = rev['our_data']
    record = ('<section class="panel edcard essay" id="record"><h2>Track record: what can be verified</h2><div class="prose">%s'
              '<div class="ourdata"><p class="plate-k">Watchdog graded data</p><p><b>%s</b></p>%s</div></div>%s</section>') % (
        paras(rev['record']), E(od['text']), '<p>%s</p>' % E(fill(od['context'], st)) if od.get('context') else '', record_table(rev.get('record_table')))
    cust = ''.join('<li class="cr %s"><div class="crh">%s<span class="muted small">%s</span></div><p>%s</p>%s</li>' % (
        't-neg' if c['tone'] == 'Negative' else 't-pos' if c['tone'] == 'Positive' else 't-neu', tag(c['type']), E(c['date']), E(c['text']),
        '<p class="small"><a href="%s" rel="nofollow noopener">%s</a></p>' % (E(src[c['source']]['url']), E(src[c['source']]['title'])) if c['source'] is not None else '')
        for c in rev['customers'])
    seen = [(t, sum(c['tone'] == t for c in rev['customers'])) for t in ('Positive', 'Negative', 'Mixed', 'Neutral')]
    tone = '<ul class="tones">%s</ul>' % ''.join('<li class="%s"><b>%d</b> %s</li>' % (
        {'Positive': 'up', 'Negative': 'dn'}.get(t, 'ev'), n, t.lower()) for t, n in seen if n) if rev['customers'] else ''
    customers = ('<section class="panel edcard" id="customers"><h2>What customers say</h2><p class="lede tight">%s</p>%s<ul class="crs">%s</ul>'
                 '<p class="muted small">%d entries above, each dated and linked; allegations stay allegations. <a href="../about.html">How we collect them</a></p></section>') % (
        E(rev['customers_intro']), tone, cust, len(rev['customers']))
    conf = '<section class="panel edcard essay" id="conflicts"><h2>Conflicts of interest</h2><div class="prose">%s</div></section>' % paras(rev['conflicts'])
    verdict = ('<section class="split" id="verdict"><div class="edsec good"><h2>%sStrengths</h2><ul>%s</ul></div>'
               '<div class="edsec bad"><h2>%sConcerns</h2><ul>%s</ul></div></section>') % (
        icon('plus'), ''.join('<li>%s</li>' % E(x) for x in rev['strengths']), icon('minus'), ''.join('<li>%s</li>' % E(x) for x in rev['concerns']))
    cards = tracked_cards(rev['slug'], ctx.get('cappers'), ctx.get('who'))
    check = ('<section class="panel edcard" id="before"><h2>Before you pay any handicapper</h2><ol class="chk">%s</ol>'
             '<p class="small more"><a href="../learn/scam-handicapper-red-flags.html">Scam red flags</a> · <a href="../learn/break-even-win-rate.html">Break even win rates</a></p></section>'
             '<section class="panel edcard probox"><div class="proh"><div><p class="plate-k">Independent records</p><h2>Compare %s with a tracked record</h2></div>'
             '<a class="btn" href="../cappers.html">Browse graded records free</a></div>%s<div class="procta"><p>Rankings and profiles are free. <b>Watchdog Pro</b> opens the full graded pick log with odds and post times, '
             'and compares up to four records side by side.</p><a class="btn pro" href="../pricing.html">See Watchdog Pro</a></div></section>') % (
        ''.join('<li>%s</li>' % E(x) for x in rev['checklist']), E(rev['name']), cards)
    faq = '<section class="panel edcard" id="faq"><h2>Common questions</h2><div class="faqs">%s</div></section>' % ''.join(
        '<details class="faq" open><summary>%s</summary><p>%s</p></details>' % (E(q), E(a)) for q, a in rev['faq'])
    rel = '<section class="edsec relsec"><h2>Related reviews</h2><div class="relrow">%s</div></section>' % ''.join(
        '<a class="rel" href="%s.html">%s<div><span>Review</span><b>%s</b><em>%s</em></div></a>' % (
            s, logo(s, names.get(s, s), logos, True), E(names.get(s, s)), E(labels.get(s) or '')) for s in rev['related'])
    sources = ('<section class="panel edcard srcpanel" id="sources"><h2>Sources</h2><ol class="src">%s</ol></section>') % ''.join(
        '<li><a href="%s" rel="nofollow noopener">%s</a> <span class="muted small">accessed %s</span></li>' % (E(s['url']), E(s['title']), E(s['accessed'])) for s in src)
    standards = ('<section class="panel edcard" id="standards"><h2>How we review, corrections and right of reply</h2><div class="prose">'
                 '<p>This review of %s rests on the %d sources listed above, last checked %s. %s can reply or send a correction through our '
                 '<a href="../contact.html">contact page</a>; changes are dated here. <a href="how-we-rate.html">How we rate a service</a> · <a href="../about.html">Our standards</a>.</p>'
                 '</div></section>') % (E(rev['name']), len(src), E(rev['checked']), E(rev['name']))
    side = ('<aside class="rside"><nav class="rtoc" aria-label="On this page"><p class="plate-k">On this page</p>%s</nav>'
            '<div class="sidepro"><p class="plate-k">Watchdog Pro</p><p>Graded records captured before the game starts. Check a handicapper before you pay one.</p>'
            '<a class="btn pro" href="../pricing.html">See Watchdog Pro</a></div></aside>') % ''.join('<a href="#%s">%s</a>' % (a, E(b)) for a, b in toc)
    body = hero + '<div class="rlayout">' + side + '<article class="rmain">' + answer + verdict + perf_section(rev, pf) + record + prices + guar + claims + customers + conf + check + ALERTS + faq + rel + sources + standards + '</article></div>'
    org = {'@type': 'Organization', 'name': 'Handicapper Watchdog', 'url': 'https://handicapperwatchdog.com/'}
    ld = {'@context': 'https://schema.org', '@graph': [
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Reviews', 'item': 'https://handicapperwatchdog.com/reviews/'},
            {'@type': 'ListItem', 'position': 3, 'name': rev['name'], 'item': url}]},
        {'@type': 'Article', 'headline': rev['title'], 'description': rev['description'], 'url': url, 'mainEntityOfPage': url,
         'datePublished': rev['checked_iso'], 'dateModified': rev['updated_iso'], 'author': org, 'publisher': org,
         'image': 'https://handicapperwatchdog.com/og-card.png',
         'about': {k: v for k, v in (('@type', 'Organization'), ('name', rev['name']), ('legalName', rev.get('legal_name'))) if v}}]}
    if rev.get('faq'):   # the same questions and answers shown in the "Common questions" section, word for word
        ld['@graph'].append({'@type': 'FAQPage', 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in rev['faq']]})
    html = document(1, 'reviews/index.html', rev['title'], rev['description'], url, body)
    html = html.replace('</head>', '<link rel="stylesheet" href="../review2.css%s">\n<script src="../review2.js%s" defer></script>\n<script type="application/ld+json">%s</script>\n</head>' % (
        ctx.get('v', ''), ctx.get('v', ''), json.dumps(ld, ensure_ascii=True).replace('<', '\\u003c')), 1)
    return html


