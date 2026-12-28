"""Watchdog Pro is $49.99 a month or $499 once. No built page may call the $499 price yearly. Usage: python tests/price_wording.py <built site>"""
import re
import sys
from pathlib import Path

# The pending picks template is lifetime wording at the source, not only after the build rewrites it.
source = (Path(__file__).resolve().parent.parent / 'build.py').read_text(encoding='utf-8')
cta = source[source.index('id="pendingCta"'):][:400]
assert '$499 once for lifetime' in cta and '$499 a year' not in cta, cta[:200]

root = Path(sys.argv[1] if len(sys.argv) > 1 else '_site')
if len(sys.argv) < 2 and not (root / 'index.html').is_file():
    print('SKIP price wording: no built site here')
    sys.exit(0)
bad = re.compile(r'(?<![\d,])\$499(?!\d)(?:\.00)?\s*(?:/|a |per |each |every )\s*(?:yr|year)|(?<![\d,])\$499(?!\d)[^.<]{0,30}(?:annual|yearly)|(?:annual|yearly) plan[^.<]{0,30}\$499', re.I)
hits, pages, priced = [], 0, 0
for path in list(root.rglob('*.html')) + list(root.glob('*.js')):
    if 'handicappers' in path.parts and path.name != 'index.html':
        continue  # old address stubs
    text = re.sub(r'</?(?:b|span|strong|em|small)[^>]*>', '', path.read_text(encoding='utf-8', errors='replace'))
    pages += 1
    priced += '$499' in text
    for m in bad.finditer(text):
        near = text[max(0, m.start() - 200):m.end() + 60]
        if path.parent.name == 'reviews' and not re.search(r'Watchdog Pro|49\.99', near):
            continue  # a seller's own $499 price
        if path.name == 'account.js' and "s.plan === 'annual'" in near:
            continue  # label for an old yearly subscriber, true for that account
        hits.append('%s: %s' % (path.relative_to(root), m.group(0)))
assert pages > 100 and priced > 5, (pages, priced)
assert not hits, hits[:20]
assert '$499 once for lifetime' in (root / 'pending-picks.html').read_text(encoding='utf-8'), 'pending-picks.html'
print('PASS price wording: %d files, %d name the $499 price, none call it yearly' % (pages, priced))
