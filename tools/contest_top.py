"""Top contest handicappers by record: their pending picks and the consensus, for the Pro feed.
Read only, public pages, polite pacing. fetch_top() returns a dict or None; build.py keeps the last good copy in .cache.
Contestants are published as rank + record only (no usernames)."""
import html, json, re, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = 'https://contests.covers.com'
SPORTS = [('NFL', '40c2ea89-6c99-49af-bc57-b4a9002c159f'), ('NBA', '7a0ed7ca-559f-4a15-8dd2-b4de00a01048'),
          ('NCAAB', '0ef08844-2274-43cc-9793-b4dd00fa4bb2'), ('NCAAF', '00e524de-cec6-4d58-8292-b4a9002ac076'),
          ('NHL', '6f6317dc-76a1-4ef5-b007-b4d300bd58ba'), ('MLB', 'e5713952-9e16-4e14-8534-b3f100a8d9ae')]
UA = 'Mozilla/5.0 (compatible; HWDResearch/0.1)'
MAINTENANCE = False  # set when the contest site answers with its maintenance page (seen 17 Dec 2026)


def paused(page):
    low = page.lower()  # the general phrase counts only at the top of the page, so a footer notice cannot drop the board
    return 'scheduled maintenance' in low[:600] or any(t in low for t in ('site contests paused','contests on the site are paused'))


def _get(path):
    global MAINTENANCE
    if MAINTENANCE:
        raise RuntimeError('contest site in maintenance')
    # one slow answer used to drop a whole sport for that build (seen 7 Dec 2026, NHL), so each page gets three tries
    for wait in (3, 10, None):
        time.sleep(0.6)
        try:
            req = urllib.request.Request(BASE + path, headers={'User-Agent': UA})
            page = urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'replace')
            if paused(page):
                MAINTENANCE = True
                raise RuntimeError('contest site in maintenance')  # retrying 300 pages would not help
            return page
        except urllib.error.HTTPError as exc:
            if exc.code == 503 and paused(exc.read(200000).decode('utf8','replace')):
                MAINTENANCE = True
                raise RuntimeError('contest site in maintenance') from exc
            if wait is None or exc.code in (401,403,404,429):
                raise
            time.sleep(wait)
        except RuntimeError:
            raise
        except Exception:
            if wait is None:
                raise
            time.sleep(wait)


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
        out.append({'cid': m.group(1), 'name': tds[1], 'rank': int(tds[0]), 'w': int(wlt.group(1)), 'l': int(wlt.group(2)),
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


def fetch_sport(contest, n=100, names=False):
    rows, seen = [], set()
    for pg in (1, 2, 3):
        if len(rows) >= n:
            break
        for player in parse_leaderboard(_get('/kingofcovers/overallleaderboard/fullleaderboard/%s?seasonPhase=FullSeason&pageSize=50&pageNum=%d' % (contest, pg))):
            # Rankings can shift between page loads. A contestant gets one place.
            if player['cid'] not in seen:
                seen.add(player['cid'])
                rows.append(player)
    rows = rows[:n]
    if len(rows) < min(n, 20):
        return None

    def one(c):
        return parse_pending(_get('/kingofcovers/contestant/pendingpicks/popup?ContestantId=' + c['cid']))
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    cons, cmap = [], {}
    for c, picks in zip(rows, res):
        cons.append(({'name': c['name']} if names else {}) | {'rank': c['rank'], 'w': c['w'], 'l': c['l'], 't': c['t'], 'pct': c['pct'], 'units': c['units'], 'picks': picks})
        for p in picks:
            m = re.match(r'^(.*?)\s*([+-]?\d+(?:\.\d+)?)?$', p['pick'])
            side, line = m.group(1).strip(), m.group(2)
            k = (p['d'], p['m'], side)
            e = cmap.setdefault(k, {'d': p['d'], 'm': p['m'], 'side': side, 'n': 0, 'ranks': [], 'lines': []})
            if c['cid'] in e.setdefault('_voters', set()):
                continue
            e['_voters'].add(c['cid'])
            e['n'] += 1
            e['ranks'].append(c['rank'])
            if line is not None:
                e['lines'].append(float(line))
    consensus = []
    for e in cmap.values():
        e.pop('_voters')
        ln = e.pop('lines')
        e['line'] = max(set(ln), key=ln.count) if ln else None
        consensus.append(e)
    consensus.sort(key=lambda e: (-e['n'], sum(e['ranks'])))
    return {'size': len(rows), 'contestants': cons, 'consensus': consensus}


def fetch_top(n=100, names=False):
    global MAINTENANCE
    MAINTENANCE = False
    out = {}
    for sp, cid in SPORTS:
        if MAINTENANCE:
            break
        try:
            d = fetch_sport(cid, n, names)
        except Exception as e:
            print('contest_top:', sp, 'left out:', type(e).__name__)
            d = None
        if d and any(c['picks'] for c in d['contestants']):
            out[sp] = d
    if MAINTENANCE:
        print('contest_top: source paused, withholding partial results')
        return None
    if not out:
        return None
    return {'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sports': out}


if __name__ == '__main__':
    d = fetch_top()
    if not d:
        raise SystemExit('FAILED')
    for sp, x in d['sports'].items():
        print(sp, x['size'], 'contestants,', sum(len(c['picks']) for c in x['contestants']), 'picks,', len(x['consensus']), 'distinct;', x['consensus'][0]['n'], x['consensus'][0]['m'], x['consensus'][0]['side'])
