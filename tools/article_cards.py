"""One share image (og:image, 1200x630) per /research/ and /learn/ page, drawn from that page's own figures.

build.py calls apply(site) as the last step over the built pages. Every page that still points at the site wide og-card.png
gets og/a-<folder>-<page>.png and an alt text that states the chart. Charts read the tables printed on the page, so the
picture can never disagree with the article. A page whose table is missing keeps the site wide card and the build says so.
  python tools/article_cards.py <built site> [out folder]     draws every card without touching the pages
"""
import glob
import html as _html
import json
import math
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = 'https://handicapperwatchdog.com/'
S = 2  # drawn at double size, then reduced, so edges and type are smooth
W, H = 1200, 630
FONT = {'h': 'BarlowCondensed-800', 'n': 'BarlowCondensed-700', 'b': 'Barlow-700', 't': 'Barlow-500'}
DARK = dict(bg='#0B1422', ink='#F2F6FA', mut='#A9BACB', grid='#22344B', tile='#15243A', up='#2FA8D8', dn='#E0692F', hi='#F3C64B', brand='#4DB4FF')
PAPER = dict(bg='#F6F3EC', ink='#14202E', mut='#4E5B69', grid='#D8D2C4', tile='#EAE5D9', up='#1668B8', dn='#C4501B', hi='#8A6100', brand='#1668B8')
_fonts = {}


def font(kind, size):
    from PIL import ImageFont
    key = (kind, round(size * S))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(os.path.join(_HERE, 'fonts', FONT[kind] + '.ttf'), key[1])
    return _fonts[key]


def num(s):
    """'-2.5%', 'plus 0.3%', '1,463', '$10,000' to a float."""
    s = str(s).replace('minus ', '-').replace('plus ', '+').replace('\u2212', '-').replace(',', '').replace('$', '')
    m = re.search(r'[+-]?\d+(?:\.\d+)?', s)
    if not m:
        raise ValueError('no number in %r' % s)
    return float(m.group(0))


def nums(s):
    return [float(x.replace(',', '')) for x in re.findall(r'[+-]?\d[\d,]*(?:\.\d+)?', str(s).replace('\u2212', '-'))]


def sg(v, d=1, unit=''):
    t = '{:,.{d}f}'.format(abs(v), d=d)
    return (('+' if v > 0 else '\u2212') if float(t.replace(',', '')) else '') + t + unit


class Card:
    def __init__(self, title, kicker, foot, th):
        from PIL import Image, ImageDraw
        self.th, self.boxes = th, []
        self.im = Image.new('RGB', (W * S, H * S), th['bg'])
        self.d = ImageDraw.Draw(self.im)
        self.rect(0, 0, W, 8, th['brand'])
        x = 56
        try:
            m = Image.open(os.path.join(os.path.dirname(_HERE), 'shield.webp')).convert('RGBA')
            m = m.resize((round(m.width * 42 * S / m.height), 42 * S), Image.LANCZOS)
            self.im.paste(m, (x * S, 30 * S), m)
            x += m.width // S + 12
        except Exception:
            pass
        self.text(x, 51, 'HANDICAPPER WATCHDOG', 'n', 27, 'ink')
        self.text(W - 56, 51, kicker, 'n', 27, 'mut', 'r')
        size = 74
        lines = self.wrap(title, 'h', size)
        while len(lines) > 1 and size > 58:   # one big line when it fits, else two
            size -= 2
            lines = self.wrap(title, 'h', size)
        if len(lines) > 2:
            raise ValueError('headline too long: ' + title)
        y = 120 if len(lines) == 1 else 113
        for i, t in enumerate(lines):
            self.text(56, y + i * size * .92, t, 'h', size, 'ink')
        self.top = 172 if len(lines) == 1 else 213
        self.rect(56, 576, W - 56, 577.5, th['grid'])
        self.text(56, 600, foot, 't', 21, 'mut', width=800)
        self.text(W - 56, 600, 'handicapperwatchdog.com', 'b', 21, 'brand', 'r')

    def col(self, c):
        return self.th.get(c, c)

    def size(self, t, kind, size):
        return self.d.textlength(t, font=font(kind, size)) / S

    def wrap(self, t, kind, size, width=W - 112):
        out, cur = [], ''
        for w in t.split():
            if cur and self.size(cur + ' ' + w, kind, size) > width:
                out.append(cur)
                cur = w
            else:
                cur = (cur + ' ' + w).strip()
        return out + [cur]

    def text(self, x, y, t, kind, size, col, a='l', width=None):
        """y is the middle of the line. Text that would leave the card or touch other text stops the card."""
        while width and size > 19 and self.size(t, kind, size) > width:
            size -= 1
        w = self.size(t, kind, size)
        x0 = x - (0 if a == 'l' else w if a == 'r' else w / 2)
        box = (x0, y - size * .36, x0 + w, y + size * .36)
        if x0 < 20 or x0 + w > W - 20 or box[1] < 8 or box[3] > H - 6:
            raise ValueError('text leaves the card: %r' % t)
        for b, other in self.boxes:
            if box[0] < b[2] - 1 and b[0] < box[2] - 1 and box[1] < b[3] - 1 and b[1] < box[3] - 1:
                raise ValueError('text overlaps: %r on %r' % (t, other))
        self.boxes.append((box, t))
        self.d.text((x0 * S, y * S), t, font=font(kind, size), fill=self.col(col), anchor='lm')

    def rect(self, x0, y0, x1, y1, col, r=0):
        if x1 <= x0 or y1 <= y0:
            return
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
        self.d.rounded_rectangle([x0 * S, y0 * S, max(x0 * S, x1 * S - 1), max(y0 * S, y1 * S - 1)], radius=r * S, fill=self.col(col))

    def line(self, pts, col, w=2):
        p = [(x * S, y * S) for x, y in pts]
        self.d.line(p, fill=self.col(col), width=round(w * S), joint='curve')

    def dash(self, x0, y0, x1, y1, col, w=2):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) // 12))
        for i in range(n):
            a, b = i / n, (i + .55) / n
            self.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a), (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)], col, w)

    def dot(self, x, y, r, col, ring=True):
        if ring:
            self.d.ellipse([(x - r - 2) * S, (y - r - 2) * S, (x + r + 2) * S, (y + r + 2) * S], fill=self.col('bg'))
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=self.col(col))

    def save(self, path):
        from PIL import Image
        self.im.resize((W, H), Image.LANCZOS).save(path, optimize=True)

    # ---------- parts ----------
    def hero(self, big, cap, col='ink', x=56, w=330):
        """A large figure on the left with up to four short lines under it; the chart takes the rest."""
        size = 150
        while self.size(big, 'h', size) > w:
            size -= 2
        y = self.top + 40 + 60
        self.text(x, y, big, 'h', size, col)
        for i, t in enumerate(cap):
            self.text(x, y + size * .36 + 38 + i * 34, t, 'b' if i == 0 else 't', 27, 'ink' if i == 0 else 'mut', width=w + 20)

    def rows(self, n, y0=None, y1=560):
        y0 = y0 or self.top + 8
        step = (y1 - y0) / n
        return [y0 + step * (i + .5) for i in range(n)], step

    def hbars(self, data, fmt, x0=440, x1=1144, lab=190, head=None, y1=560):
        """data: (label, value, colour or None). Bars grow from one zero line, so losses run left."""
        y0 = self.top + 8
        if head:
            self.text(x0, y0 + 12, head, 't', 24, 'mut', width=x1 - x0)
            y0 += 34
        ys, step = self.rows(len(data), y0, y1)
        size = min(31, step * .62)
        vw = max(self.size(fmt(v), 'n', size + 3) for _l, v, _c in data) + 14
        lo, hi = min(0, min(v for _l, v, _c in data)), max(0, max(v for _l, v, _c in data))
        a, b = x0 + lab + (vw if lo < 0 else 0), x1 - (vw if hi > 0 else 0)
        sc = (b - a) / (hi - lo)
        z = a - lo * sc
        for (label, v, c), y in zip(data, ys):
            self.text(x0, y, label, 'b', size - 3, 'ink', width=lab - 12)
            c = c or ('up' if v >= 0 else 'dn')
            h = min(30, step * .56)
            self.rect(min(z, z + v * sc), y - h / 2, max(z, z + v * sc), y + h / 2, c, 4)
            self.text(z + v * sc + (10 if v >= 0 else -10), y, fmt(v), 'n', size + 3, 'ink', 'l' if v >= 0 else 'r')
        self.rect(z - 1, ys[0] - step / 2, z + 1, ys[-1] + step / 2, 'mut')

    def ranges(self, data, ref, reflab, fmt, x0=440, x1=1144, lab=190, head=None, side=None):
        """data: (label, low, mid or None, high). ref: the vertical line every range is read against."""
        y0 = self.top + 8
        if head:
            self.text(x0, y0 + 12, head, 't', 24, 'mut', width=x1 - x0)
            y0 += 34
        ys, step = self.rows(len(data), y0, 532)
        size = min(30, step * .6)
        lw = max(self.size(fmt(d[1]), 'n', size) for d in data) + 14
        rw = max(self.size(fmt(d[3]), 'n', size) for d in data) + 14
        lo, hi = min([ref] + [d[1] for d in data]), max([ref] + [d[3] for d in data])
        a, b = x0 + lab + lw, x1 - rw
        px = lambda v: a + (v - lo) / (hi - lo) * (b - a)
        self.dash(px(ref), y0, px(ref), 536, 'mut', 2)
        self.text(px(ref), 552, reflab, 't', 22, 'mut', 'c')
        for (label, l, m, h), y in zip(data, ys):
            self.text(x0, y, label, 'b', size - 3, 'ink', width=lab - 12)
            self.rect(px(l), y - 7, px(h), y + 7, 'up', 7)
            if m is not None:
                self.dot(px(m), y, 9, 'hi')
            for a_, b_ in ((px(l) - 16 - self.size(fmt(l), 'n', size), px(l) - 8), (px(h) + 8, px(h) + 16 + self.size(fmt(h), 'n', size))):
                self.rect(a_, y - size * .45, b_, y + size * .45, 'bg')
            self.text(px(l) - 12, y, fmt(l), 'n', size, 'ink', 'r')
            self.text(px(h) + 12, y, fmt(h), 'n', size, 'ink')

    def tiles(self, items, cols, y0=None, y1=556, big=None):
        """items: (head, line, line). A labelled grid for pages that hold steps instead of a table."""
        y0 = y0 or self.top + 12
        rows = -(-len(items) // cols)
        gap = 16
        tw, th = (W - 112 - gap * (cols - 1)) / cols, (y1 - y0 - gap * (rows - 1)) / rows
        for i, it in enumerate(items):
            x, y = 56 + (i % cols) * (tw + gap), y0 + (i // cols) * (th + gap)
            self.rect(x, y, x + tw, y + th, 'tile', 12)
            self.rect(x, y + 14, x + 6, y + th - 14, 'brand', 3)
            n = len(it)
            mid = y + th / 2 - (n - 1) * 16
            self.text(x + 28, mid, it[0], 'n', big or 38, 'ink', width=tw - 48)
            for k, t in enumerate(it[1:]):
                self.text(x + 28, mid + (big or 0) * .35 + 40 + k * 32, t, 't', 25, 'mut', width=tw - 48)


# ---------- reading the built page ----------
class Page:
    def __init__(self, path, site):
        self.site, self.name = site, os.path.basename(path)[:-5]
        self.key = os.path.basename(os.path.dirname(path)) + '/' + self.name
        with open(path, encoding='utf-8', newline='') as f:
            self.html = f.read()
        m = re.search(r'<main.*?</main>', self.html, re.S)
        body = re.sub(r'<(script|style|svg).*?</\1>', '', m.group(0) if m else self.html, flags=re.S)
        self.tables = [[[_clean(c) for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', r, re.S)] for r in re.findall(r'<tr.*?</tr>', t, re.S)]
                       for t in re.findall(r'<table.*?</table>', body, re.S)]
        self.body = _clean(body)

    def table(self, *heads):
        """The first table whose header row holds every one of these column names, as dicts keyed by those names."""
        for t in self.tables:
            if t and all(h in t[0] for h in heads):
                return [dict(zip(t[0], r)) for r in t[1:] if len(r) == len(t[0])]
        raise ValueError('no table with columns %s' % (heads,))

    def find(self, pattern):
        m = re.search(pattern, self.body)
        if not m:
            raise ValueError('text not found: ' + pattern)
        return m.groups()


def _clean(s):
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


_CARDS = {}


def page(key):
    def add(fn):
        _CARDS[key] = fn
        return fn
    return add


def guide(title, foot='Free guide with the full math', th=PAPER):
    return Card(title, 'GUIDE', foot, th)


def study(title, foot, th=DARK):
    return Card(title, 'RESEARCH', foot, th)


# ---------- guides ----------
@page('learn/break-even-win-rate')
def _(p):
    want = ('-200', '-150', '-110', '-105')
    t = {r['Price']: num(r['Break even']) for r in p.table('Price', 'Decimal', 'Break even')}
    c = guide('How often must you win just to break even?')
    c.hero('%.2f%%' % t['-110'], ['The number to beat', 'at the standard price', 'of -110'], 'up')
    c.hbars([(k, t[k], 'hi' if k == '-110' else 'up') for k in want], lambda v: '%.2f%%' % v, lab=110, head='Win rate needed at each price')
    return c, 'Break even win rate by price: ' + ', '.join('%s needs %.2f%%' % (k, t[k]) for k in want) + '.'


@page('learn/closing-line-value')
def _(p):
    rows = p.table('Bets', 'Typical swing in average CLV', 'Typical swing in ROI')
    c = guide('Closing line value shows skill before profit does')
    r = next(x for x in rows if x['Bets'] == '100')
    a, b = num(r['Typical swing in average CLV']), num(r['Typical swing in ROI'])
    c.hbars([('Closing line value', a, 'up'), ('ROI', b, 'dn')], lambda v: '\u00b1%.1f pts' % v, x0=56, lab=250, head='Typical luck swing after 100 bets, in percentage points', y1=440)
    c.text(56, 500, 'Less luck in the number means fewer bets before it tells you something.', 'b', 31, 'ink', width=1080)
    return c, 'After 100 bets luck moves average closing line value by about %.1f points and ROI by about %.1f points.' % (a, b)


@page('learn/consumer-disputes')
def _(p):
    p.find(r'(\$20 cash wager at \+150 was marked void).*?\$20 returned.*?return \$50 including the stake.*?in question is \$30')
    c = guide('Bet settled wrong? Know what you are owed', 'Worked example from the guide')
    c.hero('$30', ['Still in question', 'on one $20 bet at +150', 'marked void'], 'dn')
    c.hbars([('A win returns', 50, 'up'), ('You received', 20, 'mut'), ('In dispute', 30, 'dn')], lambda v: '$%d' % v, lab=200)
    return c, 'Worked example: a $20 bet at +150 marked void. A win returns $50, you received $20, so $30 is in dispute.'


@page('learn/free-sports-picks-vs-paid-picks')
def _(p):
    bad, n = map(int, p.find(r'(\d+) of (\d+) services are Not verified'))
    month = next(r for r in p.table('Price', 'Middle price') if r['Price'] == 'One month')['Middle price']
    c = guide('Paid picks: can you even check the record?', 'Pick services we reviewed')
    c.hero('%d of %d' % (bad, n), ['services: Not verified', 'Middle monthly price: ' + month], 'dn')
    cols = 25
    r, step = 9, 27.5
    for i in range(n):
        c.dot(478 + (i % cols) * step, c.top + 46 + (i // cols) * 38, r, 'dn' if i < bad else 'up', False)
    y = c.top + 46 + -(-n // cols) * 38 + 14
    c.dot(478, y, 9, 'dn', False)
    c.text(498, y, 'Not verified: %d' % bad, 'b', 27, 'ink')
    c.dot(768, y, 9, 'up', False)
    c.text(788, y, 'All others: %d' % (n - bad), 'b', 27, 'ink')
    return c, '%d of the %d pick services we reviewed are Not verified. The middle monthly price is %s.' % (bad, n, month)


@page('learn/how-to-verify-a-handicapper-record')
def _(p):
    steps = [re.sub(r'^\d+\. ', '', r['Step']) for r in p.table('Step', 'What to ask for')]
    c = guide('%d checks before you believe any record' % len(steps), 'The full checklist is free')
    text = {'Times': 'Posted before the game', 'Full log': 'Every pick, losers too', 'Odds': 'Price and sportsbook', 'Stake': 'Unit size set first',
            'Recount': 'Add it up yourself', 'Sample': '100 picks at the least', 'Grader': 'Who kept the score?'}
    c.tiles([('%d. %s' % (i + 1, s), text[s]) for i, s in enumerate(steps)] + [('Fail one?', 'Do not pay')], 4)
    return c, 'Checks before you believe a record: ' + ', '.join(s.lower() for s in steps) + '.'


@page('learn/index')
def _(p):
    c = guide('Think before you buy a pick. Start here.', 'Free guides, no account needed')
    c.tiles([('Is the record real?', 'Seven checks to run'), ('Is it just luck?', 'Sample size in plain words'), ('Is the fee worth it?', 'Do the math first'),
             ('Is it a scam?', 'Know the red flags'), ('What is a unit?', 'Units and ROI explained'), ('What must I win?', 'Break even at any price')], 3)
    return c, 'Sports betting guides: check a record, sample size, fees, scam red flags, units and ROI, break even win rates.'


@page('learn/sample-size')
def _(p):
    rows = [r for r in p.table('Picks', 'Chance a no edge bettor shows +10% ROI or better') if r['Picks'] in ('50', '100', '250')]
    k = 'Chance a no edge bettor shows +10% ROI or better'
    vals = [(r['Picks'] + ' picks', num(r[k])) for r in rows]
    c = guide('How many picks until a record means something?')
    c.hero('%d%%' % vals[1][1], ['chance of luck alone', 'showing +10% ROI', 'after 100 picks'], 'dn')
    c.hbars([(a, v, 'dn') for a, v in vals], lambda v: '%d%%' % v, lab=150, head='Chance a bettor with no edge shows +10% ROI or better')
    return c, 'Chance a bettor with no edge shows +10% ROI or better: ' + ', '.join('%d%% after %s' % (v, a) for a, v in vals) + '.'


@page('learn/scam-handicapper-red-flags')
def _(p):
    p.find(r'(hook, proof, close and keep you paying)')
    c = guide('The pick seller script runs in four steps', 'All the warning signs are in the guide')
    y0, y1 = c.top + 30, 530
    for i, (a, b, d) in enumerate((('Hook', 'A free lock or a', 'hot streak'), ('Proof', 'Winning slips,', 'no full log'), ('Close', 'A countdown and', 'a guarantee'), ('Keep paying', 'Lost? Take more', 'picks, not cash'))):
        x = 56 + i * 276
        c.d.polygon([(px * S, py * S) for px, py in ((x, y0), (x + 230, y0), (x + 260, (y0 + y1) / 2), (x + 230, y1), (x, y1), (x + (30 if i else 0), (y0 + y1) / 2))],
                    fill=c.col('dn' if i == 3 else 'tile'))
        ink, mut = ('#FFFFFF', '#FFFFFF') if i == 3 else ('ink', 'mut')
        c.text(x + 46, y0 + 56, str(i + 1), 'h', 62, ink)
        c.text(x + 46, y0 + 128, a, 'n', 38, ink, width=184)
        c.text(x + 46, y0 + 176, b, 't', 25, mut, width=186)
        c.text(x + 46, y0 + 208, d, 't', 25, mut, width=186)
    return c, 'The four step script pick sellers follow: hook, proof, close, keep you paying.'


@page('learn/should-you-pay-for-sports-picks')
def _(p):
    r = next(x for x in p.table('Monthly fee', 'At 2% ROI') if x['Monthly fee'] == '$100')
    ks = ('1%', '2%', '4%', '6%')
    c = guide('What a $100 a month pick service must earn')
    c.hero(r['At 2% ROI'], ['in bets every month', 'just to cover the fee', 'at a 2% edge'], 'dn')
    c.hbars([(k + ' ROI', num(r['At %s ROI' % k]), 'hi' if k == '2%' else 'up') for k in ks], lambda v: '${:,.0f}'.format(v), lab=130, head='Total bets needed each month to pay back $100')
    return c, 'Total monthly bets needed to pay back a $100 fee: ' + ', '.join('%s at %s ROI' % (r['At %s ROI' % k], k) for k in ks) + '.'


@page('learn/sports-handicapper-guarantees-explained')
def _(p):
    rows = p.table('What the terms say', 'Services', 'Share')
    n = {r['What the terms say']: int(num(r['Services'])) for r in rows}
    a, b = n['No refunds'], n['Credit, more picks or free time']
    c = guide('"Guaranteed picks" rarely means a refund', 'Terms published by the services we reviewed')
    c.hbars([('No refunds', a, 'dn'), ('Credit or more picks', b, 'dn'), ('No term found', n['No guarantee or refund term found'], 'mut'), ('Pay only after a win', n['Pay only after a win'], 'up')],
            lambda v: '%d' % v, x0=56, lab=300, head='Number of services by what their terms say')
    return c, 'Pick service terms: %d allow no refunds and %d give credit, more picks or free time instead of cash.' % (a, b)


@page('learn/sportsbook-restrictions')
def _(p):
    p.find(r'(\$100 requested, \$15 accepted)')
    c = guide('Bet limited? Find out which of these four it is', 'Each one leaves a different record')
    c.tiles([('Refused wager', 'You asked for $100,', 'the book took $15'), ('Personal safety limit', 'A cap set on your', 'own account'),
             ('Verification hold', 'The book wants to', 'confirm who you are'), ('Disputed settlement', 'The bet stood, the', 'result is in question')], 2)
    return c, 'Four different sportsbook restrictions: a refused wager, a personal safety limit, a verification hold and a disputed settlement.'


@page('learn/units-and-roi')
def _(p):
    rows = p.table('Record', 'Graded picks', 'Units', 'ROI')
    big = max(rows, key=lambda r: num(r['ROI']))
    c = guide('Units and ROI: two numbers that settle it', 'Real graded records from the guide')
    c.hbars([('%s picks, %s units' % (r['Graded picks'], sg(num(r['Units']), 2)), num(r['ROI']), None) for r in rows], lambda v: sg(v, 1, '%'),
            x0=56, lab=370, head='ROI of four real records')
    return c, 'Four real records by ROI: ' + ', '.join('%s picks %s' % (r['Graded picks'], r['ROI']) for r in rows) + '.'


@page('learn/variance-and-risk')
def _(p):
    p.find(r'(Ledger A falls \$40 from \$100, or 40%)')
    a, b = [100], [100]
    for w in [0] * 4 + [1] * 6:
        a.append(a[-1] + (10 if w else -10))
    for w in [1, 0] * 4 + [1, 1]:
        b.append(b[-1] + (10 if w else -10))
    c = guide('Same picks, same profit. One of them fell 40%.', 'Hypothetical ledgers from the guide: six $10 wins, four $10 losses')
    x0, x1, y0, y1 = 130, 860, c.top + 30, 540
    X, Y = lambda i: x0 + (x1 - x0) * i / 10, lambda v: y1 - (v - 50) / 80 * (y1 - y0)
    for v in (60, 80, 100, 120):
        c.rect(x0, Y(v) - .7, x1, Y(v) + .7, 'grid')
        c.text(x0 - 14, Y(v), '$%d' % v, 't', 23, 'mut', 'r')
    c.line([(X(i), Y(v)) for i, v in enumerate(b)], 'up', 4)
    c.line([(X(i), Y(v)) for i, v in enumerate(a)], 'dn', 4)
    c.dot(X(4), Y(60), 9, 'dn')
    c.text(X(4) + 20, Y(56), 'Down 40%', 'n', 30, 'ink')
    c.dot(X(10), Y(120), 9, 'ink')
    c.text(888, Y(120), 'Both finish at $120', 'n', 30, 'ink', width=270)
    for y, col, t in ((330, 'dn', 'Losses came first'), (376, 'up', 'Losses spread out')):
        c.rect(888, y - 3, 916, y + 3, col, 3)
        c.text(928, y, t, 'b', 25, 'ink', width=220)
    return c, 'Two hypothetical ledgers with the same ten bets both finish at $120. One fell 40% on the way because its losses came first.'


@page('learn/verified-handicapper-records')
def _(p):
    p.table('Question', 'A good answer', 'A warning answer')
    c = guide('"Verified" by whom? Ask these three questions')
    y0 = c.top + 14
    c.text(450, y0 + 10, 'GOOD ANSWER', 'n', 26, 'up')
    c.text(815, y0 + 10, 'WARNING', 'n', 26, 'dn')
    for i, (q, g, b) in enumerate((('Who keeps the record?', 'One the seller does not pay', '"We do"'), ('Where are picks posted?', 'In public, before the game', 'A private group'), ('Can I see every pick?', 'Yes, losses included', 'Members only'))):
        y = y0 + 40 + i * 100
        c.rect(56, y, 1144, y + 86, 'tile', 10)
        c.text(80, y + 43, q, 'b', 28, 'ink', width=340)
        c.rect(430, y + 18, 435, y + 68, 'up', 2)
        c.text(450, y + 43, g, 't', 27, 'ink', width=330)
        c.rect(795, y + 18, 800, y + 68, 'dn', 2)
        c.text(815, y + 43, b, 't', 27, 'ink', width=310)
    return c, 'Three questions for a verified record: who keeps it, where the picks are posted, and whether every pick can be seen.'


@page('learn/what-bettors-say-about-handicappers')
def _(p):
    n, a, b, m = map(int, p.find(r'Of the (\d+) reviews we read, (\d+) were positive, (\d+) were negative and (\d+) were mixed'))
    if a + b + m != n:
        raise ValueError('review counts do not add up')
    c = guide('We read %d buyer reviews of pick sellers' % n, 'Reviews show who writes reviews, not who wins')
    x0, x1, y = 56, 1144, c.top + 110
    w = x1 - x0
    xa, xb = x0 + w * a / n, x0 + w * (a + m) / n
    c.rect(x0, y, xa - 2, y + 110, 'up', 6)
    c.rect(xa, y, xb - 2, y + 110, 'mut')
    c.rect(xb, y, x1, y + 110, 'dn', 6)
    c.text(x0, y - 44, '%d positive' % a, 'h', 60, 'ink')
    c.text(x1, y - 44, '%d negative' % b, 'h', 60, 'ink', 'r')
    c.text(xb, y + 138, '%d mixed' % m, 't', 24, 'mut', 'c')
    c.text(56, y + 200, 'The most common complaint: a hot record went cold right after they paid.', 'b', 31, 'ink', width=1080)
    return c, '%d customer reviews of pick sellers: %d positive, %d negative, %d mixed.' % (n, a, b, m)


# ---------- research ----------
@page('research/favorites-vs-underdogs')
def _(p):
    names = (('Heavy favorite', 'Heavy favorites'), ('Moderate favorite', 'Mid favorites'), ('Short favorite', 'Short favorites'), ('Even money', 'Even money'), ('Small underdog', 'Small dogs'), ('Underdog', 'Bigger dogs'))
    rows = p.table('Odds group', 'ROI', '95% CI')
    data = []
    for k, lab in names:
        r = next(x for x in rows if x['Odds group'].split(' (')[0] == k)
        lo, hi = nums(r['95% CI'].replace(' to ', ' '))
        data.append((lab, lo, num(r['ROI']), hi))
    c = study('Favorites or underdogs: which ones made money?', 'Pooled public picks, 95% range around each ROI')
    c.ranges(data, 0, 'Break even', lambda v: sg(v, 1, '%'), x0=56, lab=230, head='ROI by price (dot) and its 95% range (bar)')
    return c, 'ROI by odds group: ' + ', '.join('%s %s' % (d[0].lower(), sg(d[2], 1, '%')) for d in data) + '.'


@page('research/hot-hand')
def _(p):
    r = {x['Number']: num(x['A']) for x in p.table('Number', 'A', 'B', 'Status')}
    o, n, al = r['top quartile Oct ROI'], r['top quartile Nov ROI'], r['all Nov ROI']
    c = study("October's best records. Then came November.", 'Top quarter of accounts by October ROI, pooled')
    x0, x1, y0, y1 = 420, 860, c.top + 40, 500
    Y = lambda v: y1 - (v + 6) / 27 * (y1 - y0)
    c.dash(200, Y(0), 1000, Y(0), 'mut')
    c.text(190, Y(0), 'Break even', 't', 24, 'mut', 'r')
    for x, t in ((x0, 'OCTOBER'), (x1, 'NOVEMBER')):
        c.text(x, 548, t, 'n', 28, 'mut', 'c')
    c.line([(x0, Y(o)), (x1, Y(n))], 'dn', 7)
    c.dot(x0, Y(o), 13, 'up')
    c.dot(x1, Y(n), 13, 'dn')
    c.text(x0 - 28, Y(o), sg(o, 1, '%'), 'h', 88, 'ink', 'r')
    c.text(x1 + 28, Y(n) + 22, sg(n, 1, '%'), 'h', 88, 'ink')
    return c, 'The top quarter of accounts by October ROI went from %s in October to %s in November.' % (sg(o, 1, '%'), sg(n, 1, '%'))


@page('research/index')
def _(p):
    with open(os.path.join(p.site, 'data', 'index.json'), encoding='utf-8') as f:
        rows = [r for r in json.load(f)['cappers'] if r.get('picks', 0) >= 100 and r.get('roi') is not None]
    up = sum(1 for r in rows if r['units'] > 0)
    c = study('Every dot is a real graded record', '%d accounts with 100 or more graded picks' % len(rows))
    x0, x1, y0, y1 = 130, 1144, c.top + 26, 532
    lim = max(20, max(abs(r['roi']) for r in rows)) * 1.04
    top = max(r['picks'] for r in rows)
    X = lambda v: x0 + (math.log(v) - math.log(100)) / (math.log(top) - math.log(100)) * (x1 - x0 - 16) + 6
    Y = lambda v: (y0 + y1) / 2 - v / lim * (y1 - y0) / 2
    c.rect(x0, Y(0) - 1, x1, Y(0) + 1, 'mut')
    for v in (-20, 0, 20):
        c.text(x0 - 14, Y(v), sg(v, 0, '%'), 't', 23, 'mut', 'r')
    for v in (100, 250, 500, 1000):
        if v < top * .92:
            c.text(X(v) + (0 if v > 100 else 30), 554, '{:,} picks'.format(v), 't', 22, 'mut', 'c')
    for r in rows:
        c.dot(X(r['picks']), Y(r['roi']), 5, 'up' if r['units'] > 0 else 'dn', False)
    c.dot(760, c.top + 16, 7, 'up', False)
    c.text(776, c.top + 16, '%d ahead' % up, 'b', 27, 'ink')
    c.dot(930, c.top + 16, 7, 'dn', False)
    c.text(946, c.top + 16, '%d not ahead' % (len(rows) - up), 'b', 27, 'ink')
    return c, 'ROI and number of picks for %d accounts with 100 or more graded picks. %d are ahead.' % (len(rows), up)


@page('research/odds-and-profit')
def _(p):
    rows = p.table('Price taken', 'Picks', 'Won', 'Needed', 'ROI')
    pick = [rows[0], rows[1], rows[3], rows[-1]]
    c = study('A high win rate is not the same as profit', 'Every graded public pick, by price taken')
    y0 = c.top + 10
    c.dot(70, y0 + 12, 9, 'hi', False)
    c.text(88, y0 + 12, 'Won', 'b', 25, 'ink')
    c.rect(168, y0 - 2, 174, y0 + 26, 'ink', 2)
    c.text(186, y0 + 12, 'Needed to break even', 'b', 25, 'ink')
    c.text(1144, y0 + 12, 'ROI', 'b', 25, 'ink', 'r')
    ys, step = c.rows(4, y0 + 36, 566)
    a, b = 300, 920
    X = lambda v: a + (v - 25) / 55 * (b - a)
    for r, y in zip(pick, ys):
        w, n, roi = num(r['Won']), num(r['Needed']), num(r['ROI'])
        c.text(56, y, r['Price taken'], 'b', 28, 'ink', width=230)
        c.rect(X(25), y - 5, X(w), y + 5, 'grid', 5)
        c.rect(X(n) - 3, y - 19, X(n) + 3, y + 19, 'ink', 2)
        c.dot(X(w), y, 10, 'hi')
        c.text(max(X(w), X(n)) + 24, y, '%.1f%%' % w, 'n', 31, 'ink')
        c.text(1144, y, sg(roi, 1, '%'), 'n', 38, 'ink', 'r')
        c.dot(1144 - c.size(sg(roi, 1, '%'), 'n', 38) - 20, y, 6, 'up' if roi > 0 else 'dn', False)
    return c, 'Win rate and ROI by price: ' + ', '.join('%s won %s for %s' % (r['Price taken'], r['Won'], r['ROI']) for r in pick) + '.'


@page('research/roi-and-sample-size')
def _(p):
    rows = p.table('Graded picks', 'Accounts', 'Middle 80% of ROI', 'Median ROI')
    data = []
    for r in rows:
        lo, hi = nums(r['Middle 80% of ROI'].replace(' to ', ' '))
        data.append((r['Graded picks'].replace(' or more', '+').replace(' to ', '\u2013').replace('\u2013', ' to '), lo, num(r['Median ROI']), hi))
    c = study('A 30 pick ROI is mostly noise. Watch it shrink.', 'Middle 80% of real accounts by number of graded picks')
    c.ranges(data, 0, 'Break even', lambda v: sg(v, 1, '%'), x0=56, lab=270, head='ROI range (bar) and the median account (dot)')
    return c, 'Middle 80% of account ROI by sample: ' + ', '.join('%s %s to %s' % (d[0], sg(d[1], 1, '%'), sg(d[3], 1, '%')) for d in data) + '.'


@page('research/sample-size')
def _(p):
    data = []
    for r in p.table('Graded picks', 'Share', '95% CI'):
        lo, hi = nums(r['95% CI'].replace(' to ', ' '))
        data.append((r['Graded picks'].replace('-plus', '+').replace('-', ' to ') + ' picks', lo, num(r['Share']), hi))
    c = study('Does a longer record make profit more likely?', 'Share of accounts in profit, with 95% ranges')
    c.ranges(data, 50, 'Half of accounts', lambda v: '%.0f%%' % v, x0=56, lab=230, head='Share of accounts in profit (dot) and its 95% range (bar)')
    return c, 'Share of accounts in profit by record size: ' + ', '.join('%s %.0f%%' % (d[0], d[2]) for d in data) + '.'


@page('research/sports')
def _(p):
    rows = [r for r in p.table('Sport', 'ROI', 'Units', 'Picks') if r['Sport'] != 'Other leagues']
    c = study('Which sports do handicappers make money on?', 'Every graded public pick, all accounts combined')
    c.hbars([(r['Sport'], num(r['Units']), None) for r in rows], lambda v: sg(v, 0), x0=56, lab=150, head='Combined units won or lost by sport')
    return c, 'Combined units by sport: ' + ', '.join('%s %s' % (r['Sport'], r['Units']) for r in rows) + '.'


@page('research/today')
def _(p):
    rows = p.table('Climbed', 'Rank', 'New picks', 'Units')
    for t in p.tables:   # the longest look back on the page has the fullest climb list
        if t and t[0][:2] == ['Climbed', 'Rank'] and len(t) > len(rows) + 1:
            rows = [dict(zip(t[0], r)) for r in t[1:]]
    data = [(r['Climbed'], ) + tuple(int(x) for x in nums(r['Rank'].replace(' to ', ' '))) for r in rows[:5]]
    if len(data) < 2:
        raise ValueError('too few climbers')
    c = study("Who is climbing the board right now?", 'Rank among established accounts, updated through the day')
    ys, step = c.rows(len(data), c.top + 44, 566)
    top = max(a for _n, a, _b in data)
    X = lambda v: 1090 - (v - 1) / (top - 1) * 560
    c.text(56, c.top + 22, 'Biggest rank gains', 't', 24, 'mut')
    c.text(1144, c.top + 22, 'Closer to No. 1', 't', 24, 'mut', 'r')
    for (n, a, b), y in zip(data, ys):
        c.text(56, y, n, 'b', 29, 'ink', width=330)
        c.rect(X(a), y - 3, X(b), y + 3, 'up', 3)
        c.dot(X(a), y, 7, 'mut')
        c.dot(X(b), y, 11, 'up')
        c.text(X(a) - 18, y, str(a), 'n', 28, 'mut', 'r')
        c.text(X(b) + 20, y, str(b), 'n', 34, 'ink')
    return c, 'Biggest climbs on the board: ' + ', '.join('%s from %d to %d' % d for d in data) + '.'


@page('research/tools')
def _(p):
    c = study('Type in the odds. See what they really mean.', 'Free calculators, no account needed')
    c.tiles([('-110', 'American odds'), ('1.909', 'Decimal odds'), ('52.38%', 'Break even win rate')], 3, y1=556, big=92)
    return c, 'Example from the odds converter: -110 is 1.909 in decimal odds and needs a 52.38% win rate to break even.'


@page('research/luck-calculator')
def _(p):
    n, k = 100, 60
    q = [math.comb(n, i) / 2 ** n for i in range(n + 1)]
    c = Card('Is your capper lucky or actually good?', 'FREE CALCULATOR', 'Exact math. No account needed.', DARK)
    c.hero('%.1f%%' % (100 * sum(q[k:])), ['of coin flippers go', '60-40 or better', 'over 100 picks'], 'hi')
    a, b, y1 = 450, 1144, 520
    lo, hi = 32, 68
    w = (b - a) / (hi - lo + 1)
    for i in range(lo, hi + 1):
        h = q[i] / max(q) * (y1 - c.top - 40)
        c.rect(a + (i - lo) * w + 1, y1 - h, a + (i - lo + 1) * w - 1, y1, 'hi' if i >= k else 'up', 3)
    c.rect(a, y1, b, y1 + 1.5, 'mut')
    for v in (40, 50, 60):
        c.text(a + (v - lo + .5) * w, y1 + 24, '%d wins' % v, 't', 23, 'mut', 'c')
    return c, 'Chance that pure coin flips win 60 or more of 100 picks: %.1f%%.' % (100 * sum(q[k:]))


def _review(p):
    """A review with a "card" block in its content file gets its own picture: up to three facts stated on that page."""
    with open(os.path.join(os.path.dirname(_HERE), 'content', 'reviews_v2', p.name + '.json'), encoding='utf-8') as f:
        rev = json.load(f)
    card = rev['card']
    c = Card(card['headline'], 'SERVICE REVIEW', 'Checked %s. Every fact is sourced on the page.' % rev['checked'], DARK)
    c.tiles(card['tiles'], 3, y0=c.top + 34, y1=530, big=62)
    return c, '%s review: %s.' % (rev['name'], '; '.join(t[0] + (' ' if t[0][0].isdigit() else ': ') + ' '.join(t[1:]) for t in card['tiles']))


def _review_cards():
    out = []
    for f in sorted(glob.glob(os.path.join(os.path.dirname(_HERE), 'content', 'reviews_v2', '*.json'))):
        with open(f, encoding='utf-8') as h:
            if json.load(h).get('card'):
                out.append(os.path.basename(f)[:-5])
    return out


def _weekly(p):
    rows = p.table('League', 'Picks graded', 'Combined units')
    rows.sort(key=lambda r: -num(r['Combined units']))
    day = p.find(r'graded week ending ([A-Z][a-z]+ \d+, \d{4})')[0]
    n = sum(num(r['Picks graded']) for r in rows)
    c = study('%s led the week. %s lost the most.' % (rows[0]['League'], rows[-1]['League']), 'Week ending ' + day)
    c.hero('{:,.0f}'.format(n), ['picks graded', 'in these %d leagues' % len(rows)], w=290)
    c.hbars([(r['League'], num(r['Combined units']), None) for r in rows], lambda v: sg(v, 2), x0=400, lab=190 if any(len(r['League']) > 8 for r in rows) else 110, head='Combined units, all accounts')
    return c, 'Combined units for the week ending %s: ' % day + ', '.join('%s %s' % (r['League'], r['Combined units']) for r in rows) + '.'


def draw(path, site):
    p = Page(path, site)
    fn = _review if p.key.startswith('reviews/') else _weekly if p.name.startswith('weekly-') else _CARDS.get(p.key) or _CARDS.get('research/' + p.name)
    if not fn:
        raise ValueError('no card drawn for this page yet')
    return (p,) + fn(p)


def _targets(site):
    out = sorted(glob.glob(os.path.join(site, 'research', '*.html')) + glob.glob(os.path.join(site, 'learn', '*.html')))
    out += [os.path.join(site, 'reviews', s + '.html') for s in _review_cards()]
    return [f for f in out + [os.path.join(site, 'luck-calculator.html')] if os.path.isfile(f)]


def apply(site):
    """Give every page that still shares the site wide card its own. Returns (cards made, pages left on the shared card)."""
    shared, made, left = ROOT + 'og-card.png', 0, []
    os.makedirs(os.path.join(site, 'og'), exist_ok=True)
    for path in _targets(site):
        with open(path, encoding='utf-8', newline='') as f:
            html = f.read()
        rel = os.path.relpath(path, site).replace(os.sep, '/')
        # Carried weekly HTML may refer to a card from a previous output tree.
        png = 'a-%s.png' % rel[:-5].replace('/', '-')
        previous = ROOT + 'og/' + png
        repair = (rel.startswith('research/weekly-') and previous in html
                  and not os.path.isfile(os.path.join(site, 'og', png)))
        if repair:
            html = html.replace(previous, shared)
        if 'property="og:image" content="%s"' % shared not in html:
            continue
        try:
            _p, c, alt = draw(path, site)
            c.save(os.path.join(site, 'og', png))
        except Exception as e:  # the page still ships, with the site card
            print('article card skipped for %s: %s' % (rel, e))
            if repair:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(html)
            left.append(rel)
            continue
        html = html.replace(shared, ROOT + 'og/' + png)
        a = _html.escape(alt, quote=True)
        html, n = re.subn(r'(<meta property="og:image:alt" content=")[^"]*', lambda m: m.group(1) + a, html, count=1)
        if not n:
            html = re.sub(r'(<meta property="og:image" content="[^"]*"\s*/?>)', lambda m: m.group(1) + '\n<meta property="og:image:alt" content="%s">' % a, html, count=1)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(html)
        made += 1
    print('article cards: %d made, %d on the shared card' % (made, len(left)))
    return made, left


if __name__ == '__main__':
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(sys.argv[1], 'og')
    os.makedirs(out, exist_ok=True)
    for f in _targets(sys.argv[1]):
        try:
            p_, c_, alt_ = draw(f, sys.argv[1])
            c_.save(os.path.join(out, 'a-%s.png' % os.path.relpath(f, sys.argv[1])[:-5].replace(os.sep, '-')))
            print('ok  ', p_.key, '|', alt_)
        except Exception as e_:
            print('FAIL', f, e_)
