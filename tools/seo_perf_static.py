"""Static page weight per template for a built site (no network, no Lighthouse).  python tools/seo_perf_static.py <site> [<site2>]
Reports html bytes (raw/gzip), local css and js bytes, render-blocking scripts, images (count, bytes, missing size attrs, not lazy)."""
import gzip
import os
import re
import sys

T = [('home', 'index.html'), ('pricing', 'pricing.html'), ('review', 'reviews/cappertek.html'), ('profile_large', 'handicappers/259f310b1f.html'),
     ('sport', 'sports/nfl.html'), ('research', 'research/sports.html'), ('cappers', 'cappers.html'), ('guide', 'learn/closing-line-value.html')]


def size(site, ref, base):
    ref = ref.split('?')[0].split('#')[0]
    if ref.startswith('http') or ref.startswith('//') or ref.startswith('data:'):
        return None
    path = os.path.join(site, ref.lstrip('/')) if ref.startswith('/') else os.path.normpath(os.path.join(os.path.dirname(base), ref))
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def one(site, rel):
    p = os.path.join(site, rel)
    try:
        h = open(p, encoding='utf-8').read()
    except OSError:
        return None
    raw = len(h.encode())
    gz = len(gzip.compress(h.encode()))
    head = h[:h.find('</head>')] if '</head>' in h else h
    css = [m for m in re.findall(r'<link[^>]+rel="stylesheet"[^>]*href="([^"]+)"', h)]
    scripts = re.findall(r'<script([^>]*)>', h)
    ext = [re.search(r'src="([^"]+)"', a).group(1) for a in scripts if 'src=' in a]
    blocking = [a for a in scripts if 'src=' in a and 'defer' not in a and 'async' not in a and 'type="module"' not in a]
    imgs = re.findall(r'<img([^>]*)>', h)
    ib = 0
    for a in imgs:
        m = re.search(r'src="([^"]+)"', a)
        if m:
            ib += size(site, m.group(1), p) or 0
    inline_js = sum(len(m) for m in re.findall(r'<script(?![^>]*src=)[^>]*>(.*?)</script>', h, re.S))
    return {'html': raw, 'html_gz': gz, 'css_n': len(css), 'css_b': sum(size(site, c, p) or 0 for c in css), 'js_n': len(ext), 'js_b': sum(size(site, s, p) or 0 for s in ext),
            'inline_js_b': inline_js, 'blocking_js': len(blocking), 'img_n': len(imgs), 'img_b': ib, 'img_no_size': sum(1 for a in imgs if 'width=' not in a or 'height=' not in a),
            'img_not_lazy': sum(1 for a in imgs if 'loading=' not in a), 'ext_css': sum(1 for c in css if c.startswith('http')), 'ext_js': sum(1 for s in ext if s.startswith('http'))}


for site in sys.argv[1:]:
    print('==', site)
    for name, rel in T:
        print(name, one(site, rel))
