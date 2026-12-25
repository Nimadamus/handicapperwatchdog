"""Counts used by the buyer guides in content/learn.json.

Terms and prices: every review in content/reviews_v2 has one row in content/guarantee_terms.json, read and sorted by hand. The row keeps
the exact terms and price text it was read from. If that text changes on the review, the row is left out of the counts and named in the
build output until someone reads it again (tests/test_guide_facts.py fails on it). Results: counted from the published board."""
import json
import os
import re
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
LABELS = {  # policy: (name in the table, what it means for the buyer, reviews named as examples)
    'no_refunds': ('No refunds', 'Sales are final, or a refund is left to the seller or limited to billing errors and cancelled games.',
                   ('sports-information-traders', 'vegasinsider-expert-picks', 'big-al')),
    'credit': ('Credit, more picks or free time', 'If the covered package loses, you get store credit, another pick or extra days. Your cash is not returned.',
               ('wagertalk', 'docs-sports', 'pickdawgz')),
    'none_found': ('No guarantee or refund term found', 'We found no written promise on the pages we could open.', ('stu-feiner', 'betql', 'pregame')),
    'pay_after_win': ('Pay only after a win', 'On the covered picks the charge comes after a winning result.', ('marc-lawrence-playbook', 'nellys-sports', 'betvisors')),
    'free': ('Free to read', 'There is no pick fee to refund.', ('covers-expert-picks', 'pickswise', 'oddsshark-picks')),
    'cash_if_lose': ('Money back advertised if you lose', 'A return of the fee is promised, with conditions.', ('sharpline-sports', 'rb-picks')),
    'refund_other': ('Refund not tied to results', 'Money can come back for time not used or within a set window, whatever the picks did.', ('unabated', 'right-angle-sports')),
}
_TERMS = re.compile(r'(?i)guarantee|refund|terms|money back')
_PRICE = re.compile(r'(?i)price')


def terms_text(rev):
    return ' | '.join(v for k, v in rev['glance'] if _TERMS.search(k))


def price_text(rev):
    return ' | '.join(v for k, v in rev['glance'] if _PRICE.search(k))


def load():
    """({slug: row that still matches its review}, {slug: review}, [slugs that need reading again])"""
    with open(os.path.join(HERE, 'content', 'guarantee_terms.json'), encoding='utf-8') as f:
        rows = json.load(f)
    folder, revs = os.path.join(HERE, 'content', 'reviews_v2'), {}
    for name in sorted(os.listdir(folder)):
        if name.endswith('.json'):
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                r = json.load(f)
            revs[r['slug']] = r
    good, again = {}, sorted(set(rows) - set(revs))
    for s, r in revs.items():
        e = rows.get(s)
        if e and e['policy'] in LABELS and e['terms'] == terms_text(r) and e['price'] == price_text(r):
            good[s] = e
        else:
            again.append(s)
    return good, revs, again


def _median(v):
    v = sorted(v)
    n = len(v)
    return None if not n else v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def usd(v):
    return 'n/a' if v is None else '${:,.0f}'.format(v) if v == int(v) else '${:,.2f}'.format(v)


def _pct(a, b):
    return str(round(100 * a / b)) if b else '0'


def _signed(v, d=1):
    return 'n/a' if v is None else ('%+.*f%%' % (d, v)).replace('-0.0%', '0.0%')


def _date(iso):
    y, m, d = iso.split('-')
    return '%d %s %s' % (int(d), 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(m) - 1], y)


def _a(slug, revs):
    return '<a href="../reviews/%s.html">%s</a>' % (slug, escape(revs[slug]['name']))


def compute(cappers, bands):
    good, revs, again = load()
    if again:
        print('GUIDES: left out of the refund counts, read these reviews again and update content/guarantee_terms.json:', ', '.join(again))
    n = len(good)
    by = {p: sorted((s for s, e in good.items() if e['policy'] == p), key=lambda s: re.sub(r'^the ', '', revs[s]['name'].lower())) for p in LABELS}
    out = {'g_reviews': str(n)}
    for p in LABELS:
        out['g_' + p], out['g_%s_pct' % p] = str(len(by[p])), _pct(len(by[p]), n)
    seen = sorted(revs[s]['checked_iso'] for s in good)
    out['g_from'], out['g_to'] = (_date(seen[0]), _date(seen[-1])) if seen else ('n/a', 'n/a')
    out['g_unverified'] = str(sum(revs[s]['status']['label'] == 'Not verified' for s in good))
    out['g_partly'] = str(sum(revs[s]['status']['label'] == 'Partly graded' for s in good))
    for k in ('month', 'year'):
        v = [float(e[k].replace(',', '')) for e in good.values() if e.get(k)]
        med = _median(v)
        out.update({'g_%s_n' % k: str(len(v)), 'g_%s_med' % k: usd(med), 'g_%s_lo' % k: usd(min(v) if v else None), 'g_%s_hi' % k: usd(max(v) if v else None)})
        for r in (2, 5):
            out['g_%s_need%d' % (k, r)] = usd(None if med is None else round(med * 100 / r))
        if k == 'year':
            out['g_year_2k'] = str(sum(1900 <= x <= 2000 for x in v))
    order = sorted(LABELS, key=lambda p: -len(by[p]))
    out['g_table'] = '<table class="gtab"><tr><th>What the terms say</th><th>Services</th><th>Share</th><th>What it means for you</th><th>Examples</th></tr>%s</table>' % ''.join(
        '<tr><td><b>%s</b></td><td data-l="Services">%d</td><td data-l="Share">%s%%</td><td data-l="What it means">%s</td><td data-l="Examples">%s</td></tr>' % (
            escape(LABELS[p][0]), len(by[p]), _pct(len(by[p]), n), escape(LABELS[p][1]), ', '.join(_a(s, revs) for s in LABELS[p][2] if s in by[p])) for p in order)
    out['g_lists'] = ''.join('<p><b>%s (%d).</b> %s</p>' % (escape(LABELS[p][0]), len(by[p]), ', '.join(_a(s, revs) for s in by[p])) for p in order if by[p])

    rows = [c for c in cappers if c.get('roi') is not None and c.get('picks')]
    w, l, u = sum(c['w'] for c in rows), sum(c['l'] for c in rows), sum(c.get('units') or 0 for c in rows)
    win, roi = (100 * w / (w + l), 100 * u / (w + l)) if w + l else (None, None)
    est = [c for c in rows if c['picks'] >= 100]
    two = sum(c['roi'] >= 2 for c in est)
    out.update(p_accounts='{:,}'.format(len(rows)), p_record='{:,}-{:,}'.format(w, l), p_win='n/a' if win is None else '%.1f%%' % win, p_roi=_signed(roi),
               p_units='{:+,.0f}'.format(u), p_est='{:,}'.format(len(est)), p_two='{:,}'.format(two), p_two_pct=_pct(two, len(est)),
               p_win_down='{:,}'.format(sum((c.get('win_pct') or 0) >= 52.4 and (c.get('units') or 0) < 0 for c in est)))
    out['p_bands'] = '<table class="gtab"><tr><th>Graded picks on the account</th><th>Accounts</th><th>Share up money</th><th>Middle ROI</th><th>Lowest tenth at or below</th><th>Highest tenth at or above</th></tr>%s</table>' % ''.join(
        '<tr><td><b>%s</b></td><td data-l="Accounts">%s</td><td data-l="Share up money">%s%%</td><td data-l="Middle ROI">%s</td><td data-l="Lowest tenth">%s</td><td data-l="Highest tenth">%s</td></tr>' % (
            b['label'], '{:,}'.format(b['n']), round(100 * b['up']), _signed(b['med']), _signed(b['p10']), _signed(b['p90'])) for b in bands if b['n'])
    return out
