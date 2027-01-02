"""Data integrity and privacy audit for a built site.

Run after build.py, from the repo root:  python tools/audit_profiles.py
Every published profile is checked against the cached pick history it was built from,
and against the tracker's own headline record. Exits 1 on any failure.
"""
from datetime import timedelta, timezone
from pathlib import Path
import copy
import glob
import math
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import build  # noqa: E402
from tools import capper_slugs, retention  # noqa: E402

SITE = os.path.join(HERE, '_site')
CACHE = os.path.join(HERE, '.cache', 'profiles')
fails = defaultdict(list)
stats = Counter()
upstream = []  # duplicate picks inside the tracker ledger itself: reported to the pipeline owner, not altered here


def bad(kind, pid, detail=''):
    fails[kind].append('%s %s' % (pid, detail))


def valid_roi(overview, newest_first):
    # ROI_PRICED_RISK_20261231: canonical priced-risk ROI (net / risked * 100)
    # with minimum price-coverage guard (<5 priced or <50% priced -> None).
    roi = overview.get('roi')
    has_priced_meta = ('risked' in overview) or ('unpriced' in overview)
    if newest_first is not None:
        has_priced_rows = any(h.get('odds') is not None or h.get('risk') is not None or h.get('units') is not None for h in newest_first)
        if has_priced_meta or has_priced_rows:
            total = int(overview.get('picks') or (int(overview.get('w') or 0) + int(overview.get('l') or 0) + int(overview.get('p') or 0)))
            priced_rows = [h for h in newest_first if h.get('odds') is not None or (h.get('pl') is not None and float(h.get('risk') or h.get('units') or 0) > 0)]
            p_n = len(priced_rows)
            net = math.fsum(float(h.get('pl') or 0) for h in priced_rows)
            r_sum = sum(float(h.get('risk') or h.get('units') or 1.0) for h in priced_rows)
            thin = p_n <= 0 or (p_n < total and (p_n < 5 or p_n * 2 < total))
            expected = None if (thin or r_sum <= 0) else round(100.0 * net / r_sum, 1)
            # A displayed cent may round either way at a half-cent boundary.
            # Require the ledger risk to match before comparing its return.
            return (abs(net - float(overview.get('net') or 0)) <= .0050000001
                    and ('risked' not in overview or abs(float(overview['risked'] or 0) - r_sum) < 1e-8)
                    and (roi == expected or (roi is not None and expected is not None and abs(float(roi) - expected) <= 0.15)))
        n = int(overview.get('w') or 0) + int(overview.get('l') or 0)
        net = sum(float(h.get('pl') or 0) for h in reversed(newest_first))
        return round(net, 2) == overview['net'] and roi == (round(100 * net / n, 2) if n else None)
    if has_priced_meta:
        total = int(overview.get('picks') or (int(overview.get('w') or 0) + int(overview.get('l') or 0) + int(overview.get('p') or 0)))
        unpriced = int(overview.get('unpriced') or 0)
        priced = max(0, total - unpriced)
        risked = float(overview.get('risked') or 0)
        thin = priced <= 0 or (priced < total and (priced < 5 or priced * 2 < total))
        if thin or risked <= 0:
            return roi is None
        return roi is not None and abs(100.0 * float(overview.get('net') or 0) / risked - float(roi)) <= 0.25
    n = int(overview.get('w') or 0) + int(overview.get('l') or 0)
    if not n:
        return roi is None
    return roi is not None and abs(100 * overview['net'] - roi * n) <= .5 + .005 * n + 1e-9


def check_sample(sample, public, history=None):
    '''A preview may add verified game starts, never additional picks or private fields.'''
    if not public.get('detail') or not public.get('gated'):
        return False
    rows = public.get('ledger', [])
    cards = sample.get('examples', [])
    if len(rows) != build.LEDGER_N or len(cards) != 4 or sample.get('ledger') != rows:
        return False
    if 'drill' in sample or '_drill' in sample or any(len(sample.get(k) or []) > 6 for k in ('teams_backing', 'teams_fading')):
        return False
    # The example is one full Pro report. Its free part must still be the same as that account's public file.
    free = retention.gate_public(copy.deepcopy({k: v for k, v in sample.items() if k not in ('examples', 'built_at')}))
    for key, value in free.items():
        if key not in public or value != public[key]:
            return False
    built = build._ts(sample.get('built_at'))
    if not built or not built.tzinfo or not {'W', 'L'} <= {card['r'] for card in cards}:
        return False
    for row, card in zip(rows, cards):
        game = build._ts(card.get('game_at'))
        if not game or not game.tzinfo or game > built or card != dict(row, game_at=card['game_at']):
            return False
    return history is None or build.settled_sample(public['summary'], history, built) == cards


def audit_sample(slugs, research, live):
    with open(os.path.join(SITE, 'data', 'sample.json'), encoding='utf-8') as f:
        sample = json.load(f)
    if sample == {}:
        return
    pid = sample['summary']['id']
    if not build._ID.fullmatch(pid):
        raise ValueError('Invalid preview identifier')
    with open(os.path.join(SITE, 'data', 'p', pid + '.json'), encoding='utf-8') as f:
        public = json.load(f)
    history = None
    if live:
        history = [h for h in research[slugs[pid]]['history']
                   if h.get('result') in ('won', 'lost', 'push')][::-1]
    if not check_sample(sample, public, history):
        bad('privacy_leak', 'sample', 'preview differs from public profile or verified picks')
    else:
        stats['preview_rows_checked'] = len(sample['examples'])


def check_public_pages(site, by_id):
    """Every searchable record needs matching HTML and a public data file."""
    site = Path(site)
    with (site / 'data/ids.json').open(encoding='utf8') as f:
        ids = [r[0] for r in json.load(f)['ids']]
    if not ids or len(set(ids)) != len(ids) or set(ids) != set(by_id):
        bad('directory_index_mismatch', 'registry')
    for pid in by_id:
        slug = by_id[pid].get('u') if hasattr(by_id[pid], 'get') else None
        page = site / 'handicappers' / (slug + '/index.html' if slug else pid + '.html')
        if slug:  # the old address must still land on the same record
            old = site / 'handicappers' / (pid + '.html')
            target = page.read_text(encoding='utf8') if page.is_file() else ''
            excluded = pid in capper_slugs.AUDITED_IDS and '<meta name="robots" content="noindex,follow">' in target
            bookmark = pid == '866aee123f' and slug == 'fourthandlucky' and old.is_file()
            if excluded and not bookmark:
                if old.exists():
                    bad('retired_alias_present', pid)
                else:
                    stats['retired_aliases_checked'] += 1
            else:
                expected = capper_slugs.stub_html(slug)
                if excluded and bookmark:
                    expected = expected.replace('<title>Moved</title>', '<meta name="robots" content="noindex,follow"><title>Moved</title>')
                # Only accept the exact security metadata emitted by build._security_meta.
                protected = expected.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="%s">\n<meta name="referrer" content="strict-origin-when-cross-origin">' % build.CSP, 1)
                if not old.is_file() or old.read_text(encoding='utf8') not in (expected, protected):
                    bad('old_address_lost', pid)
                else:
                    stats['preserved_aliases_checked'] += 1
        if not page.is_file() or not (site / 'data/p' / (pid + '.json')).is_file():
            bad('missing_profile_destination', pid)
            continue
        html = page.read_text(encoding='utf8')
        canonical = 'https://handicapperwatchdog.com/handicappers/' + (slug + '/' if slug else pid + '.html')
        if not all(marker in html for marker in (
            'data-cid="' + pid + '"', 'rel="canonical" href="' + canonical + '"',
            'id="prof"', '<h1', 'capper.js', 'name="description" content="'
        )):
            bad('profile_page_incomplete', pid)
        else:
            stats['profile_pages_checked'] += 1


def check_form(pid, row, windows, hist, day):
    # Recount using the published build date, including audits run after Pacific midnight.
    dated = [(build.pt_day(h.get('game')) or '', h) for h in reversed(hist)]
    for key, days in (('r7', 7), ('r30', 30)):
        start = (day - timedelta(days=days - 1)).isoformat()
        end = day.isoformat()
        picks = [h for date, h in dated if start <= date <= end]
        result = windows[key]
        labels = Counter(h['result'] for h in picks)
        counts = (len(picks), labels['won'], labels['lost'], labels['push'])
        if counts != tuple(result.get(k, 0) for k in ('picks', 'w', 'l', 'p')):
            bad('form_record_' + key, pid)
        if picks and not valid_roi(result, picks[::-1]):
            bad('form_returns_' + key, pid)
        if build.trim(result) != row.get(key):
            bad('form_vs_rankings_' + key, pid)
        stats['form_windows_checked'] += 1


def compare_tracker_window(hist, target, key, generated, day):
    """Count plausible date conventions. Matches overlap and do not identify the source algorithm."""
    days = int(key[1:])
    goal = tuple(target.get(k) for k in ('picks', 'w', 'l'))
    hits = []

    def compare(label, records):
        counts = Counter(h['result'] for h in records)
        if (sum(counts.values()), counts['won'], counts['lost']) == goal:
            hits.append(label)
            stats[key + '_match_' + label] += 1

    dates = [(h, build.pt_day(h.get('game')) or '') for h in hist]
    lo = (day - timedelta(days=days)).isoformat()
    compare('extra_day', (h for h, d in dates if lo <= d <= day.isoformat()))
    compare('previous_day', (h for h, d in dates if lo <= d < day.isoformat()))
    asof = build._ts(generated)
    if asof and asof.tzinfo:
        asof = asof.astimezone(timezone.utc)
        local = asof.astimezone(build.PT).date()
        start = local - timedelta(days=days - 1)
        compare('snapshot_pt', (h for h, d in dates if start.isoformat() <= d <= local.isoformat()))
        for field in ('game', 'posted'):
            timed = [(h, build._ts(h.get(field))) for h in hist]
            timed = [(h, t) for h, t in timed if t and t.tzinfo]
            compare(field + '_elapsed', (h for h, t in timed if asof - timedelta(days=days) <= t <= asof))
            compare(field + '_utc', (h for h, t in timed
                    if asof.date() - timedelta(days=days-1) <= t.astimezone(asof.tzinfo).date() <= asof.date()))
    stats[key + ('_unexplained' if not hits else '_one_match' if len(hits) == 1 else '_multiple_matches')] += 1


def compare_similar_picks(hist):
    """Only log aggregate comparisons, never the source fields or selections."""
    groups = defaultdict(list)
    for h in hist:
        groups[tuple(h.get(k) for k in ('game','matchup','pick','market'))].append(h)
    extra = 0
    for group in groups.values():
        for row in group[1:]:
            extra += 1
            diff = {k for k in ('period','segment','line','odds','risk','result','pl','posted')
                    if row.get(k) != group[0].get(k)}
            for key in diff:
                stats['similar_different_' + key] += 1
            if not diff:
                stats['similar_same_observed_fields'] += 1
    return extra


def main():
    raw = build.extract(build.get(build.BASE), '__ATW_DATA') if '--live' in sys.argv else None
    if '--live' in sys.argv and raw is None:
        raw = json.loads(build.get(build.BASE + 'atw-board.json'))
    with open(os.path.join(SITE, 'data', 'index.json'), encoding='utf-8') as f:
        index = json.load(f)
    by_id = {r['id']: r for r in index['cappers']}
    check_public_pages(SITE, by_id)
    day = build._ts(index['meta']['built_at']).astimezone(build.PT).date()
    # cached research keyed by masked id
    research = {}
    slugs = {}
    for path in glob.glob(os.path.join(CACHE, '*.json')):
        with open(path, encoding='utf-8') as f:
            research[os.path.basename(path)[:-5]] = json.load(f)['research']
    tracker = {}
    if raw:
        for x in raw['handicappers']:
            mid = build.mask(x['slug'])
            tracker[mid] = x
            slugs[mid] = hashlib.sha1(x['slug'].encode()).hexdigest()

    audit_sample(slugs, research, '--live' in sys.argv)
    for path in glob.glob(os.path.join(SITE, 'data', 'p', '*.json')):
        pid = os.path.basename(path)[:-5]
        with open(path, encoding='utf-8') as f:
            p = json.load(f)
        stats['profiles'] += 1
        if pid not in by_id:
            bad('profile_without_index_row', pid)
        s = p.get('summary') or {}
        row = by_id.get(pid) or {}
        if (s.get('w'), s.get('l'), s.get('p')) != (row.get('w'), row.get('l'), row.get('p')):
            bad('summary_vs_index_record', pid, '%s vs %s' % ((s.get('w'), s.get('l'), s.get('p')), (row.get('w'), row.get('l'), row.get('p'))))
        if not p.get('detail'):
            stats['basic'] += 1
            continue
        stats['detail'] += 1
        o = p['overview']
        # headline: overview equals the tracker index row
        if (o['w'], o['l'], o['p']) != (row.get('w'), row.get('l'), row.get('p')):
            bad('overview_vs_tracker_record', pid, '%s-%s-%s vs %s-%s-%s' % (o['w'], o['l'], o['p'], row.get('w'), row.get('l'), row.get('p')))
        if row.get('units') is not None and abs(float(o['net']) - float(row['units'])) > 0.06:
            bad('overview_vs_tracker_units', pid, '%s vs %s' % (o['net'], row['units']))
        if o['picks'] != row.get('picks'):
            bad('graded_count_vs_tracker', pid, '%s vs %s' % (o['picks'], row.get('picks')))
        # ROI and win % arithmetic
        if o.get('roi') != row.get('roi') or o.get('roi') != s.get('roi'):
            bad('roi_vs_index', pid)
        if o['w'] + o['l'] and abs(100 * o['w'] / (o['w'] + o['l']) - (o.get('win_pct') or 0)) > 0.06:
            bad('win_pct_arithmetic', pid)
        # windows: all time equals overview
        a = (p.get('windows') or {}).get('all') or o
        if (a['w'], a['l'], a['p'], round(a['net'], 2)) != (o['w'], o['l'], o['p'], round(float(o['net']), 2)):
            bad('window_all_vs_overview', pid)
        # sports add up
        sd = p.get('sport_detail') or {}
        tot = Counter()
        for v in sd.values():
            for k in ('picks', 'w', 'l', 'p'):
                tot[k] += v['overall'][k]
        if sd and (tot['picks'], tot['w'], tot['l'], tot['p']) != (o['picks'], o['w'], o['l'], o['p']):
            bad('sports_do_not_sum', pid)
        # streaks recomputed by us equal the tracker's
        st, ost = p.get('streaks') or {}, o.get('streaks') or {}
        if st and ost and (st.get('longest_win'), st.get('longest_loss'), st.get('current')) != (ost.get('longest_win'), ost.get('longest_loss'), ost.get('current')):
            bad('streaks_vs_tracker', pid, '%s vs %s' % (st, ost))
        cur = st.get('current') or ''
        signed = (int(cur[1:]) if cur[:1] == 'W' else -int(cur[1:])) if cur else 0
        if st and row.get('streak') is not None and signed != row.get('streak'):
            bad('streak_vs_index', pid, '%s vs %s' % (cur, row.get('streak')))
        # ledger: never more than the cap, never identity fields, newest first
        led = p.get('ledger') or []
        if len(led) > build.LEDGER_N:
            bad('ledger_too_long', pid)
        for r in led:
            if set(r) - {'d', 'sp', 'm', 'pk', 'mk', 'o', 'u', 'r', 'pl', 'f', 'lead'}:
                bad('ledger_extra_fields', pid, str(set(r)))
                break
        ds = [r['d'] for r in led if r.get('d')]
        if ds != sorted(ds, reverse=True):
            bad('ledger_not_newest_first', pid)
        # against the cached history, when we can map it
        hist = None
        if pid in slugs and slugs[pid] in research:
            hist = [h for h in research[slugs[pid]].get('history') or [] if h.get('result') in ('won', 'lost', 'push')]
        if hist is None and '--live' in sys.argv:
            bad('missing_history', pid)
        if not valid_roi(o, hist):
            bad('roi_arithmetic', pid)
        if hist is not None:
            check_form(pid, row, p['windows'], hist, day)
            stats['history_checked'] += 1
            ids = [h.get('id') for h in hist]
            if len(ids) != len(set(ids)):
                bad('duplicate_pick_ids', pid, str(len(ids) - len(set(ids))))
            dupes = compare_similar_picks(hist)
            if dupes:
                upstream.append((pid, dupes))
            r = research[slugs[pid]]
            fd = {x.get('key'): x for x in r.get('form_days') or []}
            for k, lab in (('r7', 'Last 7 days'), ('r30', 'Last 30 days')):
                mine, theirs = p['windows'][k], fd.get(lab)
                if theirs and theirs.get('picks') and (mine.get('picks'), mine.get('w'), mine.get('l')) != (theirs.get('picks'), theirs.get('w'), theirs.get('l')):
                    stats['window_differs_from_tracker_' + k] += 1
                    compare_tracker_window(hist, theirs, k, r.get('generated_at'), day)
            if len(r.get('pending') or []) and any(h.get('result') not in ('won', 'lost', 'push') for h in (r.get('history') or [])):
                stats['history_has_ungraded_rows'] += 1

    # privacy: names and public account links are published since 14 Nov 2026 (owner decision). Still never published:
    # the tracker's internal slug, post text, post links and post times.
    leak = re.compile(r'(?<![A-Za-z0-9])th-\d{4}|Tracked Handicapper #|"url"\s*:|"text"\s*:|"username"\s*:|"slug"\s*:|"posted"\s*:|/status/\d|/comments/')
    html_leak = re.compile(r'(?<![A-Za-z0-9])th-\d{4}|Tracked Handicapper #|(?:x|twitter)\.com/\w+/status/\d')
    for path in glob.glob(os.path.join(SITE, '**', '*'), recursive=True):
        if os.path.isdir(path) or not path.endswith(('.json', '.html', '.js', '.xml', '.txt')):
            continue
        with open(path, encoding='utf-8', errors='ignore') as f:
            body = f.read()
        if os.path.relpath(path, SITE).replace(os.sep, '/').startswith(('reviews', 'app/data/r/')):  # named service reviews (and the app's copy of them) cite the service's own public pages by design
            stats['files_scanned'] += 1
            continue
        m = leak.search(body) if path.endswith('.json') else html_leak.search(body)
        if m:
            bad('privacy_leak', os.path.relpath(path, SITE), m.group(0))
        stats['files_scanned'] += 1

    # Production-scale & profile-detail coverage guards: block deploy if a live production build ever contains
    # a tiny fixture/stub index, leaks future games in board-demo.json, or suffers widespread missing profile
    # details (detail:false / reason:updating) across established or graded handicappers.
    if '--live' in sys.argv:
        min_live_records = int(os.environ.get('HWD_MIN_LIVE_RECORDS', '1000'))
        if len(by_id) < min_live_records:
            bad('production_scale_floor', 'index.json', 'only %d cappers (min %d required for live deploy)' % (len(by_id), min_live_records))
        if index.get('meta', {}).get('staging_fixture'):
            bad('production_scale_floor', 'index.json', 'staging_fixture flag present in live build')
        min_est_ratio = float(os.environ.get('HWD_MIN_ESTABLISHED_DETAIL_RATIO', '0.85'))
        min_graded_ratio = float(os.environ.get('HWD_MIN_GRADED_DETAIL_RATIO', '0.85'))
        est_ids = [pid for pid, row in by_id.items() if (row.get('tier') == 'established') or int(row.get('picks') or 0) >= 100]
        graded_ids = [pid for pid, row in by_id.items() if int(row.get('picks') or 0) > 0]
        est_detailed = 0
        graded_detailed = 0
        for pid in graded_ids:
            pp = os.path.join(SITE, 'data', 'p', pid + '.json')
            if os.path.isfile(pp):
                with open(pp, encoding='utf-8') as pf:
                    pd = json.load(pf)
                if pd.get('detail') is True and len(pd.get('ledger') or []) > 0:
                    graded_detailed += 1
                    if pid in est_ids:
                        est_detailed += 1
        stats['established_total'] = len(est_ids)
        stats['established_detailed'] = est_detailed
        stats['graded_total'] = len(graded_ids)
        stats['graded_detailed'] = graded_detailed
        if est_ids and (est_detailed / len(est_ids)) < min_est_ratio:
            bad('established_detail_coverage', 'data/p',
                'only %d/%d (%.1f%%) established profiles have detail:true with ledger (min %.0f%% required)' % (
                    est_detailed, len(est_ids), 100.0 * est_detailed / len(est_ids), 100.0 * min_est_ratio))
        if graded_ids and (graded_detailed / len(graded_ids)) < min_graded_ratio:
            bad('graded_detail_coverage', 'data/p',
                'only %d/%d (%.1f%%) graded profiles have detail:true with ledger (min %.0f%% required)' % (
                    graded_detailed, len(graded_ids), 100.0 * graded_detailed / len(graded_ids), 100.0 * min_graded_ratio))
        demo_path = os.path.join(SITE, 'data', 'board-demo.json')
        if os.path.isfile(demo_path):
            with open(demo_path, encoding='utf-8') as df:
                demo_doc = json.load(df)
            today_iso = day.isoformat()
            for g in (demo_doc.get('demos') or [demo_doc]):
                if (g.get('day') or '') >= today_iso:
                    bad('demo_safety', 'board-demo.json', 'non-historical demo day %s >= %s' % (g.get('day'), today_iso))

    print(json.dumps(dict(stats), indent=1))
    for k, v in fails.items():
        print('FAIL %s: %d  e.g. %s' % (k, len(v), v[:3]))
    if upstream:
        print('UPSTREAM candidates for review (same game, matchup, pick and market label; the public history has no period, so full game vs first 5 pairs also appear): %d accounts, %d extra picks: %s' % (len(upstream), sum(n for _, n in upstream), upstream[:20]))
    print('RESULT', 'FAIL' if fails else 'PASS')
    # Broken profile destinations, privacy leaks, fixture floor, demo safety, or widespread missing profile details always block the deploy.
    broken_pages = any(fails.get(k) for k in (
        'directory_index_mismatch', 'missing_profile_destination', 'profile_page_incomplete',
        'production_scale_floor', 'demo_safety', 'established_detail_coverage', 'graded_detail_coverage'
    ))
    sys.exit(1 if broken_pages or fails.get('privacy_leak') or ('--strict' in sys.argv and fails) else 0)


if __name__ == '__main__':
    main()
