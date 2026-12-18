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


if __name__ == '__main__':
    import json, sys
    site, out, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
    idx = {c['id']: c for c in json.load(open(os.path.join(site, 'data/index.json'), encoding='utf-8'))['cappers']}
    os.makedirs(out, exist_ok=True)
    for i in ids:
        card(idx[i], idx[i].get('name') or '#' + i[:6].upper(), os.path.join(out, 'share_%s.png' % i))
    print('ok')
