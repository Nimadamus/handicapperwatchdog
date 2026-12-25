"""The buyer guides may only state terms and prices their reviews state. Run: python tests/test_guide_facts.py"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import guide_facts

# guide wording that must be in the guide, and the words in the review it rests on
EXAMPLES = {
    'ben-burns': ('$25', '$38'), 'teddy-covers': ('$35', '$53', '7-13', '75% YTD'), 'pickdawgz': ('9 months after they are added to your account',),
    'northcoast-sports': ('$30', '$40'), 'sharpline-sports': ('90 days', 'seven days'), 'rb-picks': ('money back',), 'betvisors': ('$5', '$10'),
    'asa-sports': ('pay only when you win',), 'unabated': ('14 days',), 'right-angle-sports': ('prorated',), 'cappertek': ('30 minutes after',),
    'sports-information-traders': ('sales are final',), 'brandon-lang': ('sales are final',),
}

good, revs, again = guide_facts.load()
assert not again, 'terms or price text changed, read again and update content/guarantee_terms.json: %s' % again
assert len(good) == len(revs)
with open(os.path.join(ROOT, 'content', 'learn.json'), encoding='utf-8') as f:
    learn = {a['slug']: json.dumps(a, ensure_ascii=False) for a in json.load(f)['articles']}
guides = [learn[s] for s in ('free-sports-picks-vs-paid-picks', 'sports-handicapper-guarantees-explained', 'how-to-verify-a-handicapper-record')]
bad = []
for slug, words in EXAMPLES.items():
    text = json.dumps(revs[slug], ensure_ascii=False).lower().replace('all sales final', 'all sales are final')
    if not any('reviews/%s.html' % slug in g for g in guides):
        bad.append('%s is not linked' % slug)
    for w in words:
        if w.lower() not in text:
            bad.append('%s: review does not say %r' % (slug, w))
        if not any(w.lower() in g.lower() for g in guides):
            bad.append('%s: no guide says %r' % (slug, w))
for g in guides:
    bad += ['no such review: ' + s for s in re.findall(r'reviews/([a-z0-9-]+)\.html', g) if s not in revs]
rows = [{'w': 60, 'l': 40, 'picks': 100, 'units': 14.5, 'roi': 14.5, 'win_pct': 60.0}, {'w': 55, 'l': 45, 'picks': 100, 'units': -5.0, 'roi': -5.0, 'win_pct': 55.0}]
f = guide_facts.compute(rows, [])
assert (f['p_record'], f['p_roi'], f['p_two'], f['p_win_down']) == ('115-85', '+4.8%', '1', '1'), f
assert sum(int(f['g_' + p]) for p in guide_facts.LABELS) == len(revs)
for g in guides:
    bad += ['unknown number {{%s}}' % k for k in re.findall(r'\{\{([gp]_\w+)\}\}', g) if k not in f]
assert not bad, '\n'.join(bad)
print('guide facts OK: %d reviews, %d examples' % (len(revs), sum(map(len, EXAMPLES.values()))))
