"""Offline classifier for first-party beacon data (legacy 'ev:' counters and, once deployed, 'evc:' class counters).

    python tools/hwd_visit_classes.py <ev_summary.json>          # legacy file: GET /api/ev/summary?days=30
    python tools/hwd_visit_classes.py <ev_summary_classes.json>  # with ?classes=1 : exact human/bot/internal split

Legacy counters carry NO user agent and NO interaction signal, so from them only the source-based split is possible:
internal (own-site referrer or owner), ai-referral (chatgpt.com), search, direct. The exact human/bot split needs the
'evc:' record that the new track.js + backend collect from deploy day on. Mirrors uaClass()/sourceGroup() in backend/core.mjs.
"""
import json, re, sys, collections

AI_REF = re.compile(r'^(chatgpt\.com|chat\.openai\.com)$')
SEARCH = re.compile(r'(^|\.)(google|bing|yahoo|duckduckgo|ecosia|brave)\.')
def source_group(src):
    if AI_REF.match(src): return 'ai-referral'
    if src == 'internal': return 'internal'
    if src == 'direct': return 'direct'
    if SEARCH.search(src): return 'search'
    return 'other'

_SEC = r'(?:handicappers|reviews|learn|research|sports|sportsbooks)'
PHANTOM = re.compile(r'^(?!/research/sports$|/sportsbooks/reviews/how-we-rate(?:/index)?$)/' + _SEC + r'/(?:' + _SEC + r'(?:/|$)|(?:pricing|cappers|about|privacy|terms|account|the-board|top-picks|how-we-grade)$)')
def phantom(path):
    """Addresses that never existed (crawler loops off the old 404 page). Same rule as phantomPath() in backend/core.mjs."""
    return bool(PHANTOM.match(path or ''))

def legacy(days):
    land = collections.Counter(); by_day = collections.defaultdict(collections.Counter); ai_land = collections.Counter()
    for day, rec in days.items():
        for k, n in rec.items():
            ev, src, detail = (k.split(' ', 2) + ['', ''])[:3]
            if ev != 'land': continue
            g = 'crawler-404' if phantom(detail) else source_group(src)
            land[g] += n; by_day[day][g] += n
            if g == 'ai-referral': ai_land[detail] += n
    return land, by_day, ai_land

def classes(cls):
    tot = collections.Counter(); ai = collections.Counter()
    for day, rec in cls.items():
        for k, n in rec.items():
            ev, c, g = k.split(' ', 2)
            if ev == 'land': tot[c] += n
            if ev == 'engaged': tot['engaged:' + c] += n
            if g == 'ai-referral' and ev == 'land': ai[c] += n
    return tot, ai

if __name__ == '__main__':
    d = json.load(open(sys.argv[1]))
    land, by_day, ai_land = legacy(d['days'])
    T = sum(land.values())
    print(f'LEGACY (source based only; no user agent in this data)  days={len(d["days"])}  land events={T}')
    for g, n in land.most_common(): print(f'  {g:12} {n:5}  {n / T:6.1%}')
    print('  top landing pages for ai-referral:', ai_land.most_common(6))
    ai_days = sorted(by_day.items())
    print('  ai-referral per day:', ' '.join(f'{k[5:]}:{v["ai-referral"]}' for k, v in ai_days))
    if 'classes' in d and d['classes']:
        tot, ai = classes(d['classes'])
        print('CLASSES (exact)', dict(tot)); print('  ai-referral by class', dict(ai))
