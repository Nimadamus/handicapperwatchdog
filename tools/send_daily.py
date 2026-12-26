"""Watchdog Pro daily summary email. Opt in, off by default, switched on from the dashboard (7 Dec 2026).

What a subscriber gets: yesterday's graded results from the accounts they follow, the streak alerts they set, and the open
contest sides (Covers King of Covers top 100 per sport) that reach their agreement level in the sports they chose.
Nothing new means no email. The API lists who is due today, claims each one before mailing and sends the email itself, so a
rerun never mails twice and no address or mail key is needed here.

Scheduled by .github/workflows/daily.yml (8 AM Pacific, on GitHub's servers). Dry run prints the emails and sends nothing:
  python tools/hwd_secrets.py run -- python tools/send_daily.py --dry-run
Needs ALERTS_TOKEN and HWD_PRO_KEY (opens the sealed logs).
HWD_API and HWD_SITE point it at a local dev server; mail is only ever sent when both are production.
"""
import argparse, base64, datetime, hashlib, hmac, json, os, sys, time, urllib.request
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import send_digest as D

API = os.environ.get('HWD_API', D.API)
SITE = os.environ.get('HWD_SITE', D.SITE)
LOCAL = (API, SITE) != (D.API, D.SITE)
MAX_SIDES, MAX_ROWS = 5, 8


def unseal(secret, label, blob):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hmac.new(secret.encode(), label.encode(), hashlib.sha256).digest()
    raw = base64.b64decode(blob)
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], None).decode('utf-8'))


def sealed(secret, label, name, stamp):
    req = urllib.request.Request(f'{SITE}/data/x/{name}.bin?d={stamp}', headers=D.UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        blob = r.read().decode().strip()
    if '.' in blob:  # sealed with a daily key: "20261209.<base64>"
        day, blob = blob.split('.', 1)
        label = f'{label}-{day}'
    return unseal(secret, label, blob)


def odds(o):
    return '' if o is None else f' ({o:+d})' if isinstance(o, int) else f' ({o})'


def account_part(c, rows, rule, yday):
    """Text for one followed account, or None when there is nothing the subscriber asked for."""
    new = [x for x in rows if x.get('d') == yday and x.get('r') in ('W', 'L', 'P')]
    if not new:
        return None
    name = (c.get('name') or '#' + c['id'][:6].upper()) + (f" ({c['src']})" if c.get('src') else '')
    streak, need, out = int(c.get('streak') or 0), int(rule.get('streak') or 0), []
    if need and abs(streak) >= need:
        out.append(f"  Streak alert: {abs(streak)} {'wins' if streak > 0 else 'losses'} in a row")
    if rule.get('results', True):
        n = {k: sum(x['r'] == k for x in new) for k in 'WLP'}
        out.append(f"  {D.rec(n['W'], n['L'], n['P'])}, {D.units(sum(x.get('pl') or 0 for x in new))}")
        word = {'W': 'Won', 'L': 'Lost', 'P': 'Push'}
        out += [f"  {word[x['r']]}: {x['pk'].replace(chr(0x2212), '-')}{odds(x.get('o'))}, {x['m']}" for x in new[:MAX_ROWS]]
        if len(new) > MAX_ROWS:
            out.append(f'  and {len(new) - MAX_ROWS} more')
    return '\n'.join([name] + out + [f"  {SITE}/handicappers/{c['u'] + '/' if c.get('u') else c['id'] + '.html'}"]) if out else None


def side(e):
    line = e.get('line')
    if line is None:
        return e['side']
    plus = '+' if line > 0 and e['side'].isalpha() and e['side'].isupper() and 2 <= len(e['side']) <= 5 else ''
    return f"{e['side']} {plus}{f'{line:g}' if isinstance(line, (int, float)) else line}"


def still_open(d, today):
    """Contest dates are text such as 'Dec 7' without a year. Only a date that is clearly past is dropped: the source lists pending picks only."""
    t = datetime.date.fromisoformat(today)
    days = []
    for y in (t.year - 1, t.year, t.year + 1):
        try:
            days.append(datetime.datetime.strptime(f'{d} {y}', '%b %d %Y').date())
        except ValueError:
            pass
    return not days or min(days, key=lambda x: abs((x - t).days)) >= t


def against(e, rows):
    """Contestants on the opposite side of the same game: a total against a total, a team against a team."""
    tot = lambda x: x['side'].lower() in ('over', 'under')
    return sum(x['n'] for x in rows if (x['d'], x['m']) == (e['d'], e['m']) and x['side'] != e['side'] and tot(x) == tot(e))


def contest_part(cons, sports, need, today):
    out = []
    for sp in sports:
        d = (cons or {}).get('sports', {}).get(sp)
        hits = [e for e in d['consensus'] if e['n'] >= need and still_open(e['d'], today)] if d else []
        if hits:
            hits.sort(key=lambda e: -e['n'])
            out.append(sp + '\n' + '\n'.join(f"  {side(e)}, {e['m']}: {e['n']} of {d['size']}, {against(e, d['consensus'])} on the other side" for e in hits[:MAX_SIDES]) +
                       (f'\n  and {len(hits) - MAX_SIDES} more on your dashboard' if len(hits) > MAX_SIDES else ''))
    return '\n\n'.join(out)


def body_for(acct, by_id, rows_of, cons, today, yday):
    accounts = []
    for i in acct['follows']:
        if i in by_id:
            t = account_part(by_id[i], rows_of(i), (acct.get('rules') or {}).get(i) or {}, yday)
            if t:
                accounts.append(t)
    contest = contest_part(cons, acct.get('sports') or [], acct.get('min_agree') or 5, today)
    if not accounts and not contest:
        return None
    parts = ['Your Watchdog Pro daily summary']
    if accounts:
        parts.append(f'GRADED RESULTS FROM YOUR WATCHLIST, GAMES ON {yday}\n\n' + '\n\n'.join(accounts))
    if contest:
        parts.append('OPEN CONTEST PICKS\nSides that contestants in the top 100 of the public Covers King of Covers leaderboards have open. '
                     'They are separate from the accounts we grade.\n\n' + contest)
    parts += [f'Open your dashboard: {SITE}/dashboard.html',
              'Records are past results, not predictions or a guarantee. 21+. Gambling problem? Call 1 800 GAMBLER.',
              f"Change what is in this email on your dashboard. Stop it: {acct['unsub']}"]
    return '\n\n'.join(parts)


def wait_for(now):
    """Seconds until the 8 to 11 AM Pacific sending window, 0 inside it, None when this run has nothing to do."""
    m = now.hour * 60 + now.minute
    return None if m < 450 or m >= 660 else max(0, 480 * 60 - m * 60 - now.second)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--only', help='one account id')
    ap.add_argument('--scheduled', action='store_true', help='wait for 8 AM Pacific, stop outside 7:30 to 11 AM, keep the public log free of customer data')
    a = ap.parse_args()
    tok, secret = (os.environ.get(k) for k in ('ALERTS_TOKEN', 'HWD_PRO_KEY'))
    if not tok or not secret:
        sys.exit('missing ALERTS_TOKEN or HWD_PRO_KEY')
    if os.environ.get('GITHUB_ACTIONS') and (a.dry_run or not a.scheduled):
        sys.exit('the Actions log is public: only --scheduled runs there')
    say = (lambda *x: None) if a.scheduled else (lambda *x: print(*x, flush=True))
    if a.scheduled:
        w = wait_for(datetime.datetime.now(ZoneInfo('America/Los_Angeles')))
        if w is None:
            return print('outside the sending window, nothing to do')
        time.sleep(w)
    if LOCAL and not a.dry_run:
        sys.exit('a local API or site is for --dry-run only')
    now = datetime.datetime.now(ZoneInfo('America/Los_Angeles')).date()
    today, yday = str(now), str(now - datetime.timedelta(days=1))
    auth = {'x-alerts-token': tok}
    due = D.get(f'{API}/api/daily/list?day={today}', auth)['accounts']
    if a.only:
        due = [x for x in due if x['id'] == a.only]
    say(f'{today}: {len(due)} due')
    if not due:
        return print('finished')
    by_id = {c['id']: c for c in D.get(f'{SITE}/data/index.json?daily={today}')['cappers']}
    try:
        cons = sealed(secret, 'consensus', 'consensus', today)
        age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(cons['fetched_at'].replace('Z', '+00:00'))
        if age > datetime.timedelta(hours=6):
            print('contest picks left out: copy is', age, 'old', flush=True)
            cons = None
    except Exception as e:
        print('contest picks left out:', str(e)[:120], flush=True)
        cons = None
    logs = {}

    def rows_of(i):
        if i not in logs:
            try:
                logs[i] = sealed(secret, 'capper:' + i, i, today).get('ledger') or []
            except Exception as e:
                say('no log for', i, str(e)[:80])
                logs[i] = []
        return logs[i]

    sent = skipped = failed = 0
    for acct in due:
        text = body_for(acct, by_id, rows_of, cons, today, yday)
        if a.dry_run:
            print('---', acct['id'], '\n' + (text or '(nothing to send)'))
            continue
        if not text:
            skipped += 1   # not claimed: a later run this morning may have something
            continue
        try:
            D.post(f'{API}/api/daily/send', {'day': today, 'id': acct['id'], 'text': text}, auth)
            sent += 1
        except Exception as e:   # the API keeps or gives back the claim, so the next run knows what to do
            failed += 1
            say('send failed', acct['id'], str(e)[:120])
    say(f'sent {sent}, nothing to say {skipped}, failed {failed}')
    if failed:
        sys.exit('finished with send errors, the next run retries')
    print('finished')


if __name__ == '__main__':
    main()
