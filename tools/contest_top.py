"""Top contest handicappers by record: their pending picks and the consensus, for the Pro feed.
Read only, public pages, polite pacing. fetch_top() returns a dict or None; build.py keeps the last good copy in .cache.
Contestants are published as rank + record only (no usernames)."""
import html, json, re, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = 'https://contests.covers.com'
CONTEST = '40c2ea89-6c99-49af-bc57-b4a9002c159f'
UA = 'Mozilla/5.0 (compatible; HWDResearch/0.1)'


def _get(path):
    time.sleep(0.6)
    req = urllib.request.Request(BASE + path, headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'replace')


def _txt(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def parse_leaderboard(page):
    out = []
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', page, flags=re.S):
        m = re.search(r'/kingofcovers/contestant/([0-9a-f-]{36})', r)
        tds = [_txt(t) for t in re.findall(r'<td[^>]*>(.*?)</td>', r, flags=re.S)]
        if not m or len(tds) < 5 or not tds[0].isdigit():
            continue
        wlt = re.match(r'(\d+)-(\d+)(?:-(\d+))?', tds[2])
        if not wlt:
            continue
        out.append({'cid': m.group(1), 'rank': int(tds[0]), 'w': int(wlt.group(1)), 'l': int(wlt.group(2)),
                    't': int(wlt.group(3) or 0), 'pct': tds[3], 'units': tds[4]})
    return out


def parse_pending(page):
    picks = []
    body = page.split('<tbody>', 1)[-1]
    for tr in re.findall(r'<tr>(.*?)</tr>', body, flags=re.S):
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, flags=re.S)
        if len(tds) < 4:
            continue
        date = _txt(tds[0])
        teams = [t for t in re.split(r'\s+vs\.?\s+', _txt(tds[1]))]
        sel = [_txt(x) for x in re.findall(r'<div>\s*([^<]*?)\s*</div>', tds[2], flags=re.S) if _txt(x)]
        odds = [_txt(x) for x in re.findall(r'data-market-id="[^"]+">(.*?)</div>', tds[3], flags=re.S) if _txt(x)]
        for i, o in enumerate(odds):
            picks.append({'d': date, 'm': ' vs '.join(teams), 'pick': o, 'side': sel[i] if i < len(sel) else ''})
    return picks


def fetch_top(n=100):
    rows = []
    for pg in (1, 2, 3):
        if len(rows) >= n:
            break
        rows += parse_leaderboard(_get('/kingofcovers/overallleaderboard/fullleaderboard/%s?seasonPhase=FullSeason&pageSize=50&pageNum=%d' % (CONTEST, pg)))
    rows = rows[:n]
    if len(rows) < n * 0.9:
        return None

    def one(c):
        return parse_pending(_get('/kingofcovers/contestant/pendingpicks/popup?ContestantId=' + c['cid']))
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    cons, cmap = [], {}
    for c, picks in zip(rows, res):
        cons.append({'rank': c['rank'], 'w': c['w'], 'l': c['l'], 't': c['t'], 'pct': c['pct'], 'units': c['units'], 'picks': picks})
        for p in picks:
            m = re.match(r'^(.*?)\s*([+-]?\d+(?:\.\d+)?)?$', p['pick'])
            side, line = m.group(1).strip(), m.group(2)
            k = (p['d'], p['m'], side)
            e = cmap.setdefault(k, {'d': p['d'], 'm': p['m'], 'side': side, 'n': 0, 'ranks': [], 'lines': []})
            e['n'] += 1
            e['ranks'].append(c['rank'])
            if line is not None:
                e['lines'].append(float(line))
    consensus = []
    for e in cmap.values():
        ln = e.pop('lines')
        e['line'] = max(set(ln), key=ln.count) if ln else None
        consensus.append(e)
    consensus.sort(key=lambda e: (-e['n'], sum(e['ranks'])))
    return {'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'size': len(rows),
            'contestants': cons, 'consensus': consensus}


if __name__ == '__main__':
    d = fetch_top()
    if not d:
        raise SystemExit('FAILED')
    print(d['size'], 'contestants,', sum(len(c['picks']) for c in d['contestants']), 'picks,', len(d['consensus']), 'distinct')
    for e in d['consensus'][:8]:
        print(e['n'], e['d'], e['m'], '|', e['side'])
    json.dump(d, open('contest_top_test.json', 'w'))
