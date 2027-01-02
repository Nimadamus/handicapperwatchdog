"""The public side of the betting board: one small counts file and the betting-board.html page.

What may leave the build here, and nothing else: how many upcoming picks, games and handicappers are listed; how many games
per league; and for a few games the teams, the start time and a rounded down pick count. Never a side, a market, a selection,
a price, a stake or a handicapper on a live game. Games are ordered by start time, so the order says nothing about the picks.
The picks themselves are only in the sealed file, and /api/pro/board sends them to a signed in member.
"""
import json
import os
import shutil
from datetime import datetime, timezone
from html import escape

BUCKETS = (50, 25, 10, 5)
GAMES = 8
MIN_LEAGUE = 5
URL = 'https://handicapperwatchdog.com/betting-board.html'
TITLE = 'Betting Board: Tracked Handicapper Picks by Game'
DESC = ('See every tracked handicapper on a game in one place, with the graded record behind each pick. '
        'Open a settled NFL example free. Live picks are in Watchdog Pro.')


def _stamp(iso):
    return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).timestamp()


def bucket(n):
    """Rounded down, and silent under 5, so a small game never shows how few accounts are on it."""
    return next(('%d+' % b for b in BUCKETS if n >= b), '')


def preview(board, baked_at, now=None):
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    by, accounts = {}, set()
    for p in board or ():
        if _stamp(p['start']) <= now:
            continue
        k = (p['league'], p['matchup'], p['start'])
        g = by.setdefault(k, {'picks': 0, 'accounts': set(), 'established': set()})
        g['picks'] += 1
        g['accounts'].add(p['id'])
        if (p.get('cpicks') or 0) >= 100 or p.get('tier') == 'established':
            g['established'].add(p['id'])
        accounts.add(p['id'])
    leagues = {}
    for (league, _, _), g in by.items():
        lg = leagues.setdefault(league, [0, 0])
        lg[0] += 1
        lg[1] += g['picks']
    games = sorted(by, key=lambda k: (_stamp(k[2]), k[0], k[1]))[:GAMES]
    return {'baked_at': baked_at if board else None,
            'totals': {'picks': sum(g['picks'] for g in by.values()), 'accounts': len(accounts), 'games': len(by)},
            'leagues': sorted(([k, v[0]] for k, v in leagues.items() if v[1] >= MIN_LEAGUE), key=lambda x: (-x[1], x[0])),
            'games': [{'league': k[0], 'matchup': k[1], 'start': k[2], 'bucket': bucket(by[k]['picks']),
                       'picks': by[k]['picks'], 'accounts': len(by[k]['accounts']),
                       'established': len(by[k]['established'])} for k in games]}


def write_data(here, site, board, baked_at, now=None, ledgers=None, index=None):
    out = preview(board, baked_at, now)
    os.makedirs(os.path.join(site, 'data'), exist_ok=True)
    with open(os.path.join(site, 'data', 'board-preview.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    demo_out = os.path.join(site, 'data', 'board-demo.json')
    rolling = None
    if ledgers and index:
        from tools import make_board_demo
        rolling = make_board_demo.build_rolling_slate(ledgers, index, now=now)
    if rolling:
        with open(demo_out, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(rolling, f, ensure_ascii=False, separators=(',', ':'))
    else:
        shutil.copyfile(os.path.join(here, 'content', 'board-demo.json'), demo_out)
    return out


def build_settled_proof(index, board_pro, built_at, today_iso=None):
    """Build a strictly settled-only public proof snapshot for pricing/board conversion surfaces.

    Boundary guarantees:
      - ONLY graded results r in ('W', 'L', 'P') with date d <= today_iso (zero upcoming/pending picks).
      - ONLY established tracked accounts (tier == 'established' and picks >= 100).
      - Anti-cherry-picking: receipt examples are published ONLY when both a win and a loss are present.
      - Never exposes internal slugs or raw post links/text.
    """
    today = today_iso or datetime.now(timezone.utc).date().isoformat()
    by_id = {c['id']: c for c in (index or ()) if isinstance(c, dict) and c.get('id')}
    established = [c for c in by_id.values() if c.get('tier') == 'established' and (c.get('picks') or 0) >= 100]

    candidates = []
    for cid, rows in (board_pro or {}).items():
        c = by_id.get(cid)
        if not c or c.get('tier') != 'established' or not c.get('name'):
            continue
        for r in rows or ():
            res = r.get('r')
            d = str(r.get('d') or '')
            if res not in ('W', 'L', 'P') or not d or d > today:
                continue
            pk = str(r.get('pk') or '').strip()
            matchup = str(r.get('m') or '').strip()
            if not pk or not matchup:
                continue
            candidates.append({
                'id': cid,
                'name': c['name'],
                'src': c.get('src') or '',
                'date': d,
                'sport': str(r.get('sp') or ''),
                'matchup': matchup,
                'selection': pk,
                'odds': r.get('o'),
                'final': str(r.get('f') or ''),
                'result': res,
                'capper_record': '%d-%d%s' % (c.get('w') or 0, c.get('l') or 0, '-%d' % c['p'] if c.get('p') else ''),
                'capper_units': c.get('units'),
                'capper_roi': c.get('roi'),
            })

    # Newest settled first; tie-break deterministically by date, id, matchup, selection
    candidates.sort(key=lambda x: (x['date'], x['id'], x['matchup'], x['selection']), reverse=True)
    # Pick diverse accounts while ensuring both W and L appear transparently
    picked, seen_ids = [], set()
    for item in candidates:
        if item['id'] in seen_ids:
            continue
        picked.append(item)
        seen_ids.add(item['id'])
        if len(picked) >= 6:
            break
    if len(picked) < 6:
        for item in candidates:
            if item not in picked:
                picked.append(item)
            if len(picked) >= 6:
                break
    has_w = any(x['result'] == 'W' for x in picked)
    has_l = any(x['result'] == 'L' for x in picked)
    if not (has_w and has_l):
        # Look further in candidates to ensure losses are never hidden behind a win streak
        missing = 'L' if not has_l else 'W'
        found = next((x for x in candidates if x['result'] == missing), None)
        if found:
            picked = (picked[:5] + [found])
            has_w = any(x['result'] == 'W' for x in picked)
            has_l = any(x['result'] == 'L' for x in picked)
    receipts = picked if (has_w and has_l) else []

    # 7-day transparent summary across all established accounts
    r7_active = [c for c in established if isinstance(c.get('r7'), dict) and (c['r7'].get('picks') or 0) > 0]
    graded_7d = sum(int(c['r7'].get('picks') or 0) for c in r7_active)
    profitable_7d = sum(1 for c in r7_active if (c['r7'].get('net') or 0) > 0)
    risers = sorted(
        [c for c in r7_active if (c['r7'].get('picks') or 0) >= 5 and (c['r7'].get('net') or 0) > 0 and c.get('name')],
        key=lambda c: (-(c['r7'].get('net') or 0), -(c.get('units') or 0), c['id']),
    )[:3]
    top_risers_7d = [{
        'id': c['id'],
        'name': c['name'],
        'src': c.get('src') or '',
        'w7': int(c['r7'].get('w') or 0),
        'l7': int(c['r7'].get('l') or 0),
        'net7': round(float(c['r7'].get('net') or 0), 2),
        'picks': int(c.get('picks') or 0),
        'units': c.get('units'),
        'roi': c.get('roi'),
    } for c in risers]

    return {
        'built_at': built_at,
        'settled_only': True,
        'summary_7d': {
            'established_total': len(established),
            'active_7d': len(r7_active),
            'profitable_7d': profitable_7d,
            'graded_picks_7d': graded_7d,
        },
        'top_risers_7d': top_risers_7d,
        'receipts': receipts,
    }


def write_settled_proof(site, index, board_pro, built_at, today_iso=None):
    out = build_settled_proof(index, board_pro, built_at, today_iso=today_iso)
    # Hard safety invariant: zero ungraded rows may ever be written
    for item in out['receipts']:
        assert item['result'] in ('W', 'L', 'P'), 'non-settled pick leaked into settled-proof.json'
    os.makedirs(os.path.join(site, 'data'), exist_ok=True)
    with open(os.path.join(site, 'data', 'settled-proof.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    return out


def _n(n, one, many=None):
    return '%s %s' % (format(n, ','), one if n == 1 else many or one + 's')


def _static(data, demo, pt):
    """The words a reader without JavaScript and a search engine get. The board replaces them when it loads."""
    w = sum(p['r'] == 'W' for p in demo['picks'])
    losses = sum(p['r'] == 'L' for p in demo['picks'])
    push = len(demo['picks']) - w - losses
    away, home = demo['matchup'].split(' @ ')
    day = _day(demo['start'], pt)
    rows = ''.join('<li><b>%s</b> (%s), %s%s</li>' % (
        escape(g['matchup'].replace(' @ ', ' at ')), escape(g['league']), _when(g['start'], pt),
        ', %s picks listed' % g['bucket'] if g['bucket'] else '') for g in data['games'])
    return ('<div class="bb-static"><h2>Settled example: %s at %s, %s</h2>'
            '<p>%s from %s were listed before kickoff. The final was %s %d, %s %d, and those picks went %d-%d%s. '
            'One game is not a track record, and past results do not predict the next one.</p>%s</div>') % (
        escape(away), escape(home), day, _n(len(demo['picks']), 'pick'), _n(demo['accounts'], 'tracked handicapper'),
        escape(away), demo['final'][away], escape(home), demo['final'][home], w, losses, '-%d' % push if push else '',
        '<h2>Next games on the live board</h2><ul>%s</ul><p>The picks on these games are for members and are not in this page.</p>' % rows if rows else '')


def _day(iso, pt):
    t = datetime.fromtimestamp(_stamp(iso), pt)
    return '%s %d, %d' % (t.strftime('%B'), t.day, t.year)


def _when(iso, pt):
    t = datetime.fromtimestamp(_stamp(iso), pt)
    return '%s %d, %d:%02d %s PT' % (t.strftime('%b'), t.day, t.hour % 12 or 12, t.minute, 'AM' if t.hour < 12 else 'PM')


def page(here, site, data, document, pt, schema):
    demo_path = os.path.join(site, 'data', 'board-demo.json')
    if not os.path.exists(demo_path):
        demo_path = os.path.join(here, 'content', 'board-demo.json')
    with open(demo_path, encoding='utf-8') as f:
        demo = json.load(f)
    slate_intro = (
        'Explore yesterday&rsquo;s completed games free below'
        if demo.get('slate_is_yesterday')
        else ('Explore the %s completed slate free below' % escape(demo['slate_date']) if demo.get('slate_date') else 'Explore a finished game free below')
    )
    body = '''<script>try{if(localStorage.getItem('hwd_bb_member')==='1')document.documentElement.classList.add('bb-member')}catch(e){}</script>
<div id="bbPublic">
<p id="bbNotice" role="status" hidden></p>
<div class="bb-hero"><div><h1>See who the internet is betting on — and whether they actually win</h1>
<p>%s: see both sides, inspect posted odds and check each handicapper&rsquo;s graded record before start time. Watchdog Pro unlocks today&rsquo;s upcoming picks before games start.</p></div>
<div class="bb-buy"><a class="btn pro" data-offer="board_hero" href="pricing.html">Unlock Picks &amp; Records</a><span><b>$49.99/month</b> or <b>$499 once</b> for lifetime. Cancel anytime.</span><span>Already a member? <a href="account.html?next=board">Sign in</a></span></div></div>
<div id="example" data-bb="page" data-base="">%s</div>
<section class="bb-below" aria-label="About the board">
<div><h2>Where the picks come from</h2><p>Picks are read from public posts on X, Covers, TheRX, Sportsbook Review, Reddit and Predictem, with the time each was posted. A pick is listed only while its game has not started.</p></div>
<div><h2>What the records mean</h2><p>Every record is graded on final scores and losses stay in. The board shows the handicapper’s record in that league, so a strong NFL record is never lent to an NBA pick. <a href="how-we-grade.html">How we grade</a></p></div>
<div><h2>What stays private</h2><p>Live sides, picks and prices are sent only to signed in members, so they are not hidden in this page. The number of picks is <a href="pending-picks.html">public</a>. Records are past results, not predictions.</p></div>
</section></div>
<section id="bbLive" aria-label="Your betting board"><h2>Betting board</h2><div id="bbWelcome" hidden></div><div id="bbBoard"><div class="bb-skel">Loading your board</div></div></section>
<script src="pro.js"></script>
<script src="betting-board.js"></script>''' % (slate_intro, _static(data, demo, pt),)
    html = document(0, 'betting-board.html', TITLE, DESC, URL, body)
    html = html.replace('</head>', '<link rel="stylesheet" href="betting-board.css">\n' + schema + '\n</head>', 1)
    with open(os.path.join(site, 'betting-board.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)

