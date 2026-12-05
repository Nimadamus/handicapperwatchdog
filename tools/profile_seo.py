"""Profile page content for the SEO preview (HWD_PREVIEW_SEO=1). Standalone: no import of build.py.

Everything is computed from one account's own public numbers (the index row and its free data/p/<id>.json).
A sentence is written only when its number exists; nothing is estimated or invented. Wording varies by a stable hash of
(account id, slot) and by the data itself, so a build always renders the same page and pages are not near duplicates.

  block(r, pub, name) -> dict(html, faq_ld, words, prose_words, facts, sentences)
"""
import hashlib
import math
import re
from datetime import datetime

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _h(cid, slot):
    return int(hashlib.md5(('%s|%s' % (cid, slot)).encode()).hexdigest(), 16)


def say(cid, slot, options, **kw):
    """One of several wordings, chosen by a stable hash of (account, slot); named fields fill the chosen template."""
    return options[_h(cid, slot) % len(options)] % kw


def day(iso):
    try:
        d = datetime.strptime(str(iso)[:10], '%Y-%m-%d')
        return '%d %s %d' % (d.day, MONTHS[d.month - 1][:3], d.year)
    except (TypeError, ValueError):
        return None


def month_name(key):
    try:
        y, m = str(key).split('-')
        return '%s %s' % (MONTHS[int(m) - 1], y)
    except (ValueError, IndexError):
        return str(key)


def sgn(v, d=2, suffix=''):
    return 'n/a' if v is None else ('%+.' + str(d) + 'f%s') % (v, suffix)


def rec(x):
    return '%d-%d%s' % (x.get('w', 0), x.get('l', 0), '-%d' % x['p'] if x.get('p') else '')


def wilson(w, l, z=1.96):
    n = w + l
    if n <= 0:
        return None
    p = w / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return 100 * (c - h), 100 * (c + h)


def roi_ci(pub):
    """95% range for ROI from the account's own per pick spread: roi +/- 1.96 * sd(units per pick) / avg stake / sqrt(n)."""
    adv = (pub or {}).get('advanced') or {}
    sd, n, stake = adv.get('volatility'), adv.get('volatility_n'), adv.get('avg_stake')
    roi = ((pub or {}).get('overview') or {}).get('roi')
    if not (sd and n and stake and roi is not None and n >= 20):
        return None
    se = 100.0 * sd / stake / math.sqrt(n)
    return roi - 1.96 * se, roi + 1.96 * se


def _rows(pub, key, minimum):
    return [x for x in ((pub or {}).get(key) or []) if isinstance(x, dict) and (x.get('picks') or 0) >= minimum and x.get('net') is not None]


def gather(r, pub):
    f = {}
    sp = _rows(pub, 'sports', 10)
    f['sports'] = sp
    if len(sp) >= 2:
        f['best_sport'] = max(sp, key=lambda x: x['net'])
        f['worst_sport'] = min(sp, key=lambda x: x['net'])
    mo = _rows(pub, 'month', 10)
    f['months'] = sorted(mo, key=lambda x: x['key'])
    f['months_all'] = sorted((x for x in ((pub or {}).get('month') or []) if isinstance(x, dict)), key=lambda x: x['key'])
    if len(mo) >= 2:
        f['best_month'] = max(mo, key=lambda x: x['net'])
        f['worst_month'] = min(mo, key=lambda x: x['net'])
    ov = (pub or {}).get('overview') or {}
    f['streaks'] = (pub or {}).get('streaks') or ov.get('streaks') or {}
    f['adv'] = (pub or {}).get('advanced') or {}
    f['ov'] = ov
    f['roi_ci'] = roi_ci(pub)
    f['win_ci'] = wilson(r.get('w') or 0, r.get('l') or 0)
    f['favdog'] = {x.get('key'): x for x in _rows(pub, 'fav_dog', 15)}
    f['markets'] = sorted(_rows(pub, 'markets', 15), key=lambda x: -x['picks'])[:6]
    f['windows'] = (pub or {}).get('windows') or {}
    return f


def prose(r, pub, name):
    cid = r['id']
    f = gather(r, pub)
    n, w, l = r['picks'], r.get('w') or 0, r.get('l') or 0
    roi, wp = r.get('roi'), r.get('win_pct')
    paras = []

    s = []  # sports
    if 'best_sport' in f:
        b, wr = f['best_sport'], f['worst_sport']
        kw = dict(b=b['key'], bu=sgn(b['net']), bn=b['picks'], br=sgn(b.get('roi'), 1, '%'), w=wr['key'], wu=sgn(wr['net']), wn=wr['picks'])
        if wr['net'] < 0 < b['net']:
            s.append(say(cid, 's1', [
                '%(b)s is the strongest sport on this record at %(bu)s units over %(bn)d graded picks (%(br)s ROI), while %(w)s is the weak spot at %(wu)s units over %(wn)d.',
                'Split by sport, %(b)s earned the most: %(bu)s units on %(bn)d graded picks at %(br)s ROI. %(w)s cost the most, %(wu)s units over %(wn)d picks.',
                'Looking at sports one at a time, the best result is %(b)s (%(bu)s units, %(bn)d picks, %(br)s ROI) and the worst is %(w)s (%(wu)s units, %(wn)d picks).'], **kw))
        elif b['net'] > 0:
            s.append(say(cid, 's2', [
                'Every sport with at least 10 graded picks is ahead; %(b)s leads with %(bu)s units over %(bn)d picks, and %(w)s trails at %(wu)s over %(wn)d.',
                'No sport with a real sample is in the red here. %(b)s is on top (%(bu)s units, %(bn)d picks) and %(w)s is last but still positive at %(wu)s units over %(wn)d picks.'], **kw))
        else:
            s.append(say(cid, 's3', [
                'No sport with at least 10 graded picks is ahead. %(b)s lost least (%(bu)s units over %(bn)d picks) and %(w)s lost most (%(wu)s over %(wn)d).',
                'Sport by sport this record is under water: the smallest loss is %(b)s at %(bu)s units on %(bn)d picks, the largest is %(w)s at %(wu)s units on %(wn)d.'], **kw))
        top = max(f['sports'], key=lambda x: x['picks'])
        share = 100.0 * top['picks'] / n if n else 0
        if share >= 60:
            s.append(say(cid, 's4', ['%(t)s makes up %(p)d%% of the graded picks, so this is mainly a %(t)s record.',
                                     'About %(p)d%% of the graded picks are %(t)s, which makes this a specialist profile for that sport.'], t=top['key'], p=round(share)))
        elif len(f['sports']) >= 3:
            s.append(say(cid, 's5', ['The card is spread across %(k)d sports with 10 or more picks, with %(t)s the largest at %(n)d picks.',
                                     'Volume is spread out: %(k)d sports have at least 10 graded picks, and the busiest is %(t)s (%(n)d picks).'], k=len(f['sports']), t=top['key'], n=top['picks']))
    elif len(f['sports']) == 1:
        o = f['sports'][0]
        s.append(say(cid, 's6', ['Every graded pick with a sample behind it is in %(k)s: %(n)d picks, %(u)s units, %(r)s ROI.',
                                 'This profile covers one sport in depth. In %(k)s it has %(n)d graded picks for %(u)s units (%(r)s ROI).'],
                     k=o['key'], n=o['picks'], u=sgn(o['net']), r=sgn(o.get('roi'), 1, '%')))
    if s:
        paras.append(' '.join(s))

    m = []  # months
    if 'best_month' in f and f['best_month']['key'] != f['worst_month']['key']:
        b, wr = f['best_month'], f['worst_month']
        m.append(say(cid, 'm1', [
            '%(b)s was the best month at %(bu)s units over %(bn)d picks, and %(w)s the worst at %(wu)s units over %(wn)d.',
            'By calendar month the high point is %(b)s (%(bu)s units, %(bn)d picks) and the low point is %(w)s (%(wu)s units, %(wn)d picks).',
            'Month to month the results swing: %(b)s returned %(bu)s units on %(bn)d picks, while %(w)s returned %(wu)s on %(wn)d.'],
            b=month_name(b['key']), bu=sgn(b['net']), bn=b['picks'], w=month_name(wr['key']), wu=sgn(wr['net']), wn=wr['picks']))
        ups = sum(1 for x in f['months'] if x['net'] > 0)
        m.append(say(cid, 'm2', ['%(u)d of %(k)d months with 10 or more graded picks finished ahead.',
                                 'The record has been ahead in %(u)d of its %(k)d months with a real sample.'], u=ups, k=len(f['months'])))
    elif len(f['months']) == 1:
        x = f['months'][0]
        m.append('Only %s has 10 or more graded picks so far (%s units over %d picks), so there is no month to month comparison yet.' % (
            month_name(x['key']), sgn(x['net']), x['picks']))
    if f['months_all']:
        cur = f['months_all'][-1]
        if 0 < (cur.get('picks') or 0) < 10:
            m.append('%s is still early with %d graded pick%s.' % (month_name(cur['key']), cur['picks'], '' if cur['picks'] == 1 else 's'))
    if m:
        paras.append(' '.join(m))

    t = []  # streaks
    st, adv = f['streaks'], f['adv']
    if st.get('longest_win') or st.get('longest_loss'):
        lw, ll = int(st.get('longest_win') or 0), int(st.get('longest_loss') or 0)
        cs, tail = st.get('current'), ''
        if cs and re.fullmatch(r'[WL]\d+', str(cs)):
            k = int(cs[1:])
            tail = ' The current run is %d %s.' % (k, ('win' if cs[0] == 'W' else 'loss') + ('' if k == 1 else ('s' if cs[0] == 'W' else 'es')))
        t.append(say(cid, 't1', [
            'The longest winning streak is %(a)d and the longest losing streak is %(b)d.%(t)s',
            'Streaks run both ways: %(a)d wins in a row at the best, %(b)d losses in a row at the worst.%(t)s',
            'At its best the account won %(a)d straight; at its worst it lost %(b)d straight.%(t)s'], a=lw, b=ll, t=tail))
    if adv.get('max_drawdown') is not None and adv.get('peak_units') is not None and abs(adv['max_drawdown']) >= 2:
        t.append(say(cid, 't3', [
            'The deepest drawdown was %(d).1f units, measured from a peak of %(p)+.1f units.',
            'From a high of %(p)+.1f units the record fell as far as %(d).1f units, the swing a follower would have had to sit through.'],
            d=abs(adv['max_drawdown']), p=adv['peak_units']))
    if t:
        paras.append(' '.join(t))

    c = []  # sample caveat
    ci, wci = f['roi_ci'], f['win_ci']
    if ci and roi is not None:
        kw = dict(n=n, lo=ci[0], hi=ci[1])
        if ci[0] > 0:
            c.append(say(cid, 'c1', [
                'At %(n)d graded picks the 95%% range for ROI is %(lo)+.1f%% to %(hi)+.1f%%, and the whole range is above zero, so this record has so far beaten what chance alone would give.',
                'With %(n)d picks the margin of error on ROI is wide, %(lo)+.1f%% to %(hi)+.1f%% at 95%% confidence, but it stays above zero.'], **kw))
        elif ci[1] < 0:
            c.append(say(cid, 'c2', [
                'At %(n)d graded picks the 95%% range for ROI is %(lo)+.1f%% to %(hi)+.1f%%, entirely below zero, so the losses are not just noise.',
                'The 95%% range on ROI with %(n)d picks is %(lo)+.1f%% to %(hi)+.1f%%; every value in it is a loss.'], **kw))
        else:
            c.append(say(cid, 'c3', [
                'At %(n)d graded picks the 95%% range for ROI runs from %(lo)+.1f%% to %(hi)+.1f%%. It includes zero, so this record does not prove an edge in either direction.',
                'With %(n)d picks, ROI could plausibly sit anywhere from %(lo)+.1f%% to %(hi)+.1f%% (95%% range). Because zero is inside it, the sample is not proof of skill or of luck.',
                'The ROI of %(n)d picks carries a 95%% range of %(lo)+.1f%% to %(hi)+.1f%%, wide enough to hold a losing and a winning account alike.'], **kw))
    elif wci and (w + l) >= 10:
        c.append('The win rate of %.1f%% on %d decided picks has a 95%% range of %.1f%% to %.1f%%; a ROI range is not on file for this account.' % (
            100.0 * w / (w + l), w + l, wci[0], wci[1]))
    be = adv.get('break_even') or {}
    if be.get('needed_pct') is not None and be.get('actual_pct') is not None and be.get('n', 0) >= 30:
        gap = be['actual_pct'] - be['needed_pct']
        c.append(say(cid, 'c4', [
            'Given the prices actually taken, the break even win rate was %(a).1f%% and the account won %(b).1f%%, %(g).1f points %(d)s.',
            'Its odds need %(a).1f%% wins to break even; it has won %(b).1f%%, %(g).1f points %(d)s the line.'],
            a=be['needed_pct'], b=be['actual_pct'], g=abs(gap), d='above' if gap >= 0 else 'below'))
    clv = adv.get('clv') or {}
    if clv.get('n', 0) >= 30 and clv.get('beat_pct') is not None:
        c.append('Of %d picks with a closing line on file, %.1f%% beat the close (average %+.2f points).' % (clv['n'], clv['beat_pct'], clv.get('avg_pts') or 0))
    small = min([x['picks'] for x in f['sports']] + [x['picks'] for x in f['months']] or [0])
    kw = dict(n=n, k=len(f['sports']) + len(f['months']), sm=small, big=max([x['picks'] for x in f['sports']] or [n]))
    if n < 100:
        c.append(say(cid, 'c5', ['Only %(n)d picks are graded, so the %(k)d sport and month splits above describe what happened and say little about what comes next; the thinnest has %(sm)d picks.',
                                 'With %(n)d graded picks, one hot week can move every figure here. The smallest split on this page rests on %(sm)d picks.',
                                 'A sample of %(n)d is small. Of the %(k)d splits shown, the thinnest is %(sm)d picks and the largest sport has %(big)d.'], **kw))
    elif n < 300:
        c.append(say(cid, 'c6', ['%(n)d graded picks is a moderate sample, but the %(k)d sport and month splits are smaller, down to %(sm)d picks, and move fast with each result.',
                                 'The overall sample of %(n)d is moderate. Individual splits are thinner (the smallest has %(sm)d picks), so read them as direction, not proof.',
                                 'Across %(n)d graded picks the totals are steadier than the splits: the largest sport holds %(big)d picks and the thinnest split %(sm)d.'], **kw))
    else:
        c.append(say(cid, 'c7', ['%(n)d graded picks is a large sample for a public handicapper, though the thinnest of its %(k)d splits still holds only %(sm)d picks.',
                                 'At %(n)d picks the totals are well sampled; the smallest split shown has %(sm)d.'], **kw))
    if c:
        paras.append(' '.join(c))

    e = []  # status
    last, first = day(r.get('last_pick')), day(r.get('first_pick'))
    if last and first:
        e.append(say(cid, 'e1', ['Graded picks run from %(f)s to %(l)s.', 'The first graded pick is dated %(f)s and the latest is dated %(l)s.',
                                 'Tracking began on %(f)s; the last result graded so far is from %(l)s.'], f=first, l=last))
    if r.get('tier'):
        e.append(say(cid, 'e2', ['With %(n)s graded picks it sits in the %(t)s tier.', 'Watchdog counts %(n)s graded picks here, enough for the %(t)s tier.',
                                 'Tier: %(t)s, on %(n)s graded picks.'], n=f"{n:,}", t=r['tier']))
    r30 = f['windows'].get('r30') or {}
    if r30.get('picks', 0) >= 10 and r30.get('roi') is not None:
        e.append('Over the last 30 days it went %s over %d picks for %s units (%s ROI).' % (rec(r30), r30['picks'], sgn(r30.get('net')), sgn(r30.get('roi'), 1, '%')))
    if e:
        paras.append(' '.join(e))
    return {'paras': paras, 'words': sum(len(x.split()) for x in paras), 'facts': f}


def _tr(cells, head=False):
    tag = 'th' if head else 'td'
    return '<tr>%s</tr>' % ''.join('<%s%s>%s</%s>' % (tag, ' class="l"' if i == 0 else '', c, tag) for i, c in enumerate(cells))


def tables(r, f):
    out = []
    ov, adv, st = f['ov'], f['adv'], f['streaks']
    rows = [('Graded picks', f"{r['picks']:,}"), ('Record', rec(r)), ('Win rate', 'n/a' if r.get('win_pct') is None else '%.1f%%' % r['win_pct']),
            ('Units won', sgn(r.get('units'))), ('ROI', sgn(r.get('roi'), 1, '%'))]
    if f['roi_ci']:
        rows.append(('ROI 95% range', '%+.1f%% to %+.1f%%' % f['roi_ci']))
    if f['win_ci']:
        rows.append(('Win rate 95% range', '%.1f%% to %.1f%%' % f['win_ci']))
    if isinstance(ov.get('avg_odds'), (int, float)) and ov.get('avg_odds'):
        rows.append(('Average price', '%+d' % ov['avg_odds']))
    if st.get('longest_win') or st.get('longest_loss'):
        rows.append(('Longest win / loss streak', '%d / %d' % (int(st.get('longest_win') or 0), int(st.get('longest_loss') or 0))))
    if adv.get('max_drawdown') is not None:
        rows.append(('Deepest drawdown', '%.1f units' % abs(adv['max_drawdown'])))
    if day(r.get('first_pick')):
        rows.append(('First graded pick', day(r['first_pick'])))
    if day(r.get('last_pick')):
        rows.append(('Last graded pick', day(r['last_pick'])))
    out.append('<h3>Key stats</h3><div class="tw"><table class="mini keystats"><thead>%s</thead><tbody>%s</tbody></table></div>' % (
        _tr(['Measure', 'Value'], True), ''.join(_tr([esc(a), esc(b)]) for a, b in rows)))
    head = _tr(['', 'Record', 'Picks', 'Units', 'ROI'], True)
    if f['months']:
        body = ''.join(_tr([esc(month_name(x['key'])), rec(x), f"{x['picks']:,}", sgn(x['net']), sgn(x.get('roi'), 1, '%')]) for x in f['months'][-6:])
        out.append('<h3>By month</h3><div class="tw"><table class="mini bymonth"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">Month</th>'), body))
    if f['markets']:
        body = ''.join(_tr([esc(x['key']), rec(x), f"{x['picks']:,}", sgn(x['net']), sgn(x.get('roi'), 1, '%')]) for x in f['markets'])
        out.append('<h3>By bet type</h3><div class="tw"><table class="mini bymarket"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">Bet type</th>'), body))
    wins = [(lab, f['windows'][k]) for k, lab in (('r7', 'Last 7 days'), ('r30', 'Last 30 days'), ('r90', 'Last 90 days'), ('all', 'All time')) if (f['windows'].get(k) or {}).get('picks')]
    if len(wins) >= 2 and wins[-1][1].get('picks') == wins[-2][1].get('picks'):
        wins = wins[:-1]  # all time equals the longest window: one row
    if wins:
        body = ''.join(_tr([lab, rec(x), f"{x['picks']:,}", sgn(x.get('net')), sgn(x.get('roi'), 1, '%')]) for lab, x in wins)
        out.append('<h3>Recent form</h3><div class="tw"><table class="mini form"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">Window</th>'), body))
    return ''.join(out)


def faq(r, name, f):
    cid = r['id']
    n, units, roi = r['picks'], r.get('units'), r.get('roi')
    qa = []
    ci = f['roi_ci']
    a = '%s has %s units on %s graded picks, a %s record at %s ROI.' % (name, sgn(units), f"{n:,}", 'profitable' if (units or 0) > 0 else 'losing', sgn(roi, 1, '%'))
    if ci:
        a += ' The 95%% range for ROI is %+.1f%% to %+.1f%%%s.' % (ci[0], ci[1], ', which includes zero, so the sample does not prove an edge' if ci[0] <= 0 <= ci[1] else '')
    qa.append((say(cid, 'q1', ['Is %(n)s profitable?', 'Has %(n)s made money for followers?'], n=name), a))
    weeks = None
    try:
        weeks = max((datetime.strptime(r['last_pick'][:10], '%Y-%m-%d') - datetime.strptime(r['first_pick'][:10], '%Y-%m-%d')).days / 7.0, 1.0)
    except (KeyError, TypeError, ValueError):
        pass
    a = '%s has %s graded picks%s.' % (name, f"{n:,}", (' over about %d week%s, roughly %.1f a week' % (round(weeks), '' if round(weeks) == 1 else 's', n / weeks)) if weeks else '')
    qa.append((say(cid, 'q2', ['How many picks has %(n)s had graded?', 'How big is the %(n)s sample?'], n=name), a))
    if 'best_sport' in f:
        b = f['best_sport']
        qa.append((say(cid, 'q3', ['Which sport is %(n)s best at?', 'Where does %(n)s make the most units?'], n=name),
                   'By units, %s: %s units over %d graded picks (%s ROI)%s.' % (b['key'], sgn(b['net']), b['picks'], sgn(b.get('roi'), 1, '%'),
                                                                             '; %d other sport%s with 10 or more picks trail it' % (len(f['sports']) - 1, '' if len(f['sports']) == 2 else 's') if len(f['sports']) > 1 else '')))
    fd = f['favdog']
    if 'Favorite' in fd and 'Underdog' in fd:
        fv, dg = fd['Favorite'], fd['Underdog']
        qa.append(('Does %s do better on favorites or underdogs?' % name,
                   'On favorites: %s, %s units (%s ROI). On underdogs: %s, %s units (%s ROI).' % (
                       rec(fv), sgn(fv['net']), sgn(fv.get('roi'), 1, '%'), rec(dg), sgn(dg['net']), sgn(dg.get('roi'), 1, '%'))))
    lo = ci[0] if ci else None
    tail = ('The 95%% ROI range, %+.1f%% to %+.1f%%, %s.' % (ci[0], ci[1], 'includes zero' if ci[0] <= 0 <= ci[1] else 'sits on one side of zero')) if ci else 'No ROI range is on file for this account.'
    qa.append((say(cid, 'q4', ['Is the sample big enough to trust %(n)s?', 'How much should I read into the %(n)s record?'], n=name),
               say(cid, 'q4a', ['%(n)d graded picks is %(w)s. %(t)s', 'The record has %(n)d graded picks, %(w)s. %(t)s', 'Count: %(n)d graded picks (%(w)s). %(t)s'],
                   n=n, w='a small sample' if n < 100 else 'a moderate sample' if n < 300 else 'a large sample for a public handicapper', t=tail)))
    r30n = (f['windows'].get('r30') or {}).get('picks') or 0
    if day(r.get('last_pick')):
        qa.append((say(cid, 'q5', ['When was the last graded pick for %(n)s?', 'Is the %(n)s record still active?'], n=name),
                   'The latest graded pick is dated %s; %s.' % (day(r['last_pick']), ('%d picks were graded in the last 30 days' % r30n) if r30n else 'none were graded in the last 30 days')))
    return qa


def block(r, pub, name):
    """name is the plain public name. Returns html (profstats + FAQ sections), the FAQPage node, word counts and sentences."""
    pr = prose(r, pub, name)
    f = pr['facts']
    qa = faq(r, name, f)
    html = ('<section class="edsec profstats"><h2>%s: performance breakdown</h2>%s%s</section>'
            '<section class="edsec proffaq"><h2>Questions about this record</h2>%s</section>') % (
        esc(name), ''.join('<p>%s</p>' % esc(x) for x in pr['paras']), tables(r, f),
        ''.join('<h3>%s</h3><p>%s</p>' % (esc(q), esc(a)) for q, a in qa))
    ld = {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}
    sentences = [s.strip() for x in pr['paras'] + [q + ' ' + a for q, a in qa] for s in re.split(r'(?<=[.?!])\s+', x) if s.strip()]
    return {'html': html, 'faq_ld': ld, 'prose_words': pr['words'], 'words': pr['words'] + sum(len(q.split()) + len(a.split()) for q, a in qa),
            'facts': f, 'sentences': sentences, 'n_sports': len(f['sports']), 'n_months': len(f['months_all'])}
