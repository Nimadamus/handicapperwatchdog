"""Refund, renewal and price counts over the reviews. Frozen to sellers.json on 27 Dec 2026 (149 reviews). Run again only for a new edition."""
import json, os, statistics as st, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, ROOT)
import guide_facts
good, revs, again = guide_facts.load()
assert not again, again
RENEW = sorted(json.load(open(sys.argv[1], encoding='utf-8')))  # slug -> the sentence on the review that says so
assert not set(RENEW) - set(revs)
m = sorted(float(str(e['month']).replace(',', '')) for e in good.values() if e.get('month'))
q = st.quantiles(m, n=4, method='inclusive')
out = {'date': '2026-12-27', 'reviews': len(good), 'policy': dict(Counter(e['policy'] for e in good.values()).most_common()), 'renew': len(RENEW), 'renew_slugs': RENEW,
       'monthly': {'n': len(m), 'median': st.median(m), 'q1': q[0], 'q3': q[2], 'min': m[0], 'max': m[-1], 'le100': sum(x <= 100 for x in m), 'ge200': sum(x >= 200 for x in m)}}
json.dump(out, open(os.path.join(HERE, 'sellers.json'), 'w', encoding='utf-8', newline='\n'), indent=1)
print({k: v for k, v in out.items() if k != 'renew_slugs'})
