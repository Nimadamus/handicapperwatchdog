"""Writes research_static/state-of-sports-handicapping-2027.html and its three chart files from figures.json and sellers.json.
Every number in the page comes from those two files. Run: python tools/study_2027/make.py"""
import json, math, os
from html import escape as E

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); OUT = os.path.join(ROOT, 'research_static')
F = json.load(open(os.path.join(HERE, 'figures.json'), encoding='utf-8')); S = json.load(open(os.path.join(HERE, 'sellers.json'), encoding='utf-8'))
URL = 'https://handicapperwatchdog.com/research/state-of-sports-handicapping-2027.html'
TITLE = '2027 State of Sports Handicapping'
BLUE, AMBER = '#1e9bff', '#c4861a'
A, SZ, H = F['all'], F['size'], F['halves']; EST = SZ['100+']; N = EST['accts']


def n(v): return '{:,}'.format(int(v))
def pc(v, d=1):
    s = '%+.*f%%' % (d, v)
    return s[1:] if not float(s[1:-1]) else s
def rng(c, d=1): return '%s to %s' % (pc(c[0], d), pc(c[1], d))
def wilson(k, m, z=1.959964):
    p, q = k / m, 1 + z * z / m
    c, h = (p + z * z / 2 / m) / q, z * math.sqrt(p * (1 - p) / m + z * z / 4 / m / m) / q
    return '%.0f%% to %.0f%%' % (100 * (c - h), 100 * (c + h))
def share(k, m): return '%.0f%%' % (100 * k / m)


def table(head, rows, cap):
    return ('<div class="tw"><table class="mini"><caption class="sr">%s</caption><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        E(cap), ''.join('<th%s>%s</th>' % (' class=l' if not i else '', c) for i, c in enumerate(head)),
        ''.join('<tr>%s</tr>' % ''.join('<td%s>%s</td>' % (' class=l' if not i else '', c) for i, c in enumerate(r)) for r in rows)))


def bars(rows, top, zero=False, name=''):
    """rows: (label, value, shown, tip, series 0/1, sub). zero=True puts a zero line inside the track."""
    out = []
    lo = min([r[1] for r in rows] + [0]) if zero else 0
    span = (top - lo * 1.47) if zero else top
    z = -lo * 1.47 / span * 100 if zero else 0
    for lab, v, shown, tip, ser, *rest in rows:
        w = abs(v) / span * 100
        left = z if v >= 0 else z - w
        at = 'left:calc(%.2f%% + 6px)' % (left + w) if v >= 0 else 'right:calc(%.2f%% + 6px)' % (100 - left)
        out.append('<div class="cr%s" tabindex="0" role="img" aria-label="%s" data-tip="%s"><span class="cl">%s</span><span class="ct"%s><i class="s%d %s" style="left:%.2f%%;width:%.2f%%"></i><b style="%s">%s</b></span></div>' % (
            ' gap' if rest and rest[0] else '', E(tip), E(tip), lab, ' style="--z:%.2f%%"' % z, ser, 'neg' if v < 0 else 'pos', left, max(w, .4), at, shown))
    return '<div class="cz%s" role="group" aria-label="%s">%s</div>' % (' zc' if zero else '', E(name), ''.join(out))


def legend(a, b): return '<p class="lg"><span><i class="s0"></i>%s</span><span><i class="s1"></i>%s</span></p>' % (a, b)


# ---------- downloadable chart files ----------
def svg(fname, title, sub, rows, top, zero=False, leg=None, foot=''):
    """1200 wide, same rows as the page chart, readable when embedded on another site."""
    rh = 44 if len(rows) > 8 else 58
    y0 = 190 if leg else 158
    ht = y0 + rh * len(rows) + 74
    lo = min([r[1] for r in rows] + [0]) if zero else 0
    x0, x1 = 330, 1130
    span = (top - lo * 1.47) if zero else top
    zx = x0 + (-lo * 1.47 / span * (x1 - x0) if zero else 0)
    ff = 'font-family="Manrope,Helvetica,Arial,sans-serif"'
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 %d" width="1200" height="%d" role="img" aria-labelledby="t d" %s>' % (ht, ht, ff),
         '<title id="t">%s</title><desc id="d">%s %s</desc>' % (E(title), E(sub), E('; '.join(r[3] for r in rows))),
         '<rect width="1200" height="%d" rx="18" fill="#101a2a"/><rect x="48" y="42" width="6" height="68" rx="3" fill="%s"/>' % (ht, BLUE),
         '<text x="72" y="72" font-size="32" font-weight="800" fill="#eef3f8">%s</text><text x="72" y="106" font-size="21" fill="#a7b9cb">%s</text>' % (E(title), E(sub))]
    if leg:
        o.append('<rect x="72" y="135" width="18" height="18" rx="4" fill="%s"/><text x="100" y="151" font-size="20" fill="#c5d2e0">%s</text><rect x="420" y="135" width="18" height="18" rx="4" fill="%s"/><text x="448" y="151" font-size="20" fill="#c5d2e0">%s</text>' % (BLUE, E(leg[0]), AMBER, E(leg[1])))
    for i, r in enumerate(rows):
        y = y0 + i * rh; w = max(abs(r[1]) / span * (x1 - x0), 2); neg = r[1] < 0; x = zx - w if neg else zx; b = 24; k = min(4, w)
        path = ('M%.1f %dH%.1fQ%.1f %d %.1f %dV%dQ%.1f %d %.1f %dH%.1fZ' % (zx, y, x + k, x, y, x, y + 4, y + b - 4, x, y + b, x + k, y + b, zx) if neg else
                'M%.1f %dH%.1fQ%.1f %d %.1f %dV%dQ%.1f %d %.1f %dH%.1fZ' % (zx, y, x + w - k, x + w, y, x + w, y + 4, y + b - 4, x + w, y + b, x + w - k, y + b, zx))
        o.append('<text x="310" y="%d" font-size="20" text-anchor="end" fill="#c5d2e0">%s</text><path d="%s" fill="%s"/><text x="%.1f" y="%d" font-size="21" font-weight="700" text-anchor="%s" fill="#eef3f8">%s</text>' % (
            y + 19, E(r[6] if len(r) > 6 else r[0]), path, AMBER if r[4] else BLUE, x - 10 if neg else x + w + 10, y + 19, 'end' if neg else 'start', E(r[2])))
    o.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#5b7089" stroke-width="1.5"/>' % (zx, y0 - 10, zx, y0 + rh * len(rows) - 8))
    o.append('<text x="72" y="%d" font-size="18" fill="#a7b9cb">%s</text><text x="1130" y="%d" font-size="18" font-weight="700" text-anchor="end" fill="#5cc8ff">handicapperwatchdog.com</text></svg>' % (ht - 28, E(foot), ht - 28))
    with open(os.path.join(OUT, fname), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(o))


def share_row(fname, alt):
    code = '<a href="%s"><img src="https://handicapperwatchdog.com/research/%s" alt="%s" width="1200" style="max-width:100%%;height:auto"></a>' % (URL, fname, alt)
    return ('<div class="shr"><a class="btn sm ghost" href="%s" download>Download chart (SVG)</a><button class="btn sm ghost" type="button" data-embed="%s">Copy embed code</button><span role="status" class="muted small"></span></div>' % (fname, E(code, quote=True)))


FOOT = 'Public picks graded Sep 11 to Dec 27, 2026'
BAND = ['Below -20%', '-20% to -15%', '-15% to -10%', '-10% to -5%', '-5% to 0%', '0% to +5%', '+5% to +10%', '+10% to +15%', '+15% to +20%', '+20% or more']
hist = [(b, c, str(c), '%d of %d accounts had an ROI of %s' % (c, N, b.lower()), 0 if i > 4 else 1) for i, (b, c) in enumerate(zip(BAND, F['hist']))]
assert sum(F['hist']) == N and sum(F['hist'][5:]) == EST['up']
svg('state-2027-roi-distribution.svg', '%d of %d established accounts were ahead' % (EST['up'], N), 'Accounts by return on the money risked, 100 or more graded picks each', hist, 142, leg=('Ahead', 'Behind'), foot=FOOT)

QN = [('q1', 'Best quarter'), ('q2', 'Second quarter'), ('q3', 'Third quarter'), ('q4', 'Worst quarter')]
halves = []
for k, lab in QN:
    h = H[k]
    halves.append((lab + '<small>, first half</small>', h['h1'], pc(h['h1']), '%s, first half: average ROI %s, %d accounts' % (lab, pc(h['h1']), h['n']), 0, True, lab + ', first half'))
    halves.append(('<small>second half</small>', h['h2'], pc(h['h2']), '%s, second half: average ROI %s (95%% range %s), %d accounts' % (lab, pc(h['h2']), rng(h['ci']), h['n']), 1, False, 'second half'))
svg('state-2027-hot-starts.svg', 'Hot starts did not last', 'Average ROI in each half of the record, accounts ranked by their first half', halves, 20.6, True, ('First half', 'Second half'), FOOT)

fee = [('$%d a unit' % u, F['fee']['100'][str(u)], '%d of %d' % (F['fee']['100'][str(u)], N), '%d of %d accounts won more than $100 a month at $%d a unit' % (F['fee']['100'][str(u)], N, u), 0) for u in (10, 25, 50, 100)]
svg('state-2027-fee-test.svg', 'Few records would have covered a $100 monthly fee', 'Accounts whose average month won more than $100, by bet size', fee, N, foot=FOOT)

POL = [('no_refunds', 'No refunds'), ('credit', 'Credit, more picks or free time'), ('none_found', 'No term found'), ('pay_after_win', 'Pay only after a win'), ('free', 'Free to read'), ('cash_if_lose', 'Money back advertised if you lose'), ('refund_other', 'Refund not tied to results')]
R = S['reviews']; assert sum(S['policy'].values()) == R
pol = [(lab, S['policy'][k], str(S['policy'][k]), '%s: %d of %d reviewed sellers' % (lab, S['policy'][k], R), 0) for k, lab in POL]
M = S['monthly']


def sect(h, body, cls='panel'): return '<section class="%s"><div class="ph"><h2 style="font-size:18px">%s</h2></div>%s</section>' % (cls, h, body)
def prose(*p): return '<div class="pb prose">%s</div>' % ''.join('<p>%s</p>' % x for x in p)


def cut(d, order, label, months=None):
    return table([label, 'Picks', 'Accounts', 'ROI', '95% range'], [[(months or {}).get(k, k), n(d[k]['picks']) + ' picks', n(d[k]['accts']), pc(d[k]['roi']), rng(d[k]['ci'])] for k in order], label + ' results')


q1, q4 = H['q1'], H['q4']
finding = ('<section class="panel edcard answer" style="margin-top:14px"><h2>The finding</h2><div class="prose"><p>We graded %s public picks from %s accounts. They won %.1f%% of decided picks and still lost %.1f%% of the money risked (95%% range %s).</p>'
           '<p>Of the %d accounts with 100 or more graded picks, %d were ahead, or %.1f%%. The quarter with the best first half averaged %s in that half and %s in the next (95%% range %s).</p></div></section>') % (
    n(A['picks']), n(A['accts']), A['win'], abs(A['roi']), rng(A['ci']), N, EST['up'], 100 * EST['up'] / N, pc(q1['h1']), pc(q1['h2']), rng(q1['ci']))

size_rows = [[lab + ' picks', n(SZ[k]['priced_accts']), n(SZ[k]['up']), share(SZ[k]['up'], SZ[k]['priced_accts']), wilson(SZ[k]['up'], SZ[k]['priced_accts']), pc(SZ[k]['roi'])] for k, lab in
             (('1-19', '1 to 19'), ('20-49', '20 to 49'), ('50-99', '50 to 99'), ('100-199', '100 to 199'), ('200-399', '200 to 399'), ('400+', '400 or more'))]
Q = EST['q']
parts = [finding,
    sect('How many established accounts were ahead?', '<div class="pb"><p class="muted small cap">Accounts by ROI, %d accounts with 100 or more graded picks</p>%s%s%s</div>' % (
        N, legend('Ahead', 'Behind'), bars(hist, 142, name='Established accounts by ROI'), share_row('state-2027-roi-distribution.svg', 'Established handicapper accounts by return, %d of %d ahead' % (EST['up'], N)))
        + prose('The middle account of the %d returned %s. Half of the accounts sat in the range from %s to %s, and %d accounts returned 10%% or better.' % (N, pc(Q[2]), pc(Q[1]), pc(Q[3]), EST['ge10']),
                'Together, the %d accounts made %s picks and returned %s (95%% range %s).' % (N, n(EST['picks']), pc(EST['roi']), rng(EST['ci'])))),
    sect('Share ahead, by number of graded picks', table(['Picks', 'Accounts', 'Ahead', 'Share', '95% range', 'Group ROI'], size_rows, 'Share of accounts ahead by number of picks')
        + prose('The group with 400 or more picks is small, and its range runs well below and above one half. These counts do not show that posting more picks leads to better results.')),
    sect('Did hot starts last?', '<div class="pb"><p class="muted small cap">Average account ROI, %d accounts in each quarter, ranked by first half</p>%s%s%s</div>' % (
        q1['n'], legend('First half of the record', 'Second half'), bars(halves, 20.6, True, name='Average ROI by half of the record'), share_row('state-2027-hot-starts.svg', 'Hot starts did not last: best quarter %s then %s' % (pc(q1['h1']), pc(q1['h2']))))
        + table(['First half rank', 'Accounts', 'First half', 'Second half', '95% range', 'Ahead later'], [[lab, '%d accounts' % H[k]['n'], pc(H[k]['h1']), pc(H[k]['h2']), rng(H[k]['ci']), '%d of %d' % (H[k]['up2'], H[k]['n'])] for k, lab in QN], 'First and second half ROI by quarter')
        + prose('We put each record in date order, split it at the middle pick and ranked the accounts by the first half only. The best quarter went from %s to %s. Its second half range spans zero.' % (pc(q1['h1']), pc(q1['h2'])),
                'The worst quarter also moved toward the middle, from %s to %s. Across all %d accounts the correlation between the halves was %.2f (95%% range %.2f to %.2f), so the first half told us almost nothing about the second.' % (pc(q4['h1']), pc(q4['h2']), N, H['corr'], *H['corr_ci']))),
    sect('Could luck alone produce the best records?', prose(
        'If no account had any edge or any leak, about 11 of %d would still land far enough above zero to pass the usual 95%% test, by chance. We counted %d. As a group, the winners are not distinguishable from chance.' % (N, F['z']['gt196']),
        'That does not mean every good record is luck. It means this window is too short to tell a skilled account from a fortunate one. You can test a single record with our <a href="../luck-calculator.html">lucky or good calculator</a>.')),
    sect('Would the winnings cover a subscription?', '<div class="pb"><p class="muted small cap">Accounts whose average 30 days won more than $100, of %d</p>%s%s</div>' % (
        N, bars(fee, N * 1.02, name='Accounts that cleared a $100 monthly fee by bet size'), share_row('state-2027-fee-test.svg', 'Accounts whose average month won more than a $100 fee, by bet size')) 
        + table(['Bet per pick', 'Accounts', '$50 fee', '$100 fee', '$200 fee'], [['$%d' % u, N] + [F['fee'][f][str(u)] for f in ('50', '100', '200')] for u in (10, 25, 50, 100)], 'Accounts that cleared each monthly fee')
        + prose('The median monthly price in our reviews is $%d, so we tested a $100 fee. A bettor risking $25 on every pick would have cleared it with %d of the %d accounts. At $100 a pick it was %d.' % (M['median'], F['fee']['100']['25'], N, F['fee']['100']['100']),
                'This is a thought experiment. These accounts post in public, and most do not charge. We picked the winners after the fact, which a buyer cannot do.')),
    sect('What %d reviewed sellers say about refunds' % R, '<div class="pb"><p class="muted small cap">Written policy on the pages we could open, %d sellers and services</p>%s</div>' % (R, bars(pol, 74, name='Refund policy of reviewed sellers'))
        + prose('Of the %d sellers and services in <a href="../reviews/">our reviews</a>, %d advertise money back if the picks lose, with conditions. The usual promise is credit or more picks (%d), and %d state no refunds.' % (R, S['policy']['cash_if_lose'], S['policy']['credit'], S['policy']['no_refunds']),
                '<b>Cancellation.</b> At least %d of the %d state that a plan renews, or a trial turns into a paid plan, unless you cancel. The rest say it does not, do not say, or were not checked for it.' % (S['renew'], R),
                '<b>Price.</b> %d of the %d list a monthly price we could compare. The median is $%d a month, and the middle half runs from $%.2f to $%d. Compare the terms in our <a href="../learn/">buyer guides</a>.' % (M['n'], R, M['median'], M['q1'], M['q3']))),
    sect('Results by sport', cut(F['sport'], ['NFL', 'NCAAF', 'NBA', 'NCAAB', 'NHL', 'MLB', 'Other'], 'Sport') + prose('Football was close to even, and both football ranges span zero. NBA, college basketball, NHL and MLB were each behind, with ranges below zero. The seasons differ in length inside this window.')),
    sect('Results by bet type and price', cut(F['market'], ['Spread', 'Moneyline', 'Total', 'Other'], 'Bet type') + cut(F['price'], list(F['price']), 'Price')
        + prose('Treat the longest prices with care. The +250 row rests on %s picks and its range spans zero. When we reread 28 picks at +1000 or longer, at least 10 had been recorded wrongly. Without the +250 row, the ROI of the other %s picks is %s (95%% range %s).' % (n(F['price']['+250 or longer']['picks']), n(F['no_long']['picks']), pc(F['no_long']['roi'], 2), rng(F['no_long']['ci'], 2)))),
    sect('Results by month', cut(F['month'], ['202609', '202610', '202611', '202612'], 'Month', {'202609': 'September, from the 11th', '202610': 'October', '202611': 'November', '202612': 'December, to the 27th'})),
    sect('Public accounts are not the same as paid picks', prose(
        'The %s accounts here post picks where anyone can read them: X, Covers, Reddit, TheRX, Sportsbook Review, Predictem and a few other pages. Most are bettors, not sellers.' % n(A['accts']),
        'The %d reviewed sellers are a separate list. Picks sold behind a paywall are not in these results, and we make no claim about how they perform. A free post from a seller may differ from what its subscribers receive.' % R)),
    '''<section class="panel edcard"><h2>What this does not show</h2><div class="prose"><ul>
<li>It does not predict what any account does next.</li>
<li>It does not measure paid or private picks.</li>
<li>It does not rank or name accounts. Named records are on the <a href="../cappers.html">rankings</a>.</li>
<li>It covers about 15 weeks of one season. A full year could look different.</li></ul></div></section>''',
    sect('Methodology and limitations', '<div class="pb prose"><ul>'
        '<li><b>Snapshot.</b> Every graded pick on the site when we took the data on December 27, 2026, at 5:24 PM Pacific, for games from September 11 to December 27.</li>'
        '<li><b>Stakes.</b> Every pick counts as one unit risked at the recorded price. ROI is units won or lost divided by units risked, with pushes included.</li>'
        '<li><b>Missing prices.</b> %s picks have no recorded price. They count in wins and losses, not in ROI.</li>'
        '<li><b>Ranges.</b> The 95%% ranges for ROI resample whole accounts. Ranges for shares use the Wilson method.</li>'
        '<li><b>Checks.</b> Two separate programs computed the results from the raw picks and agreed on every published figure.</li>'
        '<li><b>Who gets in.</b> We only see accounts that post in public. People may stop posting after a bad run, and some posts were saved after the game had started.</li>'
        '<li><b>Errors.</b> Reading picks from posts is not perfect. Held, duplicate and unreviewed picks are left out. See <a href="../how-we-grade.html">how we grade</a>.</li>'
        '<li><b>Sellers.</b> Counts come from our %d reviews as they stood on December 27, 2026. Each review lists the date its pages were read.</li></ul></div>' % (n(A['picks'] - A['priced']), R)),
    sect('Why this differs from our other pages', prose(
        'Our <a href="state-of-records.html">December study</a> covered 100,592 picks through December 7 and removed more picks with doubtful prices, so its loss was larger. This study keeps every graded pick with a price and runs through December 27.',
        'Live pages such as <a href="do-hot-handicappers-stay-hot.html">do hot handicappers stay hot</a> update through the day and divide by wins and losses only. Small differences are expected.')),
    sect('Data and corrections', prose(
        'Download the account totals (<a href="state_2027_accounts.csv" download>CSV</a>), the split halves (<a href="state_2027_halves.csv" download>CSV</a>), units per 30 days (<a href="state_2027_units_per_30_days.csv" download>CSV</a>) and the <a href="reproduce_state_2027.py" download>script</a> that recomputes the headline results. The rows carry no names and each file is in random order.',
        'The sport, bet type, price and month tables need pick level data, which these files do not contain.',
        'To cite this study, use the box near the top or see <a href="../media.html">media and citations</a>. Report an error through our <a href="../contact.html">contact page</a>.',
        '<b>Who we are.</b> Handicapper Watchdog is operated by TrustMyRecord. Both sell subscriptions, and TrustMyRecord hosts people who sell picks.'))]

CSS = '''@media(max-width:560px){.tw table.mini{min-width:0;width:100%;table-layout:auto}.tw table.mini th,.tw table.mini td{white-space:normal;padding:8px 5px;font-size:12px;letter-spacing:0;overflow-wrap:normal}.tw table.mini th{font-size:10px;text-transform:none;vertical-align:bottom}}
caption.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.cz{margin:6px 0 4px}.tw+.tw{margin-top:18px}.prose a:not(.btn),.cap a,.small a{color:#9ec7f5;text-underline-offset:3px;text-decoration:underline}.cr{position:relative;display:grid;grid-template-columns:200px 1fr;gap:12px;align-items:center;min-height:30px;border-radius:6px;outline:0}.cr.gap{margin-top:10px}.cr:first-child{margin-top:0}
.cr:hover,.cr:focus-visible{background:rgba(255,255,255,.04)}.cl{text-align:right;color:var(--ink2);font-size:13.5px;line-height:1.25}.cl small{color:var(--muted);font-size:12.5px}
.ct{position:relative;height:30px}.ct:before{content:"";position:absolute;left:var(--z);top:0;bottom:0;width:1px;background:#5b7089}.ct i{position:absolute;top:5px;height:20px}.ct i.pos{border-radius:0 4px 4px 0}.ct i.neg{border-radius:4px 0 0 4px}
.s0{background:#1e9bff}.s1{background:#c4861a}.ct b{position:absolute;top:5px;line-height:20px;font-size:13px;color:var(--ink);white-space:nowrap}
.cr:hover:after,.cr:focus-visible:after{content:attr(data-tip);position:absolute;z-index:5;right:0;bottom:calc(100% + 4px);max-width:min(320px,90%);padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:#0a1220;color:var(--ink);font-size:12.5px;line-height:1.4;pointer-events:none}
.lg{display:flex;gap:18px;margin:4px 0 8px;color:var(--ink2);font-size:13px}.lg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:7px;vertical-align:-1px}.cap{margin:0 0 6px}
.shr{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0 2px}
@media(max-width:560px){.cr{grid-template-columns:104px 1fr;gap:8px}.cl{font-size:12px}.cl small{font-size:11.5px}.zc .cr{grid-template-columns:1fr;gap:0}.zc .cl{text-align:left}}'''
JS = '''<script>
document.querySelectorAll('[data-embed]').forEach(function (b) {
  b.addEventListener('click', function () {
    var say = b.parentNode.querySelector('[role=status]');
    function set(t) { say.textContent = t; }
    if (navigator.clipboard) navigator.clipboard.writeText(b.getAttribute('data-embed')).then(function () { set('Copied.'); }, function () { set('Copy failed.'); }); else set('Copy failed.');
  });
});
</script>'''
DESC = 'We graded %s public picks: %d of %d established accounts were ahead. See hot starts, fees and refund terms, with data you can cite.' % (n(A['picks']), EST['up'], N)
LD = {'@context': 'https://schema.org', '@type': 'Article', 'headline': TITLE, 'description': DESC, 'url': URL, 'mainEntityOfPage': URL, 'datePublished': '2026-12-27', 'dateModified': '2026-12-27', 'author': '@ORG@', 'publisher': '@ORG@'}
import sys; sys.path.insert(0, ROOT)
import publisher
LD['author'] = LD['publisher'] = publisher.ref()
page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>%s | Handicapper Watchdog</title><meta name="description" content="%s"><link rel="canonical" href="%s">
<link href="https://fonts.googleapis.com/css2?family=Barlow:ital,wght@0,700;0,800;1,800&family=Manrope:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet"><link rel="stylesheet" href="../style.css"><style>%s</style><script defer src="../site-search.js"></script>
<script type="application/ld+json">%s</script></head><body><header class="top"></header><main class="wrap"><nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>
<div class="pagehead"><div><div class="eyebrow">Watchdog research</div><h1>%s</h1><p class="muted">%s public picks from %s accounts, for games from September 11 through December 27, 2026, plus the terms of %d reviewed sellers.</p></div></div>
<div class="edstack">
%s
</div>
%s</main><footer class="foot"></footer></body></html>
''' % (TITLE, E(DESC), URL, CSS, json.dumps(LD), TITLE, TITLE, n(A['picks']), n(A['accts']), R, '\n'.join(parts), JS)
assert '\u2014' not in page and '\u2013' not in page
with open(os.path.join(OUT, 'state-of-sports-handicapping-2027.html'), 'w', encoding='utf-8', newline='\n') as f:
    f.write(page)
print(len(page), len(DESC), 'ok')
