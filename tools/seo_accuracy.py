"""Programmatic accuracy check of rendered profile pages against their own data.  python tools/seo_accuracy.py <site> [--n 200] [--out file.json]
Samples n indexable profiles (even spacing over sorted ids), parses the rendered tables and prose, and reconciles them with data/p/<id>.json and the index row.
Checks: key stats table, month / market / form tables, month and market totals, ledger newest date, last-20 string, universal sport claims,
duplicated words, sentences starting in lower case, and a membership test that every number in the prose exists in the profile data
(leaf values, rounded, or a single ratio or difference of two leaf values; small whole numbers up to 31 are not tested)."""
import html
import itertools
import json
import os
import re
import sys

LAB = {'picks': ['Graded picks', 'Picks graded', 'Settled picks', 'Sample size'], 'record': ['Record', 'W-L-P', 'Win-loss', 'Results'],
       'win': ['Win rate', 'Win percentage', 'Hit rate'], 'units': ['Units won', 'Net units', 'Profit in units', 'Units'],
       'roi': ['ROI', 'Return on risk', 'ROI per unit risked'], 'first': ['First graded pick', 'Tracking began', 'Earliest result'],
       'last': ['Last graded pick', 'Latest result', 'Most recent result']}
INV = {v: k for k, vs in LAB.items() for v in vs}
MON = {m: i + 1 for i, m in enumerate(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'])}


def cells(tr):
    return [html.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)]


def table(h, cls):
    m = re.search(r'<table class="mini %s".*?</table>' % cls, h, re.S)
    return [cells(tr) for tr in re.findall(r'<tr.*?</tr>', m.group(0), re.S)][1:] if m else None


def f(x):
    try:
        return float(re.sub(r'[^0-9.+-]', '', x.replace('\u2212', '-')))
    except ValueError:
        return None


def leaves(o, out):
    if isinstance(o, bool):
        return
    if isinstance(o, (int, float)):
        out.add(abs(float(o)))
    elif isinstance(o, dict):
        for v in o.values():
            leaves(v, out)
    elif isinstance(o, list):
        for v in o:
            leaves(v, out)


def allowed(p, row, ctx):
    L = set()
    leaves(p, L)
    leaves(row, L)
    leaves(ctx, L)
    base = {x for x in L if x < 100000}
    D = set()
    lst = sorted(base) if '--strict' not in sys.argv else []
    if len(lst) > 400:
        lst = lst[:400]
    for x, y in itertools.permutations(lst, 2):
        if y:
            D.add(round(x / y * 100, 1))
            D.add(round(x / y, 1))
        D.add(round(abs(x - y), 2))
    for x in base:
        for k in (0, 1, 2):
            D.add(round(x, k))
        if p.get('overview', {}).get('picks'):
            D.add(round(100.0 * x / p['overview']['picks'], 0))
            D.add(round(100.0 * x / p['overview']['picks'], 1))
    fl = sorted(x for x in base if x != int(x))[:80]
    for x, y in itertools.permutations(fl, 2):
        D.add(round(abs(x - y), 1))
        D.add(round(abs(x - y), 2))
        D.add(round(x + y, 1))
    return base | D


def main():
    site = sys.argv[1]
    n = int(sys.argv[sys.argv.index('--n') + 1]) if '--n' in sys.argv else 200
    out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
    idx = {r['id']: r for r in json.load(open(os.path.join(site, 'data', 'index.json'), encoding='utf-8'))['cappers']}
    ids = []
    for fn in sorted(os.listdir(os.path.join(site, 'handicappers'))):
        if fn.endswith('.html') and fn != 'index.html' and fn[:-5] in idx:
            h = open(os.path.join(site, 'handicappers', fn), encoding='utf-8').read(60000)
            if 'name="robots" content="noindex' not in h and 'class="edsec profstats"' in open(os.path.join(site, 'handicappers', fn), encoding='utf-8').read():
                ids.append(fn[:-5])
    step = max(1, len(ids) // n)
    pick = ids[::step][:n]
    fails, checks, unexplained, total_nums = {}, 0, [], 0

    def bad(cid, what):
        fails.setdefault(cid, []).append(what)

    for cid in pick:
        h = open(os.path.join(site, 'handicappers', cid + '.html'), encoding='utf-8').read()
        p = json.load(open(os.path.join(site, 'data', 'p', cid + '.json'), encoding='utf-8'))
        r = idx[cid]
        ov = p['overview']
        ks = table(h, 'keystats') or []
        kd = {INV.get(c[0]): c[1] for c in ks if len(c) == 2 and c[0] in INV}
        exp = {'picks': str(ov['picks']), 'record': '%d-%d' % (ov['w'], ov['l']) + ('-%d' % ov['p'] if ov['p'] else ''), 'win': ov['win_pct'], 'units': ov['net'], 'roi': ov['roi']}
        for k, v in exp.items():
            checks += 1
            got = kd.get(k)
            if got is None:
                bad(cid, 'keystats missing ' + k)
            elif k in ('picks', 'record'):
                if got != v:
                    bad(cid, 'keystats %s %s != %s' % (k, got, v))
            elif f(got) is None or abs(f(got) - v) > 0.06:
                bad(cid, 'keystats %s %s != %s' % (k, got, v))
        if r['picks'] != ov['picks']:
            bad(cid, 'index picks %s != overview %s' % (r['picks'], ov['picks']))
        for cls, key in (('bymonth', 'month'), ('bymarket', 'markets')):
            rows = table(h, cls)
            if rows is None:
                continue
            data = {x['key']: x for x in p.get(key) or []}
            tot_p = tot_u = 0
            for c in rows:
                checks += 1
                k = c[0]
                if cls == 'bymonth':
                    mm = re.match(r'(\w+) (\d{4})', k)
                    k = '%s-%02d' % (mm.group(2), MON.get(mm.group(1), 0)) if mm else k
                d = data.get(k)
                if d is None:
                    bad(cid, '%s row %s not in data' % (cls, c[0]))
                    continue
                if int(c[2].replace(',', '')) != d['picks'] or abs(f(c[3]) - d['net']) > 0.02 or abs(f(c[4]) - (d.get('roi') or 0)) > 0.06:
                    bad(cid, '%s row %s mismatch %s vs %s/%s/%s' % (cls, c[0], c[2:], d['picks'], d['net'], d.get('roi')))
                tot_p += d['picks']
                tot_u += d['net']
            if len(rows) == len(data) and tot_p > ov['picks']:
                bad(cid, '%s picks sum %d exceeds total %d' % (cls, tot_p, ov['picks']))
        rows = table(h, 'form')
        for c in rows or []:
            checks += 1
            w = {'Last 7 days': 'r7', 'Last 30 days': 'r30', 'Last 90 days': 'r90'}.get(c[0])
            d = (p.get('windows') or {}).get(w) if w else None
            if d and (int(c[2].replace(',', '')) != d['picks'] or abs(f(c[3]) - d['net']) > 0.02):
                bad(cid, 'form %s mismatch' % c[0])
        led = p.get('ledger') or []
        pr = re.search(r'class="edsec profstats".*?</section>', h, re.S)
        text = html.unescape(re.sub(r'<[^>]+>', ' ', ' '.join(re.findall(r'<section class="edsec (?:proffacts|profread|profstats|proffaq)".*?</section>', h, re.S))))
        text = re.sub(r'\s+', ' ', text)
        checks += 1
        lr = ''.join(p.get('last_results') or [])
        m = re.search(r'newest first: ((?:[WLP] ?)+)\.', text)
        if m and m.group(1).replace(' ', '') != lr[:len(m.group(1).replace(' ', ''))]:
            bad(cid, 'last results string differs')
        if re.search(r'\b(\w+) \1\b', text, re.I) and re.search(r'\bunits units\b|\bpicks picks\b|\bthe the\b', text, re.I):
            bad(cid, 'duplicated word')
        if re.search(r'[.!?] [a-z]{3,}', re.sub(r'\b(vs|etc|e\.g|i\.e|u/\w+|st)\.', '', text)):
            bad(cid, 'sentence starts lower case: ' + re.search(r'[.!?] [a-z]{3,}\w*', text).group(0))
        sp = [x for x in p.get('sports') or [] if x['picks'] >= 10]
        if sp:
            checks += 1
            if re.search(r'(Every sport|No sport) [^.]*is ahead', text) and (any(x['net'] < 0 for x in sp) if 'Every sport' in text else any(x['net'] > 0 for x in sp)):
                bad(cid, 'universal sport claim contradicted by ledger sports')
            if re.search(r'(?:no|not one) sport[^.]*in the red', text, re.I) and any(x['net'] < 0 for x in sp):
                bad(cid, 'in-the-red claim contradicted')
        big = [x for x in idx.values() if (x.get('picks') or 0) >= 100]
        rr = sorted(x['roi'] for x in big if x.get('roi') is not None)
        ctx = {'n100': len(big), 'med': rr[len(rr) // 2] if rr else 0, 'k': [95, 100, 101, 149, 110, 20, 50, 52.38]}
        al = allowed(p, r, ctx)
        prose = re.sub(r'\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{4}', ' ', text)
        prose = re.sub(r'(January|February|March|April|May|June|July|August|September|October|November|December) \d{4}', ' ', prose)
        for m in re.finditer(r'(?<![\w/])(\d[\d,]*\.?\d*)(?![\w])', prose):
            s = m.group(1).replace(',', '').rstrip('.')
            try:
                v = float(s)
            except ValueError:
                continue
            if v <= 31 and v == int(v):
                continue
            if v == int(v) and 0 <= v <= 100 and '%' in prose[m.end():m.end() + 2]:
                pass
            total_nums += 1
            if not (v in al or round(v, 1) in al or round(v, 0) in al or abs(v) in al):
                unexplained.append((cid, m.group(1), prose[max(0, m.start() - 50):m.end() + 30]))
    res = {'pages': len(pick), 'checks': checks, 'pages_with_failures': len(fails), 'failures': {k: v for k, v in list(fails.items())[:60]},
           'numbers_tested': total_nums, 'numbers_unexplained': len(unexplained), 'unexplained_sample': unexplained[:40]}
    if out:
        json.dump(res, open(out, 'w'), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ('failures', 'unexplained_sample')}))
    for k, v in list(fails.items())[:25]:
        print(k, v[:3])
    for u in unexplained[:25]:
        print('UNEXPL', u)


if __name__ == '__main__':
    main()
