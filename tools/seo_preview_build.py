"""Preview build from the live PUBLIC data (data/index.json + data/p/*.json fetched from the production site).
Runs the real build functions for the whole public stage (profile pages, guides, research, sport pages, reviews, sitemap, seo pass).
  python tools/seo_preview_build.py --root <dir with build.py> --live <live dir> --out <site dir> [--flag]
Used on a base copy and on this branch with the flag off to prove the default build is byte identical.
"""
import argparse, json, os, shutil, sys

ap = argparse.ArgumentParser()
ap.add_argument('--root', required=True); ap.add_argument('--live', required=True); ap.add_argument('--out', required=True)
ap.add_argument('--flag', action='store_true'); ap.add_argument('--today', default='2026-12-05')
a = ap.parse_args()
if a.flag:
    os.environ['HWD_PREVIEW_SEO'] = '1'
os.environ['HWD_SEO_TODAY'] = a.today
sys.path.insert(0, a.root)
os.chdir(a.root)
import build  # noqa: E402

doc = json.load(open(os.path.join(a.live, 'index.json'), encoding='utf-8'))
rows = doc['cappers']
site = os.path.abspath(a.out)
if os.path.isdir(site):
    shutil.rmtree(site)
os.makedirs(os.path.join(site, 'data', 'p'))
for f in build.STATIC:
    src = os.path.join(a.root, f)
    if os.path.exists(src):
        dst = os.path.join(site, f)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(src, dst)
for r in rows:
    if r.get('name'):
        build.NAME_BY_ID[r['id']] = r['name']
    p = os.path.join(a.live, 'p', r['id'] + '.json')
    if os.path.exists(p):
        shutil.copy(p, os.path.join(site, 'data', 'p', r['id'] + '.json'))
        if not r.get('bs') or not r.get('spark'):  # the live index is slimmed; rebuild them from the same public file
            pub = json.load(open(p, encoding='utf-8'))
            if not r.get('bs'):
                r['bs'] = {x['key']: [x['picks'], x.get('net'), x.get('roi'), (100.0 * x['w'] / (x['w'] + x['l'])) if (x.get('w', 0) + x.get('l', 0)) else None,
                                  '%d-%d%s' % (x.get('w', 0), x.get('l', 0), '-%d' % x['p'] if x.get('p') else '')] for x in pub.get('sports') or [] if x.get('picks')}
with open(os.path.join(site, 'data', 'index.json'), 'w', encoding='utf-8') as f:
    json.dump({'meta': doc['meta'], 'cappers': rows}, f, separators=(',', ':'))
build.SITE = site
build._write_profile_pages(site, rows)
build.stamp_public_pages(site)
build._seo_finish(site)
if getattr(build, "SEO_PREVIEW", False):
    build._seo_links(site, rows)
n = sum(len(fs) for _, _, fs in os.walk(site))
print('built', site, n, 'files')
