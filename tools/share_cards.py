"""Share image (og:image, 1200x630) for one handicapper profile, drawn from the same graded numbers the page shows.
Everything sits in the centre 630 px so a square crop keeps it whole. Used by build.py when HWD_SHARE_CARDS=1;
if Pillow is missing the build keeps the site-wide card. The fonts ship in tools/fonts so every machine draws the same card.
usage: share_cards.py <site_dir> <out_dir> id [id ...]"""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_FONTS = (os.path.join(_HERE, 'fonts', 'DejaVuSans-Bold.ttf'), os.path.join(_HERE, 'fonts', 'DejaVuSans.ttf'))
_cache = {}

INK, MUTED, DIM = (238, 243, 248), (167, 185, 203), (142, 163, 184)
BLUE, WIN, LOSS = (30, 155, 255), (61, 204, 160), (240, 122, 122)
PANEL, TILE, LINE = (13, 23, 38), (21, 34, 53), (40, 60, 86)


def _font(kind, size):
    from PIL import ImageFont
    key = (kind, size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(_FONTS[kind], size)
    return _cache[key]


_bg = None


def _background():
    """Dark field with a soft blue glow, faint chart bars at both edges and the centre panel with the brand row."""
    global _bg
    if _bg is None:
        from PIL import Image, ImageDraw, ImageFilter
        W, H = 1200, 630
        im = Image.new('RGB', (W, H), (7, 13, 23))
        glow = Image.new('RGB', (W, H), (7, 13, 23))
        g = ImageDraw.Draw(glow)
        g.ellipse([300, -260, 900, 300], fill=(16, 58, 104))
        g.ellipse([-200, 380, 260, 820], fill=(10, 34, 62))
        g.ellipse([940, 380, 1400, 820], fill=(10, 34, 62))
        im = glow.filter(ImageFilter.GaussianBlur(120))
        d = ImageDraw.Draw(im)
        for i, h in enumerate((70, 120, 95, 170, 140, 215)):
            x = 34 + i * 38
            d.rounded_rectangle([x, 560 - h, x + 22, 560], radius=5, fill=(15, 29, 48))
            x = 1166 - 22 - i * 38
            d.rounded_rectangle([x, 560 - h, x + 22, 560], radius=5, fill=(15, 29, 48))
        d.line([(34, 568), (256, 568)], fill=(22, 40, 62), width=2)
        d.line([(944, 568), (1166, 568)], fill=(22, 40, 62), width=2)
        d.rounded_rectangle([285, 30, 915, 600], radius=30, fill=PANEL, outline=LINE, width=2)
        d.rounded_rectangle([520, 29, 680, 35], radius=3, fill=BLUE)
        mark = None
        try:
            mark = Image.open(os.path.join(os.path.dirname(_HERE), 'shield.webp')).convert('RGBA')
            mark = mark.resize((int(mark.width * 46 / mark.height), 46), Image.LANCZOS)
        except Exception:
            pass
        f = _font(0, 24)
        a, b = 'HANDICAPPER ', 'WATCHDOG'
        tw = d.textlength(a + b, font=f)
        mw = (mark.width + 14) if mark else 0
        x = (W - tw - mw) / 2
        if mark:
            im.paste(mark, (int(x), 62), mark)
        d.text((x + mw, 72), a, font=f, fill=INK)
        d.text((x + mw + d.textlength(a, font=f), 72), b, font=f, fill=BLUE)
        d.line([(335, 128), (865, 128)], fill=LINE, width=2)
        _bg = im
    return _bg.copy()


def card(r, name, path, asof=''):
    """r: an index row (w, l, p, roi, units, picks). name: the public name shown on the page."""
    from PIL import ImageDraw
    im = _background()
    d = ImageDraw.Draw(im)
    W = 1200

    def ctr(y, t, font, fill, cx=W / 2):
        d.text((cx - d.textlength(t, font=font) / 2, y), t, font=font, fill=fill)

    def fit(t, kind, size, width):
        while size > 22 and d.textlength(t, font=_font(kind, size)) > width:
            size -= 2
        return _font(kind, size)

    nm = name if len(name) <= 34 else name[:33].rstrip() + '\u2026'
    f = fit(nm, 0, 46, 540)
    ctr(150 + (46 - f.size) // 2, nm, f, INK)
    ctr(218, 'GRADED RECORD', _font(0, 19), DIM)
    rec = '%d-%d%s' % (r['w'], r['l'], '-%d' % r['p'] if r.get('p') else '')
    f = fit(rec, 0, 104, 540)
    ctr(246 + (104 - f.size) // 2, rec, f, INK)
    has = r.get('roi') is not None and r.get('units') is not None
    tiles = []
    if has:
        col = WIN if r['units'] > 0 else LOSS if r['units'] < 0 else MUTED
        tiles = [('ROI', '%+.1f%%' % r['roi'], col), ('UNITS', '%+.2f' % r['units'], col)]
    tiles.append(('GRADED PICKS', '{:,}'.format(r['picks']), INK))
    n = len(tiles)
    gap, left, right = 14, 325, 875
    tw = (right - left - gap * (n - 1)) / n
    for i, (lab, val, col) in enumerate(tiles):
        x0 = left + i * (tw + gap)
        d.rounded_rectangle([x0, 392, x0 + tw, 500], radius=16, fill=TILE, outline=LINE, width=2)
        cx = x0 + tw / 2
        ctr(408, lab, _font(0, 15), DIM, cx)
        f = fit(val, 0, 38, tw - 24)
        ctr(436 + (38 - f.size) // 2, val, f, col, cx)
    foot = 'Past results, graded independently' + (', as of ' + asof if asof else '')
    ctr(528, foot, fit(foot, 1, 19, 540), DIM)
    ctr(560, 'handicapperwatchdog.com', _font(0, 17), BLUE)
    im.save(path, optimize=True)


# ---------- study cards (og/study-*.png) ----------
# Same field, brand row and fonts as a profile card on a wide panel. Text stays in the centre 630 px; only bars run wide.

def _study(question, foot):
    from PIL import ImageDraw
    im = _background()
    d = ImageDraw.Draw(im)
    brand = im.crop((330, 56, 870, 114))
    d.rounded_rectangle([40, 26, 1160, 604], radius=30, fill=PANEL, outline=LINE, width=2)
    d.rounded_rectangle([520, 25, 680, 31], radius=3, fill=BLUE)
    im.paste(brand, (330, 40))

    def ctr(y, t, kind, size, fill, cx=600, width=620):
        while size > 22 and d.textlength(t, font=_font(kind, size)) > width:
            size -= 1
        f = _font(kind, size)
        d.text((cx - d.textlength(t, font=f) / 2, y), t, font=f, fill=fill)

    ctr(112, question, 0, 40, INK)
    ctr(558, foot, 1, 24, MUTED)
    return im, d, ctr


def study_split(path, question, big, bigcap, groupcap, up, down, foot):
    """One big count, then one bar split between the accounts that were up and those that were not."""
    im, d, ctr = _study(question, foot)
    ctr(164, big, 0, 124, INK)
    ctr(306, bigcap, 0, 32, BLUE)
    ctr(374, groupcap, 0, 27, MUTED)
    x0, x1, y0, y1 = 90, 1110, 418, 482
    mid = x0 + (x1 - x0) * up / (up + down)
    d.rounded_rectangle([x0, y0, mid - 3, y1], radius=10, fill=WIN)
    d.rounded_rectangle([mid + 3, y0, x1, y1], radius=10, fill=LOSS)
    share = round(100 * up / (up + down))
    ctr(431, '%d%%' % share, 0, 34, PANEL, (max(x0, 285) + mid) / 2)
    ctr(431, '%d%%' % (100 - share), 0, 34, PANEL, (mid + min(x1, 915)) / 2)
    ctr(496, '%d were up' % up, 0, 29, WIN, (max(x0, 285) + mid) / 2, 260)
    ctr(496, '%d were not' % down, 0, 29, LOSS, (mid + min(x1, 915)) / 2, 340)
    im.save(path, optimize=True)


def study_halves(path, question, groups, foot):
    """Average ROI in the first and second half of a record. groups: (label, who, first, second); one shared zero line."""
    im, d, ctr = _study(question, foot)
    ctr(168, 'Average ROI, first half vs second half', 1, 27, MUTED)
    zero, scale = 408, 88 / max(abs(v) for g in groups for v in g[2:4])
    for (label, who, first, second), cx in zip(groups, (345, 855)):
        ctr(212, label, 0, 28, INK, cx, 460)
        ctr(246, who, 1, 22, MUTED, cx, 460)
        for v, x, half in ((first, cx - 95, '1st half'), (second, cx + 95, '2nd half')):
            col = WIN if v >= 0 else LOSS
            y = zero - v * scale
            d.rounded_rectangle([x - 70, min(y, zero), x + 70, max(y, zero)], radius=6, fill=col)
            ctr(y - 42 if v >= 0 else y + 4, '%+.1f%%' % v, 0, 33, col, x, 180)
            ctr(zero + 8 if v >= 0 else zero - 36, half, 1, 24, MUTED, x, 180)
    d.line([(90, zero), (1110, zero)], fill=DIM, width=3)
    im.save(path, optimize=True)


def study_shares(path, question, big, bigcap, bars, foot):
    """One big share, then a 0 to 100% bar per group. bars: (label, part, whole)."""
    im, d, ctr = _study(question, foot)
    ctr(162, big, 0, 124, INK)
    ctr(304, bigcap, 0, 32, BLUE)
    x0, x1 = 90, 1110
    for i, (label, part, whole) in enumerate(bars):
        y = 364 + i * 94
        ctr(y, '%s: %d of %d (%d%%)' % (label, part, whole, round(100 * part / whole)), 0, 27, INK)
        d.rounded_rectangle([x0, y + 40, x1, y + 74], radius=10, fill=TILE, outline=LINE, width=2)
        d.rounded_rectangle([x0, y + 40, x0 + (x1 - x0) * part / whole, y + 74], radius=10, fill=BLUE if i == 0 else DIM)
    im.save(path, optimize=True)


if __name__ == '__main__':
    import json, sys
    site, out, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
    idx = {c['id']: c for c in json.load(open(os.path.join(site, 'data/index.json'), encoding='utf-8'))['cappers']}
    os.makedirs(out, exist_ok=True)
    for i in ids:
        card(idx[i], idx[i].get('name') or '#' + i[:6].upper(), os.path.join(out, 'share_%s.png' % i))
    print('ok')
