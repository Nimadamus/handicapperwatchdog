"""Sprint 2 (25 Dec 2026): what a free visitor sees, what a Pro member sees, and the real count of tracked pending picks.

pending_board(pend, index)   rows for the sealed Pro board: every tracked account with a pick that has not started.
pending_counts(board)        {id: [all upcoming, starting before 6 AM Pacific]}. Counts only: no game, side, price or league.
gate_public(prof)            the public copy of a profile: record, curve, streaks, 10 latest graded picks. Splits stay in the sealed file.
apply_badges(...)            writes the counts into the public files of the top profiles, after the board is known.
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PT = ZoneInfo('America/Los_Angeles')
BADGE_PROFILES = 50
FREE_LEDGER = 10
# The parts of `advanced` the free 95% ROI range and the drawdown line need.
FREE_ADVANCED = ('max_drawdown', 'peak_units', 'volatility', 'volatility_n', 'avg_stake')
FREE_WINDOWS = ('r7', 'r30')
GATED_KEYS = ('sports', 'markets', 'month', 'season', 'odds_buckets', 'fav_dog', 'plus_money', 'over_under', 'home_away',
              'teams_backing', 'teams_fading', 'conference_backing', 'division_backing', 'weekday', 'after', 'form_picks', 'form_days',
              'market_detail', 'sport_detail', 'recent_vs_lifetime', 'roi_curve', 'rolling_n', 'rolling_win', 'activity', 'best_sport',
              'best_market', 'by_sport', 'drill', '_drill', 'deep')


def stamp(value):
    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()


def tonight_end(now=None):
    """6 AM Pacific after the current evening: late West Coast games still belong to tonight."""
    d = datetime.fromtimestamp(time.time() if now is None else now, PT)
    day = d.date() if d.hour < 6 else d.date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, 6, tzinfo=PT).timestamp()


def pending_board(pend, index, now=None):
    now = time.time() if now is None else now
    ctx, board = {s['id']: s for s in index}, []
    for cid, picks in ((pend or {}).get('by_id') or {}).items():
        c = ctx.get(cid)
        if not c:
            continue
        for p in picks:
            if stamp(p['start']) <= now:
                continue
            row = dict(p, id=cid, name=c.get('name'), cw=c['w'], cl=c['l'], cp=c['p'], cpicks=c['picks'], cu=c['units'],
                       croi=c['roi'], tier=c['tier'], r30=c.get('r30'), sport=(c.get('bs') or {}).get(p.get('league')))
            if c.get('u'):
                row['u'] = c['u']
            if c.get('src'):
                row['src'] = c['src']   # where the account posts, for the source filter on the betting board
            board.append(row)
    board.sort(key=lambda r: (r['start'], -(r['cu'] if r['cu'] is not None else -1e9)))
    return board


LIVE_FIELDS = ('name', 'w', 'l', 'p', 'picks', 'units', 'roi', 'tier', 'r30', 'bs', 'u', 'src')


def live_context(index, slug_ids, listed, built_at, now=None, days=21):
    """What the API needs to turn a live export row into a board row: the masked id of each slug and the public record of each
    account that posted lately. Sealed by the build,
    one account a line, so the API parses only the ones on the board. An account quiet for longer is added by the next build once it posts."""
    since = datetime.fromtimestamp((time.time() if now is None else now) - days * 86400, timezone.utc).strftime('%Y-%m-%d')
    keep = {s['id']: {k: s[k] for k in LIVE_FIELDS if s.get(k) is not None} for s in index
               if (s.get('last_pick') or '') >= since or s['id'] in listed}
    return {'built_at': built_at, 'rows': '\n'.join('%s %s %s' % (slug, cid, json.dumps(keep[cid], separators=(',', ':'))) for slug, cid in sorted(slug_ids.items()) if cid in keep)}


def pending_counts(board, now=None):
    end, out = tonight_end(now), {}
    for p in board:
        n = out.setdefault(p['id'], [0, 0])
        n[0] += 1
        n[1] += stamp(p['start']) < end
    return out


def badge_ids(index, limit=BADGE_PROFILES):
    """Top profiles by units among established accounts that are ahead."""
    rows = [r for r in index if r.get('tier') == 'established' and (r.get('units') or 0) > 0]
    return [r['id'] for r in sorted(rows, key=lambda r: (-r['units'], r['id']))[:limit]]


def badge_text(n, tonight):
    if tonight > 0:
        return '%d Active Pending Pick%s Tonight' % (tonight, '' if tonight == 1 else 's')
    return '%d Active Pending Pick%s' % (n, '' if n == 1 else 's') if n > 0 else ''


def badge_html(n, tonight, at, href='pricing.html?src=pending_badge'):
    text = badge_text(n, tonight)
    return '' if not text else '<a class="pendbadge" data-at="%s" href="%s"><b>%s</b><span>Unlock with Pro</span></a>' % (at, href, text)


def gate_public(prof):
    for k in GATED_KEYS:
        prof.pop(k, None)
    if isinstance(prof.get('advanced'), dict):
        prof['advanced'] = {k: prof['advanced'][k] for k in FREE_ADVANCED if k in prof['advanced']}
    if isinstance(prof.get('windows'), dict):
        prof['windows'] = {k: v for k, v in prof['windows'].items() if k in FREE_WINDOWS}
    if isinstance(prof.get('summary'), dict):
        prof['summary'].pop('bs', None)
        prof['summary'].pop('by_sport', None)
    if isinstance(prof.get('ledger'), list):
        prof['ledger'] = prof['ledger'][:FREE_LEDGER]
    prof['locked'] = True
    return prof


def apply_badges(site, index, counts, at, page_of):
    """Put the real pending pick count on every profile JSON with active pending picks (capper.js)
    and inject the static header badge on the top established profiles. page_of(row) = path of the page."""
    done = 0
    by_id = {r['id']: r for r in index}
    top_ids = set(badge_ids(index))
    for cid, pair in sorted((counts or {}).items()):
        n, t = pair if pair else (0, 0)
        if n <= 0:
            continue
        path = os.path.join(site, 'data', 'p', cid + '.json')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                prof = json.load(f)
            prof['pend'] = {'n': n, 't': t, 'at': at}
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(prof, f, separators=(',', ':'))
        if cid not in top_ids or cid not in by_id:
            continue
        page = os.path.join(site, page_of(by_id[cid]))
        if os.path.exists(page):
            with open(page, encoding='utf-8', newline='') as f:
                html = f.read()
            html, k = re.subn(r'(<h1 class="idc">.*?</h1>)', lambda m: m.group(1) + badge_html(n, t, at), html, count=1, flags=re.S)
            if k:
                with open(page, 'w', encoding='utf-8', newline='') as f:
                    f.write(html)
                done += 1
    return done
