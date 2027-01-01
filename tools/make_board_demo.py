"""Rolling daily settled-slate generator for the public Betting Board free demonstration.

Builds a multi-game completed slate from yesterday (Pacific time), or falls back to the most recent
completed date strictly before today when yesterday had no completed games.

Strict safety guarantees:
  - Only settled, final, graded picks (result in W/L/P and a valid final score) dated strictly before
    today Pacific time may ever enter board-demo.json.
  - Never exports upcoming selections, pending picks, unsettled wagers, or protected member keys.
  - Computes each handicapper's sport record strictly BEFORE the game's date using canonical priced-risk
    ROI (net units / priced units risked x 100) with the minimum price-coverage guard (<5 priced or <50%).
  - Includes up to 5 recent prior graded wagers per handicapper in that sport so visitors can inspect
    real individual wagers behind the numbers without exposing the full paid database.

CLI usage:
  Single game (legacy):
    python tools/make_board_demo.py <ledgers_dir> <index.json> <league> "<Away @ Home>" <day> <start_iso>
  Rolling completed slate:
    python tools/make_board_demo.py --rolling <profiles_or_ledgers_dir> <index.json> [--out path] [--now ISO]
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    PT = ZoneInfo('America/Los_Angeles')
except Exception:
    PT = timezone(timedelta(hours=-8))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, 'content', 'board-demo.json')
MAX_DEMO_GAMES = 8
MAX_RECENT_WAGERS = 5
SCORE_RE = re.compile(r'^\s*(\d+)\s*[-–]\s*(\d+)\s*$')


def _norm_result(val):
    v = str(val or '').strip().lower()
    if v in ('w', 'win', 'won'):
        return 'W'
    if v in ('l', 'loss', 'lost'):
        return 'L'
    if v in ('p', 'push', 'pushed'):
        return 'P'
    return ''


def _norm_row(r):
    """Normalize either a compact build.py ledger row or a Watchdog research['history'] row."""
    if not isinstance(r, dict):
        return None
    if 'sp' in r and 'm' in r:
        res = _norm_result(r.get('r'))
        day = str(r.get('d') or '')[:10]
        return {
            'd': day,
            'sp': str(r.get('sp') or '').strip(),
            'm': str(r.get('m') or '').strip(),
            'f': str(r.get('f') or '').strip(),
            'mk': str(r.get('mk') or '').strip(),
            'pk': str(r.get('pk') or '').replace('\u2212', '-').strip(),
            'o': r.get('o'),
            'u': r.get('u'),
            'lead': r.get('lead'),
            'r': res,
            'pl': r.get('pl'),
            'game': r.get('game') or r.get('g') or None,
            'posted': r.get('posted') or r.get('posted_at') or None,
        }
    if 'sport' in r and 'matchup' in r:
        res = _norm_result(r.get('result'))
        game_iso = r.get('game') or ''
        posted_iso = r.get('posted') or ''
        day = ''
        lead = None
        if game_iso:
            try:
                gt = datetime.fromisoformat(str(game_iso).replace('Z', '+00:00'))
                day = gt.astimezone(PT).strftime('%Y-%m-%d')
                if posted_iso:
                    pt_dt = datetime.fromisoformat(str(posted_iso).replace('Z', '+00:00'))
                    diff = int(round((gt - pt_dt).total_seconds() / 60))
                    if diff >= 0:
                        lead = diff
            except Exception:
                day = str(game_iso)[:10]
        return {
            'd': day,
            'sp': str(r.get('sport') or '').strip(),
            'm': str(r.get('matchup') or '').strip(),
            'f': str(r.get('final') or '').strip(),
            'mk': str(r.get('market') or '').strip(),
            'pk': str(r.get('pick') or '').replace('\u2212', '-').strip(),
            'o': r.get('odds'),
            'u': r.get('risk') if r.get('risk') is not None else r.get('units'),
            'lead': lead,
            'r': res,
            'pl': r.get('pl'),
            'game': game_iso or None,
            'posted': posted_iso or None,
        }
    return None


def _parse_score(final_str):
    m = SCORE_RE.match(str(final_str or ''))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def before(ledger, league, day):
    """[picks, units, roi, win%, W-L(-P), priced] in one league strictly before `day`.
    Uses canonical priced-risk ROI with minimum price-coverage safeguard (<5 priced or <50% priced -> None)."""
    rows = []
    for raw in ledger:
        r = _norm_row(raw) if not ('sp' in raw and 'r' in raw and len(str(raw.get('r') or '')) <= 1) else raw
        if r and r['sp'] == league and (r['d'] or '9') < day and r['r'] in ('W', 'L', 'P'):
            rows.append(r)
    if not rows:
        return None
    w = sum(1 for r in rows if r['r'] == 'W')
    l = sum(1 for r in rows if r['r'] == 'L')
    p = sum(1 for r in rows if r['r'] == 'P')
    priced_rows = [r for r in rows if r.get('o') is not None or (r.get('pl') is not None and float(r.get('u') or 0) > 0)]
    priced_n = len(priced_rows)
    net = sum(float(r.get('pl') or 0) for r in priced_rows)
    risk = sum(float(r.get('u') or 1.0) for r in priced_rows)
    total = len(rows)
    thin = priced_n <= 0 or (priced_n < total and (priced_n < 5 or priced_n * 2 < total))
    roi = None if (thin or risk <= 0) else round(100.0 * net / risk, 1)
    win_pct = round(100.0 * w / (w + l), 1) if (w + l) else None
    rec = '%d-%d' % (w, l) + ('-%d' % p if p else '')
    return [total, round(net, 2) if priced_n else 0.0, roi, win_pct, rec, priced_n]


def _recent_prior_wagers(ledger, league, day, limit=MAX_RECENT_WAGERS):
    """Up to `limit` most recent settled wagers by this account in `league` strictly before `day`."""
    rows = [r for r in ledger if r['sp'] == league and (r['d'] or '9') < day and r['r'] in ('W', 'L', 'P')]
    rows.sort(key=lambda r: (r['d'], r.get('game') or ''), reverse=True)
    out = []
    for r in rows[:limit]:
        out.append({
            'd': r['d'],
            'm': r['m'],
            'mk': r['mk'],
            'pk': r['pk'],
            'o': r['o'],
            'r': r['r'],
            'pl': round(float(r['pl']), 2) if r.get('pl') is not None else None,
        })
    return out


def _fmt_day_label(day_iso):
    dt = datetime.strptime(day_iso, '%Y-%m-%d')
    return '%s %d, %d' % (dt.strftime('%b'), dt.day, dt.year)


def build_rolling_slate(ledgers_by_id, index, now=None, max_games=MAX_DEMO_GAMES, min_accounts=2):
    """Build a rolling multi-game settled demonstration slate strictly prior to today (PT).

    `ledgers_by_id`: dict mapping capper id -> list of ledger/history rows.
    `index`: dict with `'cappers'` list (from index.json) or dict mapping capper id -> capper metadata.
    `now`: optional epoch seconds or datetime (UTC/aware) for deterministic runs & testing.
    Returns None if no valid completed slate exists.
    """
    if now is None:
        now_dt = datetime.now(PT)
    elif isinstance(now, (int, float)):
        now_dt = datetime.fromtimestamp(now, timezone.utc).astimezone(PT)
    elif isinstance(now, str):
        now_dt = datetime.fromisoformat(now.replace('Z', '+00:00')).astimezone(PT)
    else:
        now_dt = now.astimezone(PT) if now.tzinfo else now.replace(tzinfo=PT)

    today_iso = now_dt.strftime('%Y-%m-%d')
    yesterday_iso = (now_dt - timedelta(days=1)).strftime('%Y-%m-%d')
    today_start_utc = datetime(now_dt.year, now_dt.month, now_dt.day, tzinfo=PT).astimezone(timezone.utc)

    if isinstance(index, dict) and 'cappers' in index:
        ctx = {c['id']: c for c in index['cappers'] if c.get('id')}
    elif isinstance(index, dict):
        ctx = index
    else:
        ctx = {c['id']: c for c in index if c.get('id')}

    # Normalize ledgers once per account and index all strictly completed games (< today PT)
    norm_ledgers = {}
    by_day_game = defaultdict(list)  # (day, league, matchup) -> list of (cid, row)
    for cid, raw_rows in (ledgers_by_id or {}).items():
        if cid not in ctx or not raw_rows:
            continue
        cleaned = []
        for raw in raw_rows:
            nr = _norm_row(raw)
            if nr and nr['r'] in ('W', 'L', 'P') and nr['d'] and nr['sp']:
                cleaned.append(nr)
        if not cleaned:
            continue
        norm_ledgers[cid] = cleaned
        for nr in cleaned:
            if nr['d'] >= today_iso:
                continue  # NEVER include today or future games
            if ' @ ' not in nr['m']:
                continue
            if _parse_score(nr['f']) is None:
                continue  # NEVER include games without a final score
            if nr.get('game'):
                try:
                    gdt = datetime.fromisoformat(str(nr['game']).replace('Z', '+00:00'))
                    if gdt >= today_start_utc:
                        continue
                except Exception:
                    pass
            by_day_game[(nr['d'], nr['sp'], nr['m'])].append((cid, nr))

    # Group eligible games by day (require >= min_accounts distinct handicappers per game)
    games_by_day = defaultdict(list)
    for (day, league, matchup), entries in by_day_game.items():
        accts = {cid for cid, _ in entries}
        if len(accts) < min_accounts:
            continue
        # Ensure consistent final score across rows (take consensus final if minor discrepancy)
        score_counts = defaultdict(int)
        for _, nr in entries:
            sc = _parse_score(nr['f'])
            if sc is not None:
                score_counts[sc] += 1
        if not score_counts:
            continue
        top_score = max(score_counts.items(), key=lambda kv: kv[1])[0]
        matching = [(cid, nr) for cid, nr in entries if _parse_score(nr['f']) == top_score]
        accts_ok = {cid for cid, _ in matching}
        if len(accts_ok) < min_accounts:
            continue
        games_by_day[day].append({
            'day': day,
            'league': league,
            'matchup': matchup,
            'score': top_score,
            'accounts': len(accts_ok),
            'entries': matching,
        })

    if not games_by_day:
        return None

    # Prefer yesterday PT; fall back to most recent completed day strictly < today PT
    if yesterday_iso in games_by_day:
        target_day = yesterday_iso
        is_yesterday = True
    else:
        target_day = max(games_by_day.keys())
        is_yesterday = False

    candidates = sorted(games_by_day[target_day], key=lambda g: (-g['accounts'], -len(g['entries']), g['league'], g['matchup']))

    # Select up to max_games ensuring multi-sport breadth first (top game from each league), then fill by accounts
    chosen, seen_keys, seen_leagues = [], set(), set()
    for g in candidates:
        k = (g['league'], g['matchup'])
        if g['league'] not in seen_leagues and len(chosen) < max_games:
            chosen.append(g)
            seen_keys.add(k)
            seen_leagues.add(g['league'])
    for g in candidates:
        k = (g['league'], g['matchup'])
        if k not in seen_keys and len(chosen) < max_games:
            chosen.append(g)
            seen_keys.add(k)
    chosen.sort(key=lambda g: (-g['accounts'], -len(g['entries']), g['league'], g['matchup']))

    demos = []
    for g in chosen:
        away, home = g['matchup'].split(' @ ', 1)
        start_isos = [nr['game'] for _, nr in g['entries'] if nr.get('game')]
        start_iso = min(start_isos) if start_isos else (target_day + 'T18:00:00Z')
        # Normalize start_iso to Z suffix
        try:
            start_iso = datetime.fromisoformat(str(start_iso).replace('Z', '+00:00')).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        except Exception:
            start_iso = target_day + 'T18:00:00Z'

        picks = []
        prior_cache = {}
        recent_cache = {}
        for cid, nr in g['entries']:
            c = ctx[cid]
            if cid not in prior_cache:
                prior_cache[cid] = before(norm_ledgers[cid], g['league'], target_day)
                recent_cache[cid] = _recent_prior_wagers(norm_ledgers[cid], g['league'], target_day)
            row_obj = {
                'id': cid,
                'name': c.get('name') or c.get('u') or ('#' + cid[:6].upper()),
                'u': c.get('u') or '',
                'src': c.get('src') or c.get('source') or '',
                'league': g['league'],
                'matchup': g['matchup'],
                'start': start_iso,
                'bet_type': nr['mk'] or 'Straight',
                'selection': nr['pk'],
                'odds': nr['o'],
                'line': None,
                'units': nr['u'],
                'lead': nr['lead'],
                'posted_at': nr.get('posted'),
                'sport': prior_cache[cid],
                'recent': recent_cache[cid],
                'r': nr['r'],
                'pl': round(float(nr['pl']), 4) if nr.get('pl') is not None else 0.0,
            }
            picks.append(row_obj)

        picks.sort(key=lambda p: (-(p['sport'][1] if p['sport'] else -1e9), p['id']))
        demos.append({
            'league': g['league'],
            'matchup': g['matchup'],
            'day': target_day,
            'start': start_iso,
            'final': {away: g['score'][0], home: g['score'][1]},
            'accounts': len({p['id'] for p in picks}),
            'picks': picks,
        })

    lead = demos[0]
    sports = sorted({d['league'] for d in demos})
    total_picks = sum(len(d['picks']) for d in demos)
    total_accounts = len({p['id'] for d in demos for p in d['picks']})
    label_prefix = 'Yesterday' if is_yesterday else 'Latest completed slate'
    return {
        # Backwards-compatible lead game fields at top level
        'league': lead['league'],
        'matchup': lead['matchup'],
        'day': lead['day'],
        'start': lead['start'],
        'final': lead['final'],
        'accounts': lead['accounts'],
        'picks': lead['picks'],
        # Rolling multi-game slate metadata
        'rolling': True,
        'slate_date': target_day,
        'slate_is_yesterday': is_yesterday,
        'slate_label': '%s — %s (PT)' % (label_prefix, _fmt_day_label(target_day)),
        'timezone': 'America/Los_Angeles',
        'generated_at': now_dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'sports': sports,
        'slate_totals': {'games': len(demos), 'picks': total_picks, 'accounts': total_accounts},
        'demos': demos,
    }


def _load_ledgers_from_folder(folder):
    """Load ledgers from either a build.py opened-ledgers folder (<id>.json with 'ledger')
    or a .cache/profiles folder (<sha>.json with research['history'] + capper id)."""
    out = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith('.json'):
            continue
        fp = os.path.join(folder, name)
        try:
            data = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get('ledger'), list):
            out[name[:-5]] = data['ledger']
        elif isinstance(data, dict) and isinstance(data.get('research'), dict) and isinstance(data['research'].get('history'), list):
            cid = data.get('id') or name[:-5]
            out[cid] = data['research']['history']
    return out


def build(folder, index, league, matchup, day, start):
    """Legacy single-game builder preserved for backwards compatibility."""
    ctx, picks, finals = {c['id']: c for c in index['cappers']}, [], set()
    for name in sorted(os.listdir(folder)):
        cid = name[:-5]
        c = ctx.get(cid)
        if not name.endswith('.json') or not c:
            continue
        with open(os.path.join(folder, name), encoding='utf-8') as f:
            ledger = json.load(f)['ledger']
        for r in ledger:
            if r['m'] != matchup or r['d'] != day or r['sp'] != league:
                continue
            finals.add(r['f'])
            picks.append({'id': cid, 'name': c.get('name'), 'u': c.get('u'), 'src': c.get('src'), 'league': league, 'matchup': matchup,
                          'start': start, 'bet_type': r['mk'], 'selection': r['pk'].replace('\u2212', '-'), 'odds': r['o'], 'line': None,
                          'units': r['u'], 'lead': r['lead'], 'sport': before(ledger, league, day), 'r': r['r'], 'pl': r['pl']})
    if len(finals) != 1:
        raise SystemExit('the final is not the same on every row: %s' % finals)
    picks.sort(key=lambda p: (-(p['sport'][1] if p['sport'] else -1e9), p['id']))
    away, home = matchup.split(' @ ')
    return {'league': league, 'matchup': matchup, 'day': day, 'start': start, 'final': dict(zip((away, home), map(int, finals.pop().split('-')))),
            'accounts': len({p['id'] for p in picks}), 'picks': picks}


if __name__ == '__main__':
    if len(sys.argv) >= 2 and sys.argv[1] == '--rolling':
        ap = argparse.ArgumentParser(description='Generate rolling daily completed slate for board-demo.json')
        ap.add_argument('--rolling', action='store_true')
        ap.add_argument('folder', help='Folder of ledger or cached profile JSONs')
        ap.add_argument('index', help='Path to site index.json')
        ap.add_argument('--out', default=OUT)
        ap.add_argument('--now', default=None, help='Override current timestamp (ISO-8601) for testing')
        ap.add_argument('--max-games', type=int, default=MAX_DEMO_GAMES)
        ap.add_argument('--min-accounts', type=int, default=2)
        args = ap.parse_args()
        with open(args.index, encoding='utf-8') as f:
            idx_data = json.load(f)
        ledgers = _load_ledgers_from_folder(args.folder)
        d = build_rolling_slate(ledgers, idx_data, now=args.now, max_games=args.max_games, min_accounts=args.min_accounts)
        if not d:
            raise SystemExit('No eligible completed slate found prior to today PT.')
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
        print('rolling board demo (%s): %d games, %d picks, %d accounts, sports=%s, %d bytes' % (
            d['slate_label'], d['slate_totals']['games'], d['slate_totals']['picks'],
            d['slate_totals']['accounts'], ','.join(d['sports']), os.path.getsize(args.out)))
    else:
        folder, idx, league, matchup, day, start = sys.argv[1:7]
        with open(idx, encoding='utf-8') as f:
            d = build(folder, json.load(f), league, matchup, day, start)
        with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
        w = sum(p['r'] == 'W' for p in d['picks'])
        print('board demo: %d picks, %d accounts, %d won, %d bytes' % (len(d['picks']), d['accounts'], w, os.path.getsize(OUT)))
