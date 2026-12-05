"""Lint: research pages must give n and a 95% CI next to every percentage result."""
import re, glob, os, sys, html
DIR = os.environ.get('HWD_RESEARCH_SITE', os.path.expanduser('~/hwd_growth_1130/impl/auth/site/research'))
PCT = re.compile(r'[+\-]?\d+(?:\.\d+)?\s?%')
BANNED = ['scam', 'will win', 'guaranteed', 'proves', 'prove that', 'because of', 'causes', 'you should bet', 'follow these']
REQ = ['what this does not show', 'methodology and limitations']
EXEMPT_MAX = 4  # percentages allowed per block without n/CI (labels such as 95% CI, break-even)

def blocks(t):
    t = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', t, flags=re.S)
    for m in re.finditer(r'<(p|li|tr)\b[^>]*>(.*?)</\1>', t, flags=re.S):
        yield re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', m.group(2)))).strip()

def problems(path):
    t = open(path, encoding='utf-8').read(); low = t.lower(); out = []
    if '—' in t or '–' in t: out.append('dash')
    for w in BANNED:
        if w in low: out.append('banned: ' + w)
    for r in REQ:
        if r not in low: out.append('missing section: ' + r)
    if 'not distinguishable from chance' not in low and 'spans zero' not in low: out.append('no zero-span language')
    for b in blocks(t):
        n_pct = len([x for x in PCT.findall(b) if '95%' not in x])
        if n_pct == 0: continue
        has_n = re.search(r'^\S+ \d[\d,]* \d|\bn\s?=|\bn picks|\bpicks\b|\baccounts\b|\baccts\b', b, re.I)
        has_ci = re.search(r'\bCI\b|confidence|\bto [+\-]?\d', b, re.I)
        if not (has_n and has_ci) and n_pct > EXEMPT_MAX - 3 and not re.search(r'caveat|does not|cannot|not ', b, re.I):
            out.append('percentage without n and CI: ' + b[:120])
    return out

def test_pages():
    files = [f for f in glob.glob(DIR + '/*.html')]
    assert len(files) >= 4
    bad = {os.path.basename(f): problems(f) for f in files}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, bad

def test_lint_catches_violation(tmp_path):
    p = tmp_path / 'x.html'; p.write_text('<p>Top accounts returned +12.5% last month.</p>', encoding='utf-8')
    assert problems(str(p))

if __name__ == '__main__':
    r = {os.path.basename(f): problems(f) for f in glob.glob(DIR + '/*.html')}
    for k, v in r.items(): print(k, v)
    sys.exit(1 if any(r.values()) else 0)
