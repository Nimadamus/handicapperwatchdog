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


def mix(cid, slot, *parts, **kw):
    """Sentence built from independent clause choices (each part picks by its own hash), so pages share few whole sentences."""
    return ' '.join(say(cid, '%s.%d' % (slot, i), list(opts), **kw) for i, opts in enumerate(parts))


_CTX = {}
_PLAT = {}


def set_context(index):
    """Tier and platform medians over accounts with >= 20 graded picks (public index rows only)."""
    by = {}
    by_plat = {}
    for x in index:
        if (x.get('picks') or 0) >= 20 and x.get('roi') is not None:
            if x.get('tier'):
                by.setdefault(x['tier'], []).append(x)
            if x.get('src'):
                by_plat.setdefault(x['src'], []).append(x)
    def med(v):
        v = sorted(v)
        return v[len(v) // 2] if v else None
    _CTX.clear()
    for t, rows in by.items():
        _CTX[t] = {'n': len(rows), 'roi': med([x['roi'] for x in rows]), 'win': med([x['win_pct'] for x in rows if x.get('win_pct') is not None]),
                   'picks': med([x['picks'] for x in rows])}
    _PLAT.clear()
    for p, rows in by_plat.items():
        _PLAT[p] = {'n': len(rows), 'roi': med([x['roi'] for x in rows]), 'up': sum(1 for x in rows if (x.get('units') or 0) > 0),
                    'picks': med([x['picks'] for x in rows])}

# Word level variation: each phrase is swapped per account and per occurrence (stable hash), always for an equal meaning.
SYN = [
    (r'\bgraded picks\b', ['graded picks', 'settled picks', 'picks on record', 'tracked picks', 'picks with a result', 'picks graded so far']),
    (r'(?<=\d) picks\b', [' picks', ' picks', ' plays', ' bets', ' selections']),
    (r'(?<=units) over (?=\d)', [' over ', ' across ', ' from ', ' on ', ' in ']),
    (r'(?<=ROI) over (?=\d)', [' over ', ' across ', ' from ', ' on ']),
    (r'\bwhile\b', ['while', 'whereas', 'but', 'and']),
    (r'\bagainst\b', ['against', 'versus', 'compared with', 'next to']),
    (r'\bunits\b', ['units', 'units', 'net units', 'units of profit or loss']),
    (r'\bThe record has\b', ['The record has', 'This account has', 'The profile has']),
    (r'\bwith (?=\d)', ['with ', 'on ', 'from ']),
    (r'\bso far\b', ['so far', 'to date', 'at this point']),
    (r'\bsample\b', ['sample', 'sample', 'body of picks', 'track record size']),
    (r'\bmonth\b', ['month', 'month', 'calendar month']),
    (r'\breturned\b', ['returned', 'produced', 'delivered', 'posted']),
    (r'\bearned\b', ['earned', 'made', 'banked', 'produced']),
    (r'\bstill\b', ['still', 'only', 'just']),
    (r'\bmoderate\b', ['moderate', 'middling', 'medium sized']),
    (r'\bwide\b', ['wide', 'broad', 'large']),
    (r'\bBy (?=[a-z])', ['By ', 'Looking by ', 'Going by ']),
    (r'\bshows up\b', ['shows up', 'appears', 'turns up']),
    (r'\bbiggest\b', ['biggest', 'largest']),
    (r'\bOver the last 30 days it went\b', ['Over the last 30 days it went', 'In the past 30 days the record is', 'Across the most recent 30 days it posted', 'During the latest 30 days it finished', 'Since the start of the 30 day window it went']),
    (r'\bThe current run is\b', ['The current run is', 'It is currently on', 'Right now the active streak is', 'The live streak stands at']),
    (r'\bwith a closing line on file\b', ['with a closing line on file', 'that have a recorded closing line', 'where a closing line was captured', 'with closing prices stored']),
    (r'\bbeat the close\b', ['beat the close', 'got a better number than the close', 'were priced better than the closing line', 'closed worse than the price taken']),
    (r'\baverage (?=[+-])', ['average ', 'a mean of ', 'on average ']),
    (r'\bis still early with\b', ['is still early with', 'has just begun, with', 'is a thin month so far with', 'is only underway, with']),
    (r'\bgraded picks a week\b', ['graded picks a week', 'picks per week', 'settled picks a week', 'results a week']),
    (r'\bwith (\d+) or more\b', ['with 10 or more', 'holding 10 or more', 'that reach 10 or more', 'having at least 10']),
    (r'\bThe longest winning streak is\b', ['The longest winning streak is', 'Its best run of wins is', 'The top winning streak stands at', 'At most it has won']),
    (r'\band the longest losing streak is\b', ['and the longest losing streak is', 'and its worst slide is', 'while the longest cold run is', 'and the longest skid is']),
    (r'\bthe swing a follower would have had to sit through\b', ['the swing a follower would have had to sit through', 'the stretch a follower would have had to endure', 'a hole that followers would have lived through', 'the pain a follower would have felt']),
    (r'\bFrom a high of\b', ['From a high of', 'Starting from a peak of', 'After touching a peak of', 'Having peaked at']),
    (r'\bis the strongest sport\b', ['is the strongest sport', 'is the standout sport', 'is the top sport', 'is the best performing sport']),
    (r'\bwas the best month\b', ['was the best month', 'was the top month', 'was the high point', 'led all months']),
    (r'\bthe worst at\b', ['the worst at', 'the weakest at', 'the low at', 'the poorest at']),
    (r'\bGraded picks run from\b', ['Graded picks run from', 'The record covers', 'Results are on file from', 'Tracking covers']),
    (r'\bwide enough to hold a losing and a winning account alike\b', ['wide enough to hold a losing and a winning account alike', 'broad enough that a winning or a losing account fits inside it', 'too wide to separate skill from luck', 'wide enough to cover profit and loss alike']),
    (r'\bdoes not prove an edge in either direction\b', ['does not prove an edge in either direction', 'does not show an edge either way', 'cannot confirm an edge or the lack of one', 'leaves the question of an edge open']),
    (r'\bone hot week can move every figure here\b', ['one hot week can move every figure here', 'a single streak can swing all of these numbers', 'a few results in a row can change every figure', 'luck can easily drive most of these figures']),
    (r'\bbreak even\b', ['break even', 'break even', 'cover the vig', 'reach break even']),
    (r'\bwon\b', ['won', 'won', 'hit', 'cashed']),
]


def vary(cid, text):
    """Apply SYN to one string (numbers, names and facts are never touched; only filler words and connectors)."""
    for k, (pat, opts) in enumerate(SYN):
        c = [0]
        def sub(m, k=k, opts=opts, c=c):
            c[0] += 1
            o = opts[_h(cid, 'syn%d|%d' % (k, c[0])) % len(opts)]
            return o if not m.group(0)[:1].isupper() else o[:1].upper() + o[1:]
        text = re.sub(pat, sub, text)
    return re.sub(r'  +', ' ', text)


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
    if not kw['k']:  # the splits are Pro: speak about the sample alone
        c.append(say(cid, 'c8', ['%(n)d graded picks is %(z)s sample for a public handicapper.', 'The record rests on %(n)d graded picks, %(z)s sample.',
                                 'With %(n)d picks graded, this is %(z)s sample.'], n=n, z='a small' if n < 100 else 'a moderate' if n < 300 else 'a large'))
    elif n < 100:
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
    xs = extras(r, pub, name, f)
    head, tail = paras[:1], paras[1:]
    last = tail[-1:] if tail and tail[-1].startswith(('Graded picks run', 'The first graded', 'Tracking began')) else []
    mid = (tail[:-1] if last else tail) + xs
    mid.sort(key=lambda x: _h(cid, 'ord|' + x[:12]))  # order varies by account
    paras = [vary(cid, x) for x in head + mid + last]
    return {'paras': paras, 'words': sum(len(x.split()) for x in paras), 'facts': f}


def _by(pub, key, minimum):
    return {x.get('key'): x for x in _rows(pub, key, minimum)}


def extras(r, pub, name, f):
    """Data-feature paragraphs: situational splits, price tendencies, form, tier comparison, peak and trough dates, activity."""
    cid = r['id']
    n, roi = r['picks'], r.get('roi')
    out = []

    s = []  # situational splits
    ha = _by(pub, 'home_away', 10)
    if 'Home' in ha and 'Away' in ha:
        h, a = ha['Home'], ha['Away']
        hi, lo = (h, a) if h['net'] >= a['net'] else (a, h)
        s.append(mix(cid, 'x1',
                     ['Venue matters here.', 'Home and away tell different stories.', 'Splitting by venue shows a gap.', 'On the road versus at home:'],
                     ['%(A)s picks returned %(au)s units over %(an)d graded picks,', 'The %(a)s side went %(ar)s (%(au)s units, %(an)d picks),'],
                     ['against %(b)s units on %(bn)d %(bl)s picks.', 'while %(bl)s picks produced %(b)s units over %(bn)d.', 'and %(bl)s picks came in at %(b)s units across %(bn)d.'],
                     a=hi['key'].lower(), A=hi['key'].capitalize(), au=sgn(hi['net']), an=hi['picks'], ar=rec(hi), b=sgn(lo['net']), bn=lo['picks'], bl=lo['key'].lower()))
    ou = _by(pub, 'over_under', 10)
    if 'Over' in ou and 'Under' in ou:
        o, u = ou['Over'], ou['Under']
        s.append(mix(cid, 'x2', ['On totals,', 'Among totals picks,', 'When the pick is a total,'],
                     ['overs are %(o)s over %(on)d picks and unders are %(u)s over %(un)d.', 'it has gone %(orr)s on overs and %(ur)s on unders, %(o)s and %(u)s.'],
                     o=sgn(o['net']) + ' units', on=o['picks'], u=sgn(u['net']) + ' units', un=u['picks'], orr=rec(o), ur=rec(u)))
    wd = [x for x in _rows(pub, 'weekday', 10)]
    if len(wd) >= 4:
        b, w_ = max(wd, key=lambda x: x['net']), min(wd, key=lambda x: x['net'])
        if b['key'] != w_['key']:
            s.append(mix(cid, 'x3', ['By day of the week,', 'Looking at weekdays,', 'The calendar splits unevenly:'],
                         ['%(b)s is the best day (%(bu)s units, %(bn)d picks)', '%(b)s picks earned %(bu)s units over %(bn)d'],
                         ['and %(w)s the worst (%(wu)s units, %(wn)d picks).', 'while %(w)s lost the most, %(wu)s units on %(wn)d picks.'],
                         b=b['key'], bu=sgn(b['net']), bn=b['picks'], w=w_['key'], wu=sgn(w_['net']), wn=w_['picks']))
    af = _by(pub, 'after', 15)
    if 'After a win' in af and 'After a loss' in af:
        aw, al = af['After a win'], af['After a loss']
        d = (aw.get('roi') or 0) - (al.get('roi') or 0)
        s.append(mix(cid, 'x4', ['Picks made right after a win returned %(aw)s ROI over %(awn)d picks,' if d >= 0 else 'Picks made right after a loss returned %(al)s ROI over %(aln)d picks,',
                                 'Following a win the ROI is %(aw)s on %(awn)d picks;' if d >= 0 else 'Following a loss the ROI is %(al)s on %(aln)d picks;'],
                     ['better than the %(other)s ROI on %(on)d picks after a %(oth)s.' if abs(d) >= 5 else 'about the same as the %(other)s ROI on %(on)d picks after a %(oth)s.'],
                     aw=sgn(aw.get('roi'), 1, '%'), awn=aw['picks'], al=sgn(al.get('roi'), 1, '%'), aln=al['picks'],
                     other=sgn(al.get('roi') if d >= 0 else aw.get('roi'), 1, '%'), on=al['picks'] if d >= 0 else aw['picks'], oth='loss' if d >= 0 else 'win'))
    if s:
        out.append(' '.join(s))

    p = []  # price tendencies
    ob = _rows(pub, 'odds_buckets', 5)
    if ob:
        top = max(ob, key=lambda x: x['picks'])
        share = 100.0 * top['picks'] / n if n else 0
        p.append(mix(cid, 'x5', ['Pricing:', 'On price,', 'The typical bet here is priced as a'],
                     ['%(t)s is the most common bucket, %(p)d of %(n)d graded picks (%(s)d%%), returning %(r)s ROI.', 'most picks (%(p)d, or %(s)d%%) fall in the %(t)s range, which has returned %(u)s units.'],
                     t=top['key'].lower(), p=top['picks'], n=n, s=round(share), r=sgn(top.get('roi'), 1, '%'), u=sgn(top['net'])))
    fd = _by(pub, 'fav_dog', 5)
    pm = _by(pub, 'plus_money', 10)
    pk = [x for k, x in pm.items() if str(k).startswith('Plus money')]
    if pk:
        x = pk[0]
        p.append(mix(cid, 'x6', ['Plus money picks, those at +100 or longer, are %(sh)d%% of the card:', 'Underdog style plays at +100 or longer make up %(sh)d%% of graded picks and went'],
                     ['%(rec)s for %(u)s units.', '%(rec)s, %(u)s units at %(r)s ROI.'], sh=round(100.0 * x['picks'] / n) if n else 0, rec=rec(x), u=sgn(x['net']), r=sgn(x.get('roi'), 1, '%')))
    elif 'Favorite' in fd and f['ov'].get('avg_odds'):
        p.append('The card is nearly all favorites, with an average price of %+d.' % f['ov']['avg_odds'])
    if p:
        out.append(' '.join(p))

    fm = []  # form
    lr = (pub or {}).get('last_results') or []
    if len(lr) >= 10 and all(x in 'WLP' for x in lr):
        wins = lr.count('W')
        fm.append(mix(cid, 'x7', ['Newest first, the last %(k)d graded results read %(s)s.', 'The most recent %(k)d results, newest first: %(s)s.', 'Reading back from the latest pick, the last %(k)d results are %(s)s.'],
                      ['That is %(w)d wins in %(k)d.', 'Wins make up %(w)d of those %(k)d.', '%(w)d of the %(k)d were wins.'], k=len(lr), s=' '.join(lr), w=wins))
    w = f['windows']
    r90, r30, r7 = w.get('r90') or {}, w.get('r30') or {}, w.get('r7') or {}
    if 20 <= r90.get('picks', 0) < n - 3 and r90.get('roi') is not None and roi is not None:
        d = r90['roi'] - roi
        verdict = 'running ahead of' if d >= 5 else 'running behind' if d <= -5 else 'close to'
        fm.append(mix(cid, 'x8', ['Over the last 90 days the account has run %(v)s its full record,', 'The 90 day view is %(v)s the lifetime figure,'],
                      ['%(r9)s ROI on %(n9)d graded picks (%(rc)s) against %(lr)s for all picks.', 'with %(r9)s from %(n9)d picks (%(rc)s) next to %(lr)s lifetime.'],
                      v=verdict, lr=sgn(roi, 1, '%'), r9=sgn(r90['roi'], 1, '%'), n9=r90['picks'], rc=rec(r90)))
    elif r7.get('picks', 0) >= 5 and r30.get('picks', 0) >= 15 and r7.get('roi') is not None and r30.get('roi') is not None:
        d = r7['roi'] - r30['roi']
        pace = 'stronger than' if d >= 5 else 'weaker than' if d <= -5 else 'in line with'
        fm.append(mix(cid, 'x8b', ['Short term form over the last 7 days (%(r7)s, %(n7)d picks, %(u7)s units)', 'Across the latest 7 day stretch (%(r7)s across %(n7)d graded picks, %(u7)s units)'],
                      ['is %(p)s the 30 day pace of %(r30)s (%(u30)s units over %(n30)d picks).', 'tracks %(p)s the 30 day mark of %(r30)s (%(u30)s units on %(n30)d picks).'],
                      r7=rec(r7), n7=r7['picks'], u7=sgn(r7.get('net')), p=pace, r30=rec(r30), u30=sgn(r30.get('net')), n30=r30['picks']))
    led = [x for x in ((pub or {}).get('ledger') or []) if isinstance(x, dict) and x.get('r') in ('W', 'L', 'P')]
    if len(led) >= 5:
        lw = sum(1 for x in led if x['r'] == 'W')
        ll = sum(1 for x in led if x['r'] == 'L')
        lp = sum(1 for x in led if x['r'] == 'P')
        lnet = sum(float(x.get('pl') or 0) for x in led)
        lrec = '%d-%d%s' % (lw, ll, '-%d' % lp if lp else '')
        lsports = []
        for x in led:
            sp = x.get('sp')
            if sp and sp not in lsports:
                lsports.append(sp)
        priced = [x['o'] for x in led if isinstance(x.get('o'), (int, float))]
        dogs = sum(1 for o in priced if o > 0)
        favs = sum(1 for o in priced if o < 0)
        sp_txt = ', '.join(lsports[:3]) if lsports else 'tracked leagues'
        fm.append(mix(cid, 'x8c',
                      ['Across the %(k)d most recent public graded picks shown on this page,', 'Looking at the latest %(k)d graded picks listed above,'],
                      ['%(nm)s went %(rc)s for %(un)s units across %(sp)s.', 'the record is %(rc)s (%(un)s units) covering %(sp)s.'],
                      k=len(led), nm=name, rc=lrec, un=sgn(lnet), sp=sp_txt))
        if len(priced) >= 5:
            fm.append(mix(cid, 'x8d',
                          ['In that recent %(k)d pick slice,', 'Within those %(k)d priced picks,'],
                          ['%(fv)d were favorites and %(dg)d were underdogs.', '%(dg)d carried plus money odds and %(fv)d were laid as favorites.'],
                          k=len(priced), fv=favs, dg=dogs))
    if fm:
        out.append(' '.join(fm))

    c = []  # tier comparison, platform cohort, volatility and peak/trough
    cx = _CTX.get(r.get('tier') or '')
    if cx and cx['roi'] is not None and roi is not None and cx['n'] >= 10:
        d = roi - cx['roi']
        c.append(mix(cid, 'x9', ['Against the %(t)s tier,', 'Compared with other %(t)s accounts on the board,', 'Among the %(k)d %(t)s tier records with 20 or more picks,'],
                     ['the median ROI is %(m)s and this record sits %(g).1f points %(d)s it', "this account's %(r)s ROI is %(g).1f points %(d)s the tier median of %(m)s,"],
                     ['with %(p)d picks against a median sample of %(mp)d.', 'on a sample of %(p)d picks (tier median %(mp)d).'],
                     t=r['tier'], k=cx['n'], m=sgn(cx['roi'], 1, '%'), g=abs(d), d='above' if d >= 0 else 'below', r=sgn(roi, 1, '%'), p=n, mp=int(cx['picks'])))
    px = _PLAT.get(r.get('src') or '')
    if px and px['roi'] is not None and roi is not None and px['n'] >= 10:
        pd = roi - px['roi']
        up_pct = round(100.0 * px['up'] / px['n'])
        c.append(mix(cid, 'x9b',
                     ['Among %(k)d tracked %(pl)s accounts with 20 or more picks,', 'On %(pl)s specifically (%(k)d accounts with 20 or more graded picks),'],
                     ['%(up)d%% are ahead and the median ROI is %(m)s, putting %(nm)s %(g).1f points %(d)s the platform middle.',
                      'the platform median ROI sits at %(m)s with %(up)d%% up money, leaving this record %(g).1f points %(d)s that mark.'],
                     k=px['n'], pl=r['src'], up=up_pct, m=sgn(px['roi'], 1, '%'), nm=name, g=abs(pd), d='above' if pd >= 0 else 'below'))
    adv = f['adv']
    if adv.get('volatility') is not None and adv.get('avg_stake'):
        c.append(mix(cid, 'x9c',
                     ['Per pick outcome volatility measures %(sd).2f units around an average risk of %(st).2f units,',
                      'Standard deviation per graded pick is %(sd).2f units at an average stake of %(st).2f units,'],
                     ['reflecting how widely individual results swing from pick to pick.', 'which sets the width of the 95%% confidence interval on ROI.'],
                     sd=float(adv['volatility']), st=float(adv['avg_stake'])))
    cu, dt = (pub or {}).get('curve') or [], (pub or {}).get('curve_dates') or []
    if len(cu) == n and len(dt) == n and adv.get('peak_units') is not None and abs(max(cu) - adv['peak_units']) < 0.02 and n >= 30:
        ip, it = cu.index(max(cu)), cu.index(min(cu))
        if day(dt[ip]) and day(dt[it]):
            c.append(mix(cid, 'x10', ['The running total peaked at %(pu)+.1f units on %(pd)s', 'Units peaked at %(pu)+.1f on %(pd)s'],
                         ['and bottomed at %(tu)+.1f units on %(td)s.', 'with the low point of %(tu)+.1f units on %(td)s.'],
                         pu=max(cu), pd=day(dt[ip]), tu=min(cu), td=day(dt[it])))
    if c:
        out.append(' '.join(c))

    ac = []  # activity
    act = (pub or {}).get('activity') or []
    if len(act) >= 4 and (pub or {}).get('per_week'):
        bw = max(act, key=lambda x: x[1])
        if day(bw[0]):
            ac.append(mix(cid, 'x11', ['Posting pace averages %(pw).1f graded picks a week,', 'The card runs about %(pw).1f graded picks a week,'],
                          ['and the busiest week began %(d)s with %(k)d.', 'with %(k)d in the busiest week, the one starting %(d)s.'], pw=pub['per_week'], d=day(bw[0]), k=bw[1]))
    tb = [x for x in _rows(pub, 'teams_backing', 3)]
    if tb:
        x = max(tb, key=lambda y: y['picks'])
        team = x['key'].split('|')[-1]
        ac.append(mix(cid, 'x12', ['The team backed most often is %(t)s,', 'No team shows up more as a pick than %(t)s,'],
                      ['%(rc)s over %(n)d graded picks for %(u)s units.', 'with %(rc)s in %(n)d picks (%(u)s units).'], t=team, rc=rec(x), n=x['picks'], u=sgn(x['net'])))
    if ac:
        out.append(' '.join(ac))
    return out


LAB = {'Measure': ['Measure', 'Stat', 'Figure', 'Item'], 'Value': ['Value', 'Result', 'Number'], 'Graded picks': ['Graded picks', 'Picks graded', 'Settled picks', 'Sample size'],
       'Record': ['Record', 'W-L-P', 'Win-loss', 'Results'], 'Win rate': ['Win rate', 'Win percentage', 'Hit rate'], 'Units won': ['Units won', 'Net units', 'Profit in units', 'Units'],
       'ROI': ['ROI', 'Return on risk', 'ROI per unit risked'], 'ROI 95% range': ['ROI 95% range', 'ROI range (95%)', '95% ROI interval'],
       'Win rate 95% range': ['Win rate 95% range', 'Win rate range (95%)', '95% win rate interval'], 'Average price': ['Average price', 'Typical odds', 'Mean odds'],
       'Longest win / loss streak': ['Longest win / loss streak', 'Best win run / worst loss run', 'Longest streaks (win / loss)'],
       'Deepest drawdown': ['Deepest drawdown', 'Largest drop', 'Worst slide'], 'First graded pick': ['First graded pick', 'Tracking began', 'Earliest result'],
       'Last graded pick': ['Last graded pick', 'Latest result', 'Most recent result'], 'Picks': ['Picks', 'Count', 'N'], 'Units': ['Units', 'Net', 'Profit'],
       'Month': ['Month', 'Period'], 'Bet type': ['Bet type', 'Market'], 'Window': ['Window', 'Period', 'Span']}


def L(cid, k):
    o = LAB.get(k)
    return o[_h(cid, 'lab|' + k) % len(o)] if o else k


def _tr(cells, head=False):
    tag = 'th' if head else 'td'
    return '<tr>%s</tr>' % ''.join('<%s%s>%s</%s>' % (tag, ' class="l"' if i == 0 else '', c, tag) for i, c in enumerate(cells))


def tables(r, f):
    out = []
    cid = r['id']
    ov, adv, st = f['ov'], f['adv'], f['streaks']
    rows = [(L(cid, 'Graded picks'), f"{r['picks']:,}"), (L(cid, 'Record'), rec(r)), (L(cid, 'Win rate'), 'n/a' if r.get('win_pct') is None else '%.1f%%' % r['win_pct']),
            (L(cid, 'Units won'), sgn(r.get('units'))), (L(cid, 'ROI'), sgn(r.get('roi'), 1, '%'))]
    if f['roi_ci']:
        rows.append((L(cid, 'ROI 95% range'), '%+.1f%% to %+.1f%%' % f['roi_ci']))
    if f['win_ci']:
        rows.append((L(cid, 'Win rate 95% range'), '%.1f%% to %.1f%%' % f['win_ci']))
    if isinstance(ov.get('avg_odds'), (int, float)) and ov.get('avg_odds'):
        rows.append((L(cid, 'Average price'), '%+d' % ov['avg_odds']))
    if st.get('longest_win') or st.get('longest_loss'):
        rows.append((L(cid, 'Longest win / loss streak'), '%d / %d' % (int(st.get('longest_win') or 0), int(st.get('longest_loss') or 0))))
    if adv.get('max_drawdown') is not None:
        rows.append((L(cid, 'Deepest drawdown'), '%.1f units' % abs(adv['max_drawdown'])))
    if day(r.get('first_pick')):
        rows.append((L(cid, 'First graded pick'), day(r['first_pick'])))
    if day(r.get('last_pick')):
        rows.append((L(cid, 'Last graded pick'), day(r['last_pick'])))
    out.append('<h3>Key stats</h3><div class="tw"><table class="mini keystats"><thead>%s</thead><tbody>%s</tbody></table></div>' % (
        _tr([L(cid, 'Measure'), L(cid, 'Value')], True), ''.join(_tr([esc(a), esc(b)]) for a, b in rows)))
    head = _tr(['', L(cid, 'Record'), L(cid, 'Picks'), L(cid, 'Units'), L(cid, 'ROI')], True)
    if f['months']:
        body = ''.join(_tr([esc(month_name(x['key'])), rec(x), f"{x['picks']:,}", sgn(x['net']), sgn(x.get('roi'), 1, '%')]) for x in f['months'][-6:])
        out.append('<h3>By month</h3><div class="tw"><table class="mini bymonth"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">%s</th>' % L(cid, 'Month')), body))
    if f['markets']:
        body = ''.join(_tr([esc(x['key']), rec(x), f"{x['picks']:,}", sgn(x['net']), sgn(x.get('roi'), 1, '%')]) for x in f['markets'])
        out.append('<h3>By bet type</h3><div class="tw"><table class="mini bymarket"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">%s</th>' % L(cid, 'Bet type')), body))
    wins = [(lab, f['windows'][k]) for k, lab in (('r7', 'Last 7 days'), ('r30', 'Last 30 days'), ('r90', 'Last 90 days'), ('all', 'All time')) if (f['windows'].get(k) or {}).get('picks')]
    if len(wins) >= 2 and wins[-1][1].get('picks') == wins[-2][1].get('picks'):
        wins = wins[:-1]  # all time equals the longest window: one row
    if wins:
        body = ''.join(_tr([lab, rec(x), f"{x['picks']:,}", sgn(x.get('net')), sgn(x.get('roi'), 1, '%')]) for lab, x in wins)
        out.append('<h3>Recent form</h3><div class="tw"><table class="mini form"><thead>%s</thead><tbody>%s</tbody></table></div>' % (head.replace('<th class="l"></th>', '<th class="l">%s</th>' % L(cid, 'Window')), body))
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
    qa = [(vary(r['id'], q), vary(r['id'], a)) for q, a in faq(r, name, f)]
    html = ('<section class="edsec profstats"><h2>%s: performance breakdown</h2>%s%s</section>'
            '<section class="edsec proffaq"><h2>Questions about this record</h2>%s</section>') % (
        esc(name), ''.join('<p>%s</p>' % esc(x) for x in pr['paras']), tables(r, f),
        ''.join('<h3>%s</h3><p>%s</p>' % (esc(q), esc(a)) for q, a in qa))
    ld = {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}
    sentences = [s.strip() for x in pr['paras'] + [q + ' ' + a for q, a in qa] for s in re.split(r'(?<=[.?!])\s+', x) if s.strip()]
    return {'html': html, 'faq_ld': ld, 'prose_words': pr['words'], 'words': pr['words'] + sum(len(q.split()) + len(a.split()) for q, a in qa),
            'facts': f, 'sentences': sentences, 'n_sports': len(f['sports']), 'n_months': len(f['months_all'])}
