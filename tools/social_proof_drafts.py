"""HWD Phase 5 Standalone Daily Verified-Proof X Draft Generator.

SAFETY CONTRACT:
  - DRAFT-ONLY: Writes ready-to-review Markdown + JSON drafts locally. NEVER posts to X/social.
  - ZERO LEAK: Only cites strictly settled graded picks (result in W/L/P) from data/settled-proof.json
    and public aggregate counts from data/board-preview.json (never pending sides/picks).
  - ANTI-CHERRY-PICK: Requires both W and L when emitting settled receipt posts; never promises profit
    and never mentions free/cheap trials or discounts.
  - ZERO OVERLAP: Standalone script; never touches x-campaign-ops or any live posting worker.

Usage:
  python tools/social_proof_drafts.py [--out-dir <dir>] [--site <base>] [--data-dir <dir>]
"""
import argparse
import datetime
import json
import os
import urllib.request
from zoneinfo import ZoneInfo

DEFAULT_SITE = 'https://handicapperwatchdog.com'
PT = ZoneInfo('America/Los_Angeles')


def _fmt_odds(v):
    if v is None:
        return ''
    try:
        n = int(v)
        return f'+{n}' if n > 0 else str(n)
    except Exception:
        return ''


def build_drafts(settled_data, board_data, now=None, site=DEFAULT_SITE):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    pdate = now.astimezone(PT).date().isoformat()
    today_iso = now.date().isoformat()

    raw_recs = (settled_data or {}).get('receipts') or []
    # Hard boundary: strictly settled only, date <= today
    receipts = [
        x for x in raw_recs
        if isinstance(x, dict)
        and x.get('result') in ('W', 'L', 'P')
        and x.get('selection')
        and x.get('matchup')
        and str(x.get('date') or '') <= today_iso
    ][:4]
    has_w = any(x['result'] == 'W' for x in receipts)
    has_l = any(x['result'] == 'L' for x in receipts)
    balanced = receipts if (has_w and has_l) else []

    totals = (board_data or {}).get('totals') or {}
    live_picks = int(totals.get('picks') or 0)
    live_games = int(totals.get('games') or 0)
    live_accts = int(totals.get('accounts') or 0)

    s7 = (settled_data or {}).get('summary_7d') or {}
    risers = (settled_data or {}).get('top_risers_7d') or []

    utm_board = f'{site}/betting-board.html?utm_source=x&utm_medium=organic&utm_campaign=daily_proof'
    utm_pricing = f'{site}/pricing.html?utm_source=x&utm_medium=organic&utm_campaign=daily_proof'

    drafts = []
    if len(balanced) >= 2:
        lines = [
            f"• [{x['result']}] {x['selection']}{(' (' + _fmt_odds(x.get('odds')) + ')') if _fmt_odds(x.get('odds')) else ''} — {x['matchup']} ({x['name']}, {x.get('capper_record', '')})"
            for x in balanced[:3]
        ]
        live_line = (
            f"\nLive right now: {live_picks:,} pending picks across {live_games:,} upcoming games ({live_accts:,} tracked accounts)."
            if live_picks > 0 else ''
        )
        text = (
            "Recent settled Handicapper Watchdog receipts (wins & losses graded on final scores):\n\n"
            + "\n".join(lines)
            + live_line
            + f"\n\nOpen the settled betting board & verify any record free: {utm_board}"
        )
        drafts.append({
            'id': 'hwd_settled_receipts',
            'angle': 'Recent settled HWD board receipts + live slate count',
            'char_count': len(text),
            'text': text,
            'utm_url': utm_board,
        })

    if risers:
        top = risers[0]
        cid = top.get('id', '')
        utm_prof = f'{site}/capper.html?id={cid}&utm_source=x&utm_medium=organic&utm_campaign=daily_proof'
        graded_7d = int(s7.get('graded_picks_7d') or 0)
        prof_7d = int(s7.get('profitable_7d') or 0)
        act_7d = int(s7.get('active_7d') or 0)
        context_line = (
            f"Across established accounts over the last 7 days: {graded_7d:,} graded picks ({prof_7d} of {act_7d} active accounts finished positive)."
            if graded_7d > 0 else "Every pick is captured before start and graded on final scores — losses stay on the record."
        )
        text = (
            f"7-day verified mover on Handicapper Watchdog: {top['name']} ({top.get('src') or 'tracked'}) went {top['w7']}-{top['l7']} ({top['net7']:+.2f}u) over the last 7 days "
            f"({top['picks']:,} lifetime graded picks).\n\n"
            + context_line
            + f"\n\nFull verified record: {utm_prof}\nLive board counts: {utm_pricing}"
        )
        drafts.append({
            'id': 'hwd_7day_riser',
            'angle': 'Top verified 7-day mover + transparent established cohort context',
            'char_count': len(text),
            'text': text,
            'utm_url': utm_prof,
            'share_card_hint': f'python tools/share_cards.py --id {cid}',
        })

    return {
        'product': 'handicapperwatchdog',
        'mode': 'draft_only',
        'generated_at': now.isoformat(),
        'pacific_date': pdate,
        'pricing_policy': 'full_price_only ($49.99/mo or $499 lifetime; zero trials/discounts)',
        'drafts': drafts,
    }


def render_markdown(bundle):
    out = [
        f"# HWD Daily Verified-Proof X Drafts ({bundle['pacific_date']})",
        '',
        f"- **Mode:** `{bundle['mode']}` (NOT auto-posted — review before publishing)",
        f"- **Generated:** `{bundle['generated_at']}`",
        f"- **Commercial Policy:** {bundle['pricing_policy']}",
        '',
    ]
    if not bundle['drafts']:
        out.append('_No drafts generated (need balanced settled receipts or active 7-day movers)._')
    else:
        for i, d in enumerate(bundle['drafts'], 1):
            out.append(f"## Draft {i}: {d['angle']} (`{d['id']}`, {d['char_count']} chars)")
            if d.get('share_card_hint'):
                out.append(f"- Optional image card: `{d['share_card_hint']}`")
            out.append('')
            out.append('```text')
            out.append(d['text'])
            out.append('```')
            out.append('')
    return '\n'.join(out) + '\n'


def _read_json(path_or_url):
    if path_or_url.startswith('http://') or path_or_url.startswith('https://'):
        req = urllib.request.Request(path_or_url, headers={'User-Agent': 'hwd-proof-draft/1'})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    with open(path_or_url, encoding='utf-8') as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', default=os.path.join(os.getcwd(), 'drafts'))
    ap.add_argument('--site', default=DEFAULT_SITE)
    ap.add_argument('--data-dir', default='')
    args = ap.parse_args()

    site = args.site.rstrip('/')
    settled, board = None, None
    try:
        settled = _read_json(os.path.join(args.data_dir, 'settled-proof.json') if args.data_dir else f'{site}/data/settled-proof.json')
    except Exception:
        settled = None
    try:
        board = _read_json(os.path.join(args.data_dir, 'board-preview.json') if args.data_dir else f'{site}/data/board-preview.json')
    except Exception:
        board = None

    bundle = build_drafts(settled, board, site=site)
    os.makedirs(args.out_dir, exist_ok=True)
    base = os.path.join(args.out_dir, f"social_proof_hwd_{bundle['pacific_date']}")
    with open(base + '.json', 'w', encoding='utf-8') as f:
        json.dump(bundle, f, indent=2)
    with open(base + '.md', 'w', encoding='utf-8') as f:
        f.write(render_markdown(bundle))
    print(json.dumps({'ok': True, 'mode': bundle['mode'], 'drafts': len(bundle['drafts']), 'out_md': base + '.md', 'out_json': base + '.json'}))


if __name__ == '__main__':
    main()
