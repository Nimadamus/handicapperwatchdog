"""Profile share card (og image, 1200x630) from real index data. Centred stack that stays inside the 1:1 centre crop.
usage: share_card.py <site_dir> <out_dir> id [id ...]"""
import json, os, sys
from PIL import Image, ImageDraw, ImageFont
site, out, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
idx = {c['id']: c for c in json.load(open(os.path.join(site, 'data/index.json'), encoding='utf-8'))['cappers']}
F = 'C:/Windows/Fonts/'
def f(n, s): return ImageFont.truetype(F + n, s)
os.makedirs(out, exist_ok=True)
for i in ids:
    c = idx[i]; W, H = 1200, 630
    im = Image.new('RGB', (W, H), (7, 12, 20)); d = ImageDraw.Draw(im)
    for y in range(H): d.line([(0, y), (W, y)], fill=(7, 12 + y // 25, 20 + y // 18))
    def ctr(y, t, font, fill):
        w = d.textlength(t, font=font); d.text(((W - w) / 2, y), t, font=font, fill=fill)
    ctr(70, 'HANDICAPPER WATCHDOG', f('segoeuib.ttf', 26), (61, 204, 160))
    nm = c.get('name') or 'Tracked handicapper'
    while d.textlength(nm, font=f('segoeuib.ttf', 54)) > 520 and len(nm) > 8: nm = nm[:-2]
    ctr(130, nm, f('segoeuib.ttf', 54), (238, 243, 248))
    rec = '%d-%d%s' % (c['w'], c['l'], '-%d' % c['p'] if c['p'] else '')
    ctr(215, rec, f('arialbd.ttf', 120), (238, 243, 248))
    col = (61, 204, 160) if c['roi'] > 0 else (240, 122, 122)
    ctr(370, '%+.1f%% ROI   %+.1fu' % (c['roi'], c['units']), f('segoeuib.ttf', 44), col)
    ctr(445, '%d graded picks, %s' % (c['picks'], c['tier']), f('segoeuib.ttf', 30), (167, 185, 203))
    ctr(530, 'Past results. Independently graded.', f('segoeuib.ttf', 24), (142, 163, 184))
    im.save(os.path.join(out, 'share_%s.png' % i), optimize=True)
print('ok')
