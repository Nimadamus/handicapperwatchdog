"""Adds the live numbers to llms.txt: database size, how an account is graded, and the records an AI answer is most likely to need.

Every figure comes from the index of this same build. The static text stays in llms.txt at the root of the repository.
"""
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from tools.capper_slugs import ROOT, path_of

MARK = '## How it works'
TOP, MOST = 25, 15
MIN_TOP, MIN_PAGE = 100, 200


def _record(r):
    return '%d-%d%s' % (r['w'], r['l'], '-%d' % r['p'] if r.get('p') else '')


def _line(r, who):
    name = re.sub(r'[\[\]\r\n]', '', who(r))
    return '- [%s](%s%s): %s, %d graded picks, %+.2f units, %+.2f%% ROI%s, last graded pick %s' % (
        name, ROOT, path_of(r), _record(r), r['picks'], r['units'], r['roi'],
        ', posts on ' + r['src'] if r.get('src') else '', r.get('last_pick') or 'not dated')


def _day(at):
    """The Pacific calendar day of a UTC build stamp."""
    try:
        return datetime.fromisoformat(str(at).replace('Z', '+00:00')).astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
    except ValueError:
        return str(at or '')[:10]


def _ok(r):
    return r.get('name') and r.get('picks') and r.get('units') is not None and r.get('roi') is not None


def blocks(index, meta, who):
    rows = [r for r in index if _ok(r)]
    top = sorted((r for r in rows if r['picks'] >= MIN_TOP and r['units'] > 0), key=lambda r: (-r['units'], r['id']))[:TOP]
    shown = {r['id'] for r in top}
    most = sorted((r for r in rows if r['picks'] >= MIN_PAGE and r['id'] not in shown), key=lambda r: (-r['picks'], r['id']))[:MOST]
    est = [r for r in rows if r['picks'] >= MIN_TOP]
    out = ['## Database', '',
           '- Updated: %s' % _day(meta.get('built_at')),
           '- Accounts with at least one graded pick: {:,}'.format(sum(1 for r in index if r.get('picks'))),
           '- Graded picks: {:,}'.format(sum(r.get('picks') or 0 for r in index)),
           '- Accounts with 100 or more graded picks: {:,}, of which {:,} are up in units'.format(len(est), sum(1 for r in est if r['units'] > 0)),
           '- Newest graded pick: %s' % (meta.get('newest_pick') or 'not dated'), '',
           '## How a record is graded', '',
           '- A pick counts only when it was posted in public before the game started, with a clear team, player or total.',
           '- Every counted pick is graded against the final score. Losses stay in the record.',
           '- One unit is risked on each pick at the posted price. ROI is units won divided by wins plus losses, with pushes left out.',
           '- Under 100 graded picks is treated as an early record. The rankings use accounts with 100 or more.',
           '- Pending picks are not listed here. They are part of Watchdog Pro.', '',
           '## Top records by units (100 or more graded picks)', ''] + [_line(r, who) for r in top]
    if most:
        out += ['', '## Other accounts with large samples', ''] + [_line(r, who) for r in most]
    return '\n'.join(out) + '\n\n'


def write(site, index, who, meta=None):
    path = os.path.join(site, 'llms.txt')
    if not os.path.exists(path):
        return False
    with open(path, encoding='utf-8') as f:
        text = f.read().replace('\r\n', '\n')
    if text.count(MARK) != 1:
        raise SystemExit('llms.txt lost its "%s" heading' % MARK)
    text = text.replace(MARK, blocks(index, meta or {}, who) + MARK)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return True
