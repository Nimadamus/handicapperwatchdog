"""Builds handicapperwatchdog.com into _site/ from the records TrustMyRecord already publishes.

Sources (read only, never computed differently from TMR):
  index    https://trustmyrecord.com/around-the-web/            window.__ATW_DATA, every tracked capper
  profile  https://trustmyrecord.com/around-the-web/<slug>/     window.__WD_RESEARCH, the full breakdown + pick history

Privacy rule for this site: nothing that identifies a capper is published. Each capper gets an id that is an
HMAC of the slug under HWD_MASK_KEY (a repository secret). Handles, slugs, avatars, forum names, post text,
post links, matchups and exact post times never reach _site/. The pick history is used here to compute the
per sport breakdowns and is then dropped.

The raw research is cached in .cache/ (Actions cache, never published) and a profile is fetched again only when
the capper has posted since and the cached copy is older than PROFILE_TTL, so TMR serves each profile a few times
a day at most, gzipped.
"""
import collections
from html import unescape
import base64
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import time
import urllib.request
from urllib.parse import quote
from collections import defaultdict
from datetime import datetime, timezone, timedelta

import comparisons
import guide_facts
import pro_card
import publisher
from tools.retention import apply_badges, gate_public, live_context, pending_board, pending_counts
import study_share
import review_framework as research_ui

BASE = 'https://trustmyrecord.com/around-the-web/'
ALLOWED = {'x', 'reddit', 'covers', 'therx', 'sbr', 'predictem'}  # outside handicappers only, never TMR members
KEY = (os.environ.get('HWD_MASK_KEY') or secrets.token_hex(16)).encode()
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, '.cache', 'profiles')
SITE = os.path.join(HERE, '_site')
STATIC = ('research_math.js', 'luck_calculator.js', 'luck_calculator.css', 'research_tools.js', 'research_tools.css', 'community-review.js', 'sportsbook-comparison.js', 'site-search.js', 'directory.js', 'index.html', 'home.css', 'arena.css', 'arena.js', 'watchdog-gold.png', 'watchdog-gold.webp', 'husky.webp', 'husky-sm.webp', 'shield.webp', 'logo-draftkings.svg', 'logo-fanduel.svg', 'logo-bet365.svg', 'logo-fanatics.svg', 'sportsbook-bg.jpg', 'sportsbook-bg-sm.jpg', 'capper.html', 'cappers.html', 'account.html', 'compare.html', 'picks.html', 'top-picks.html', 'top-picks.js', 'ranked-pending.js', 'dashboard.html', 'dashboard.js', 'dashboard.css', 'pro-lib.js', 'pro-desk.js', 'pro-board.css', 'style.css', 'app.js', 'capper.js', 'analytics.js', 'explore.js',
          'pro.js', 'betting-board.js', 'betting-board.css', 'track.js', 'compare.js', 'pricing.js', 'account.js', 'picks.js', 'contact.js', 'favicon.svg', 'favicon.ico', 'stadium.svg', 'hero-stadium.svg', 'og-card.png', 'review2.css', 'review2.js', 'review-live.js', 'review-stadium.webp', 'CNAME', 'robots.txt', 'llms.txt', 'sitemap.xml', '4c45f2077ce94c47a172151ef2939df2.txt')
PROFILE_TTL = int(os.environ.get('HWD_PROFILE_TTL', str(6 * 3600)))
MAX_FETCH = int(os.environ.get('HWD_MAX_FETCH', '400'))
try:  # Pacific time with daylight saving; the fixed offset is a fallback only
    from zoneinfo import ZoneInfo
    PT = ZoneInfo('America/Los_Angeles')
except Exception:
    PT = timezone(timedelta(hours=-8))
DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']


def pt_day(iso):
    """Calendar date in Pacific time for an ISO timestamp (UTC slicing showed evening picks on the next day).
    A bare YYYY-MM-DD date is already a calendar day and is returned unchanged."""
    s = str(iso or '').strip()
    if not s:
        return None
    if len(s) == 10:
        try:
            return datetime.strptime(s, '%Y-%m-%d').date().isoformat()
        except ValueError:
            return None
    try:
        t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(PT).strftime('%Y-%m-%d')


# Watchdog Pro data (full graded pick ledgers, eligible pending picks) is published only encrypted, never names or links.
# Each capper file has its own AES-GCM key HMAC(HWD_PRO_KEY, 'capper:' + id); the pending feed uses HMAC(HWD_PRO_KEY, 'pending').
# The API hands a key only to a signed in Pro account. Without HWD_PRO_KEY nothing Pro is written at all.
PRO_KEY = os.environ.get('HWD_PRO_KEY', '').encode()
# Anonymous pending export from the Watchdog (derived token, opens only /api/hwd/pending). Without it there is no pending feed.
EXPORT_URL = os.environ.get('HWD_EXPORT_URL', 'https://wd.trustmyrecord.com/api/hwd/pending')
EXPORT_TOKEN = os.environ.get('HWD_EXPORT_TOKEN', '')


def pro_key(label):
    return hmac.new(PRO_KEY, label.encode(), hashlib.sha256).digest()


def seal(label, obj, gz=False):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = secrets.token_bytes(12)
    data = json.dumps(obj, separators=(',', ':')).encode()
    if gz:   # large files only; pro.js inflates anything that starts with the gzip magic
        data = gzip.compress(data, 9, mtime=0)
    return base64.b64encode(iv + AESGCM(pro_key(label)).encrypt(iv, data, None)).decode()


def seal_daily(label, obj, gz=False):
    day = time.strftime('%Y%m%d', time.gmtime())  # a new key every UTC day (backend /api/pro/key)
    return day + '.' + seal(label + '-' + day, obj, gz)


_RESEARCH_ERR_LOGGED = 0


def fetch_research(slug):
    """One account's research object. Public profile pages stopped carrying it on Nov 2, 2026, so the Watchdog serves it to this
    build behind the derived export token (/api/hwd/research); the public page is only a fallback."""
    global _RESEARCH_ERR_LOGGED
    if EXPORT_TOKEN and not EXPORT_URL.startswith('file:'):
        try:
            url = EXPORT_URL.rsplit('/api/', 1)[0] + '/api/hwd/research?slug=' + quote(slug)
            req = urllib.request.Request(url, headers={'x-watchdog-token': EXPORT_TOKEN, 'User-Agent': 'HandicapperWatchdog/1.0'})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode('utf-8'))
            if isinstance(d, dict) and d.get('history') is not None:
                return d
        except Exception as e:
            if _RESEARCH_ERR_LOGGED < 5:
                _RESEARCH_ERR_LOGGED += 1
                code = getattr(e, 'code', type(e).__name__)
                print('research export fetch error (%s)' % code, file=sys.stderr)
    return extract(get(BASE + slug + '/'), '__WD_RESEARCH')


def fetch_pending():
    from tools.ranked_pending import load
    return load(EXPORT_URL, EXPORT_TOKEN, mask, seal, unseal, os.path.join(os.path.dirname(CACHE),'ranked-v1.bin'))


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'HandicapperWatchdog/1.0 (+https://handicapperwatchdog.com)',
                                               'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            body = gzip.decompress(body)
    return body.decode('utf-8')


def extract(html, var):
    m = re.search(r'window\.' + re.escape(var) + r'\s*=', html)
    if not m:
        return None
    payload = html[m.end():].lstrip()
    # The hub assigns a JS variable after fetching atw-board.json.
    # Use the existing fixed-origin fallback. Do not evaluate JavaScript.
    if var == '__ATW_DATA' and re.match(r'[A-Za-z_$][\w$]*\s*;', payload):
        return None
    return json.JSONDecoder().raw_decode(payload)[0]


# PREVIEW_NAMES_BEGIN (preview only: HWD_PREVIEW_NAMES=1 uses live slugs and public names from a file outside the repo; default OFF)
PREVIEW = {'ids': {}, 'names': {}}
if os.environ.get('HWD_PREVIEW_NAMES') == '1':
    try:
        with open(os.environ.get('HWD_PREVIEW_NAMES_FILE') or os.path.expanduser('~/hwd_growth_1130/impl/parity/names_overlay.json'), encoding='utf-8') as _f:
            PREVIEW = json.load(_f)
    except Exception as _e:
        print('preview names unavailable:', type(_e).__name__, file=sys.stderr)
# PREVIEW_NAMES_END


def mask(slug):
    m = hmac.new(KEY, slug.encode(), hashlib.sha256).hexdigest()[:10]
    return PREVIEW['ids'].get(m, m)


# NAMES_20261114: handicapper names are public again (owner decision, 14 Nov 2026). content/names.bin is the tracker's
# account list (public slug -> platform, handle, profile link), sealed with a key derived from HWD_PRO_KEY so the public
# repository never carries the slug to name table in the clear. tools/refresh_names.py rewrites it. An account that is
# not in the file yet keeps its Watchdog ID until the next refresh. HWD_NAMES=0 turns names off again.
NAMES_FILE = os.path.join(HERE, 'content', 'names.bin')
PLATFORM_LABEL = {'x': 'X', 'reddit': 'Reddit', 'covers': 'Covers', 'therx': 'TheRX', 'sbr': 'Sportsbook Review', 'predictem': 'Predictem'}
NAME_BY_ID = {}  # masked id -> display name, filled as rows are summarised
_NAMES = None
_LINK = re.compile(r'https://[^\s<>"\']{4,200}')


def unseal(label, blob):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(blob)
    # names.bin is sealed under the production key; HWD_NAMES_KEY lets a build with another Pro key (staging) still read it
    named = os.environ.get('HWD_NAMES_KEY', '') if label == 'names' else ''
    key = hmac.new(named.encode(), label.encode(), hashlib.sha256).digest() if named else pro_key(label)
    plain = AESGCM(key).decrypt(raw[:12], raw[12:], None)
    if plain[:2] == b'\x1f\x8b':
        plain = gzip.decompress(plain)
    return json.loads(plain.decode('utf-8'))


def load_names():
    global _NAMES
    if _NAMES is None:
        _NAMES = {}
        if os.environ.get('HWD_NAMES') == '0':
            return _NAMES
        if PREVIEW['names']:
            _NAMES = PREVIEW['names']
            return _NAMES
        try:
            with open(NAMES_FILE, encoding='ascii') as f:
                _NAMES = unseal('names', f.read().strip())
        except Exception as e:
            print('names unavailable, publishing Watchdog IDs:', type(e).__name__, file=sys.stderr)
    return _NAMES


def name_for(slug):
    """(display name, platform label, profile link or None) for a tracked account, or None when it is not in the names file."""
    v = load_names().get(mask(slug) if PREVIEW["names"] else slug)
    if not isinstance(v, (list, tuple)) or len(v) < 2 or not isinstance(v[1], str):
        return None
    plat, handle = str(v[0] or ''), re.sub(r'\s+', ' ', v[1]).strip().lstrip('@')[:40]
    if not handle or plat not in PLATFORM_LABEL:
        return None
    link = v[2] if len(v) > 2 and isinstance(v[2], str) and _LINK.fullmatch(v[2]) else None
    shown = '@' + handle if plat == 'x' else 'u/' + handle if plat == 'reddit' and not handle.lower().startswith('u/') else handle
    return shown, PLATFORM_LABEL[plat], link


def _code(x):
    return (x['id'] if isinstance(x, dict) else str(x))[:6].upper()


def _who(x):
    """Short label for an account row or masked id: its public name, or #CODE while the name is not on file."""
    i = x['id'] if isinstance(x, dict) else str(x)
    return (x.get('name') if isinstance(x, dict) else None) or NAME_BY_ID.get(i) or '#' + i[:6].upper()


def _who_long(x):
    w = _who(x)
    return 'Handicapper ' + w if w.startswith('#') else w


def _ini(x):
    w = re.sub(r'^u/|[^A-Za-z0-9]', '', _who(x))
    return (w[:2] or _code(x)[:2]).upper()


def rec(r):
    p = [int(x) for x in str(r).split('-')] + [0, 0, 0]
    return p[0], p[1], p[2]


# ---------- per sport breakdowns computed from the pick history ----------

def roi_from(w, l, units, risked=None, picks=None):
    """ROI_PRICED_RISK_20261231: unified with TrustMyRecord Watchdog (atw_research.py / build_profiles.py):
    units won / risked units on priced picks x 100 (posted price or TMR Reference Odds; unpriced picks have
    risk = 0 and stay in the W-L record without diluting ROI). Hides ROI (None) when risked == 0 or when
    fewer than 5 picks / fewer than half of the picks in the row carry a price (thin-price safeguard).
    Falls back to (W + L) only when risked is omitted by a legacy caller."""
    if units is None:
        return None
    if risked is not None:
        r = float(risked)
        if r <= 0:
            return None
        if picks is not None:
            n = int(picks)
            if n > 0 and r < n and (r < 5 or r * 2 < n):
                return None
        return round(100 * float(units) / r, 2)
    dec = int(w or 0) + int(l or 0)
    if not dec:
        return None
    return round(100 * float(units) / dec, 2)


def _roi_rec(record, units, risked=None, picks=None):
    w, l, _ = rec(record) if record else (0, 0, 0)
    return roi_from(w, l, units, risked=risked, picks=picks)


def mean_odds(prices):
    """Average American price through the break even rate. A plain mean of American prices gives impossible ones (-82),
    because nothing exists between -100 and +100. Same rule in analytics.js meanOdds."""
    q = [100 / (o + 100) if o > 0 else -o / (100 - o) for o in map(float, prices) if abs(o) >= 100]
    if not q:
        return None
    m = sum(q) / len(q)
    return round(-100 * m / (1 - m)) if m > 0.5 else round(100 * (1 - m) / m)


def agg(rows):
    w = sum(1 for r in rows if r['result'] == 'won')
    l = sum(1 for r in rows if r['result'] == 'lost')
    p = sum(1 for r in rows if r['result'] == 'push')
    risked = sum(float(r.get('risk') or 0) for r in rows)
    net = sum(float(r.get('pl') or 0) for r in rows)
    priced = [r['odds'] for r in rows if r.get('odds') is not None]
    return {'picks': len(rows), 'w': w, 'l': l, 'p': p, 'net': round(net, 2), 'risked': round(risked, 2),
            'priced': len(priced),
            'roi': roi_from(w, l, net, risked=risked, picks=len(rows)),
            'win_pct': round(100 * w / (w + l), 1) if w + l else None,
            'avg_odds': mean_odds(priced)}


def streaks(rows):
    """rows oldest first."""
    best_w = best_l = cur = 0
    kind = None
    for r in rows:
        if r['result'] == 'push':
            continue
        k = r['result']
        cur = cur + 1 if k == kind else 1
        kind = k
        if k == 'won':
            best_w = max(best_w, cur)
        else:
            best_l = max(best_l, cur)
    return {'longest_win': best_w, 'longest_loss': best_l,
            'current': ('W' if kind == 'won' else 'L') + str(cur) if kind else None}


def drawdown(rows):
    cum = peak = 0.0
    mdd = 0.0
    for r in rows:
        cum += float(r.get('pl') or 0)
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    return {'max_drawdown': round(mdd, 2), 'peak_units': round(peak, 2), 'final_units': round(cum, 2)}


PRICE_BANDS = (('-200 or shorter', None, -200), ('-150 to -199', -199, -150), ('-121 to -149', -149, -121),
               ('-105 to -120', -120, -105), ('-104 to +120', -104, 120), ('+121 to +149', 121, 149),
               ('+150 to +249', 150, 249), ('+250 or longer', 250, None))


def price_band(o):
    if o is None:
        return None
    o = float(o)
    if -100 < o < 100:
        return None
    for label, lo, hi in PRICE_BANDS:
        if (lo is None or o >= lo) and (hi is None or o <= hi):
            return label
    return None


def implied(o):
    o = float(o)
    return 100.0 / (o + 100.0) if o > 0 else -o / (-o + 100.0)


def odds_bucket(o):
    if o is None:
        return None
    if o <= -200:
        return 'Heavy favorite (-200 or shorter)'
    if o <= -150:
        return 'Moderate favorite (-150 to -199)'
    if o < 100 and o < 0:
        return 'Small favorite (-101 to -149)'
    if o < 150:
        return 'Small dog (+100 to +149)'
    if o < 250:
        return 'Dog (+150 to +249)'
    return 'Long shot (+250 or longer)'


ODDS_ORDER = ['Heavy favorite (-200 or shorter)', 'Moderate favorite (-150 to -199)', 'Small favorite (-101 to -149)',
              'Small dog (+100 to +149)', 'Dog (+150 to +249)', 'Long shot (+250 or longer)']


def grouped(rows, keyf, order=None, min_picks=1):
    g = defaultdict(list)
    for r in rows:
        k = keyf(r)
        if k:
            g[k].append(r)
    out = [dict(agg(v), key=k) for k, v in g.items() if len(v) >= min_picks]
    if order:
        out.sort(key=lambda x: order.index(x['key']) if x['key'] in order else 99)
    else:
        out.sort(key=lambda x: -x['picks'])
    return out


def side(r):
    t = str(r.get('pick') or '').strip().lower()
    if t.startswith('over'):
        return 'Over'
    if t.startswith('under'):
        return 'Under'
    return None


def when(r):
    try:
        return datetime.fromisoformat(r['game'].replace('Z', '+00:00')).astimezone(PT)
    except Exception:
        return None


def sport_detail(rows):
    rows = sorted(rows, key=lambda r: r.get('game') or '')
    newest = rows[::-1]
    d = {'overall': agg(rows), 'streaks': streaks(rows), 'curve': curve(rows),
         'form': [dict(agg(newest[:n]), key='Last %d picks' % n) for n in (10, 25, 50, 100) if len(rows) >= n],
         'markets': grouped(rows, lambda r: r.get('market')),
         'fav_dog': grouped(rows, lambda r: None if r.get('odds') is None else ('Favorite' if r['odds'] < 0 else 'Underdog')),
         'odds': grouped(rows, lambda r: odds_bucket(r.get('odds')), ODDS_ORDER),
         'over_under': grouped(rows, side, ['Over', 'Under']),
         'weekday': grouped(rows, lambda r: when(r) and DAYS[when(r).weekday()], DAYS),
         'month': sorted(grouped(rows, lambda r: when(r) and when(r).strftime('%Y-%m')), key=lambda x: x['key'])}
    d['overall'].update(drawdown(rows))
    return d


def curve(rows, points=120):
    cum, out = 0.0, []
    for r in rows:
        cum += float(r.get('pl') or 0)
        out.append(round(cum, 2))
    if len(out) > points:
        step = len(out) / points
        out = [out[int(i * step)] for i in range(points)] + [out[-1]]
    return out


# ---------- the published profile ----------

KEEP = ('overview', 'form_picks', 'form_days', 'advanced', 'after', 'sports', 'markets', 'market_detail', 'fav_dog',
        'plus_money', 'odds_buckets', 'over_under', 'home_away', 'teams_backing', 'teams_fading', 'conference_backing',
        'division_backing', 'weekday', 'month', 'season', 'recent_vs_lifetime')


def strip_items(v):
    """Drop helper keys from TMR's research rows; keep only figures and labels."""
    if isinstance(v, list):
        return [strip_items(x) for x in v]
    if isinstance(v, dict):
        return {k: strip_items(x) for k, x in v.items() if k not in ('dim', 'ki', 'b')}
    return v


def _roi_fix(v):
    """Ensure every TMR research row uses the unified priced-risk ROI rule (units / risked, with thin-price guard)."""
    if isinstance(v, list):
        return [_roi_fix(x) for x in v]
    if isinstance(v, dict):
        v = {k: _roi_fix(x) for k, x in v.items()}
        if 'roi' in v and 'w' in v and 'l' in v and ('net' in v or 'units' in v):
            risked = v.get('risked') if 'risked' in v else v.get('unit_picks')
            picks = v.get('picks') if 'picks' in v else (int(v.get('w') or 0) + int(v.get('l') or 0) + int(v.get('p') or 0))
            v['roi'] = roi_from(v['w'], v['l'], v.get('net', v.get('units')), risked=risked, picks=picks)
    return v


def clv_reliable(clv, graded):
    n = int((clv or {}).get('n') or 0)
    return n >= 30 and 2 * n >= graded and clv.get('beat_pct') is not None


def build_profile(row, research):
    # The tracker lists history newest first; its order (not a re-sort) is what its streaks and curve use.
    hist = [h for h in (research.get('history') or []) if h.get('result') in ('won', 'lost', 'push')][::-1]
    by_sport = defaultdict(list)
    for h in hist:
        by_sport[h.get('sport') or 'Other'].append(h)
    prof = {k: _roi_fix(strip_items(research.get(k))) for k in KEEP if research.get(k) is not None}
    # Period tables arrive anchored to when the research file was written. Restate them on the site's one date cut.
    recent = (prof.get('recent_vs_lifetime') or {}).get('recent')
    for r in (prof.get('form_days') or []) + ([recent] if recent else []):
        days = r.get('days') or (30 if r.get('key') == 'Last 30 days' else None)
        if days:
            rows = window_rows(hist, days)
            r.update(agg(rows), unpriced=sum(1 for h in rows if h.get('odds') is None))
    # CLV_COVERAGE_20261210: the closing price comes from the tracker and not from the pick rows, so closing line figures are
    # published only when they cover at least half of this account's graded picks and at least 30 of them.
    adv = prof.get('advanced')
    if adv and not clv_reliable(adv.get('clv'), len(hist)):
        adv.pop('clv', None)
    prof['curve'] = curve(hist, 200)
    prof['last_results'] = ['W' if h['result'] == 'won' else 'L' if h['result'] == 'lost' else 'P' for h in hist[::-1][:20]]
    prof['sport_detail'] = {s: sport_detail(v) for s, v in sorted(by_sport.items(), key=lambda kv: -len(kv[1]))}
    prof['generated_at'] = research.get('generated_at')
    fd = {r.get('key'): r for r in (research.get('form_days') or [])}
    months = research.get('month') or []
    first = pt_day(min((h.get('posted') or h.get('game') or '' for h in hist), default=''))
    prof['extra'] = {
        'r7': trim(fd.get('Last 7 days')), 'r30': trim(fd.get('Last 30 days')), 'first_pick': first,
        'spark': [round(v, 1) for v in curve(hist, 24)],
        'months': len(months), 'months_up': sum(1 for m in months if (m.get('net') or 0) > 0),
        'unpriced': (research.get('overview') or {}).get('unpriced') or 0}
    prof['extra']['monitored_since'] = first
    prof.update(profile_extras(hist, research))
    for k in ('r7', 'r30', 'r90', 'r365'):
        prof['extra'][k] = trim(prof['windows'].get(k))
    # Reconcile: the pick history must reproduce TMR's headline record, or the profile is not published.
    ov, a = research.get('overview') or {}, agg(hist)
    prof['_hist'] = hist
    prof['_drill'] = drill_map(prof, research, hist)
    prof['reconciled'] = bool(ov) and (a['w'], a['l'], a['p']) == (ov.get('w'), ov.get('l'), ov.get('p')) and \
        abs(a['net'] - float(ov.get('net') or 0)) < 0.05
    return prof


def drill_map(prof, research, hist):
    """Pro drilldown: drill key -> positions in the full Pro ledger (newest first). A table row gets a drill key only when the
    picks behind it reproduce its record and units exactly, so a drilldown can never list picks that disagree with the row."""
    newest = hist[::-1]
    pos = {id(h): i for i, h in enumerate(newest)}
    asof = _ts(research.get('generated_at')) or datetime.now(timezone.utc)
    out = {}

    def keep(dk, idx, row):
        if not idx:
            return
        a = agg([newest[i] for i in idx])
        if (a['w'], a['l'], a['p']) == (row.get('w'), row.get('l'), row.get('p')) and abs(a['net'] - float(row.get('net') or 0)) < 0.05:
            out[dk] = idx
            row['dk'] = dk

    def member(x, ki):
        return x == ki or (isinstance(x, list) and ki in x)
    for k in KEEP:
        src, pub = research.get(k), prof.get(k)
        if not isinstance(src, list) or not isinstance(pub, list) or len(src) != len(pub):
            continue
        for r, pr in zip(src, pub):
            if not isinstance(r, dict) or not isinstance(pr, dict) or r.get('dim') is None:
                continue
            dim, ki = r['dim'], r.get('ki')
            if dim == 'all':
                idx = list(range(len(newest)))
            elif dim == 'n':
                idx = list(range(min(int(ki or 0), len(newest))))
            elif dim == 'd':
                cut = window_cut(int(ki or 0))
                idx = [i for i, h in enumerate(newest) if cut <= (pt_day(h.get('game')) or '') <= BUILD_DAY.isoformat()]
            else:
                idx = [i for i, h in enumerate(newest) if member((h.get('b') or {}).get(dim), ki)]
            keep('%s:%s' % (dim, ki), idx, pr)
    fns = {'markets': lambda h: h.get('market'),
           'fav_dog': lambda h: None if h.get('odds') is None else ('Favorite' if h['odds'] < 0 else 'Underdog'),
           'odds': lambda h: odds_bucket(h.get('odds')), 'over_under': side,
           'weekday': lambda h: when(h) and DAYS[when(h).weekday()], 'month': lambda h: when(h) and when(h).strftime('%Y-%m')}
    for si, (sport, d) in enumerate((prof.get('sport_detail') or {}).items()):
        rows = [h for h in hist if (h.get('sport') or 'Other') == sport]
        keep('s%d:all' % si, [pos[id(h)] for h in rows], d.get('overall') or {})
        for t, f in fns.items():
            for r in d.get(t) or []:
                keep('s%d:%s:%s' % (si, t, r.get('key')), [pos[id(h)] for h in rows if f(h) == r.get('key')], r)
        recent = sorted(rows, key=lambda r: r.get('game') or '')[::-1]
        for r in d.get('form') or []:
            n = int(str(r.get('key')).split()[1])
            keep('s%d:form:%d' % (si, n), [pos[id(h)] for h in recent[:n]], r)
    return out


# ---------- extra analytics computed from the graded history ----------

LEDGER_N = 10  # free profiles show this many most recent graded picks; never the post text, link or post id
BOARD_DAYS = 90   # graded days held in the Pro board file
# Deep analytics are sealed for Pro with the full log. They are never in the public profile file.
DEEP_KEYS = ('advanced', 'after', 'form_picks', 'market_detail', 'fav_dog', 'plus_money', 'odds_buckets', 'over_under', 'home_away', 'teams_backing', 'teams_fading',
             'conference_backing', 'division_backing', 'weekday', 'month', 'season', 'recent_vs_lifetime', 'sport_detail', 'roi_curve', 'rolling_n', 'rolling_win', 'activity',
             'best_sport', 'best_market', 'curve', 'curve_dates', 'form_days', 'sports', 'markets', 'streaks', 'per_week', 'avg_risk')
FREE_SUMMARY = ('id', 'w', 'l', 'p', 'picks', 'win_pct', 'units', 'roi', 'streak', 'last_pick', 'tier', 'first_pick', 'r7', 'r30', 'name', 'src', 'link')


def _ts(iso):
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except Exception:
        return None


def _series(values, points):
    if len(values) > points:
        step = len(values) / points
        return [values[int(i * step)] for i in range(points)] + [values[-1]]
    return values


def no_contest_copy(html):
    """Pricing copy for a build with contest open picks switched off (HWD_OPEN_PICKS=0): nothing is sold that is not there.
    The page has one contest note, in the questions, and _pricing_faq leaves it out of the page and the schema."""
    assert 'contest' not in html.lower(), 'pricing copy mentions contest picks'
    return html


def no_contest_js(site):
    """The same rule for the scripts: with contest open picks off, no page offers them."""
    def edit(name, pairs):
        path = os.path.join(site, name)
        with open(path, encoding='utf-8', newline='') as f:
            js = f.read()
        for pat, new in pairs:
            js, n = re.subn(pat, lambda m: new, js)
            assert n == 1, (name, pat)
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(js)
    edit('track.js', [(r'complete pick logs, open contest picks and a daily dashboard', 'complete pick logs and a daily dashboard')])
    edit('top-picks.js', [(r"set\('<div class=\"skel\"[^\r\n]*", "root.innerHTML = '<div class=\"pagehead\"><div><h1>Open contest picks</h1><p class=\"muted\">Open contest picks are not available right now. <a href=\"./\">Back to the rankings</a></p></div></div>'; return;")])


def ledger_row(h):
    g, p = _ts(h.get('game')), _ts(h.get('posted'))
    lead = int((g - p).total_seconds() // 60) if g and p and g >= p else None
    return {'d': g.astimezone(PT).strftime('%Y-%m-%d') if g else None, 'sp': h.get('sport'), 'm': h.get('matchup'),
            'pk': h.get('pick'), 'mk': h.get('market'), 'o': h.get('odds'), 'u': h.get('risk'), 'r': (h.get('result') or '')[:1].upper(),
            'pl': h.get('pl'), 'f': h.get('final'), 'lead': lead}


BUILD_AT = datetime.now(timezone.utc)
BUILD_DAY = BUILD_AT.astimezone(PT).date()


def window_cut(days):
    """First Pacific game date inside a last N days window. Profiles, rankings, the dashboard and watchlists all use this
    one cut, so "Last 30 days" is the same number everywhere."""
    return (BUILD_DAY - timedelta(days=max(0, days-1))).isoformat()


def window_rows(hist, days):
    cut = window_cut(days)
    return [h for h in hist if cut <= (pt_day(h.get('game')) or '') <= BUILD_DAY.isoformat()]


def profile_extras(hist, research):
    """hist: graded picks oldest first. Everything here is recomputed from those rows."""
    out = {}
    asof = _ts(research.get('generated_at')) or datetime.now(timezone.utc)
    win = {}
    for key, days in (('r7', 7), ('r30', 30), ('r90', 90), ('r365', 365)):
        rows = window_rows(hist, days)
        win[key] = dict(agg(rows), key='Last %d days' % days) if rows else {'picks': 0, 'key': 'Last %d days' % days}
    win['all'] = dict(agg(hist), key='All time')
    out['windows'] = win
    priced = [h for h in hist if float(h.get('risk') or 0) > 0]
    out['avg_risk'] = round(sum(float(h['risk']) for h in priced) / len(priced), 2) if priced else None
    out['streaks'] = streaks(hist)
    # cumulative ROI and rolling win rate for the charts (sampled so a profile file stays small)
    cum_pl, cum_risk = 0.0, 0.0
    roi_pts, dates = [], []
    for h in hist:
        cum_pl += float(h.get('pl') or 0)
        cum_risk += float(h.get('risk') or 0)
        roi_pts.append(round(100 * cum_pl / cum_risk, 1) if cum_risk >= 10 else None)
        g = _ts(h.get('game'))
        dates.append(g.astimezone(PT).strftime('%Y-%m-%d') if g else None)
    out['roi_curve'] = _series(roi_pts, 200)
    out['curve_dates'] = _series(dates, 200)
    decided = [h for h in hist if h['result'] in ('won', 'lost')]
    roll = []
    if len(decided) >= 25:
        n = min(50, max(25, len(decided) // 4))
        for i in range(n, len(decided) + 1):
            w = sum(1 for h in decided[i - n:i] if h['result'] == 'won')
            roll.append(round(100 * w / n, 1))
        out['rolling_n'] = n
    out['rolling_win'] = _series(roll, 200)
    # weekly activity, Monday weeks in Pacific time
    weeks = defaultdict(int)
    for h in hist:
        g = _ts(h.get('game'))
        if g:
            d = g.astimezone(PT).date()
            weeks[(d - timedelta(days=d.weekday())).isoformat()] += 1
    if weeks:
        first = datetime.fromisoformat(min(weeks)).date()
        last = datetime.fromisoformat(max(weeks)).date()
        series, d = [], first
        while d <= last:
            series.append([d.isoformat(), weeks.get(d.isoformat(), 0)])
            d += timedelta(days=7)
        out['activity'] = series[-104:]
        span_days = max(7, (asof.astimezone(PT).date() - first).days + 1)
        out['per_week'] = round(7 * len(hist) / span_days, 1)

    # best and worst, only from groups with a real sample
    def extremes(rows, minimum):
        ok = [r for r in rows if r['picks'] >= minimum and r.get('roi') is not None and (r.get('risked') or 0) >= minimum / 2]
        if len(ok) < 2:
            return None
        ok.sort(key=lambda r: r['roi'])
        keep = ('key', 'picks', 'w', 'l', 'p', 'net', 'roi', 'win_pct')
        return {'best': {k: ok[-1].get(k) for k in keep}, 'worst': {k: ok[0].get(k) for k in keep}, 'min': minimum}
    out['best_sport'] = extremes(grouped(hist, lambda h: h.get('sport') or 'Other'), 20)
    out['best_market'] = extremes(grouped(hist, lambda h: h.get('market')), 20)
    out['ledger'] = [ledger_row(h) for h in hist[::-1][:LEDGER_N]]
    last = _ts(hist[-1].get('game')) if hist else None
    out['last_game'] = last.astimezone(PT).strftime('%Y-%m-%d') if last else None
    out['status'] = 'active' if last and (asof - last).days <= 14 else 'quiet' if last else None
    return out


def describes(overview, s):
    """True when a research overview and a ranking summary are the same graded record: W, L, P, pick count,
    units and current streak (the streak catches two corrections that cancel out in the totals)."""
    ov = overview or {}
    cur = str((ov.get('streaks') or {}).get('current') or '')
    if re.fullmatch(r'[WL]\d+', cur) and s.get('streak') is not None and int(cur[1:]) * (1 if cur[0] == 'W' else -1) != s['streak']:
        return False
    return (ov.get('w'), ov.get('l'), ov.get('p'), ov.get('picks')) == (s['w'], s['l'], s['p'], s['picks']) and \
        (s['units'] is None or abs(float(ov.get('net') or 0) - s['units']) < 0.06)


def minimal_profile(s, reason):
    """Headline only, straight from the tracker record, for accounts whose history is not reconciled or not fetched yet."""
    keep = ('id', 'w', 'l', 'p', 'picks', 'win_pct', 'units', 'roi', 'streak', 'sports', 'last_pick', 'name', 'src', 'link')
    return {'detail': False, 'reason': reason, 'locked': True, 'summary': dict({k: s.get(k) for k in keep}, tier=tier(s['picks']))}


def trim(r):
    if not r or not r.get('picks'):
        return None
    return {k: r.get(k) for k in ('picks', 'w', 'l', 'p', 'net', 'roi', 'win_pct')}


def tier(n):
    return 'established' if n >= 100 else 'developing' if n >= 20 else 'small'


def public_row(row):
    """Drop anything that tells a reader who the capper is or where they post."""
    hidden = ('source', 'handle', 'slug', 'username', 'email', 'screen_name', 'user_id', 'account_id')
    return {k: v for k, v in row.items() if k not in hidden}


def settled_sample(summary, history, built):
    """Use a complete consecutive block. Never substitute reference prices or skip a loss."""
    if (summary.get('picks', 0) < 100 or not summary.get('src') or not summary.get('name')
            or not _ID.fullmatch(summary.get('id', '')) or len(history) != summary['picks']):
        return None
    cards, seen = [], set()
    for h in history[-4:][::-1]:
        game, posted = _ts(h.get('game')), _ts(h.get('posted'))
        odds = h.get('odds')
        if (h.get('result') not in ('won', 'lost', 'push') or not h.get('id') or h['id'] in seen
                or h.get('odds_source') != 'posted' or h.get('odds_note')
                or type(odds) not in (int, float) or not 100 <= abs(odds) <= 100000 or odds != int(odds)
                or not all(str(h.get(key) or '').strip() for key in ('matchup','pick','final','sport'))
                or not game or not posted or not game.tzinfo or not posted.tzinfo
                or not posted < game <= built):
            return None
        seen.add(h['id'])
        # Public policy permits game time and whole-minute lead, never raw post times or links.
        cards.append(dict(ledger_row(h), game_at=game.astimezone(timezone.utc).isoformat(timespec='seconds')))
    if not {'W','L'} <= {x['r'] for x in cards}:
        return None
    return cards


def preview_candidate(summary, history, profile, deep, best, built):
    # 25 Dec 2026 (owner): the example is the established account with the highest graded units whose latest four qualify.
    # It is a real record picked because it is winning, so every caption says so. An account in the red is never used.
    units = summary.get('units')
    if type(units) not in (int, float) or units <= 0:
        return None
    rank = (-units, hashlib.sha256(summary['id'].encode()).digest())
    if best is not None and rank >= best:
        return None
    cards = settled_sample(summary, history, built)
    if not cards:
        return None
    ledger = (profile.get('ledger') or [])[:LEDGER_N]
    if len(ledger) != LEDGER_N or any(row != {k:v for k,v in card.items() if k != 'game_at'}
                                      for row,card in zip(ledger, cards)):
        return None
    return rank, dict({**profile, **deep}, ledger=ledger, examples=cards,
                      built_at=built.isoformat(timespec='seconds'))


def live_stats():
    """Platform wide counters TMR's Pro page reads live (same endpoint, fetched here because it is CORS locked)."""
    try:
        d = json.loads(get('https://api.trustmyrecord.com/api/pro/watchdog/stats'))
        keep = ('generated_at', 'last_capture_at', 'last_graded_at', 'accounts_discovered', 'accounts_monitored', 'accounts_with_verified_pick', 'with_record', 'graded_picks',
                'pending_picks', 'platforms', 'communities', 'posts_captured', 'new_accounts_today', 'picks_captured_today')
        generated = _ts(d.get('generated_at'))
        if (not generated or not generated.tzinfo or generated > datetime.now(timezone.utc) + timedelta(minutes=5)
                or any(type(d.get(k)) is not int or d[k] < 0 for k in keep[3:])):
            return None
        out = {k: d.get(k) for k in keep}
        out['sources'] = [{k: x.get(k) for k in ('label', 'accounts_monitored', 'graded_picks', 'pending_picks')} for x in d.get('sources') or []]
        return out
    except Exception as e:
        print('live stats unavailable', type(e).__name__, file=sys.stderr)
        return None


def exact_roi(s, hist):
    """ROI_EXACT_INPUT_20261210: the published units total is rounded to 2 dp, so ROI taken from it drifted from the 7, 30
    and 90 day figures, which add up the graded picks. Once the pick history matches the ranked record, all-time and per
    sport ROI use that same history. Use a single displayed net once the graded ledger and ranking reconcile."""
    def apply(target, rows, record, units):
        a = agg(rows)
        w, l, p = record
        net = sum(float(r.get('pl') or 0) for r in rows)
        risked = sum(float(r.get('risk') or 0) for r in rows)
        if (a['w'], a['l'], a['p']) == (w, l, p) and units is not None and abs(net - float(units)) < 0.06:
            target['units'] = a['net']
            target['priced'] = a['priced']
            target['risked'] = a['risked']
            target['roi'] = roi_from(w, l, net, risked=risked, picks=len(rows))
    apply(s, hist, (s['w'], s['l'], s['p']), s.get('units'))
    for sport, v in (s.get('by_sport') or {}).items():
        if v.get('record'):
            apply(v, [h for h in hist if (h.get('sport') or 'Other') == sport], rec(v['record']), v.get('units'))


def reconcile_display(s, prof, hist):
    exact_roi(s, hist)
    if prof.get('overview'):
        prof['overview'].update(roi=s['roi'], net=s['units'])
        if prof.get('curve'):
            prof['curve'][-1] = s['units']


SLUG_IDS = {}   # internal slug -> masked id, for the sealed file the API reads. Never written to a page or an open file.


def summary(x):
    w, l, p = rec(x['record'])
    sports = sorted((x.get('by_sport') or {}).items(), key=lambda kv: -int(kv[1].get('graded') or 0))
    lp = x.get('last_pick_at') or ''
    SLUG_IDS[x['slug']] = mask(x['slug'])
    unit_picks = x.get('unit_picks') if x.get('unit_picks') is not None else x.get('priced')
    graded_n = int(x['graded'])
    out = {'id': mask(x['slug']), 'source': x.get('source_label') or x['source'], 'w': w, 'l': l, 'p': p,
            'picks': graded_n, 'priced': int(unit_picks) if unit_picks is not None else None,
            'win_pct': x.get('win_rate'), 'units': None if x.get('units') is None else round(float(x['units']), 2),
            'roi': roi_from(w, l, x.get('units'), risked=unit_picks, picks=graded_n),
            'streak': int(x.get('streak') or 0), 'sports': [k for k, _ in sports],
            'by_sport': {k: {'record': v.get('record'), 'picks': v.get('graded'),
                             'priced': v.get('unit_picks') if v.get('unit_picks') is not None else v.get('priced'),
                             'units': None if (v.get('unit_picks') == 0 or (v.get('unit_picks') is None and v.get('priced') == 0)) else v.get('units'),
                             'roi': _roi_rec(v.get('record'), v.get('units'),
                                             risked=v.get('unit_picks') if v.get('unit_picks') is not None else v.get('priced'),
                                             picks=v.get('graded')),
                             'win_pct': v.get('win_rate')} for k, v in sports},
            'last_pick': pt_day(lp)}
    nm = name_for(x['slug'])
    if nm:
        out['name'], out['src'] = nm[0], nm[1]
        if nm[2]:
            out['link'] = nm[2]
        NAME_BY_ID[out['id']] = nm[0]
    return out


_ID = re.compile(r'^[0-9a-f]{10}$')
_REC = re.compile(r'^\d+-\d+(?:-\d+)?$')
# Only pages that return 200 on the apex host. http, www, and github.io 301
# to these URLs and must stay out of the sitemap. noindex files are skipped.
_SITEMAP = (
    ('index.html', 'https://handicapperwatchdog.com/', 'daily', '1.0'),
    ('cappers.html', 'https://handicapperwatchdog.com/cappers.html', 'daily', '0.8'),
    ('the-board.html', 'https://handicapperwatchdog.com/the-board.html', 'daily', '0.8'),
    ('betting-board.html', 'https://handicapperwatchdog.com/betting-board.html', 'daily', '0.8'),
    ('how-we-grade.html', 'https://handicapperwatchdog.com/how-we-grade.html', 'monthly', '0.6'),
    ('luck-calculator.html', 'https://handicapperwatchdog.com/luck-calculator.html', 'monthly', '0.6'),
    ('pricing.html', 'https://handicapperwatchdog.com/pricing.html', 'monthly', '0.5'),
    ('pending-picks.html', 'https://handicapperwatchdog.com/pending-picks.html', 'daily', '0.5'),
    ('picks.html', 'https://handicapperwatchdog.com/picks.html', 'daily', '0.6'),
    ('about.html', 'https://handicapperwatchdog.com/about.html', 'yearly', '0.3'),
    ('privacy.html', 'https://handicapperwatchdog.com/privacy.html', 'yearly', '0.2'),
    ('terms.html', 'https://handicapperwatchdog.com/terms.html', 'yearly', '0.2'),
    ('contact.html', 'https://handicapperwatchdog.com/contact.html', 'yearly', '0.3'),
    ('media.html', 'https://handicapperwatchdog.com/media.html', 'daily', '0.5'),
)
_MARKERS = {
    'index.html': ('board', 'pending', 'jsonld', 'recent', 'stats', 'books3', 'bookchk', 'sportbar'),
    'cappers.html': ('fresh', 'rows', 'pending', 'jsonld', 'sportnav', 'alerts'),
}
def _rank_alerts():
    """The free weekly email form review pages already carry, as the free option under the rankings."""
    import reviewv2
    return (reviewv2.ALERTS.replace('src="../pro.js"', 'src="pro.js"').replace('Get new reviews by email', 'Not ready to pay? Get the free weekly email')
            .replace('Follow any tracked account from its profile', 'Follow any account from its free profile'))


# Sport pages need a real sample. A 21 pick hot streak never leads a sport page.
_SPORT_MIN = 30
_SPORT_PAGE_MIN = 5
_SPORT_PUBLIC_LIMIT = 25


def _esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _public(rows):
    return [r for r in rows if isinstance(r, dict) and _ID.fullmatch(str(r.get('id') or ''))]


def _signed(v, digits, suffix=''):
    n = _num(v)
    if n is None:
        return '<span class="dim">n/a</span>'
    body = '%.*f' % (digits, n)
    if n > 0:
        body = '+' + body
        return '<span class="pos">%s%s</span>' % (body, suffix)
    if n < 0:
        return '<span class="neg">%s%s</span>' % (body, suffix)
    return body + suffix


def _record(r):
    pushes = int(r.get('p') or 0)
    text = '%d-%d' % (int(r.get('w') or 0), int(r.get('l') or 0))
    return text + ('-%d' % pushes if pushes else '')


def _tier(picks):
    if picks >= 100:
        return 'est', 'Established'
    if picks >= 20:
        return 'dev', 'Developing'
    return 'sm', 'Small sample'


def _cap_cell(r, href_prefix='', link_ids=None):
    kind, label = _tier(int(r.get('picks') or 0))
    inner = ('<div class="cap"><span class="av">%s</span><span class="nm"><b class="idc">%s</b>'
             '<small><span class="badge %s">%s</span></small></span></div>') % (
                 _esc(_ini(r)), _esc(_who(r)), kind, label)
    if r.get('profile') and (link_ids is None or r['id'] in link_ids):
        return '<a href="%shandicappers/%s.html">%s</a>' % (href_prefix, r['id'], inner)
    return inner


def _row(r, n, link_ids=None):
    picks = int(r.get('picks') or 0)
    streak = int(r.get('streak') or 0)
    if streak > 0:
        streak_html = '<span class="st pos">W%d</span>' % streak
    elif streak < 0:
        streak_html = '<span class="st neg">L%d</span>' % -streak
    else:
        streak_html = '<span class="dim">0</span>'
    last = r.get('last_pick') if isinstance(r.get('last_pick'), str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', r.get('last_pick') or '') else 'n/a'
    win = r.get('win_pct')
    win_html = 'n/a' if _num(win) is None else '%.1f%%' % float(win)
    cells = (
        '<td class="l rk">%d</td>' % n,
        '<td class="l">%s</td>' % _cap_cell(r, link_ids=link_ids),
        '<td class="hm l"><span class="dim small">lifetime</span></td>',
        '<td class="hm">%s</td>' % f'{picks:,}',
        '<td>%s</td>' % _record(r),
        '<td class="hm">%s</td>' % win_html,
        '<td>%s</td>' % _signed(r.get('units'), 2),
        '<td class="hm">%s</td>' % _signed(r.get('roi'), 1, '%'),
        '<td class="hm">%s</td>' % streak_html,
        '<td class="hm muted">%s</td>' % _esc(last),
    )
    return '<tr>%s</tr>' % ''.join(cells)


def _established(cappers):
    rows = [r for r in _public(cappers) if int(r.get('picks') or 0) >= 100 and _num(r.get('units')) is not None]
    rows.sort(key=lambda r: float(r['units']), reverse=True)
    return rows


RANK_FIRST = 30
DOWN_ROW = '<tr class="downrow"><td colspan="4">Below this line: down money</td><td class="hm" colspan="6"></td></tr>'


def _ranked(cappers, limit, link_ids=None):
    rows = _established(cappers)
    # Rows after the first screen ship hidden so the browser does not lay out the whole table before the script
    # paints it in small steps. Every row and link stays in the HTML; a noscript rule in the shells shows them all.
    first = min(RANK_FIRST, limit)
    body = ''.join((DOWN_ROW if i > 1 and float(r['units']) < 0 <= float(rows[i - 2]['units']) else '') + _row(r, i, link_ids=link_ids) for i, r in enumerate(rows[:first], 1))
    body += ''.join(((DOWN_ROW if i > 1 and float(r['units']) < 0 <= float(rows[i - 2]['units']) else '') + _row(r, i, link_ids=link_ids)).replace('<tr', '<tr hidden') for i, r in enumerate(rows[first:limit], first + 1))
    return body or '<tr><td colspan="4" class="empty">No established records with 100 or more graded picks yet.</td><td class="hm" colspan="6"></td></tr>'


def _home_top(cappers, limit=6, link_ids=None):
    """Homepage leaderboard: the same established ranking as the board, by units won."""
    rows = []
    for i, r in enumerate(_established(cappers)[:limit], 1):
        code = _esc(_who(r))
        name = '<a href="handicappers/%s.html">%s</a>' % (r['id'], code) if r.get('profile') and (link_ids is None or r['id'] in link_ids) else code
        win = _num(r.get('win_pct'))
        rows.append('<tr><td><span class="rank r%d">%d</span></td><th scope="row">%s<small>%s graded picks</small></th><td>%s</td>'
                    '<td class="xw">%s</td><td class="xw">%s</td><td class="roi">%s</td></tr>' % (
                        min(i, 4), i, name, f'{int(r.get("picks") or 0):,}', _record(r), 'n/a' if win is None else '%.1f%%' % win,
                        _signed(r.get('units'), 2, 'u'), _signed(r.get('roi'), 1, '%')))
    return ''.join(rows) or '<tr><td colspan="6">No established records with 100 or more graded picks yet.</td></tr>'


def _short_date(iso):
    try:
        d = datetime.strptime(str(iso)[:10], '%Y-%m-%d')
    except ValueError:
        return ''
    return '%d %s' % (d.day, d.strftime('%b %Y'))


# Operator wordmarks for the homepage list, shown only to identify the book under review (files from Wikimedia, 2026-11-11).
# A book without a clean file gets a plain text plate.
_BOOK_TILES = {'draftkings-review': '<img src="logo-draftkings.svg" alt="" width="442" height="224" loading="lazy">',
               'fanduel-review': '<img src="logo-fanduel.svg" alt="" width="751" height="132" loading="lazy">',
               'bet365-review': '<img src="logo-bet365.svg" alt="" width="100" height="51" loading="lazy">',
               'fanatics-review': '<img src="logo-fanatics.svg" alt="" width="617" height="128" loading="lazy">',
               'betmgm-review': 'BETMGM'}


def _home_books(limit=5):
    """Homepage list: sportsbook research pages from content/sportsbooks.json. Status and state facts only, this edition has no score."""
    try:
        with open(os.path.join(HERE, 'content', 'sportsbooks.json'), encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return ''
    rows = []
    for b in (doc.get('books') or [])[:limit]:
        head, _, tail = str(b.get('status') or '').partition('. ')
        live = b.get('kind') == 'review' and head == 'Operating'
        note = tail if live and tail else (b.get('status') or '')
        if b.get('states_complete') and b.get('states'):
            note += ' %d jurisdictions named by the operator.' % len(b['states'])
        rows.append('<li><a href="sportsbooks/%s/"><span class="blogo b-%s" aria-hidden="true">%s</span>'
                    '<span class="bmain"><b>%s</b><small>%s</small></span>'
                    '<span class="bside"><span class="bstat%s">%s</span>'
                    '<span class="go">Review <span aria-hidden="true">&rarr;</span></span></span></a></li>' % (
                        _esc(b['slug']), _esc(b['slug']), _BOOK_TILES.get(b['slug']) or _esc(b.get('mark') or b['name'][:2]), _esc(b['name']), _esc(note),
                        '' if live else ' warn', 'Operating' if live else 'Status check'))
    return ''.join(rows)


def _home_book_date():
    """One line for the sportsbook card note: every sportsbook page in this edition carries the same check date."""
    try:
        with open(os.path.join(HERE, 'content', 'sportsbooks.json'), encoding='utf-8') as f:
            checked = json.load(f).get('checked')
    except (OSError, ValueError):
        checked = None
    return 'Checked %s. ' % _esc(checked) if checked else ''


def _home_coverage(cappers):
    """Use the same snapshot as the leaderboard, even before client scripts run."""
    graded = sum(int(row.get('picks') or 0) for row in cappers)
    accounts = len(_established(cappers))
    if not graded or not accounts:
        return ''
    return (
        '<div class="coverage"><a href="the-board.html"><strong>{:,}</strong> graded picks</a>'
        '<a href="cappers.html"><strong>{:,}</strong> established records</a>'
        '<a href="how-we-grade.html">How we grade <span aria-hidden="true">→</span></a></div>'
    ).format(graded, accounts)


def _home_top3(cappers, limit=3, link_ids=None):
    """First screen ranking card: the same established ranking as the board (100 or more graded picks, by units won).
    The check mark states that one criterion and nothing else."""
    rows = []
    for i, r in enumerate(_established(cappers)[:limit], 1):
        who = _esc(_who(r))
        name = '<a href="handicappers/%s.html">%s</a>' % (r['id'], who) if r.get('profile') and (link_ids is None or r['id'] in link_ids) else who
        roi = _num(r.get('roi'))
        rows.append('<li><span class="medal m%d" aria-label="Rank %d">%d</span>'
                    '<span class="t3n"><span class="t3w">%s<span class="ck" role="img" aria-label="Established record: 100 or more graded picks" '
                    'title="Established record: 100 or more graded picks, each posted before the game"></span></span>'
                    '<small>%s graded picks</small></span>'
                    '<span class="t3r"><b>%s</b><small>Record</small></span>'
                    '<span class="t3roi%s"><b>%s</b><small>ROI</small></span></li>' % (
                        i, i, i, name, f'{int(r.get("picks") or 0):,}', _record(r),
                        '' if roi is None else (' neg' if roi < 0 else ''),
                        'n/a' if roi is None else ('%+.1f%%' % roi)))
    return ''.join(rows) or '<li class="t3none">No established records with 100 or more graded picks yet.</li>'


STALE_CHECK_DAYS = 30


def stale_checks(root=None, today=None, days=STALE_CHECK_DAYS):
    """Check dates the homepage shows (sportsbook edition date, service review dates) that are older than `days`.
    The build prints them so a re-check is scheduled; it never rewrites a date, since only a real re-check may move one.
    Returns [(what, iso_date, age_days)]."""
    root = root or os.path.join(HERE, 'content')
    today = today or datetime.now(PT).date()
    out = []

    def age(iso):
        try:
            return (today - datetime.strptime(str(iso)[:10], '%Y-%m-%d').date()).days
        except ValueError:
            return None
    try:
        with open(os.path.join(root, 'sportsbooks.json'), encoding='utf-8') as f:
            sb = json.load(f)
        a = age(sb.get('checked_iso') or '')
        if a is not None and a > days:
            out.append(('sportsbooks edition', sb.get('checked_iso'), a))
    except (OSError, ValueError):
        pass
    v2 = os.path.join(root, 'reviews_v2')
    for name in sorted(os.listdir(v2)) if os.path.isdir(v2) else []:
        if name.endswith('.json'):
            try:
                with open(os.path.join(v2, name), encoding='utf-8') as f:
                    r = json.load(f)
            except (OSError, ValueError):
                continue
            iso = r.get('updated_iso') or r.get('checked_iso') or ''
            a = age(iso)
            if a is not None and a > days:
                out.append(('review ' + str(r.get('slug') or name[:-5]), iso, a))
    return out


def _home_books3(limit=3):
    """First screen review card: the first sportsbook research pages, status facts only. No score or stars, this edition has none."""
    try:
        with open(os.path.join(HERE, 'content', 'sportsbooks.json'), encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return ''
    rows = []
    for b in [b for b in (doc.get('books') or []) if b.get('kind') == 'review'][:limit]:
        head, _, tail = str(b.get('status') or '').partition('. ')
        live = head == 'Operating'
        note = ('%d jurisdictions named.' % len(b['states'])) if b.get('states_complete') and b.get('states') else (tail if live and tail else (b.get('status') or ''))
        rows.append('<li><a href="sportsbooks/%s/"><span class="blogo b-%s" aria-hidden="true">%s</span>'
                    '<span class="b3m"><span class="b3t"><b>%s</b><span class="bstat%s">%s</span></span>'
                    '<small>%s <span class="go">Full review <span aria-hidden="true">&rarr;</span></span></small></span></a></li>' % (
                        _esc(b['slug']), _esc(b['slug']), _BOOK_TILES.get(b['slug']) or _esc(b.get('mark') or b['name'][:2]), _esc(b['name']),
                        '' if live else ' warn', 'Operating' if live else 'Status check', _esc(note)))
    return ''.join(rows)


_SPORT_ORDER = ('NFL', 'NBA', 'MLB', 'NHL', 'NCAAF', 'NCAAB')
_SI = '<svg width="30" height="30" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>'
_FOOTBALL = _SI % '<path d="M5 27C4 16 10 5 27 5c1 11-5 22-22 22z"/><path d="m11 21 10-10M13 15l4 4M15.5 12.5l4 4M10.5 17.5l4 4"/>'
_HOOPS = _SI % '<circle cx="16" cy="16" r="12"/><path d="M4 16h24M16 4v24M7.5 7.5c4.500 4.500 4.500 12.500 0 17M24.500 7.500c-4.500 4.500-4.500 12.500 0 17"/>'
_SPORT_ICONS = {'NFL': _FOOTBALL, 'NCAAF': _FOOTBALL, 'NBA': _HOOPS, 'NCAAB': _HOOPS,
                'MLB': _SI % '<circle cx="16" cy="16" r="12"/><path d="M9.500 6c3.500 4 3.500 16 0 20M22.500 6c-3.500 4-3.500 16 0 20"/>',
                'NHL': _SI % '<path d="M8 4l12 19h6M24 4 12 23H6"/><ellipse cx="16" cy="27.500" rx="4.500" ry="1.800"/>'}


def _home_sportbar(cappers):
    """Sport links for the first screen: only sport pages this build writes, in a fixed league order."""
    have = _sport_pages(cappers)
    order = [s for s in _SPORT_ORDER if s in have] + [s for s in have if s not in _SPORT_ORDER]
    return ''.join('<a href="sports/%s.html">%s<span>%s</span></a>' % (_sport_slug(s), _SPORT_ICONS.get(s, _HOOPS), _esc(s)) for s in order)


def _home_reviews(limit=3):
    """Homepage editorial entries: the most recently checked service reviews. Each one separates what was read on the
    seller's own page from what the seller claims, using the labels the review page itself carries."""
    root = os.path.join(HERE, 'content')
    try:
        with open(os.path.join(root, 'reviews.json'), encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return ''
    items = {}
    for r in doc.get('reviews') or []:
        items[r['slug']] = {'slug': r['slug'], 'name': r['name'], 'label': r.get('verdict') or 'Not rated', 'dek': r.get('dek') or '',
                            'date': r.get('updated_iso') or r.get('checked_iso') or doc.get('checked_iso') or '', 'depth': 0}
    v2_dir = os.path.join(root, 'reviews_v2')
    for name in sorted(os.listdir(v2_dir)) if os.path.isdir(v2_dir) else []:
        if not name.endswith('.json'):
            continue
        with open(os.path.join(v2_dir, name), encoding='utf-8') as f:
            r = json.load(f)
        price = next((row for row in r.get('pricing') or [] if len(row) >= 2 and row[0] and row[1] and str(row[2] if len(row) > 2 else '').lower() != 'free'), None)
        claim = next((c for c in r.get('claims') or [] if str(c.get('status') or '').startswith(('Seller claim', 'Selected', 'Seller graded', 'Graded by the seller'))), None)
        items[r['slug']] = {'slug': r['slug'], 'name': r['name'], 'label': (r.get('status') or {}).get('label') or 'Not rated', 'dek': r.get('dek') or '',
                            'date': r.get('updated_iso') or r.get('checked_iso') or '', 'depth': len(r.get('customers') or []),
                            'price': price, 'claim': claim}
    # newest check first; on the same day the review holding the most customer evidence leads, a flagged one ahead of that
    order = sorted(items.values(), key=lambda x: x['name'])
    order.sort(key=lambda x: (x['date'], x['label'] == 'Scam', x['depth']), reverse=True)
    rows = []
    for x in order[:limit]:
        kind = ' bad' if x['label'] == 'Scam' else ' yes' if x['label'] == 'Verified' else ' warn'
        href = 'reviews/%s.html' % _esc(x['slug'])
        facts = ''
        if x.get('price'):
            facts += '<div class="yes"><dt>Read on the seller&rsquo;s page</dt><dd>%s: %s</dd></div>' % (_esc(x['price'][0]), _esc(x['price'][1]))
        if x.get('claim'):
            facts += '<div class="no"><dt>Not verified</dt><dd>%s <em>%s</em></dd></div>' % (_esc(x['claim']['claim']), _esc(x['claim']['status']))
        rows.append('<li><article><p class="kick"><span>Service review</span><span class="tag%s">%s</span></p>'
                    '<h3><a href="%s">%s</a></h3><p class="dek">%s</p>%s'
                    '<p class="rfoot"><span>Checked %s</span><a href="%s" aria-label="Read the review of %s">Read the review <span aria-hidden="true">&rarr;</span></a></p></article></li>' % (
                        kind, _esc(x['label']), href, _esc(x['name']), _esc(x['dek']), '<dl class="rfacts">%s</dl>' % facts if facts else '',
                        _esc(_short_date(x['date']) or 'this edition'), href, _esc(x['name'])))
    return ''.join(rows)


def _home_stats(meta, cappers):
    """Homepage statistics tiles, straight from the published index. The live tracker panel replaces them in the browser when it is up."""
    est = _established(cappers)
    up = sum(1 for r in est if float(r['units']) > 0)
    cells = (
        ('Picks graded', f'{int(meta.get("graded_picks") or 0):,}'),
        ('Handicappers with a graded record', f'{int(meta.get("tracked") or 0):,}'),
        ('Accounts monitored', f'{int(meta.get("monitored") or meta.get("profiles") or 0):,}'),
        ('Established records up money', '%d of %d' % (up, len(est)) if est else 'n/a'),
    )
    return ''.join('<div><dt>%s</dt><dd>%s</dd></div>' % (_esc(k), _esc(v)) for k, v in cells)


def _live(meta):
    est = int(meta.get('established') or 0)
    up = int(meta.get('established_up') or 0)
    share = '%d%%' % round(100 * up / est) if est else 'n/a'
    cells = (
        (f'{int(meta.get("tracked") or 0):,}', 'Handicappers with a record'),
        (f'{int(meta.get("graded_picks") or 0):,}', 'Picks graded'),
        (f'{int(meta.get("profiles") or 0):,}', 'Profiles published'),
        (share, 'Of established records are up money'),
    )
    return ''.join('<div class="kv"><b>%s</b><span>%s</span></div>' % (_esc(n), _esc(label)) for n, label in cells)


def _reality(meta, cappers):
    est = int(meta.get('established') or 0)
    up = int(meta.get('established_up') or 0)
    qual = int(meta.get('qualified') or 0)
    prof = int(meta.get('profitable') or 0)
    pct = round(100 * up / est) if est else 0
    bars = _platform_bars(meta, cappers)
    return ('<div class="eyebrow">Established records, 100 or more picks</div><div class="big">%d%%</div>'
            '<p class="muted small">are up money: %s of %s handicappers. Among records with 20 or more picks, %s of %s are up money. '
            'Records show a public name when available, otherwise a Watchdog ID. These are past results, not predictions.</p>%s') % (
                pct, f'{up:,}', f'{est:,}', f'{prof:,}', f'{qual:,}', bars)


def _platform_bars(meta, cappers):
    rows = meta.get('by_platform') if isinstance(meta.get('by_platform'), list) else None
    if not rows:
        roll = {}
        for r in _public(cappers):
            if int(r.get('picks') or 0) < 20 or _num(r.get('units')) is None:
                continue
            name = r.get('source') if isinstance(r.get('source'), str) else ''
            if not name:
                continue
            bucket = roll.setdefault(name, [0, 0])
            bucket[0] += 1
            if float(r['units']) > 0:
                bucket[1] += 1
        rows = [{'name': k, 'n': v[0], 'up': v[1]} for k, v in sorted(roll.items(), key=lambda kv: -kv[1][0])]
    parts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name, n, up = row.get('name'), int(row.get('n') or 0), int(row.get('up') or 0)
        if not isinstance(name, str) or not name or n <= 0:
            continue
        pct = round(100 * up / n)
        parts.append('<div class="srcrow"><span>%s <span class="dim small">%s</span></span>'
                     '<span class="bar" style="width:90px"><i style="width:%d%%"></i></span><b class="num">%d%%</b></div>' % (
                         _esc(name), f'{n:,}', pct, pct))
    if not parts:
        return ''
    return '<div class="eyebrow" style="margin:14px 0 4px">Up money by posting site, 20 or more picks</div>' + ''.join(parts)


def _sport_slug(sport):
    slug = re.sub(r'[^a-z0-9]+', '-', sport.lower()).strip('-')
    return slug or 'sport'


def _sport_depth(cappers):
    depth = {}
    for r in _public(cappers):
        bs = r.get('bs') if isinstance(r.get('bs'), dict) else {}
        for sport, raw in bs.items():
            if isinstance(sport, str) and isinstance(raw, list) and raw and int(raw[0] or 0) >= _SPORT_MIN:
                depth[sport] = depth.get(sport, 0) + 1
    return depth


def _sport_pages(cappers):
    depth = _sport_depth(cappers)
    return [s for s in sorted(depth, key=lambda s: depth[s], reverse=True) if depth[s] >= _SPORT_PAGE_MIN]


def _sport_leaders(cappers, sport):
    top = []
    for r in _public(cappers):
        raw = (r.get('bs') or {}).get(sport)
        if not isinstance(raw, list) or len(raw) < 2 or int(raw[0] or 0) < _SPORT_MIN or _num(raw[1]) is None:
            continue
        top.append((float(raw[1]), r, raw))
    top.sort(key=lambda item: item[0], reverse=True)
    return top


def _sport_nav(cappers):
    return ''.join('<a href="sports/%s.html">%s</a>' % (_sport_slug(sport), _esc(sport)) for sport in _sport_pages(cappers))


def _sports(cappers):
    blocks = []
    for sport in _sport_pages(cappers)[:6]:
        items = []
        for units, r, raw in _sport_leaders(cappers, sport):
            if units <= 0:
                continue
            rec = raw[4] if len(raw) > 4 and isinstance(raw[4], str) and _REC.fullmatch(raw[4]) else ''
            label = '<span class="badge">%s</span><span class="muted">%s</span>' % (_esc(_who(r)), _esc(rec))
            linked = '<a href="handicappers/%s.html">%s</a>' % (r['id'], label) if r.get('profile') else label
            items.append('<li>%s%s</li>' % (linked, _signed(units, 1, 'u')))
            if len(items) == 3:
                break
        if items:
            blocks.append('<div class="sc s-%s"><p class="sptitle"><span>%s</span><a class="muted small" href="sports/%s.html">View all</a></p><ol>%s</ol></div>' % (
                _sport_slug(sport), _esc(sport), _sport_slug(sport), ''.join(items)))
    return ''.join(blocks)


def _fresh(meta):
    when = 'recently'
    raw = meta.get('built_at') or ''
    try:
        dt = datetime.fromisoformat(str(raw).replace('Z', '+00:00')).astimezone(PT)
        when = '%s %d, %d PT' % ('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[dt.month - 1], dt.day, dt.year)
    except (TypeError, ValueError):
        pass
    return '%s handicappers with graded picks. Records show a public name when available, otherwise a Watchdog ID. Updated %s.' % (f'{int(meta.get("tracked") or 0):,}', when)


def _pending(meta):
    live = meta.get('live') if isinstance(meta.get('live'), dict) else {}
    n = _num(live.get('pending_picks')) if live else None
    if n is None:
        return 'Tracked picks waiting on a result are never counted in a record.'
    count = f'{int(n):,}'
    noun = 'tracked pick is' if int(n) == 1 else 'tracked picks are'
    return '%s %s waiting on a result at the last snapshot. A pick waiting on a result is never counted in a record.' % (count, noun)


def _itemlist(cappers, page_url, name, link_ids=None):
    from tools import capper_slugs
    rows = _established(cappers)
    if link_ids is not None:
        rows = [r for r in rows if r['id'] in link_ids] or rows
    items = []
    for i, r in enumerate(rows[:10], 1):
        entry = {'@type': 'ListItem', 'position': i, 'name': '%s, %+.2f units, %d graded picks' % (
            _who_long(r), float(r['units']), int(r.get('picks') or 0))}
        if r.get('profile') and (link_ids is None or r['id'] in link_ids):
            entry['url'] = 'https://handicapperwatchdog.com/' + capper_slugs.path_of(r)
        items.append(entry)
    data = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': name, 'url': page_url, 'itemListElement': items}
    return '<script type="application/ld+json">%s</script>' % json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')


def _fill(page, html, name, inner, required):
    start, end = '<!--seo:%s-->' % name, '<!--/seo:%s-->' % name
    if start not in html or end not in html or html.find(end, html.find(start)) < 0:
        if name in required:
            raise SystemExit('seo marker %s missing in %s' % (name, page))
        return html
    pre, rest = html.split(start, 1)
    _, post = rest.split(end, 1)
    return pre + start + inner + end + post


def _write_retired_rating(site):
    """The old sportsbook-relative rating address was never a page. Send readers
    to the real guide without adding a sitemap URL or a second canonical target."""
    folder = os.path.join(site, 'sportsbooks', 'reviews')
    os.makedirs(folder, exist_ok=True)
    html = '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>How we rate</title>
<meta name="robots" content="noindex">
<link rel="canonical" href="https://handicapperwatchdog.com/reviews/how-we-rate.html">
<meta http-equiv="refresh" content="0; url=/reviews/how-we-rate.html">
</head>
<body>
<p>This address is not a page. The rating guide is <a href="/reviews/how-we-rate.html">how we rate</a>.</p>
</body>
</html>
'''
    with open(os.path.join(folder, 'how-we-rate.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)


# 30 Nov 2026 SEO evaluation (owner OK "all"): Google left these short pages "Crawled - currently not indexed". They stay
# in the menus but leave the index and the sitemap until they are deepened, so the indexed set is only the strongest pages.
THIN_NOINDEX = ('research/weekly-*.html',)
# Reviews that earned the most Google impressions (GSC 8 to 14 Nov). Linked from every page footer so they are not
# buried 2 clicks deep with about 10 internal links each.
SPOTLIGHT_REVIEWS = (('stu-feiner', 'Stu Feiner'), ('juice-reel', 'Juice Reel'), ('wayne-allyn-root-winningedge', 'Wayne Allyn Root'),
                     ('covers-expert-picks', 'Covers experts'), ('sharp-football-analysis', 'Sharp Football Analysis'),
                     ('the-jewish-sharp', 'The Jewish Sharp'), ('vegas-dave', 'Vegas Dave'), ('pickswise', 'Pickswise'),
                     ('marc-lawrence-playbook', 'Marc Lawrence Playbook'), ('brandon-lang', 'Brandon Lang'))
# The operator line is prepared but OFF until the owner approves it (HWD_DISCLOSE_OPERATOR=1). Until then the
# billing note on the pricing page stays the one approved mention, which backend/e2e.mjs enforces.
SHARE_CARDS = os.environ.get('HWD_SHARE_CARDS') == '1'
if SHARE_CARDS:
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
        import share_cards
        import PIL  # noqa: F401
    except Exception as _e:  # no Pillow on this machine: keep the site-wide card
        print('HWD_SHARE_CARDS off:', _e)
        SHARE_CARDS = False
BRAND_NOTE = ('Handicapper Watchdog is operated by TrustMyRecord. It is independent of every pick seller we review and is not affiliated with Cappers Watchdog.'
              if os.environ.get('HWD_DISCLOSE_OPERATOR') == '1' else
              'Handicapper Watchdog is independent and is not affiliated with Cappers Watchdog or with any pick seller we review.')


def _seo_pass(site):
    """Last pass over the built pages: noindex the thin pages, add the review spotlight and brand note to every footer."""
    import glob
    for pattern in THIN_NOINDEX:
        for path in glob.glob(os.path.join(site, pattern.replace('/', os.sep))):
            if _noindex(path):
                continue
            with open(path, encoding='utf-8', newline='') as f:
                html = f.read()
            if '<meta charset="utf-8">' in html:
                html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex,follow">', 1)
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(html)
    # Old weekly reports can name a profile that has since left the board: keep the name, drop the dead link.
    for path in glob.glob(os.path.join(site, 'research', 'weekly-*.html')):
        with open(path, encoding='utf-8', newline='') as f:
            html = f.read()
        fixed = re.sub(r'<a [^>]*href="\.\./handicappers/([0-9a-f]+)\.html"[^>]*>(.*?)</a>',
                       lambda m: m.group(0) if os.path.isfile(os.path.join(site, 'handicappers', m.group(1) + '.html')) else m.group(2), html, flags=re.S)
        if fixed != html:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(fixed)
    have = {s for s, _ in SPOTLIGHT_REVIEWS if os.path.isfile(os.path.join(site, 'reviews', s + '.html'))}
    block = ('<p>Popular reviews: %s</p><p>%s</p>' % (
        ' · '.join('<a href="/reviews/%s.html">%s</a>' % (s, _esc(n)) for s, n in SPOTLIGHT_REVIEWS if s in have), _esc(BRAND_NOTE)))
    # Every review gets steady internal links: each page's footer lists 6 more reviews, picked by a stable hash of
    # (page, review) so the set never shuffles between builds and a new review only moves the pages it ranks on.
    pool = []
    rdir = os.path.join(site, 'reviews')
    for f in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        slug = f[:-5]
        if not f.endswith('.html') or f == 'index.html' or slug in have:
            continue
        with open(os.path.join(rdir, f), encoding='utf-8') as fh:
            m = re.search(r'<h1[^>]*>([^<]+?) review\s*<', fh.read(60000))
        if m:
            pool.append((slug, unescape(m.group(1)).strip()))
    for root, _dirs, files in os.walk(site):
        for name in files:
            if not name.endswith('.html'):
                continue
            path = os.path.join(root, name)
            with open(path, encoding='utf-8', newline='') as f:
                html = f.read()
            if 'class="foot"' not in html or 'Popular reviews:' in html or '<p>21+.' not in html:
                continue
            page = os.path.relpath(path, site).replace(os.sep, '/')
            pick = sorted(((hashlib.md5((page + '|' + s).encode()).hexdigest(), s, n) for s, n in pool if 'reviews/%s.html' % s != page))[:6]
            more = '<p>More reviews: %s</p>' % ' · '.join('<a href="/reviews/%s.html">%s</a>' % (s, _esc(n)) for _h, s, n in pick) if pick else ''
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(html.replace('<p>21+.', block.replace('</p><p>', '</p>' + more + '<p>', 1) + '<p>21+.', 1))


def _noindex(path):
    with open(path, encoding='utf-8') as f:
        head = f.read(8000).lower()
    return 'name="hwd-stub"' in head or 'name="robots"' in head and 'noindex' in head  # a moved address is never listed or decorated


LASTMOD_CACHE = os.path.join(HERE, '.cache', 'lastmod.json')
# Clock times, ISO stamps and ?v= cache busters change on every 30 minute build without the page saying anything new.
_VOLATILE = re.compile(r'<b>As of [A-Z][a-z]+ \d{1,2}, \d{4}:</b>|\d{4}-\d{2}-\d{2}T[\d:.+-]+Z?|\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?(?:\s*[A-Z]{2,4})?|\?v=[\w.-]+')


def _load_lastmods():
    try:
        with open(LASTMOD_CACHE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_lastmods(seen):
    os.makedirs(os.path.dirname(LASTMOD_CACHE), exist_ok=True)
    with open(LASTMOD_CACHE, 'w', encoding='utf-8') as f:
        json.dump(seen, f, separators=(',', ':'))


def _hashed_lastmod(seen, filename, path, today):
    """lastmod for a page with no dateModified of its own: the date its content last really changed (30 Nov 2026)."""
    with open(path, 'rb') as f:
        text = f.read().decode('utf-8', 'replace')
    # The menu and the footer are the same on every page: a new link there does not make a page newer.
    text = re.sub(r'<header class="top.*?</header>|<footer class="foot".*?</footer>', '', text, flags=re.S)
    digest = hashlib.sha1(_VOLATILE.sub('', text).encode('utf-8')).hexdigest()
    old = seen.get(filename)
    if old and old[0] == digest and old[1] <= today:
        return old[1]
    seen[filename] = [digest, today]
    return today


def _write_sitemap(site, lastmod):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    entries = list(_SITEMAP)
    sport_dir = os.path.join(site, 'sports')
    if os.path.isdir(sport_dir):
        for name in sorted(os.listdir(sport_dir)):
            if name.endswith('.html'):
                loc = 'https://handicapperwatchdog.com/sports/' if name == 'index.html' else 'https://handicapperwatchdog.com/sports/' + name
                entries.append(('sports/' + name, loc, 'daily', '0.7'))
    for folder, freq, priority in (('reviews', 'weekly', '0.6'), ('sportsbooks', 'weekly', '0.6'), ('learn', 'weekly', '0.7'), ('research', 'daily', '0.7'),
                                   ('news', 'weekly', '0.7'), ('handicappers', 'daily', '0.5')):
        folder_dir = os.path.join(site, folder)
        if not os.path.isdir(folder_dir):
            continue
        for name in sorted(os.listdir(folder_dir)):
            path = os.path.join(folder_dir, name)
            if name.endswith('.html') and os.path.isfile(path):
                if folder == 'handicappers' and name != 'index.html' and not SEO_PREVIEW:  # HWD_PREVIEW_SEO lists the gated profiles (noindex ones are skipped below)
                    continue  # profile pages are templated records; only the directory goes in the sitemap
                loc = 'https://handicapperwatchdog.com/' + folder + '/' + name
                if folder in ('reviews', 'sportsbooks', 'learn', 'research', 'news', 'handicappers') and name == 'index.html':
                    loc = 'https://handicapperwatchdog.com/%s/' % folder
                entries.append((folder + '/' + name, loc, freq, priority))
            elif (folder == 'sportsbooks' or folder == 'handicappers' and SEO_PREVIEW) and os.path.isfile(os.path.join(path, 'index.html')):
                entries.append((folder + '/' + name + '/index.html',
                                'https://handicapperwatchdog.com/%s/%s/' % (folder, name), freq, priority))
    seen = _load_lastmods()
    for filename, loc, freq, priority in entries:
        path = os.path.join(site, filename.replace('/', os.sep))
        if not os.path.isfile(path) or _noindex(path):
            continue
        with open(path, encoding='utf-8') as f:
            mod = re.search(r'"dateModified":\s*"(\d{4}-\d{2}-\d{2})', f.read())
        # A page that states its own dateModified (reviews, articles) reports that date, not the build date,
        # so lastmod changes only when the content does. Never later than the build date.
        page_mod = mod.group(1) if mod and mod.group(1) <= lastmod else _hashed_lastmod(seen, filename, path, lastmod)
        lines.append('  <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>%s</changefreq><priority>%s</priority></url>' % (loc, page_mod, freq, priority))
    _save_lastmods(seen)
    lines.append('</urlset>')
    with open(os.path.join(site, 'sitemap.xml'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def _name_parts(name):
    return [p for p in re.findall(r'[A-Za-z0-9]+', name) if len(p) > 1 or p.isupper()]


def _base_mark(name):
    compact = re.sub(r'[^A-Za-z0-9]', '', name)
    caps = [c for c in compact if c.isupper()]
    if ' ' not in name and len(caps) >= 2:
        return caps[0] + caps[1]
    parts = _name_parts(name)
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return 'NR'


def _marks(names):
    bases = {name: _base_mark(name) for name in names}
    used = {}
    for mark in bases.values():
        used[mark] = used.get(mark, 0) + 1
    out = {}
    for name, mark in bases.items():
        parts = _name_parts(name)
        if used[mark] > 1 and len(parts) >= 3:
            mark = (parts[0][0] + parts[1][0] + parts[2][0]).upper()
        out[name] = mark
    return out


def _mark(initials):
    return (
        '<svg class="mono" viewBox="0 0 88 88" role="img" aria-label="%s">'
        '<rect width="88" height="88" rx="18" fill="#122033" stroke="#f5c451" stroke-opacity=".7"/>'
        '<text x="44" y="56" text-anchor="middle" fill="#f5c451" font-family="Inter,Arial,sans-serif" '
        'font-size="28" font-weight="800">%s</text></svg>'
    ) % (_esc(initials), _esc(initials))


def _rel(depth, href):
    if href.startswith('http') or href.startswith('#'):
        return href
    return ('../' * depth) + href


_CARET = ('<svg class="car" width="10" height="6" viewBox="0 0 10 6" aria-hidden="true"><path d="m1 1 4 4 4-4" fill="none" '
          'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
# One navigation for every page. (href, label, submenu); a submenu href starting with '#' is an anchor on the homepage.
NAV_ITEMS = (
    ('betting-board.html', 'Betting Board', ()),
    ('pending-picks.html', 'Pending Picks', ()),
    ('cappers.html', 'Rankings', (('handicappers/', 'Handicapper directory'), ('compare.html', 'Compare records'),
                                  ('the-board.html', 'The board'), ('how-we-grade.html', 'How we grade'),
                                  ('about.html#standards', 'Standards'))),
    ('reviews/', 'Reviews', (('reviews/#communities', 'Betting communities'),
                                       ('reviews/compare-paid-pick-services.html', 'Compare pick services'),
                                       ('reviews/how-we-rate.html', 'How we rate'),
                                       ('learn/what-bettors-say-about-handicappers.html', 'What bettors say'))),
    ('sportsbooks/', 'Sportsbooks', (('sportsbooks/comparison/', 'Compare sportsbooks'), ('sportsbooks/how-we-score/', 'How we score'))),
    ('learn/', 'Guides', (('luck-calculator.html', 'Lucky or good calculator'), ('research/tools.html', 'Research tools'), ('#calculator', 'Subscription calculator'),
                          ('learn/break-even-win-rate.html', 'Break even win rate'), ('learn/sample-size.html', 'Sample size'),
                          ('learn/scam-handicapper-red-flags.html', 'Scam red flags'))),
    ('research/', 'Research', ()),
    ('pricing.html', 'Pricing', ()),
)


def _nav(depth, current):
    home = '../' * depth if depth else './'
    out = []
    for href, label, sub in NAV_ITEMS:
        on = ' class="on" aria-current="page"' if href == current else ''
        if not sub:
            out.append('<a href="%s"%s>%s</a>' % (_rel(depth, href), on, label))
            continue
        out.append('<div class="dd"><a href="%s"%s>%s%s</a><div class="ddm">%s</div></div>' % (
            _rel(depth, href), on, label, _CARET,
            ''.join('<a href="%s">%s</a>' % ((home + h) if h.startswith('#') else _rel(depth, h), t) for h, t in sub)))
    out.append('<a class="mobonly" href="%saccount.html">Sign in</a>' % ('../' * depth))
    return '<nav class="navlinks" id="sitenav" aria-label="Main">%s</nav>' % ''.join(out)


_RESEARCH_DESC = {
    'Favorites and underdogs': 'Pooled graded picks from tracked handicapper accounts, split by price band: how favorites and underdogs performed, with the method, the data file and the limits.',
    'October leaders in November': 'Did the best handicapper records of October 2026 keep winning in November? A dated test on graded public picks, with the data file and the limits of the sample.',
    'Sample size and profitable records': 'How the share of profitable handicapper accounts changes as the number of graded picks grows, from short runs to long records. Method and data included.',
    'State of handicapper records': 'A December 2026 snapshot of every handicapper record Watchdog grades: how many accounts are ahead, how results spread and what the numbers cannot show.',
}


_OLD_FONT_LINK = re.compile(r'<link href="https://fonts\.googleapis\.com/css2\?family=[^"]*" rel="stylesheet"(?: media="print" onload="this\.media=.all.")?>')
_NEW_FONT_LINK = ('<link href="https://fonts.googleapis.com/css2?family=Barlow:ital,wght@0,700;0,800;1,800&family=Manrope:wght@400;500;600;700;800'
                  '&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet" media="print" onload="this.media=\'all\'">')
_ANALYTICS_TAGS = ('<script async src="https://www.googletagmanager.com/gtag/js?id=G-SC607ZYK1F"></script>\n'
                   "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());if(!navigator.webdriver&&/^(www\.)?handicapperwatchdog\.com$/.test(location.hostname))gtag('config','G-SC607ZYK1F',{transport_type:'beacon'});</script>\n"
                   '<script src="%strack.js" defer></script>\n')


def _chrome_refresh(html, depth=1, current='research/'):
    """Research pages shipped as files or carried from earlier builds keep their own title, canonical, robots and body.
    Only the shared header, footer, font link and analytics tags are brought up to the current site chrome."""
    prefix = '../' * depth
    head = _header(depth, current)
    html = re.sub(r'(?:<script defer src="[^"]*site-search\.js"></script>)?\s*<header class="top">.*?</header>',
                  lambda m: head, html, count=1, flags=re.S)
    foot = _footer(depth)
    if '<footer class="foot">' in html:
        html = re.sub(r'<footer class="foot">.*?</footer>', lambda m: foot, html, count=1, flags=re.S)
    elif '</body>' in html:
        html = html.replace('</body>', foot + '\n</body>', 1)
    html = _OLD_FONT_LINK.sub(lambda m: _NEW_FONT_LINK, html, count=1)
    if 'googletagmanager.com/gtag/js' not in html and '</head>' in html:
        html = html.replace('</head>', (_ANALYTICS_TAGS % prefix) + '</head>', 1)
    elif 'track.js' not in html and '</head>' in html:
        html = html.replace('</head>', '<script src="%strack.js" defer></script>\n</head>' % prefix, 1)
    return html


def _research_navigation(html):
    if '<body><main' not in html:
        return html
    if '<meta name="description"' not in html:
        m = re.search(r'<title>(.*?) \| Handicapper Watchdog</title>', html)
        c = re.search(r'<link rel="canonical" href="([^"]*)"', html)
        desc = _RESEARCH_DESC.get(unescape(m.group(1))) if m else None
        if desc and c:
            title = _esc(unescape(m.group(1)))
            html = html.replace('<link rel="canonical"', (
                '<meta name="description" content="%s"><meta property="og:type" content="article">'
                '<meta property="og:site_name" content="Handicapper Watchdog"><meta property="og:title" content="%s">'
                '<meta property="og:description" content="%s"><meta property="og:url" content="%s">'
                '<meta property="og:image" content="https://handicapperwatchdog.com/og-card.png">'
                '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
                '<meta name="twitter:card" content="summary_large_image"><link rel="icon" href="../favicon.svg" type="image/svg+xml">'
                '<link rel="canonical"') % (_esc(desc), title, _esc(desc), c.group(1)), 1)
    if 'fonts.googleapis.com' not in html:
        html = html.replace('<link rel="stylesheet" href="../style.css">', '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Barlow:ital,wght@0,700;0,800;1,800&family=Manrope:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet" media="print" onload="this.media=\'all\'"><link rel="stylesheet" href="../style.css">', 1)
    return html.replace('<style>.wrap{', '<style>main.wrap table{display:block;overflow-x:auto}main.wrap td:first-child,main.wrap td:last-child,main.wrap th:last-child{white-space:normal;overflow-wrap:normal}main.wrap td:last-child,main.wrap th:last-child{text-align:left;font-family:inherit;padding-left:16px}main.wrap td:first-child{min-width:150px}main.wrap{overflow-wrap:anywhere;', 1).replace(
        '<body><main', '<body>' + _header(1, 'research/') + '<main', 1)


_SEARCH_ICON = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
                'stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>')


def _header_bar(depth, current, homepage=False):
    """The one site header. The homepage opens its own hero search, every other page gets the search form."""
    home = '../' * depth if depth else './'
    prefix = '../' * depth
    if homepage:
        search = '<a class="wd-open" id="closeVerify" href="#vq" aria-label="Search Watchdog">%s<span>Search</span></a>' % _SEARCH_ICON
    else:
        search = ('<form class="navsearch" action="%scappers.html" role="search">%s'
                  '<input name="q" placeholder="Search name or sport" aria-label="Search handicappers"></form>') % (prefix, _SEARCH_ICON)
    return (
        '<header class="top"><div class="wrap">'
        '<a class="brand" href="%s"><img src="%sshield.webp" alt="" width="38" height="44">'
        '<span class="wm"><span>Handicapper</span><b>Watchdog</b></span></a>'
        '<input id="navtoggle" class="navtoggle" type="checkbox" aria-label="Main menu">'
        '<label class="navbtn" for="navtoggle">Menu</label>'
        '%s%s'
        '<a class="btn sm ghost signin" href="%saccount.html">Sign in</a>'
        '<a class="btn sm pro" href="%spricing.html">Watchdog Pro</a>'
        '</div></header>') % (home, prefix, _nav(depth, current), search, prefix, prefix)


def _header(depth, current):
    return '<script defer src="%ssite-search.js"></script>%s' % ('../' * depth, _header_bar(depth, current))


FOOTER_SPORTS = []  # (slug, label) of sports/<slug>.html written this build; each had 1 internal link (GSC 2026-11-09)


def _footer(depth):
    prefix = '../' * depth
    links = (
        ('cappers.html', 'Rankings'),
        ('reviews/', 'Reviews'),
        ('sportsbooks/', 'Sportsbooks'),
        ('news/', 'News and alerts'),
        ('sportsbooks/justbet.html', 'JustBet'),
        ('learn/', 'Betting guides'),
        ('learn/what-bettors-say-about-handicappers.html', 'What bettors say'),
        ('handicappers/', 'Handicapper directory'),
        ('research/', 'Research'),
        ('media.html', 'Media and citations'),
        ('luck-calculator.html', 'Lucky or good calculator'),
        ('the-board.html', 'The board'),
        ('how-we-grade.html', 'How we grade'),
        ('betting-board.html', 'Betting board'),
        ('pending-picks.html', 'Pending picks'),
        ('pricing.html', 'Watchdog Pro'),
        ('partners/', 'Creator Partners (35%)'),
        ('about.html', 'About'),
        ('privacy.html', 'Privacy'),
        ('terms.html', 'Terms'),
        ('contact.html', 'Contact'),
    )
    return (
        '<footer class="foot"><div class="wrap"><div>'
        '<p><b>Handicapper Watchdog</b> grades picks captured from public posts on X, Covers, Reddit, TheRX, '
        'Sportsbook Review and Predictem. Records are past results, not predictions or guarantees. '
        'Held, duplicate and unreviewed picks are not counted.</p>'
        '%s'
        '<p>21+. Gambling problem? Call 1 800 GAMBLER.</p></div><div>%s</div></div></footer>'
    ) % (('<p>Records by sport: <a href="%ssports/">All sports</a> · %s</p>' % (prefix, ' · '.join('<a href="%ssports/%s.html">%s</a>' % (prefix, s, _esc(n)) for s, n in FOOTER_SPORTS))) if FOOTER_SPORTS else '',
         ''.join('<p><a href="%s%s">%s</a></p>' % (prefix, href, label) for href, label in links))


def _document(depth, current, title, description, canonical, body, robots=''):
    prefix = '../' * depth
    crumb = ''
    robots_meta = ('<meta name="robots" content="%s">\n' % _esc(robots)) if robots else ''
    return ('''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<meta name="description" content="%s">
<link rel="canonical" href="%s">
''' + robots_meta + '''
<meta property="og:title" content="%s">
<meta property="og:description" content="%s">
<meta property="og:type" content="website">
<meta property="og:url" content="%s">
<meta property="og:site_name" content="Handicapper Watchdog">
<meta property="og:image" content="https://handicapperwatchdog.com/og-card.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Handicapper Watchdog: who is actually winning? Independently graded records of public handicappers.">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="https://handicapperwatchdog.com/og-card.png">
<meta name="theme-color" content="#070d17">
<link rel="icon" href="%sfavicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:ital,wght@0,700;0,800;1,800&family=Manrope:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet" media="print" onload="this.media='all'">
<link rel="stylesheet" href="%sstyle.css">
<script async src="https://www.googletagmanager.com/gtag/js?id=G-SC607ZYK1F"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());if(!navigator.webdriver&&/^(www\.)?handicapperwatchdog\.com$/.test(location.hostname))gtag('config','G-SC607ZYK1F',{transport_type:'beacon'});</script>
<script src="%strack.js" defer></script>
</head>
<body>
%s
<main class="wrap">
%s
</main>
%s
</body>
</html>
''') % (_esc(title), _esc(description), canonical, _esc(title), _esc(description), canonical,
       prefix, prefix, prefix, _header(depth, current), body, _footer(depth))


def _median_roi(cappers, minimum):
    vals = sorted(float(r['roi']) for r in _public(cappers)
                  if int(r.get('picks') or 0) >= minimum and _num(r.get('roi')) is not None)
    if not vals:
        return None
    return vals[len(vals) // 2]


def _write_404(site):
    """Branded not found page. GitHub Pages serves /404.html for any missing path, so every link is root relative (20 Nov 2026)."""
    body = ('<div class="pagehead"><div><div class="eyebrow">Not found</div><h1>That page is not here</h1>'
            '<p class="muted">The link may be old, or the page may have moved. These are the main parts of the site.</p></div></div>'
            '<section class="panel"><div class="pb prose"><ul>'
            '<li><a href="/cappers.html">Handicapper rankings</a>: graded records, ranked by units</li>'
            '<li><a href="/handicappers/">Handicapper directory</a>: every account with 20 or more graded picks</li>'
            '<li><a href="/reviews/">Handicapper reviews</a>: named pick services, with sources</li>'
            '<li><a href="/learn/">Betting guides</a> and <a href="/research/">research</a></li>'
            '<li><a href="/sportsbooks/">Sportsbook research</a></li></ul>'
            '<p><a class="btn" href="/">Go to the home page</a></p></div></section>')
    html = _document(0, '404.html', 'Page Not Found | Handicapper Watchdog', 'This page could not be found on Handicapper Watchdog.',
                     'https://handicapperwatchdog.com/404.html', body, 'noindex')
    # every address is written from the root: a crawler that ignores <base> used to turn relative links on a missing nested path into
    # more missing nested paths (7 Dec 2026)
    html = re.sub(r'\b(href|src|action)="(?![a-zA-Z][a-zA-Z0-9+.-]*:|/|#)(?:\./)?([^"]*)"', r'\1="/\2"', html)
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<script>window.HWD_404=1</script>', 1)
    with open(os.path.join(site, '404.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)


def _pricing_faq(pending):
    """The questions on the pricing page. The visible text and the FAQPage schema both come from this one list."""
    faq = [
        ('What does Watchdog Pro include?',
         'The complete graded pick log behind every established record, the exact picks behind any stat row, filters by sport, '
         'bet type, price and date, side by side comparison of up to four records, a watchlist with a daily dashboard, and '
         'eligible pending picks from tracked accounts.'),
        ('Which pending picks do members see?',
         'Scheduled picks from tracked accounts are available in Pro when eligible picks are published. ' + pending),
        ('What can I see for free?',
         'Rank, record, units, ROI, win rate and the 10 most recent graded picks on every profile, plus the units chart and '
         'streaks. Pending picks, the sport, bet type, price and season splits, comparisons and the complete logs are in Pro.'),
        ('How much does it cost?', 'Watchdog Pro is $49.99 a month or $499 once for lifetime access. Prices are in US dollars.'),
        ('Can I cancel?', 'Yes. Turn off monthly renewal from your account page at any time.'),
        ('Does Watchdog Pro tell me what to bet?',
         'No. Records are past results, not predictions or a guarantee. A handicapper cannot pay for a higher rank.'),
    ]
    if os.environ.get('HWD_OPEN_PICKS') != '0':
        faq.insert(2, ('Are Covers contest picks included?',
                       'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'))
    return faq


def _ld(data):
    return '<script type="application/ld+json">%s</script>' % json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')


def _crumb_ld(name, url):
    return {'@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
        {'@type': 'ListItem', 'position': 2, 'name': name, 'item': url}]}


def _pricing_schema(faq):
    url = 'https://handicapperwatchdog.com/pricing.html'
    lifetime = os.environ.get('HWD_LIFETIME') != '0'
    def offer(name, price):
        return {'@type': 'Offer', 'name': name, 'price': price, 'priceCurrency': 'USD', 'url': url,
                'availability': 'https://schema.org/InStock', 'seller': publisher.ref()}
    monthly = offer('Watchdog Pro monthly', '49.99')
    monthly['priceSpecification'] = {'@type': 'UnitPriceSpecification', 'price': '49.99', 'priceCurrency': 'USD',
                                     'billingDuration': 'P1M', 'unitText': 'MONTH'}
    second = offer('Watchdog Pro lifetime access' if lifetime else 'Watchdog Pro yearly', '499.00')
    if not lifetime:
        second['priceSpecification'] = {'@type': 'UnitPriceSpecification', 'price': '499.00', 'priceCurrency': 'USD',
                                        'billingDuration': 'P1Y', 'unitText': 'YEAR'}
    return _ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': 'Watchdog Pro Pricing', 'publisher': publisher.ref()},
        _crumb_ld('Pricing', url),
        {'@type': 'Product', '@id': url + '#product', 'name': 'Watchdog Pro', 'url': url,
         'description': 'Complete graded pick logs, eligible pending picks from tracked accounts, filters, comparisons and a watchlist.',
         'image': 'https://handicapperwatchdog.com/og-card.png',
         'brand': {'@type': 'Brand', 'name': 'Handicapper Watchdog'}, 'offers': [monthly, second]},
        {'@type': 'FAQPage', '@id': url + '#faq', 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}]})


def _write_board(site):
    """The betting board page. Its public numbers come from data/board-preview.json, which main() writes with the sealed picks."""
    from tools import board_preview
    path = os.path.join(site, 'data', 'board-preview.json')
    if not os.path.exists(path):
        board_preview.write_data(HERE, site, [], None)
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    url = board_preview.URL
    board_preview.page(HERE, site, data, _document, PT, _ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'CollectionPage', '@id': url + '#webpage', 'url': url, 'name': board_preview.TITLE, 'publisher': publisher.ref()},
        _crumb_ld('Betting board', url)]}))


def _write_pending(site, meta):
    """The public Pending Picks page (25 Dec 2026). Counts only. The picks themselves are for members, so the locked rows are
    empty bars with no pick, price, game or account behind them."""
    live = meta.get('live') if isinstance(meta.get('live'), dict) else {}
    pro = meta.get('pro') if isinstance(meta.get('pro'), dict) else {}
    waiting = _num(live.get('pending_picks')) if live else None
    ready = int(pro.get('pending_count') or 0) if pro.get('pending_feed') else 0
    tiles = []
    if waiting is not None:
        tiles.append((f'{int(waiting):,}', 'Tracked picks waiting on a result'))
    if ready:
        tiles.append((f'{ready:,}', 'Listed for members before the start'))
    tiles.append((f"{int(meta.get('graded_picks') or 0):,}", 'Picks already graded'))
    built = _ts(meta.get('built_at')) if meta.get('built_at') else None
    when = ''
    if built and built.tzinfo:
        t = built.astimezone(PT)
        when = 'Counts from the update on %s %d, %d at %d:%02d %s PT.' % (
            t.strftime('%B'), t.day, t.year, t.hour % 12 or 12, t.minute, 'AM' if t.hour < 12 else 'PM')
    status = ('%s upcoming %s from tracked accounts %s listed for members at the last update. See who took each side before game time and investigate their complete graded betting history.' % (
        f'{ready:,}', 'pick' if ready == 1 else 'picks', 'was' if ready == 1 else 'were') if ready
        else 'No upcoming picks are available right now. Explore a finished game and see exactly how we track and grade public picks.')
    lock_row = ('<div class="lockrow"><i></i><i></i><i></i></div>')
    rows = lock_row * max(3, min(5, ready))
    url = 'https://handicapperwatchdog.com/pending-picks.html'
    pending_faq = (
        ('When does a pending pick enter a handicapper record?',
         'Never while the game is still open. A pick is timestamped before the scheduled start, held in pending status until the final score is verified, and then graded as a win, loss or push.'),
        ('Where do tracked pending picks come from?',
         'Watchdog monitors public posts on X, Covers, Reddit, TheRX, Sportsbook Review and Predictem. Only straight bets posted publicly before game start qualify; private paid plays are not monitored.'),
        ('Why are the live pending selections locked to Watchdog Pro?',
         'Graded records, rankings, 7 and 30 day form and the 10 latest settled picks stay free on every profile. Watchdog Pro funds the live pre-game capture pipeline and opens active pending picks, full graded logs and breakdown splits.'),
        ('Can a handicapper delete a losing pick after posting it?',
         'No. Once a public post is captured before kickoff or tip-off, its timestamp, market and price are locked in the tracker. Deleting the original social post later does not erase the graded result.'),
    )
    faq_html = ''.join('<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(a)) for q, a in pending_faq)
    body = """<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Pending picks</span></nav>
<div class="pagehead buyhead"><div><div class="eyebrow">Pending picks</div><h1>Picks waiting on a result</h1>
<p class="muted">Picks posted in public by accounts we grade, on games that are not settled yet. The counts are free. The picks are in Watchdog Pro.</p></div></div>
<div class="kvgrid pendkv">%s</div>
<section class="panel pb" id="rankedPending" hidden></section>
<section class="panel lockpanel" aria-labelledby="lockedHeading"><div class="ph"><h2 id="lockedHeading" style="font-size:15px">Upcoming picks from tracked accounts</h2><span class="lock">Watchdog Pro</span></div>
<div class="pb"><p>%s</p><div class="lockrows" aria-hidden="true">%s</div>
<p class="lockcta"><a class="btn pro" id="pendingCta" data-offer="pending_main" href="pricing.html">Unlock Picks &amp; Records</a> <a class="btn ghost" href="betting-board.html#example">Explore a Finished Game Free</a> <span class="muted small">$49.99/month or $499 once for lifetime. Already a member? <a href="account.html">Sign in</a></span></p>
<p class="muted small">Safe aggregate counts only — upcoming selections are never sent to logged-out browsers. %s</p></div></section>
<section class="panel" style="margin-bottom:18px"><div class="pb prose"><h2>How pre-game pending tracking works</h2>
<p>A pick counts only when it was posted in public before the game started. It stays out of the record until the final score is in, then it is graded as a win, a loss or a push at the posted price (or a matched reference price when the post carried none). Losses stay on the record.</p>
<p>Coverage spans NFL, NBA, MLB, NHL, college football, college basketball and other major leagues across six public platforms: X, Covers, Reddit, TheRX, Sportsbook Review and Predictem. Counts update automatically through the day as new posts are captured and completed games are settled.</p>
<p><a href="cappers.html">See the graded rankings</a> · <a href="sports/">Records by sport</a> · <a href="how-we-grade.html">How a record is graded</a> · <a href="pricing.html">What Pro includes</a></p></div></section>
<section class="panel edcard" style="margin-bottom:28px"><h2>Questions about pending picks</h2><div class="faqs">%s</div></section>
<script src="pro.js"></script>
<script src="ranked-pending.js"></script>
<script>window.HWD&&HWD.ready.then(function(s){if(!s.pro||!s.signed_in)return;var a=document.getElementById('pendingCta');a.href='betting-board.html';a.textContent='Open the betting board';if(document.querySelector('script[src="ranked-pending.js"]'))document.querySelector('.lockpanel').hidden=true;});</script>""" % (
        ''.join('<div class="kv"><b>%s</b><span>%s</span></div>' % t for t in tiles), _esc(status), rows, _esc(when), faq_html)
    html = _document(0, 'pending-picks.html', 'Pending Picks From Tracked Handicappers | Watchdog',
                     'How many tracked handicapper picks are waiting on a result right now. Counts are free, and the picks open in Watchdog Pro.',
                     url, body)
    html = html.replace('</head>', _ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': 'Pending Picks From Tracked Handicappers', 'publisher': publisher.ref()},
        _crumb_ld('Pending picks', url),
        {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in pending_faq]}]}) + '\n</head>', 1)
    with open(os.path.join(site, 'pending-picks.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)


def _write_guides(site, meta, cappers):
    est = int(meta.get('established') or 0)
    up = int(meta.get('established_up') or 0)
    qual = int(meta.get('qualified') or 0)
    prof = int(meta.get('profitable') or 0)
    tracked = int(meta.get('tracked') or 0)
    graded = int(meta.get('graded_picks') or 0)
    est_pct = round(100 * up / est) if est else 0
    qual_pct = round(100 * prof / qual) if qual else 0
    med_est = _median_roi(cappers, 100)
    med_txt = 'n/a' if med_est is None else '%+.1f%%' % med_est
    pending = _esc(_pending(meta))
    grade = _document(0, 'how-we-grade.html',
                      'How Handicapper Watchdog Grades a Record',
                      'How public handicapper picks are captured, graded on the final score, and ranked. Records show a public name when available, otherwise a Watchdog ID.',
                      'https://handicapperwatchdog.com/how-we-grade.html',
                      '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">How we grade</span></nav>
<div class="pagehead"><div><div class="eyebrow">Methodology</div><h1>Anyone can show you their winners. We show you their losses too.</h1>
<p class="muted">Every number on this site comes from a public pick posted before the game started. Handicappers do not submit their own winning percentages — we grade qualifying picks ourselves and keep every loss on the record.</p></div></div>
<div class="how">
<div class="panel pb"><span class="n">01</span><b>We Monitor</b><p>We monitor public handicappers across X, Covers, Reddit, TheRX, Sportsbook Review and Predictem. A pick posted after the game starts is not counted.</p></div>
<div class="panel pb"><span class="n">02</span><b>We Record &amp; Grade</b><p>Qualifying straight bets are recorded with their posting time, line and price where available, then settled against the final score. ROI equals net units divided by actual priced units risked (1 unit per priced Watchdog pick, or verified stake sizes where present), using the posted price or a matched TMR Reference Odds price when available. Priced pushes return 0.00u on their risked stake; unpriced pushes and picks with no price stay in W-L-P and sample size without entering units or ROI. Rows with fewer than 5 priced picks or under 50%% price coverage display n/a for ROI. Held, duplicate and unreviewed posts are left out.</p></div>
<div class="panel pb"><span class="n">03</span><b>You Investigate</b><p>Under 20 picks is a small sample. From 20 to 99 is developing. 100 or more is established. Explore complete records, sample sizes, price coverage, and individual wagers behind supported statistics.</p></div>
</div>
<section class="panel" style="margin-bottom:18px"><div class="pb">
<h2>What the free board shows</h2>
<p>Rank, record, units, ROI, win rate and sample size are public. Profiles show verified public names and links where available. A Watchdog ID identifies an account when a public name is unavailable.</p>
<p>A handicapper cannot pay for a higher rank, a feature, or a verified label. Rank is the graded record. Watchdog Pro adds the full graded pick log and deeper research. It is not a badge that a record is legitimate.</p>
<p>People looking for a verified handicapper record are looking for a timestamp and a sample, not a badge. On this site a pick counts only when it was posted in public before the start, and the free board opens at 100 graded picks. A directory can still print the word verified and show the pick after the start. The <a href="reviews/cappertek.html">CapperTek review</a> is that case. CapperTek says the public reveal is 30 minutes after the event starts.</p>
<p>Pending picks are not mixed into a record. %s</p>
<p class="muted small">%s handicappers have a graded record. %s picks have been graded. Of the established records, %s of %s are up money.</p>
<p><a href="cappers.html">Established rankings</a> · <a href="the-board.html">The board</a> · <a href="pricing.html">Watchdog Pro</a> · <a href="reviews/">Handicapper reviews</a> · <a href="sportsbooks/">Sportsbook research</a></p>
</div></section>
<section class="panel" style="margin-bottom:18px" id="integrity"><div class="pb">
<h2>Integrity log: what we hold out and why</h2>
<p>A record is only as good as the reading of each post. When a check finds picks whose stored bet does not match the post, they are held out of every public record until reviewed. The post, the price and the grade are kept exactly as they were, and nothing is regraded without review.</p>
<ul>
<li><b>November 3, 2026.</b> Every price of plus 150 or longer was compared with the market price when it was posted and with the original post. 278 picks were held, mostly player props, futures and combined bets that had been read as a team moneyline (a post like &ldquo;Darnell Washington +300&rdquo; is a player bet, not the Washington Huskies). The same check recomputed the long shot grades from final scores: every one that could be recomputed was correct under the grading rules. The problem was reading the post, not grading it.</li>
<li><b>November 28 and 29, 2026.</b> A moneyline and a spread on the same team in the same game now count as one pick, the earliest one posted, and the same side posted again at a new line counts once. Sportsbook odds boards, bet percentage reports, other people&rsquo;s picks being reposted, parlay legs and results recaps that had been read as new picks were held out. College basketball cards tagged #NCAAB or #CBB that had been read as football were moved to the right sport.</li>
<li><b>December 31, 2026.</b> ROI across Handicapper Watchdog and TrustMyRecord now uses one shared priced-risk definition: net units divided by actual priced units risked (posted price or matched TMR Reference Odds; variable verified stakes where present, otherwise 1 unit per priced pick). Priced pushes return 0.00u on their risked stake; unpriced picks and unpriced pushes stay in the win-loss-push record and sample size without diluting ROI. Rows with fewer than 5 priced picks or under 50%% price coverage display n/a for ROI.</li>
</ul>
<p><a href="research/odds-and-profit.html">How the price decides profit</a></p>
</div></section>''' % (pending, f'{tracked:,}', f'{graded:,}', f'{up:,}', f'{est:,}'))
    board = _document(0, 'the-board.html',
                      'How Many Handicappers Are Actually Up | Handicapper Watchdog',
                      'The share of tracked handicappers who are up money, split by sample size. Records show a public name when available, otherwise a Watchdog ID.',
                      'https://handicapperwatchdog.com/the-board.html',
                      '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">The board</span></nav>
<div class="pagehead"><div><div class="eyebrow">The board</div><h1>How many handicappers are actually up</h1>
<p class="muted">%s</p></div></div>
<div class="kvgrid" style="margin-bottom:18px">
<div class="kv"><b>%s</b><span>Handicappers with a graded record</span></div>
<div class="kv"><b>%s</b><span>Picks graded</span></div>
<div class="kv"><b>%d%%</b><span>Of established records are up money (%s of %s)</span></div>
<div class="kv"><b>%d%%</b><span>Of records with 20 or more picks are up money (%s of %s)</span></div>
</div>
<section class="panel" style="margin-bottom:18px"><div class="pb">
<p>Established means 100 or more graded picks. The median ROI on those records is %s. A record with 20 picks can still be a hot streak, which is why the free rankings open on the established list.</p>
<p>These are past results, not predictions. Records show a public name when available, otherwise a Watchdog ID. <a href="how-we-grade.html">How a record is graded</a>. Named services are reviewed apart from this board: <a href="reviews/">handicapper reviews</a>.</p>
<p><a class="btn" href="cappers.html">See the established rankings</a></p>
</div></section>
%s
<section class="proband"><div><span class="lock">Watchdog Pro</span><h2>Act on the records that are up</h2>
<p class="muted" style="margin:0">$49.99 a month, or $499 once for lifetime access. <a href="pricing.html">See Watchdog Pro</a></p></div>
<div class="feats"><div class="feat"><b>Complete pick logs</b><span>The full graded log behind a record: game, pick, odds, result, units and post time.</span></div>
<div class="feat"><b>Tracked pending picks</b><span>Eligible picks from the accounts ranked here, shown to members before the scheduled start. Availability varies by sport and time. <a href="pending-picks.html">See what is pending</a></span></div></div>
</section>''' % (pending, f'{tracked:,}', f'{graded:,}', est_pct, f'{up:,}', f'{est:,}',
                 qual_pct, f'{prof:,}', f'{qual:,}', med_txt, _board_analysis(cappers)))
    pro_meta = meta.get('pro') if isinstance(meta.get('pro'), dict) else {}
    graded_txt = '%s+ graded picks' % f'{graded // 1000 * 1000:,}' if graded >= 1000 else 'every graded pick'
    pending_txt = 'live tracked pending picks' if int(pro_meta.get('pending_count') or 0) else 'tracked pending picks when available'
    faq = _pricing_faq(pending)
    price = _document(0, 'pricing.html',
                      'Watchdog Pro Pricing | Handicapper Watchdog',
                      'Watchdog Pro is $49.99 a month or $499 once for lifetime access: complete graded pick logs, eligible pending picks from tracked accounts, filters, comparisons and a daily watchlist.',
                      'https://handicapperwatchdog.com/pricing.html',
                      '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Pricing</span></nav>
<div class="pagehead buyhead"><div><div class="eyebrow">Watchdog Pro &middot; Thousands of tracked handicappers. One subscription.</div><h1 id="proTitle">See Today&rsquo;s Picks. Check the Record Behind Every Name.</h1>
<p class="muted"><b>$49.99 monthly or $499 once for lifetime access.</b> See upcoming picks across X, Reddit, Covers and betting forums before game time, then inspect %s — independently graded, wins and losses included.</p>
<p class="bb-herocta"><a class="btn ghost" href="#boardPreview">Try a finished game free first &darr;</a> <a class="btn ghost" href="cappers.html">Browse free graded standings</a></p></div></div>
<section class="panel" style="margin:0 0 18px" aria-label="How Watchdog Pro works"><div class="pb">
<div class="eyebrow">How it works in 3 steps</div>
<div class="how" style="margin-top:10px">
<div class="panel pb"><span class="n">STEP 1</span><b>Choose a matchup and see who took each side</b>
<div style="margin:8px 0;padding:9px 11px;border-radius:8px;background:#071728;border:1px solid #173a5c;font-size:12px"><div style="display:flex;justify-content:space-between;color:#e6f3ff;font-weight:700"><span>Chicago Bears <b style="color:#4fd4ff">89</b></span><span>Detroit Lions <b style="color:#ffd758">60</b></span></div><div style="height:5px;border-radius:99px;background:#ffd758;overflow:hidden;margin:5px 0"><div style="width:59.7%%;height:100%%;background:#4fd4ff"></div></div><div style="color:#96b8d8;font-size:11px">Over 21 &middot; Under 15 &middot; 171 handicappers before kickoff</div></div>
<p>See every tracked handicapper on tonight&rsquo;s game before tip-off, grouped by side and total, across X, Reddit, Covers, TheRX, Sportsbook Review and Predictem.</p></div>
<div class="panel pb"><span class="n">STEP 2</span><b>Open a handicapper&rsquo;s complete tracked history</b>
<div style="margin:8px 0;padding:9px 11px;border-radius:8px;background:#071728;border:1px solid #173a5c;font-size:12px"><div style="display:flex;justify-content:space-between;color:#e6f3ff;font-weight:700"><span>@SnowsPicks &middot; X</span><span style="color:#28ff89">+54.64u (+9.2%% ROI)</span></div><div style="color:#96b8d8;font-size:11px;margin-top:4px">478-203-1 &middot; 593 of 682 priced (87%%) &middot; Losses stay in</div></div>
<p>Check their full independently graded record, net units, ROI, price coverage, streaks and drawdown — losses included.</p></div>
<div class="panel pb"><span class="n">STEP 3</span><b>Investigate the individual wagers behind their performance</b>
<div style="margin:8px 0;padding:9px 11px;border-radius:8px;background:#071728;border:1px solid #173a5c;font-size:12px"><div style="display:flex;justify-content:space-between;font-weight:700"><span style="color:#e6f3ff">NBA: 81-37</span><span style="color:#28ff89">+8.09u (+7.3%%)</span></div><div style="display:flex;justify-content:space-between;font-weight:700;margin-top:3px"><span style="color:#e6f3ff">MLB: 27-22</span><span style="color:#ff7178">&minus;4.99u (&minus;10.4%%)</span></div></div>
<p>Filter by sport, league, bet type, odds range and timeframe, and click supported stat rows to see the exact picks behind the numbers.</p></div>
</div>
<p class="muted small" style="margin:10px 0 0"><b>We grade the losses, too:</b> Of %s established accounts with at least 100 graded picks, only %s (%d%%) are currently profitable. <a href="cappers.html?sort=worst">See the full standings, including losing records</a> &middot; <a href="how-we-grade.html">How we grade</a>.</p>
</div></section>
<p class="disclosure" id="notice" role="status" tabindex="-1" hidden></p>
<div class="liveAvail" id="liveAvailBar" hidden></div>
<section class="settled-strip" id="settledProofStrip" aria-label="Recent settled board receipts" hidden></section>
<section class="plans" id="plans" aria-label="Plans">
<div class="plan best"><div class="eyebrow">Monthly</div><div class="amt"><b>$49.99</b><span>a month</span></div>
<p>Upcoming picks before game time, complete graded histories and full breakdowns. Renews monthly until canceled.</p>
<button class="btn pro full" type="button" data-plan="monthly">Start Watchdog Pro monthly, $49.99</button></div>
<div class="plan"><div class="eyebrow">Lifetime</div><div class="amt"><b>$499</b><span>once</span></div>
<p>Full access with one payment. No renewal. Save $100.88 compared with 12 monthly payments of $49.99.</p>
<button class="btn ghost full" type="button" data-plan="lifetime">Get lifetime Watchdog Pro, $499</button></div>
</section>
<div class="planfoot"><p class="pcnote"><span class="statusdot"></span><span id="planNote">Secure checkout by Stripe.</span><span id="guestNote" hidden> No password needed to start.</span></p>
<p class="muted small">Monthly renews automatically. Lifetime is one payment with no renewal. Turn off monthly renewal in <a href="account.html">your account</a> or <a href="contact.html">get billing help</a>. Already a member? <a href="account.html?next=pricing">Sign in</a>.</p></div>
<section class="leadbox" id="pricingLeadBox" aria-label="Free weekly graded recap" hidden></section>
<section id="boardPreview" aria-labelledby="boardHeading"><div class="bb-lead-in"><div><h2 id="boardHeading">This is the board you get</h2>
<p>Every upcoming tracked pick, sorted by game, with the graded record of the handicapper who posted it. Open the settled game to use the full view: filters, records and results, losses included.</p></div>
<a class="btn sm ghost" href="betting-board.html">Open it full page</a></div>
<div data-bb="embed" data-base="" data-cta="#plans"><p class="muted">The betting board loads here. <a href="betting-board.html">Open the betting board</a>.</p></div></section>
<section class="panel proof-sample" aria-labelledby="settledHeading"><div class="pb">
<h2 id="settledHeading">See the picks behind a record</h2>
<div id="settledPreview"><p class="muted">Loading the latest graded example…</p></div>
<p class="pro-return"><a href="#plans" id="compareAfterPreview" class="btn pro">Compare Pro plans</a></p>
</div></section>
<section class="panel" style="margin:0 0 18px"><div class="ph"><h2 style="font-size:15px">Free and Pro</h2></div>
<div class="tw"><table class="mini plancmp"><thead><tr><th class="l">Feature</th><th>Free</th><th>Pro</th></tr></thead><tbody>
<tr><td class="l">Rank, record, units, ROI, win rate, streak</td><td>Yes</td><td>Yes</td></tr>
<tr><td class="l">Every ranking list, last 7 and 30 day form, the 10 most recent graded picks</td><td>Yes</td><td>Yes</td></tr>
<tr><td class="l">Units chart, streaks and how the record was checked</td><td>Yes</td><td>Yes</td></tr>
<tr><td class="l">Eligible pending picks from tracked accounts, before the scheduled start</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Splits by sport, bet type, price, side, team, month and season, with trend charts</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Daily dashboard: new results from the accounts you follow, saved views, CSV download</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Daily morning email with your watchlist results and pending pick counts</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Follow accounts, with an optional weekly results email</td><td>Yes</td><td>Yes</td></tr>
<tr><td class="l">Click any stat row to see the exact graded picks behind it</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Complete graded pick log: game, pick, odds, result, units, time before game</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Advanced filters, and compare up to four records</td><td>No</td><td>Yes</td></tr>
<tr><td class="l">Handicapper names and links to their public accounts</td><td>Yes</td><td>Yes</td></tr>
</tbody></table></div></section>
<section class="panel" style="margin:0 0 18px"><div class="ph"><h2 style="font-size:15px">Your first ten minutes of Pro</h2></div><div class="pb"><ol style="margin:0 0 0 18px;padding:0">
<li style="margin:4px 0"><b>Open your dashboard.</b> After checkout, compare recent results with the full record and save an account to follow.</li>
<li style="margin:4px 0"><b>Check the pending picks.</b> Eligible picks from tracked accounts are listed before the scheduled start. What is there varies by sport and time.</li>
<li style="margin:4px 0"><b>Follow a few accounts.</b> Their new graded results collect on your dashboard, and a daily morning email can bring them to you. Turn it on or off on your dashboard.</li>
<li style="margin:4px 0"><b>Open a complete pick log.</b> Every established record (100 or more graded picks) opens to its full graded history: game, pick, odds, result, units and post time.</li>
<li style="margin:4px 0"><b>Click any stat row.</b> A row such as NBA spreads opens the exact picks behind it, so you can see whether it was a few long shots or a steady run.</li>
<li style="margin:4px 0"><b>Filter and compare.</b> Sport, bet type and dates, and up to four records side by side.</li></ol>
<p class="muted small" style="margin:8px 0 0">A pending pick is never counted in a record until it is graded. None of this is advice on what to bet.</p></div></section>
<section class="panel" id="preview" style="margin:0 0 18px"><div class="ph"><h2 style="font-size:15px">Preview: what Pro opens</h2></div>
<div class="pb" id="pvBody"><p class="muted">Pro opens the dashboard, eligible pending picks, the complete graded pick log, the exact picks behind every stat row, advanced filters and side by side compare. A live example from a tracked account loads here.</p></div></section>
<section class="panel" id="tmr" style="margin:0 0 18px"><div class="pb">
<h2>Handicapper Watchdog and TrustMyRecord</h2>
<p><b>Watchdog Pro</b> is for checking other people: graded records of public handicappers, their full pick logs and their pending picks. <a href="https://trustmyrecord.com/"><b>TrustMyRecord</b></a> is for your own record: post a pick before the game and it is graded on the final score.</p>
<p class="muted small">Both sites have the same operator. They are separate memberships today, each with its own sign in and its own billing, and a Watchdog Pro plan covers Handicapper Watchdog only.</p></div></section>
<section class="panel" style="margin-bottom:28px"><div class="pb">
<h2>Names are public</h2>
<p>Public names and source links appear where available. Other accounts use a Watchdog ID. You can check the public record and recent results for free. Pro adds the complete pick logs behind them.</p>
<p>%s</p>
<p>Watchdog Pro is not a verified badge. A handicapper cannot pay to be ranked higher, to be featured, or to receive a label that the record is legitimate.</p>
<p class="billnote"><b>Who bills you:</b> Handicapper Watchdog is operated by TrustMyRecord. Your card statement shows HANDICAPPER WATCHDOG. Stripe receipts and the billing portal show the TrustMyRecord business name.</p>
<p class="muted small">Prices are in US dollars. Subscriptions are covered by the <a href="pro-terms.html">Watchdog Pro subscription terms</a> and the <a href="pro-privacy.html">Watchdog Pro privacy notice</a>. Records are past results, not predictions or a guarantee. 21+. Gambling problem? Call 1 800 GAMBLER.</p>
<p><a href="cappers.html">Look at the free board first</a> · <a href="how-we-grade.html">How a record is graded</a> · <a href="reviews/">Handicapper reviews</a></p>
</div></section>
<section class="panel faq" id="questions"><div class="ph"><h2 style="font-size:15px">Questions before you subscribe</h2></div><div class="pb">
%s
</div></section>
<script src="pro.js"></script>
<script src="betting-board.js"></script>
<script src="pricing.js"></script>''' % (graded_txt, f'{est:,}', f'{up:,}', est_pct, pending,
                 '\n'.join('<h3>%s</h3><p>%s</p>' % (_esc(q), _esc(a)) for q, a in faq)))
    price = price.replace('</head>', '<link rel="stylesheet" href="betting-board.css">\n' + _pricing_schema(faq) + '\n</head>', 1)
    if os.environ.get('HWD_OPEN_PICKS') == '0':
        price = no_contest_copy(price)
    for name, html in (('how-we-grade.html', grade), ('the-board.html', board), ('pricing.html', price)):
        with open(os.path.join(site, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)


def _sport_table(cappers, sport, link_ids=None):
    rows = []
    for n, (units, r, raw) in enumerate(_sport_leaders(cappers, sport)[:_SPORT_PUBLIC_LIMIT], 1):
        picks = int(raw[0] or 0)
        roi = raw[2] if len(raw) > 2 else None
        win = raw[3] if len(raw) > 3 else None
        rec = raw[4] if len(raw) > 4 and isinstance(raw[4], str) and _REC.fullmatch(raw[4]) else ''
        win_html = 'n/a' if _num(win) is None else '%.1f%%' % float(win)
        rows.append('<tr><td class="l rk">%d</td><td class="l">%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            n, _cap_cell(r, '../', link_ids=link_ids), f'{picks:,}', _esc(rec), win_html, _signed(units, 2), _signed(roi, 1, '%')))
    return ''.join(rows)


_SPORT_CONTEXT = {
    'NFL': ('Most NFL picks are point spreads and totals priced near -110, so the 52.4% break even line applies cleanly here. '
            'With one game a week per team, even a busy NFL handicapper rarely posts more than a few hundred picks a season, '
            'which keeps NFL samples small and makes a hot month look more meaningful than it is.'),
    'NBA': ('NBA cards are long: up to 15 games a night from October to April, plus player props. Volume builds fast, so NBA records '
            'reach a real sample sooner than football ones, but late injury news moves NBA lines more than in most sports, and a pick '
            'posted before a lineup change can be graded against a number nobody could bet an hour later.'),
    'MLB': ('Baseball is mostly a moneyline sport. Favorites can cost -200 and underdogs pay +150, so win rate alone says very little: '
            'a 45% record on underdogs can make money while a 60% record on heavy favorites can lose. Units and ROI are the numbers to read on this page.'),
    'NHL': ('Hockey is priced mainly on the moneyline and the puck line, and close games are decided by one goal, empty net goals and '
            'shootouts. That randomness makes short NHL runs especially noisy, so a record needs a larger sample before it says much.'),
    'NCAAF': ('College football has more than 130 FBS teams and wide talent gaps, so spreads of 20 points or more are common. Lines on '
              'smaller programs can be softer, but limits are lower and numbers move quickly once sharp money arrives.'),
    'NCAAB': ('College basketball has the biggest card of all, with more than 350 Division I teams and dozens of games on a busy night. '
              'Handicappers who post here often post a lot, and high volume at -110 punishes a small edge that is not really there.'),
}


def _sport_analysis(cappers, sport):
    """What the records listed on one sport page show. Only the rows in the table above are used: the per sport
    breakdown is published for some accounts, not every pick, so nothing here claims to cover the whole board."""
    qual = [(int(raw[0]), float(raw[1]), raw[2] if isinstance(raw[2], (int, float)) else None)
            for units, r, raw in _sport_leaders(cappers, sport) if len(raw) >= 3]
    if not qual:
        return ''
    picks = sum(p for p, u, roi in qual)
    units = sum(u for p, u, roi in qual)
    up = sum(1 for p, u, roi in qual if u > 0)
    rois = sorted(roi for p, u, roi in qual if roi is not None)
    med = rois[len(rois) // 2] if rois else None
    big = sum(1 for p, u, roi in qual if p >= 100)
    out = ['The %d records listed above cover %s graded %s picks. Together they are %s %.1f units, about %+.1f%% per unit risked.' % (
        len(qual), f'{picks:,}', _esc(sport), 'up' if units >= 0 else 'down', abs(units), 100.0 * units / picks if picks else 0)]
    out.append('%d of the %d are ahead%s. This list only includes accounts whose %s results are broken out on their profile, '
               'a subset of everyone who posts this sport, so it is not a count of the whole board.' % (
                   up, len(qual), ', and the middle record sits at %+.1f%% ROI' % med if med is not None else '', _esc(sport)))
    if len(rois) >= 8:
        q1, q3 = rois[len(rois) // 4], rois[3 * len(rois) // 4]
        out.append('The middle half of these records runs from %+.1f%% to %+.1f%% ROI.' % (q1, q3))
    out.append(('%d of them %s 100 or more %s picks, the point where luck starts to explain less of a record.' % (
        big, 'has' if big == 1 else 'have', _esc(sport))) if big else
        'None of them has reached 100 %s picks yet, so treat every number on this page as an early read.' % _esc(sport))
    winners = sorted((u for p, u, roi in qual if u > 0), reverse=True)
    if len(winners) >= 4:
        out.append('The top three hold %d%% of the units won by the profitable records here.' % round(100.0 * sum(winners[:3]) / sum(winners)))
    ctx = _SPORT_CONTEXT.get(sport)
    paras = ''.join('<p>%s</p>' % t for t in out) + ('<p>%s</p>' % _esc(ctx) if ctx else '')
    return '<section class="panel prose" style="margin-top:18px"><h2>What these %s records show</h2>%s</section>' % (_esc(sport), paras)


def _sport_deep(cappers, sport, study, link_ids=None):
    """Deeper sport page (30 Nov 2026): whole board context for the sport, the biggest samples, FAQ with FAQPage markup."""
    year = datetime.now(PT).year
    url = 'https://handicapperwatchdog.com/sports/%s.html' % _sport_slug(sport)
    out, faq = [], []
    row = next((r for r in study if r['label'] == sport), None)
    main = [r for r in study if not r.get('other')]
    pct = lambda a, b: '%d%%' % round(100 * a / b) if b else 'n/a'
    if row:
        rank = sorted(main, key=lambda r: -r['roi']).index(row) + 1 if row in main else None
        rec = '%s-%s%s' % ('{:,}'.format(row['w']), '{:,}'.format(row['l']), '-' + '{:,}'.format(row['p']) if row['p'] else '')
        txt = ('Across every public account with at least 5 graded %s picks, the board holds %s %s picks with a combined record of %s, '
               '%s units, %+.1f%% per unit risked.' % (_esc(sport), '{:,}'.format(row['n']), _esc(sport), rec, _signed(row['units'], 1), row['roi']))
        if rank and len(main) > 1:
            txt += ' That ranks %s of the %d major sports Watchdog tracks.' % (('first' if rank == 1 else 'last' if rank == len(main) else 'number %d' % rank), len(main))
        sub = ''
        if row['accts']:
            sub = ('%s accounts have 50 or more %s picks, and %s of them are up money in %s. ' % (
                '{:,}'.format(row['accts']), _esc(sport), pct(row['up'], row['accts']), _esc(sport)))
        kp = ('<div class="kpis k4" style="margin:10px 0 14px">'
              '<div class="kpi"><b>' + '{:,}'.format(row['n']) + '</b><span>Graded ' + _esc(sport) + ' picks</span></div>'
              '<div class="kpi"><b>%.1f%%</b><span>Win rate, pushes left out</span></div>' % row['win']
              + '<div class="kpi"><b>%+.1f%%</b><span>Return per unit risked</span></div>' % row['roi']
              + '<div class="kpi"><b>' + pct(row['up'], row['accts']) + '</b><span>Accounts with 50+ picks that are up</span></div></div>')
        out.append('<section class="panel edcard"><h2>How the whole board does in ' + _esc(sport) + '</h2>' + kp + '<div class="prose"><p>' + txt + '</p><p>' + sub
                   + 'The leaders in the table above are the exception, not the norm. Compare every sport in <a href="../research/sports.html">which sports handicappers win and lose money on</a>.</p></div></section>')
        faq.append(('Do %s handicappers make money?' % sport,
                    'As a group they finish close to break even. Every graded public %s pick combined comes to %+.1f%% per unit risked over %s picks. '
                    '%s of accounts with 50 or more %s picks are up money in %s.' % (sport, row['roi'], '{:,}'.format(row['n']), pct(row['up'], row['accts']), sport, sport)))
    big = sorted((x for x in _sport_leaders(cappers, sport) if int(x[2][0] or 0) >= 100 and len(x[2]) > 2 and _num(x[2][2]) is not None),
                 key=lambda x: -int(x[2][0]))[:8]
    if len(big) >= 4:
        trs = ''.join('<tr><td class="l">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            _cap_cell(r, '../', link_ids=link_ids), '{:,}'.format(int(raw[0])), _signed(u, 2), _signed(raw[2], 1, '%')) for u, r, raw in big)
        out.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">The biggest ' + _esc(sport) + ' samples</h2>'
                   '<span class="muted small">Most graded ' + _esc(sport) + ' picks, where luck explains the least</span></div>'
                   '<div class="tw"><table class="mini"><thead><tr><th class="l">Handicapper</th><th>Picks</th><th>Units</th><th>ROI</th></tr></thead><tbody>'
                   + trs + '</tbody></table></div>'
                   '<p class="muted small" style="margin:0;padding:12px 16px">A short hot run can top the units table. A large sample that still shows a positive ROI is harder to fake. '
                   'See <a href="../research/do-hot-handicappers-stay-hot.html">do hot handicappers stay hot</a>.</p></section>')
    lead = _sport_leaders(cappers, sport)
    if lead:
        u, r, raw = lead[0]
        roi = (' (%+.1f%% ROI)' % float(raw[2])) if len(raw) > 2 and _num(raw[2]) is not None else ''
        faq.insert(0, ('Who is the best %s handicapper in %d?' % (sport, year),
                       'By units won among public accounts with %d or more graded %s picks, %s leads with %s units on %s picks%s. '
                       'Units reward volume, so check the sample size and ROI beside it before trusting any leader.' % (
                           _SPORT_MIN, sport, _who(r['id']), '%+.2f' % u, '{:,}'.format(int(raw[0])), roi)))
    faq.append(('How are these %s records graded?' % sport,
                'Only picks posted in public before the game starts count. Each is graded on the final score at the posted odds, or a reference price when the post had none, one unit risked, '
                'and every pick stays on the record. Nothing is self reported.'))
    faq.append(('How many %s picks before a record means anything?' % sport,
                'Records under 100 picks swing widely on luck alone. This page lists accounts from %d picks, but treat anything under 100 as an early read '
                'and weigh ROI on a large sample above a hot streak.' % _SPORT_MIN))
    from tools import capper_slugs
    graph = [
        {'@type': 'CollectionPage', 'name': '%s Handicapper Records' % sport, 'url': url, 'publisher': publisher.ref(),
         'isPartOf': {'@type': 'WebSite', 'name': 'Handicapper Watchdog', 'url': 'https://handicapperwatchdog.com/'}},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Sports', 'item': 'https://handicapperwatchdog.com/sports/'},
            {'@type': 'ListItem', 'position': 3, 'name': sport, 'item': url}]},
    ]
    if lead:
        il = []
        for idx_i, (u_i, r_i, raw_i) in enumerate(lead[:10], 1):
            it = {'@type': 'ListItem', 'position': idx_i, 'name': '%s (%+.2f units, %d %s picks)' % (_who(r_i), u_i, int(raw_i[0] or 0), sport)}
            if r_i.get('profile') and (link_ids is None or r_i['id'] in link_ids):
                it['url'] = 'https://handicapperwatchdog.com/' + capper_slugs.path_of(r_i)
            il.append(it)
        graph.append({'@type': 'ItemList', 'name': 'Top %s handicappers by units' % sport, 'url': url, 'itemListElement': il})
    if faq:
        out.append('<section class="panel edcard"><h2>' + _esc(sport) + ' handicapper questions</h2><div class="prose">'
                   + ''.join('<h3 style="font-size:16px;margin:14px 0 4px">%s</h3><p>%s</p>' % (_esc(q), _esc(a)) for q, a in faq) + '</div></section>')
        graph.append({'@type': 'FAQPage', 'url': url, 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]})
    ld = json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=True).replace('<', '\\u003c')
    out.append('<script type="application/ld+json">' + ld + '</script>')
    others = [x for x in _sport_pages(cappers) if x != sport]
    if others:
        out.append('<p class="muted small" style="margin:14px 0">Other sports: <a href="./">All sports</a> &middot; ' + ' &middot; '.join(
            '<a href="%s.html">%s</a>' % (_sport_slug(x), _esc(x)) for x in others) + ' &middot; <a href="../research/">All research</a></p>')
    return '<div class="edstack" style="margin:18px 0">' + '\n'.join(out) + '</div>'


def _sport_answer(cappers, sport, today=None, link_ids=None):
    """Dated short answer at the top of a sport page. It names the units leader with 100 or more picks, so a short hot run
    (or one misread long price) cannot take the headline; the table below still ranks everyone."""
    lead = _sport_leaders(cappers, sport)
    if not lead:
        return ''
    d = today or datetime.now(PT).date()
    big = [x for x in lead if int(x[2][0]) >= 100]
    u, r, raw = (big or lead)[0]
    who = '<a href="../handicappers/%s.html">%s</a>' % (r['id'], _esc(_who(r))) if r.get('profile') and (link_ids is None or r['id'] in link_ids) else _esc(_who(r))
    roi = ' (%+.1f%% ROI)' % float(raw[2]) if len(raw) > 2 and _num(raw[2]) is not None else ''
    nums = '%+.2f units on %s graded picks%s' % (u, f'{int(raw[0]):,}', roi)
    if big:
        text = 'among %d handicappers with 100 or more graded %s picks, %s has won the most, %s. Shorter records can sit higher in the table, where luck explains more.' % (
            len(big), _esc(sport), who, nums) if len(big) > 1 else (
            '%s is the only handicapper here with 100 or more graded %s picks, at %s.' % (who, _esc(sport), nums))
    else:
        text = '%s leads %s with %s. Nobody here has reached 100 graded %s picks yet, so treat the order as an early read.' % (who, _esc(sport), nums, _esc(sport))
    return '<p class="sportanswer"><b>As of %s %d, %d:</b> %s</p>' % (d.strftime('%B'), d.day, d.year, text)


def _write_sport_pages(site, cappers, link_ids=None):
    dest = os.path.join(site, 'sports')
    os.makedirs(dest, exist_ok=True)
    keep = {'index.html'}
    study = sport_study(cappers)
    study_by = {r['label']: r for r in study}
    sports_list = _sport_pages(cappers)
    year = datetime.now(PT).year
    for sport in sports_list:
        slug = _sport_slug(sport)
        keep.add(slug + '.html')
        leaders = _sport_leaders(cappers, sport)
        title = 'Top %s Handicappers %d: Graded Records Ranked by Units' % (sport, year)
        if len(title) > 65:
            title = 'Top %s Handicappers %d: Graded Records | Watchdog' % (sport, year)
        if len(title) > 65:
            title = 'Top %s Handicappers %d | Watchdog' % (sport, year)
        desc = ('Best %s handicappers ranked by units on independently graded public picks (%d+ picks), with board totals and largest samples.' % (sport, _SPORT_MIN))
        body = '''<div class="sportband s-%s" aria-hidden="true"></div>
<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Sports</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>
<div class="pagehead"><div><div class="eyebrow">%s records</div><h1>%s handicapper records</h1>
<p class="muted">%d handicappers have at least %d graded %s picks. The table shows up to 25 %s leaders by net units. <a href="../how-we-grade.html">How records are graded</a>.</p>%s</div></div>
<aside class="sportoffer" aria-label="Watchdog Pro"><p><b>What drove the record?</b> With Pro, filter by bet type, check the odds behind the results and follow accounts on your dashboard.</p>
<a class="btn sm pro" data-pro-entry data-offer="sport_intro" href="../pricing.html">Pro from $49.99/month</a> <a class="btn sm ghost" href="../betting-board.html">See the betting board</a></aside>
<section class="panel"><div class="tw"><table class="recordDirectory sportLeaders"><thead><tr><th class="l">#</th><th class="l">Handicapper</th><th>Picks</th><th>Record</th><th>Win %%</th><th>Units</th><th>ROI</th></tr></thead>
<tbody>%s</tbody></table></div></section>
%s
%s
<section class="proband" style="grid-template-columns:1fr auto"><div><span class="lock">Watchdog Pro</span><h2>Found an %s record worth following?</h2></div>
<a class="btn pro" data-pro-entry data-offer="sport_table" href="../pricing.html">See watchlist plans</a></section>''' % (
            _sport_slug(sport), _esc(sport), _esc(sport), _esc(sport), len(leaders), _SPORT_MIN, _esc(sport), _esc(sport),
            _sport_answer(cappers, sport, link_ids=link_ids), _sport_table(cappers, sport, link_ids=link_ids), _sport_analysis(cappers, sport), _sport_deep(cappers, sport, study, link_ids=link_ids), _esc(sport))
        html = _document(1, '', title, desc, 'https://handicapperwatchdog.com/sports/%s.html' % slug, body)
        with open(os.path.join(dest, slug + '.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)
    # Hub page at /sports/ (prevents 404 on /sports/ and strengthens internal linking to every league page)
    hub_url = 'https://handicapperwatchdog.com/sports/'
    hub_cards = []
    hub_rows = []
    for sport in sports_list:
        slug = _sport_slug(sport)
        leaders = _sport_leaders(cappers, sport)
        st = study_by.get(sport)
        if st:
            summary_txt = '%s graded picks, %.1f%% win rate, %+.1f%% ROI, %d accounts with %d+ picks.' % (
                '{:,}'.format(st['n']), st['win'], st['roi'], len(leaders), _SPORT_MIN)
            hub_rows.append('<tr><td class="l"><a href="%s.html"><b>%s</b></a></td><td>%s</td><td>%.1f%%</td><td>%s</td><td>%d</td></tr>' % (
                slug, _esc(sport), '{:,}'.format(st['n']), st['win'], _signed(st['roi'], 1, '%'), len(leaders)))
        else:
            summary_txt = '%d handicappers with at least %d graded %s picks ranked by net units.' % (len(leaders), _SPORT_MIN, sport)
            hub_rows.append('<tr><td class="l"><a href="%s.html"><b>%s</b></a></td><td>n/a</td><td>n/a</td><td>n/a</td><td>%d</td></tr>' % (
                slug, _esc(sport), len(leaders)))
        hub_cards.append('<a class="featcard" href="%s.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>%s handicapper records</b><br>%s</p></a>' % (
            slug, _esc(sport), _esc(summary_txt)))
    hub_ld = _ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'CollectionPage', 'name': 'Handicapper Records by Sport', 'url': hub_url, 'publisher': publisher.ref(),
         'isPartOf': {'@type': 'WebSite', 'name': 'Handicapper Watchdog', 'url': 'https://handicapperwatchdog.com/'}},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Sports', 'item': hub_url}]},
        {'@type': 'ItemList', 'name': 'Sports handicapper leaderboards', 'url': hub_url, 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'name': '%s handicapper records' % s,
             'url': 'https://handicapperwatchdog.com/sports/%s.html' % _sport_slug(s)} for i, s in enumerate(sports_list)]}]})
    hub_body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><span aria-current="page">Sports</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Sports</div><h1>Handicapper records by sport</h1>\n'
        '<p class="muted">Independently graded public pick leaderboards split by league. Every sport page lists accounts with at least %d graded picks in that sport, ranked by net units.</p></div></div>\n'
        '<section class="featgrid" style="margin-bottom:18px">%s</section>\n'
        '<section class="panel" style="margin-bottom:18px"><div class="ph"><h2 style="font-size:18px">Board totals by sport</h2></div>'
        '<div class="tw"><table class="mini"><thead><tr><th class="l">Sport</th><th>Graded picks</th><th>Win %%</th><th>Board ROI</th><th>Qualified (%d+ picks)</th></tr></thead>'
        '<tbody>%s</tbody></table></div></section>\n'
        '<section class="panel edcard"><div class="prose"><h2>How to read sport leaderboards</h2>'
        '<p>Public handicappers often post across several sports while making or losing money in only one. Checking league-specific results separates a specialist from a high-volume poster riding one hot week.</p>'
        '<p>Compare whole-board returns in <a href="../research/sports.html">which sports handicappers win and lose money on</a>, review the <a href="../cappers.html">overall rankings</a>, or read <a href="../how-we-grade.html">how records are graded</a>.</p>'
        '</div></section>\n%s'
    ) % (_SPORT_MIN, ''.join(hub_cards), _SPORT_MIN, ''.join(hub_rows), hub_ld)
    hub_html = _document(1, 'cappers.html', 'Handicapper Records by Sport: NFL, NBA, MLB, NHL | Watchdog',
                         'Independently graded public sports handicapper leaderboards by league: NFL, NBA, MLB, NHL, NCAAF, NCAAB and soccer, ranked by units and ROI.',
                         hub_url, hub_body)
    with open(os.path.join(dest, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(hub_html)
    for name in os.listdir(dest):
        if name.endswith('.html') and name not in keep:
            os.remove(os.path.join(dest, name))



def _board_analysis(cappers):
    """The board in numbers: how results spread by sample size and sport, from the published rows only (20 Nov 2026)."""
    try:
        rs = _research_stats(cappers)
    except Exception:
        return ''
    rows = ''.join('<tr><td class="l">%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s to %s</td></tr>' % (
        b['label'], f"{b['n']:,}", '%d%%' % round(100 * b['up']) if b['up'] is not None else 'n/a',
        '%+.1f%%' % b['med'] if b['med'] is not None else 'n/a',
        '%+.1f%%' % b['p10'] if b['p10'] is not None else 'n/a', '%+.1f%%' % b['p90'] if b['p90'] is not None else 'n/a')
        for b in rs['bands'] if b['n'])
    small = next((b for b in rs['bands'] if b['n'] and b['label'].startswith('20')), None)
    large = next((b for b in rs['bands'] if b['n'] and b['label'].startswith('250')), None)
    notes = []
    if small and large and small['p10'] is not None and large['p10'] is not None:
        notes.append('Look at how the range narrows. The middle 80%% of records with 20 to 49 picks runs from %+.1f%% to %+.1f%% ROI; '
                     'with 250 or more picks it shrinks to %+.1f%% to %+.1f%%. Small samples are wide mostly because luck has not '
                     'evened out yet.' % (small['p10'], small['p90'], large['p10'], large['p90']))
    if rs.get('est'):
        notes.append('Among the %s established records, %d win at least 52.4%% of the time and are still down money, and %d win less than half '
                     'and are up. Price, not win rate, decides most of the difference.' % (f"{rs['est']:,}", rs['win_down'], rs['lose_up']))
    return ('<section class="panel" style="margin-bottom:18px"><div class="pb"><h2>How results spread by sample size</h2>'
            '<div class="tw"><table class="mini"><thead><tr><th class="l">Graded picks</th><th>Records</th><th>Up money</th><th>Median ROI</th><th>Middle 80%%</th></tr></thead>'
            '<tbody>%s</tbody></table></div>%s'
            '<p class="muted small">More detail: <a href="research/roi-and-sample-size.html">ROI and sample size</a> and <a href="research/odds-and-profit.html">odds and profit</a>.</p>'
            '</div></section>') % (
        rows, ''.join('<p>%s</p>' % t for t in notes))


def _research_stats(cappers):
    """Sample size research from the published board rows only (the same numbers anyone can recount from data/index.json)."""
    rows = [c for c in cappers if c.get('roi') is not None and c.get('picks')]

    def q(v, p):
        v = sorted(v)
        return v[int(round(p * (len(v) - 1)))] if v else None

    def med(v):
        v = sorted(v)
        n = len(v)
        return None if not n else (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2)
    bands = []
    for lo, hi, label in ((20, 49, '20 to 49 picks'), (50, 99, '50 to 99 picks'), (100, 249, '100 to 249 picks'), (250, None, '250 or more picks')):
        g = [c for c in rows if c['picks'] >= lo and (hi is None or c['picks'] <= hi)]
        r = [c['roi'] for c in g]
        bands.append({'label': label, 'n': len(g), 'up': (sum(1 for c in g if (c.get('units') or 0) > 0) / len(g)) if g else None,
                      'med': med(r), 'p10': q(r, .1), 'p90': q(r, .9), 'wild': (sum(1 for x in r if abs(x) > 20) / len(g)) if g else None})
    est = [c for c in rows if c['picks'] >= 100]
    win_down = sum(1 for c in est if (c.get('win_pct') or 0) >= 52.4 and (c.get('units') or 0) < 0)
    lose_up = sum(1 for c in est if (c.get('win_pct') or 100) < 50 and (c.get('units') or 0) > 0)
    sports = {}
    for c in rows:
        for sp, v in (c.get('bs') or {}).items():
            if isinstance(v, list) and len(v) >= 3 and v[0] >= 50 and v[2] is not None:
                sports.setdefault(sp, []).append(v[2])
    sp_rows = sorted(((sp, len(v), sum(1 for x in v if x > 0) / len(v), med(v), q(v, .25), q(v, .75)) for sp, v in sports.items() if len(v) >= 10),
                     key=lambda t: -t[1])
    return {'bands': bands, 'est': len(est), 'win_down': win_down, 'lose_up': lose_up, 'sports': sp_rows, 'rows': len(rows)}



def _corr(pairs):
    import statistics as st
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    mx, my = st.mean(xs), st.mean(ys)
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** .5
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0


_RESEARCH_PICKS = (
    ('largest', 'The four largest graded records', 'The biggest samples on the board, where luck explains the least.'),
    ('best', 'Four big records that beat the price', 'The highest ROI among records with 250 or more graded picks.'),
    ('worst', 'Four big records that lost to the price', 'The lowest ROI among records with 250 or more graded picks: volume alone proves nothing.'),
    ('busiest', 'The four busiest records this week', 'Established records with the most graded picks in the last 7 days.'),
)


def _research_paths(cappers, depth=1, kind='largest', link_ids=None):
    """Pathways from a research page into profiles: each research page features a different slice of the board (20 Nov 2026)."""
    up = '../' * depth
    pool = [c for c in cappers if (c.get('picks') or 0) >= 100 and c.get('roi') is not None and c.get('profile') and not c.get('basic')]
    if link_ids is not None:
        idx_pool = [c for c in pool if c['id'] in link_ids]
        if idx_pool:
            pool = idx_pool
    big = [c for c in pool if c['picks'] >= 250] or pool
    order = {'largest': sorted(pool, key=lambda c: -c['picks']),
             'best': sorted(big, key=lambda c: -c['roi']),
             'worst': sorted(big, key=lambda c: c['roi']),
             'busiest': sorted(pool, key=lambda c: -((c.get('r7') or {}).get('picks') or 0))}[kind][:4]
    head, intro = next((h, t) for k, h, t in _RESEARCH_PICKS if k == kind)
    cards = ''.join(
        '<a class="featcard" href="%shandicappers/%s.html" style="text-decoration:none;color:inherit;grid-template-columns:1fr"><p><b>%s</b><br><b>%s graded picks</b><br>%s units, %s ROI%s.</p></a>' % (
            up, _esc(c['id']), _esc(_who(c)), '{:,}'.format(c['picks']), '%+.2f' % (c.get('units') or 0), '%+.1f%%' % c['roi'],
            ', %d picks in the last 7 days' % (c.get('r7') or {}).get('picks', 0) if kind == 'busiest' else '')
        for c in order)
    return (
        '<section class="panel edcard"><h2>%s</h2><div class="prose"><p>%s</p></div>'
        '<div class="featgrid" style="margin-top:12px">%s</div>'
        '<p class="small"><a href="%show-we-grade.html">How a pick is graded</a> · <a href="%spricing.html">Watchdog Pro</a> opens every pick log.</p></section>\n') % (
            head, intro, cards, up, up)


def _write_persist(site, meta, nice, org, cappers, link_ids=None):
    """Do hot records stay hot? Each established record split in half by pick order; aggregate only, no ids."""
    pairs = [p for p in (meta.get('halves') or []) if isinstance(p, list) and len(p) == 2]
    if len(pairs) < 50:
        return False
    import random
    import statistics as st
    corr = _corr(pairs)
    rnd = random.Random(20261103)  # fixed seed: the interval is reproducible from the published pairs
    boot = sorted(_corr([rnd.choice(pairs) for _ in pairs]) for _ in range(2000))
    lo95, hi95 = boot[50], boot[1949]
    m1, m2 = st.mean(p[0] for p in pairs), st.mean(p[1] for p in pairs)
    up2 = sum(1 for p in pairs if p[1] > 0) / len(pairs)
    on_board = sum(1 for c in cappers if (c.get('picks') or 0) >= 100 and c.get('roi') is not None)
    pct = lambda v: '%d%%' % round(v * 100)
    sg = lambda v: '%+.1f%%' % v
    bands = []
    for lo, hi, label in ((None, -10, 'Cold: below minus 10%'), (-10, 0, 'Slightly down: minus 10% to 0%'),
                          (0, 10, 'Slightly up: 0% to plus 10%'), (10, None, 'Hot: above plus 10%')):
        g = [p for p in pairs if (lo is None or p[0] >= lo) and (hi is None or p[0] < hi)]
        if g:
            bands.append({'label': label, 'n': len(g), 'h1': st.mean(p[0] for p in g), 'up': sum(1 for p in g if p[1] > 0) / len(g),
                          'med': st.median(p[1] for p in g), 'm2': st.mean(p[1] for p in g)})
    hot, cold = bands[-1], bands[0]
    verdict = 'barely related' if abs(corr) < 0.15 else 'somewhat related' if abs(corr) < 0.35 else 'clearly related'
    lead = ('Accounts that opened above plus 10% ROI (average ' + sg(hot['h1']) + ') had a median second half ROI of ' + sg(hot['med'])
            + ', and ' + pct(hot['up']) + ' of them were up in the second half. Accounts that opened below minus 10% (average ' + sg(cold['h1'])
            + ') had a median second half of ' + sg(cold['med']) + ', with ' + pct(cold['up']) + ' up.')
    cool = ('Hot starts cooled sharply: from an average first half ROI of ' + sg(hot['h1']) + ' to a median second half of ' + sg(hot['med']) + '. '
            if hot['med'] < hot['h1'] / 2 else '')
    url = 'https://handicapperwatchdog.com/research/do-hot-handicappers-stay-hot.html'
    built = str(meta.get('built_at') or '')[:10]
    ldj = json.dumps({'@context': 'https://schema.org', '@type': 'Article', 'headline': 'Do hot handicappers stay hot?', 'url': url,
                      'dateModified': built, 'author': org, 'publisher': org,
                      'isBasedOn': 'https://handicapperwatchdog.com/data/index.json'}).replace('<', '\\u003c')
    rows = ''.join('<tr><td class="l">%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        b['label'], b['n'], sg(b['h1']), pct(b['up']), sg(b['med']), sg(b['m2'])) for b in bands)
    small_n = min(b['n'] for b in bands)
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Do hot handicappers stay hot?</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Watchdog research</div><h1>Do hot handicappers stay hot?</h1>\n'
        '<p class="muted">We split every established record in half by pick order and compared the two halves. Recounted at each site update. Last update ' + nice + '.</p></div></div>\n'
        '<div class="edstack">\n'
        '<section class="panel edcard answer"><h2>The finding</h2><div class="prose"><p>' + lead + '</p>'
        '<p>' + cool + 'Across all ' + '{:,}'.format(len(pairs)) + ' accounts the two halves are ' + verdict + ': the correlation is '
        + '%.2f' % corr + ' (95% interval ' + '%.2f to %.2f' % (lo95, hi95) + '), where 0 means no relationship and 1 means the second half repeats the first. '
        'The average account went from ' + sg(m1) + ' ROI in its first half to ' + sg(m2) + ' in its second, and ' + pct(up2) + ' of accounts were up in their second half.</p>'
        '<p>A strong start is weak evidence of an edge. A record moves toward break even as it grows, so judge a handicapper on a long record graded at the posted odds.</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">Second half results by first half ROI</h2></div><div class="tw"><table class="mini"><thead><tr><th class="l">First half ROI</th><th>Accounts</th><th>Average first half ROI</th><th>Up in second half</th><th>Median second half ROI</th><th>Average second half ROI</th></tr></thead><tbody>'
        + rows + '</tbody></table></div><p class="muted small" style="margin:10px 0 0">The smallest group has ' + str(small_n) + ' accounts, so a single account moves its percentages by several points. Read the groups as direction, not precise rates.</p></section>\n'
        '<section class="panel edcard"><h2>What this shows and what it does not</h2><div class="prose"><ul>'
        '<li><b>It describes the past.</b> These are measured results for accounts already on the board. They are not a forecast for any account and not a betting system.</li>'
        '<li><b>It does not say good handicappers do not exist.</b> A small positive relationship is consistent with a few accounts holding a real edge and many hot starts being luck.</li>'
        '<li><b>Past ROI never guarantees future profit.</b> Even the accounts that stayed up in their second half may not stay up in the next one.</li></ul></div></section>\n'
        '<section class="panel edcard"><h2>Method, sample and bias checks</h2><div class="prose"><ul>'
        '<li><b>Source:</b> the full graded pick history of each account in the most recent verified snapshot, the same history Watchdog Pro members see. Every pick was posted in public before its game started and graded against the final score at the posted odds, or a reference price when the post had none. Held, duplicate, repost and parlay leg picks are excluded.</li>'
        '<li><b>Selection:</b> accounts with at least 100 graded picks in that verified history whose history reproduces the headline record exactly: '
        + '{:,}'.format(len(pairs)) + ' accounts. The rankings show ' + '{:,}'.format(on_board) + ' accounts at 100 or more picks; the difference is accounts that crossed 100 with picks graded after the last verified snapshot.</li>'
        '<li><b>Split:</b> each history in pick order, oldest half against newest half (odd counts put the extra pick in the newer half). ROI is units won divided by wins plus losses.</li>'
        '<li><b>No look ahead in the grouping:</b> accounts are grouped by their first half only, and the outcome is measured on picks made after that half ended.</li>'
        '<li><b>Survivorship:</b> to be included an account had to keep posting until it reached 100 picks. Accounts that quit after a bad or a lucky start are missing, so the cold group may look better than all cold starts really do. The study speaks for accounts that keep posting, which are the accounts a bettor can actually follow.</li>'
        '<li><b>Uncertainty:</b> the 95% interval comes from 2,000 bootstrap resamples of the published pairs with a fixed seed, so anyone can reproduce it.</li>'
        '<li><b>Population:</b> accounts that post picks in public on the platforms Watchdog monitors. They are not a random sample of all bettors.</li>'
        '<li>Nothing here is betting advice.</li></ul></div></section>\n'
        + _research_paths(cappers, kind='largest', link_ids=link_ids) +
        '<section class="ctaband"><div><h2>See the long record, not the hot week</h2><p class="muted">The free rankings sort by sample size, units and ROI.</p></div><p><a class="btn" href="../cappers.html">Open the rankings</a> <a class="btn pro" href="../pricing.html">Watchdog Pro</a></p></section>\n'
        '</div>\n<p class="muted small">Updated ' + nice + '. 21+. Gambling problem? Call 1 800 GAMBLER.</p>\n'
        '<script type="application/ld+json">' + ldj + '</script>')
    page = _document(1, 'research/', 'Do Hot Handicappers Stay Hot? | Handicapper Watchdog',
                     'We split %s established handicapper records in half and compared the halves. The first half is %s to the second. Updated from live data.' % ('{:,}'.format(len(pairs)), verdict),
                     url, body)
    page = study_share.hot_hand(page, site, share_cards if SHARE_CARDS else None, hot, cold, len(pairs), nice, url)
    with open(os.path.join(site, 'research', 'do-hot-handicappers-stay-hot.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    return True


# ---------- daily board and weekly report (snapshots of the public board, ids only) ----------

SNAP_KEEP_DAYS = 9
LIVE_SITE = 'https://handicapperwatchdog.com/'
SNAP_CACHE = os.path.join(HERE, '.cache', 'snap')


def _pt_now(meta):
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('America/Los_Angeles')
    except Exception:
        tz = PT
    try:
        t = datetime.fromisoformat(str(meta.get('built_at')).replace('Z', '+00:00'))
    except Exception:
        t = datetime.now(timezone.utc)
    return t.astimezone(tz)


def _live_get(path):
    if os.environ.get('HWD_NO_CARRY') == '1':
        return None
    try:
        req = urllib.request.Request(LIVE_SITE + path, headers={'User-Agent': 'hwd-build'})
        return urllib.request.urlopen(req, timeout=20).read()
    except Exception:
        return None


def _carry(rel):
    """A file a previous build published: the CI cache first, then the live site. None when neither has it."""
    local = os.path.join(SNAP_CACHE, rel.replace('/', '_'))
    if os.path.isfile(local):
        with open(local, 'rb') as f:
            return f.read()
    data = _live_get(rel)
    if data:
        os.makedirs(SNAP_CACHE, exist_ok=True)
        with open(local, 'wb') as f:
            f.write(data)
    return data


def _snap_of(cappers):
    est = _established(cappers)
    rank = {r['id']: i for i, r in enumerate(est, 1)}
    out = {}
    for r in _public(cappers):
        u = _num(r.get('units'))
        if u is None or not r.get('id'):
            continue
        bs = r.get('bs') if isinstance(r.get('bs'), dict) else {}
        out[r['id']] = [int(r.get('picks') or 0), round(u, 2), rank.get(r['id']), int(r.get('w') or 0), int(r.get('l') or 0),
                        {k: [int(v[0] or 0), v[1]] for k, v in bs.items() if isinstance(v, list) and len(v) > 1 and v[1] is not None}]
    return out


def _snapshots(site, meta, cappers):
    """Write today's snapshot, carry the recent ones forward, return {date: snap} including today."""
    now = _pt_now(meta)
    today = now.date().isoformat()
    folder = os.path.join(site, 'data', 'snap')
    os.makedirs(folder, exist_ok=True)
    os.makedirs(SNAP_CACHE, exist_ok=True)
    snaps = {}
    man = {}
    raw = _carry('data/snap/index.json') if not os.path.isfile(os.path.join(SNAP_CACHE, 'data_snap_index.json')) else None
    try:
        man = json.loads(raw or open(os.path.join(SNAP_CACHE, 'data_snap_index.json'), encoding='utf-8').read())
    except Exception:
        man = {}
    days = sorted(set(man.get('days') or []) | {f[len('data_snap_'):-5] for f in os.listdir(SNAP_CACHE)
                                                     if re.fullmatch(r'data_snap_\d{4}-\d{2}-\d{2}\.json', f)})
    keep_from = (now.date() - timedelta(days=SNAP_KEEP_DAYS)).isoformat()
    for d in days:
        if d < keep_from or d == today:
            continue
        data = _carry('data/snap/%s.json' % d)
        try:
            snaps[d] = json.loads(data)['r']
        except Exception:
            continue
        with open(os.path.join(folder, d + '.json'), 'wb') as f:
            f.write(data)
    cur = _snap_of(cappers)
    body = json.dumps({'d': today, 'built_at': meta.get('built_at'), 'r': cur}, separators=(',', ':')).encode()
    for path in (os.path.join(folder, today + '.json'), os.path.join(SNAP_CACHE, 'data_snap_%s.json' % today)):
        with open(path, 'wb') as f:
            f.write(body)
    snaps[today] = cur
    for f in os.listdir(SNAP_CACHE):
        m = re.fullmatch(r'data_snap_(\d{4}-\d{2}-\d{2})\.json', f)
        if m and m.group(1) < keep_from:
            os.remove(os.path.join(SNAP_CACHE, f))
    man = {'days': sorted(snaps), 'weekly': sorted(set(man.get('weekly') or []))}
    return snaps, man, now


def _write_snap_manifest(site, man):
    body = json.dumps(man, separators=(',', ':')).encode()
    for path in (os.path.join(site, 'data', 'snap', 'index.json'), os.path.join(SNAP_CACHE, 'data_snap_index.json')):
        with open(path, 'wb') as f:
            f.write(body)


def _streak_chance(n, p, k):
    """Expected number of runs of at least k in a row in n picks at rate p (a standard approximation)."""
    if not n or p <= 0 or p >= 1 or k <= 0:
        return None
    return max(0.0, (n - k + 1) * (1 - p) * p ** k + p ** k)


def _cid(i):
    return _esc(str(i)[:6].upper())


def _plink(i, up='../', link_ids=None):
    if link_ids is not None and i not in link_ids:
        return _esc(_who(i))
    return '<a href="%shandicappers/%s.html">%s</a>' % (up, _esc(i), _esc(_who(i)))


def _diff(cur, old, by_rank=False):
    """Per account change between two snapshots: [id, dpicks, dunits, rank_now, rank_then]."""
    out = []
    for i, v in cur.items():
        o = old.get(i)
        if not o:
            continue
        dp, du = v[0] - o[0], round(v[1] - o[1], 2)
        if dp < 0:
            continue  # a regrade or a removed pick, not new activity
        out.append([i, dp, du, v[2], o[2]])
    return out


def _sg(v, d=2):
    return ('%+.' + str(d) + 'f') % v


_PHONE_HIDE = ('Record size', 'Win rate', 'Lifetime picks', 'Graded picks', 'Lifetime ROI', 'Picks')


def _mover_table(rows, cols):
    if not rows:
        return '<div class="empty small">Nothing to show for this window yet.</div>'
    cls = lambda j: ' class="l"' if j == 0 else (' class="hx"' if cols[j] in _PHONE_HIDE else '')
    return ('<div class="tw"><table class="mini daytab"><thead><tr>' + ''.join('<th%s>%s</th>' % (cls(j), c) for j, c in enumerate(cols))
            + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join('<td%s>%s</td>' % (cls(j), c) for j, c in enumerate(r)) + '</tr>' for r in rows)
            + '</tbody></table></div>')


def _rank_moves(cur, old, n=5, link_ids=None):
    moves = [m for m in _diff(cur, old) if m[3] and m[4] and m[3] != m[4]]
    ups = sorted(moves, key=lambda m: (m[3] - m[4], -m[2]))[:n]
    downs = sorted(moves, key=lambda m: (m[4] - m[3], m[2]))[:n]
    fmt = lambda m: [_plink(m[0], link_ids=link_ids), '%d to %d' % (m[4], m[3]), '{:,}'.format(m[1]), _sg(m[2])]
    return [fmt(m) for m in ups if m[3] < m[4]], [fmt(m) for m in downs if m[3] > m[4]]


def _write_today(site, meta, cappers, link_ids=None):
    """research/today.html: what changed on the board, rebuilt at every site update from real graded data."""
    snaps, man, now = _snapshots(site, meta, cappers)
    today = now.date().isoformat()
    cur = snaps[today]
    prior = sorted(d for d in snaps if d < today)
    yday = prior[-1] if prior else None
    week = next((d for d in reversed(prior) if d <= (now.date() - timedelta(days=7)).isoformat()), None)
    nice = '%s %d, %d' % (now.strftime('%B'), now.day, now.year)
    stamp = now.strftime('%I:%M %p').lstrip('0') + (' PST' if now.utcoffset() == timedelta(hours=-8) else ' PDT')
    est = _established(cappers)
    rows = {r['id']: r for r in _public(cappers)}
    pl = lambda cid: _plink(cid, link_ids=link_ids)
    sec = []
    # 1. since yesterday's close
    if yday:
        d = _diff(cur, snaps[yday])
        new_accts = [i for i in cur if i not in snaps[yday]]
        graded = sum(m[1] for m in d) + sum(cur[i][0] for i in new_accts)
        active = [m for m in d if m[1] > 0]
        crowd = round(sum(m[2] for m in active), 2)
        top_new = sorted((m for m in active if m[1] >= 3), key=lambda m: -m[1])[:8]
        sec.append(
            '<section class="panel edcard"><h2>Since the end of ' + datetime.fromisoformat(yday).strftime('%A') + '</h2>'
            '<div class="kpis" style="margin:10px 0 14px">'
            '<div class="kpi"><b>' + '{:,}'.format(graded) + '</b><span>Picks graded</span></div>'
            '<div class="kpi"><b>' + '{:,}'.format(len(active) + len(new_accts)) + '</b><span>Accounts with new grades</span></div>'
            '<div class="kpi"><b>' + _sg(crowd) + '</b><span>Units, all those picks combined</span></div>'
            '<div class="kpi"><b>' + '{:,}'.format(len(new_accts)) + '</b><span>New accounts on the board</span></div></div>'
            + _mover_table([[pl(m[0]), '{:,}'.format(m[1]), _sg(m[2]), '{:,}'.format(cur[m[0]][0])] for m in top_new],
                           ['Most picks graded today', 'New picks', 'Units today', 'Record size'])
            + '<p class="muted small" style="margin:10px 0 0">One day of results is noise. These tables show activity, not skill.</p></section>')
        ups, downs = _rank_moves(cur, snaps[yday], link_ids=link_ids)
        if ups or downs:
            sec.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">Biggest ranking moves today</h2><span class="muted small">Established records, ranked by units</span></div>'
                       '<div class="g2" style="gap:12px">' + _mover_table(ups, ['Climbed', 'Rank', 'New picks', 'Units']) + _mover_table(downs, ['Dropped', 'Rank', 'New picks', 'Units']) + '</div></section>')
    if week:
        ups, downs = _rank_moves(cur, snaps[week], link_ids=link_ids)
        if ups or downs:
            sec.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">Biggest ranking moves this week</h2><span class="muted small">Since ' + datetime.fromisoformat(week).strftime('%b %d').replace(' 0', ' ') + '</span></div>'
                       '<div class="g2" style="gap:12px">' + _mover_table(ups, ['Climbed', 'Rank', 'New picks', 'Units']) + _mover_table(downs, ['Dropped', 'Rank', 'New picks', 'Units']) + '</div></section>')
    # 2. seven day swings from each account's verified history
    r7 = [(r, r['r7']) for r in est if isinstance(r.get('r7'), dict) and (r['r7'].get('picks') or 0) >= 10 and r['r7'].get('net') is not None]
    if r7:
        best = sorted(r7, key=lambda x: -x[1]['net'])[:5]
        worst = sorted(r7, key=lambda x: x[1]['net'])[:5]
        f7 = lambda x: [pl(x[0]['id']), '{:,}'.format(x[1]['picks']), _sg(x[1]['net']), _sg(x[0]['units'])]
        sec.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">Biggest seven day swings</h2><span class="muted small">Established records, 10 or more picks in the last 7 days of verified history</span></div>'
                   '<div class="g2" style="gap:12px">' + _mover_table([f7(x) for x in best], ['Best week', 'Picks', '7 day units', 'Lifetime units'])
                   + _mover_table([f7(x) for x in worst], ['Worst week', 'Picks', '7 day units', 'Lifetime units']) + '</div>'
                   '<p class="muted small" style="margin:10px 0 0">Compare the week with the lifetime column. A big week on top of a losing record is usually a good run, not a turnaround. Our research found a hot first half <a href="do-hot-handicappers-stay-hot.html">only weakly predicts</a> the second.</p></section>')
    # 3. streaks with the chance of seeing them by luck
    def streak_rows(sign):
        pool = [r for r in est if (int(r.get('streak') or 0) * sign) >= 4 and r.get('last_pick') and r['last_pick'] >= (now.date() - timedelta(days=7)).isoformat()]
        pool.sort(key=lambda r: -abs(int(r['streak'])))
        out = []
        for r in pool[:6]:
            k = abs(int(r['streak']))
            w, l = int(r.get('w') or 0), int(r.get('l') or 0)
            p = w / (w + l) if w + l else 0.5
            e = _streak_chance(w + l, p if sign > 0 else 1 - p, k)
            out.append([pl(r['id']), ('W' if sign > 0 else 'L') + str(k), '{:,}'.format(r['picks']), '%.1f%%' % (r.get('win_pct') or 0),
                        'about %s' % ('%.1f' % e if e < 10 else '%d' % round(e)) if e is not None else 'n/a'])
        return out
    hot, cold = streak_rows(1), streak_rows(-1)
    if hot or cold:
        sec.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">Current streaks, with the odds of luck</h2><span class="muted small">Established records with a pick in the last 7 days</span></div>'
                   '<div class="g2" style="gap:12px">' + _mover_table(hot, ['Win streaks', 'Run', 'Record size', 'Win rate', 'Runs this long expected by chance'])
                   + _mover_table(cold, ['Losing streaks', 'Run', 'Record size', 'Win rate', 'Runs this long expected by chance']) + '</div>'
                   '<p class="muted small" style="margin:10px 0 0">The last column estimates how many runs at least this long a record of this size would produce by chance at its own win rate. When it is 1 or more, the streak is ordinary for that record and says nothing about the next pick.</p></section>')
    # 4. recently active
    cut = (now.date() - timedelta(days=1)).isoformat()
    recent = [r for r in est if (r.get('last_pick') or '') >= cut]
    busy = sorted((r for r in est if isinstance(r.get('r7'), dict) and r['r7'].get('picks')), key=lambda r: -r['r7']['picks'])[:8]
    sec.append('<section class="panel"><div class="ph"><h2 style="font-size:18px">Most active established accounts</h2><span class="muted small">'
               + '{:,}'.format(len(recent)) + ' established records had a graded game since ' + datetime.fromisoformat(cut).strftime('%A') + '</span></div>'
               + _mover_table([[pl(r['id']), '{:,}'.format(r['r7']['picks']), _sg(r['r7']['net']), '{:,}'.format(r['picks']), _sg(r['units']), '%+.1f%%' % r['roi']] for r in busy],
                              ['Account', 'Picks last 7 days', '7 day units', 'Graded picks', 'Lifetime units', 'Lifetime ROI']) + '</section>')
    # 5. by league
    lg = []
    for sport in ('NFL', 'NCAAF', 'NBA', 'NCAAB', 'NHL', 'MLB'):
        pool = [(r, r['bs'][sport]) for r in _public(cappers) if isinstance(r.get('bs'), dict) and isinstance(r['bs'].get(sport), list)
                and int(r['bs'][sport][0] or 0) >= 50 and r['bs'][sport][1] is not None]
        if len(pool) < 5:
            continue
        up = sum(1 for _, v in pool if v[1] > 0)
        lead = sorted(pool, key=lambda x: -x[1][1])[:3]
        day = ''
        if yday:
            dp = du = 0
            for i, v in cur.items():
                o = snaps[yday].get(i)
                a, b = v[5].get(sport), (o[5].get(sport) if o else None)
                if a and b and a[0] >= b[0]:
                    dp += a[0] - b[0]
                    du += (a[1] or 0) - (b[1] or 0)
            day = ' Today: %s picks graded, %s units combined.' % ('{:,}'.format(dp), _sg(du))
        page = os.path.join(site, 'sports', _sport_slug(sport) + '.html')
        more = (' <a href="../sports/%s.html">%s research</a>' % (_sport_slug(sport), sport)) if os.path.isfile(page) else ''
        lg.append('<div class="featcard" style="grid-template-columns:1fr"><p><b>' + sport + '</b><br>' + '{:,}'.format(len(pool)) + ' accounts with 50 or more ' + sport + ' picks; '
                  + '%d%%' % round(100 * up / len(pool)) + ' are up in ' + sport + '.' + day + ' Leaders by units: '
                  + ', '.join('%s (%s, %s picks)' % (pl(r['id']), _sg(v[1]), '{:,}'.format(int(v[0]))) for r, v in lead) + '.' + more + '</p></div>')
    if lg:
        sec.append('<section class="panel edcard"><h2>By league</h2><div class="featgrid" style="margin-top:10px">' + ''.join(lg) + '</div></section>')
    # the top of the page: four verified figures and one plain sentence
    up_est = sum(1 for r in est if (r.get('units') or 0) > 0)
    wk = [r['r7'] for r in _public(cappers) if isinstance(r.get('r7'), dict) and r['r7'].get('picks')]
    wk_picks = sum(int(x['picks']) for x in wk)
    wk_units = round(sum(float(x.get('net') or 0) for x in wk), 2)
    lead_bits = []
    if r7:
        b0 = best[0]
        lead_bits.append('The best week on the board: %s, %s units on %d picks, on a lifetime record of %s units.' % (
            pl(b0[0]['id']), _sg(b0[1]['net']), b0[1]['picks'], _sg(b0[0]['units'])))
    if hot:
        lead_bits.append('The longest active win streak is %s straight wins by %s. By chance alone, a record that size at that win rate would produce a run that long %s.' % (
            hot[0][1][1:], hot[0][0], hot[0][4] + ' time' + ('' if hot[0][4] in ('about 1', 'about 1.0') else 's')))
    summary = ('<section class="panel dayhead"><div class="kpis k4">'
               '<div class="kpi"><b>' + '{:,}'.format(len(est)) + '</b><span>Established records (100+ picks)</span></div>'
               '<div class="kpi"><b>' + ('%d%%' % round(100 * up_est / len(est)) if est else 'n/a') + '</b><span>Of them up money, lifetime</span></div>'
               '<div class="kpi"><b>' + '{:,}'.format(wk_picks) + '</b><span>Picks graded, last 7 days of verified history</span></div>'
               '<div class="kpi"><b>' + _sg(wk_units) + '</b><span>Units, all of those picks combined</span></div></div>'
               + ('<p class="daylead">' + ' '.join(lead_bits) + '</p>' if lead_bits else '') + '</section>')
    sec.insert(0, summary)
    weekly = sorted(man.get('weekly') or [], reverse=True)
    wl = ''.join('<li><a href="weekly-%s.html">Week ending %s</a></li>' % (d, datetime.fromisoformat(d).strftime('%B %d, %Y').replace(' 0', ' ')) for d in weekly[:6])
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Today on the board</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Updated through the day</div><h1>Today on the board</h1>\n'
        '<p class="muted">What changed among independently graded handicapper records. Records show a public name when available, otherwise a Watchdog ID. Last update ' + nice + ', ' + stamp + '.</p></div></div>\n'
        '<div class="edstack">\n' + '\n'.join(sec) + '\n'
        + ('<section class="panel edcard"><h2>Weekly report</h2><div class="prose"><ul>' + wl + '</ul></div></section>\n' if wl else '')
        + '<section class="panel edcard"><h2>How to read this page</h2><div class="prose"><ul>'
        '<li>Every number comes from picks posted in public before the game started and graded on the final score at the posted odds, or a reference price when the post had none.</li>'
        '<li>Daily and weekly moves are short samples. They describe what happened. They do not predict the next pick.</li>'
        '<li>Rank is by lifetime units among records with 100 or more graded picks, the same order as the <a href="../cappers.html">rankings</a>.</li></ul></div></section>\n'
        '<section class="ctaband"><div><h2>The full record behind these accounts</h2><p class="muted">Watchdog Pro shows the complete graded log and every breakdown for each account.</p></div><p><a class="btn pro" href="../pricing.html">See Watchdog Pro</a></p></section>\n'
        '</div>\n<p class="muted small">21+. Gambling problem? Call 1 800 GAMBLER.</p>')
    with open(os.path.join(site, 'research', 'today.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', 'Today on the Board: Handicapper Ranking Moves and Streaks | Handicapper Watchdog',
                          'Daily ranking moves, newly graded picks, streaks with the odds of luck, and league notes from independently graded handicapper records.',
                          'https://handicapperwatchdog.com/research/today.html', body))
    _write_weekly(site, meta, cappers, snaps, man, now)
    _write_snap_manifest(site, man)
    return man


def _write_weekly(site, meta, cappers, snaps, man, now):
    """One report per week, written on the first update of each Monday (PT) once a snapshot from 7 days earlier exists.
    Earlier reports are carried forward unchanged."""
    folder = os.path.join(site, 'research')
    for d in list(man.get('weekly') or []):
        data = _carry('research/weekly-%s.html' % d)
        if data:
            try:
                data = _chrome_refresh(data.decode('utf-8')).encode('utf-8')
            except UnicodeDecodeError:
                pass
            with open(os.path.join(folder, 'weekly-%s.html' % d), 'wb') as f:
                f.write(data)
        else:
            man['weekly'].remove(d)
    end = now.date()
    if now.weekday() != 0:
        return
    key = (end - timedelta(days=1)).isoformat()  # the week ending Sunday: end of the previous Sunday to end of this one
    if key in (man.get('weekly') or []):
        return
    start = (end - timedelta(days=8)).isoformat()
    base, cur = snaps.get(start), snaps.get(key)
    if not base or not cur:
        return
    d = _diff(cur, base)
    act = [m for m in d if m[1] > 0]
    if len(act) < 20:
        return
    graded = sum(m[1] for m in act)
    crowd = round(sum(m[2] for m in act), 2)
    sports = {}
    for i, v in cur.items():
        o = base.get(i)
        if not o:
            continue
        for sp, a in v[5].items():
            b = o[5].get(sp)
            if b and a[0] > b[0]:
                s = sports.setdefault(sp, [0, 0.0, 0])
                s[0] += a[0] - b[0]
                s[1] += (a[1] or 0) - (b[1] or 0)
                s[2] += 1
    sp_rows = [[_esc(sp), '{:,}'.format(v[2]), '{:,}'.format(v[0]), _sg(v[1])] for sp, v in sorted(sports.items(), key=lambda kv: -kv[1][0]) if v[0] >= 50][:8]
    big = [m for m in act if m[1] >= 10]
    best = sorted(big, key=lambda m: -m[2])[:5]
    worst = sorted(big, key=lambda m: m[2])[:5]
    life = {i: v for i, v in cur.items()}
    fm = lambda m: [_plink(m[0]), '{:,}'.format(m[1]), _sg(m[2]), '{:,}'.format(life[m[0]][0]), _sg(life[m[0]][1])]
    # win rate trap: winning more often than not this week and still losing units
    trap = 0
    trap_pool = 0
    for m in big:
        o, v = base[m[0]], cur[m[0]]
        w, l = v[3] - o[3], v[4] - o[4]
        if w + l >= 10:
            trap_pool += 1
            if w / (w + l) >= 0.55 and m[2] < 0:
                trap += 1
    top10 = sorted(big, key=lambda m: -m[2])[:10]
    roi_of = {r['id']: _num(r.get('roi')) for r in _public(cappers)}
    rois = sorted(roi_of[m[0]] for m in top10 if roi_of.get(m[0]) is not None)
    med_life = rois[len(rois) // 2] if rois else None
    ups, downs = _rank_moves(cur, base)
    label = datetime.fromisoformat(key).strftime('%B %d, %Y').replace(' 0', ' ')
    since = (datetime.fromisoformat(start) + timedelta(days=1)).strftime('%B %d').replace(' 0', ' ')
    base_day = datetime.fromisoformat(start).strftime('%B %d').replace(' 0', ' ')
    url = 'https://handicapperwatchdog.com/research/weekly-%s.html' % key
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Week ending ' + label + '</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Weekly report</div><h1>The graded week ending ' + label + '</h1>\n'
        '<p class="muted">Every pick graded on the Watchdog board from ' + since + ' to ' + label + ', from pregame public posts.</p></div></div>\n'
        '<div class="edstack">\n'
        '<section class="panel edcard answer"><h2>The week in numbers</h2><div class="prose"><p>'
        + '{:,}'.format(graded) + ' picks from ' + '{:,}'.format(len(act)) + ' accounts were graded. All of them together finished ' + _sg(crowd) + ' units, using the posted odds or a reference price when the post had none. '
        + ('Of the ' + '{:,}'.format(trap_pool) + ' accounts with at least 10 decided picks this week, ' + str(trap) + ' won 55% or more of them and still lost units, mostly because the prices they took paid less than even money. ' if trap_pool else '')
        + ('The ten best weeks belonged to accounts with a median lifetime ROI of ' + '%+.1f%%' % med_life + ', a reminder that one week is a small sample. ' if med_life is not None else '')
        + '</p></div></section>\n'
        + ('<section class="panel"><div class="ph"><h2 style="font-size:18px">By league</h2><span class="muted small">Leagues with 50 or more graded picks this week</span></div>'
           + _mover_table(sp_rows, ['League', 'Accounts', 'Picks graded', 'Combined units']) + '</section>\n' if sp_rows else '')
        + '<section class="panel"><div class="ph"><h2 style="font-size:18px">Best and worst weeks</h2><span class="muted small">Accounts with 10 or more picks graded this week</span></div>'
        '<div class="g2" style="gap:12px">' + _mover_table([fm(m) for m in best], ['Best week', 'Picks', 'Week units', 'Lifetime picks', 'Lifetime units'])
        + _mover_table([fm(m) for m in worst], ['Worst week', 'Picks', 'Week units', 'Lifetime picks', 'Lifetime units']) + '</div></section>\n'
        + ('<section class="panel"><div class="ph"><h2 style="font-size:18px">Biggest ranking moves</h2><span class="muted small">Established records, ranked by lifetime units</span></div>'
           '<div class="g2" style="gap:12px">' + _mover_table(ups, ['Climbed', 'Rank', 'Picks this week', 'Week units']) + _mover_table(downs, ['Dropped', 'Rank', 'Picks this week', 'Week units']) + '</div></section>\n' if ups or downs else '')
        + '<section class="panel edcard"><h2>Method</h2><div class="prose"><ul>'
        '<li>Change between the public board at the end of ' + base_day + ' and at the end of ' + label + ' (Pacific time). Accounts new this week are not in the account tables.</li>'
        '<li>A pick counts only if it was posted in public before the game started. It is graded on the final score, one unit risked at the posted odds, or a reference price when the post had none.</li>'
        '<li>One week is a short sample. Nothing here predicts the next pick or is betting advice. See <a href="do-hot-handicappers-stay-hot.html">do hot handicappers stay hot</a> and <a href="roi-and-sample-size.html">ROI and sample size</a>.</li></ul></div></section>\n'
        + _research_paths(cappers, kind='best') +
        '</div>\n<p class="muted small">21+. Gambling problem? Call 1 800 GAMBLER.</p>')
    with open(os.path.join(folder, 'weekly-%s.html' % key), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', 'Handicapper Report: Week Ending %s' % label,
                          '%s picks graded from %s public handicapper accounts in the week ending %s: league results, best and worst weeks, ranking moves.' % ('{:,}'.format(graded), '{:,}'.format(len(act)), label),
                          url, body))
    os.makedirs(SNAP_CACHE, exist_ok=True)
    with open(os.path.join(folder, 'weekly-%s.html' % key), 'rb') as src, open(os.path.join(SNAP_CACHE, 'research_weekly-%s.html' % key), 'wb') as dst:
        dst.write(src.read())
    man['weekly'] = sorted(set(man.get('weekly') or []) | {key})


_C_ACT, _C_NEED = '#3f86d8', '#d07a2c'  # validated pair (dark surface #101a2a): blue = actual / positive, orange = needed / negative


def _svg_winrate(rows):
    """Dot plot: actual win rate vs the win rate the prices required, one row per price band."""
    W, rh, left, right, top = 640, 34, 128, 24, 30
    H = top + rh * len(rows) + 30
    lo, hi = 20, 80
    x = lambda v: left + (W - left - right) * (max(lo, min(hi, v)) - lo) / (hi - lo)
    g = ['<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="Actual win rate compared with the win rate needed to break even, by price band">' % (W, H)]
    for t in range(lo, hi + 1, 10):
        g.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" class="cg"/><text x="%.1f" y="%d" class="ct" text-anchor="middle">%d%%</text>' % (x(t), x(t), top - 8, H - 26, x(t), H - 10, t))
    for i, r in enumerate(rows):
        y = top + rh * i + rh / 2
        a, n = r['win'], r['need']
        g.append('<text x="%d" y="%.1f" class="cl" text-anchor="end">%s</text>' % (left - 10, y + 4, _esc(r['label'])))
        g.append('<line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f" class="cs"/>' % (x(min(a, n)), x(max(a, n)), y, y))
        g.append('<g><title>%s: needed %.1f%%</title><circle cx="%.1f" cy="%.1f" r="6" fill="%s" class="cr"/></g>' % (_esc(r['label']), n, x(n), y, _C_NEED))
        g.append('<g><title>%s: won %.1f%% of %s decided picks</title><circle cx="%.1f" cy="%.1f" r="6" fill="%s" class="cr"/></g>' % (_esc(r['label']), a, '{:,}'.format(r['dec']), x(a), y, _C_ACT))
    g.append('</svg>')
    return ''.join(g)


def _svg_roi(rows, aria='Return on investment by price band', W=640, left=128):
    """Bars from zero: ROI by price band. Blue up, orange down, every bar labeled with its value."""
    rh, right, top = 34, 70, 14
    H = top + rh * len(rows) + 14
    m = max(6.0, max(abs(r['roi']) for r in rows))
    mid = left + (W - left - right) / 2
    sc = (W - left - right) / 2 / m
    g = ['<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="%s">' % (W, H, _esc(aria)),
         '<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" class="cz"/>' % (mid, mid, top - 4, H - 8)]
    for i, r in enumerate(rows):
        y = top + rh * i + 7
        w = abs(r['roi']) * sc
        x0 = mid if r['roi'] >= 0 else mid - w
        g.append('<text x="%d" y="%.1f" class="cl" text-anchor="end">%s</text>' % (left - 10, y + 14, _esc(r['label'])))
        g.append('<g><title>%s: %+.1f%% ROI on %s picks</title><rect x="%.1f" y="%.1f" width="%.1f" height="20" rx="4" fill="%s"/></g>' % (
            _esc(r['label']), r['roi'], '{:,}'.format(r['n']), x0, y, max(w, 2), _C_ACT if r['roi'] >= 0 else _C_NEED))
        tx = mid + w + 8 if r['roi'] >= 0 else mid - w - 8
        g.append('<text x="%.1f" y="%.1f" class="cv" text-anchor="%s">%+.1f%%</text>' % (tx, y + 14, 'start' if r['roi'] >= 0 else 'end', r['roi']))
    g.append('</svg>')
    return ''.join(g)


def _write_odds_report(site, meta, nice, org, cappers, link_ids=None):
    """Research: how the price a handicapper takes decides whether a win rate makes money. Aggregates only."""
    od = meta.get('odds_study') or {}
    bands = od.get('bands') or {}
    rows, tail = [], None
    for label, _, _ in PRICE_BANDS:
        v = bands.get(label)
        if not v or v[1] + v[2] < 100:
            continue
        dec = v[1] + v[2]
        risked = float(v[4]) if len(v) > 4 and v[4] else float(dec)
        r = {'label': label, 'n': v[0], 'dec': dec, 'win': 100 * v[1] / dec, 'need': 100 * v[3] / dec, 'roi': 100 * v[5] / risked}
        if label == '+250 or longer':
            tail = r
            continue
        rows.append(r)
    accts = od.get('accts') or []
    if len(rows) < 5 or len(accts) < 50:
        return False
    heavy = rows[0]
    std = next((r for r in rows if r['label'] == '-105 to -120'), None)
    trap = [a for a in accts if a[1] >= 52.4 and a[3] < 0]
    trap_fav = [a for a in trap if a[2] > 52.4]
    above = [a for a in accts if a[1] > a[2]]
    above_up = sum(1 for a in above if a[3] > 0)
    below = [a for a in accts if a[1] <= a[2]]
    below_up = sum(1 for a in below if a[3] > 0)
    under50_up = sum(1 for a in accts if a[1] < 50 and a[3] > 0)
    total = sum(r['n'] for r in rows)
    pct = lambda a, b: '%d%%' % round(100 * a / b) if b else 'n/a'
    url = 'https://handicapperwatchdog.com/research/odds-and-profit.html'
    built = str(meta.get('built_at') or '')[:10]
    ldj = json.dumps({'@context': 'https://schema.org', '@type': 'Article', 'headline': 'Why a 70% win rate can lose money', 'url': url,
                      'dateModified': built, 'author': org, 'publisher': org, 'isBasedOn': 'https://handicapperwatchdog.com/data/index.json'}).replace('<', '\\u003c')
    trows = ''.join('<tr><td class="l">%s</td><td>%s</td><td>%.1f%%</td><td>%.1f%%</td><td>%+.1f pts</td><td>%+.1f%%</td></tr>' % (
        _esc(r['label']), '{:,}'.format(r['n']), r['win'], r['need'], r['win'] - r['need'], r['roi']) for r in rows)
    lead = ('Picks priced at %s won %.1f%% of the time and still lost money: %+.1f%% ROI, because those prices needed %.1f%% wins to break even. '
            % (heavy['label'], heavy['win'], heavy['roi'], heavy['need']))
    if std:
        lead += ('At standard spread and total prices (%s) the same crowd won %.1f%% against %.1f%% needed, %+.1f%% ROI. '
                 % (std['label'], std['win'], std['need'], std['roi']))
    lead += 'Win rate alone says almost nothing. Win rate against the price says nearly everything.'
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Odds and profit</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Watchdog research</div><h1>Why a 70% win rate can lose money</h1>\n'
        '<p class="muted">' + '{:,}'.format(total) + ' independently graded public picks, grouped by the price the handicapper took. Recounted at each site update. Last update ' + nice + '.</p></div></div>\n'
        '<div class="edstack">\n'
        '<section class="panel edcard answer"><h2>The finding</h2><div class="prose"><p>' + lead + '</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">Win rate against the win rate the price required</h2></div><div class="pb">'
        '<div class="chartkey"><span><i style="background:' + _C_ACT + '"></i>Actual win rate</span><span><i style="background:' + _C_NEED + '"></i>Needed to break even</span></div>'
        + '<div class="chartwrap">' + _svg_winrate(rows) + '</div>' + '<p class="muted small" style="margin:8px 0 0">Pushes are left out of win rates. Needed win rate is the average break even rate implied by each price used.</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">Return on investment by price</h2><span class="muted small">Units won divided by priced units risked</span></div><div class="pb">'
        + '<div class="chartwrap">' + _svg_roi(rows) + '</div>' + '</div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">The numbers</h2></div><div class="tw"><table class="mini"><thead><tr><th class="l">Price taken</th><th>Picks</th><th>Won</th><th>Needed</th><th>Edge</th><th>ROI</th></tr></thead><tbody>'
        + trows + '</tbody></table></div></section>\n'
        '<section class="panel edcard"><h2>What it means for a handicapper&rsquo;s record</h2><div class="prose"><p>Across ' + '{:,}'.format(len(accts))
        + ' accounts with at least 100 decided, priced picks:</p><ul>'
        '<li><b>' + str(len(trap)) + (' account wins' if len(trap) == 1 else ' accounts win') + ' 52.4% or more and ' + ('is' if len(trap) == 1 else 'are') + ' still down money.</b> 52.4% is the break even rate at the standard minus 110. '
        + str(len(trap_fav)) + ' of them took prices that needed more than that.</li>'
        + (('<li><b>' + str(under50_up) + (' account wins less than half of its picks and is up money</b>' if under50_up == 1 else ' accounts win less than half their picks and are up money</b>') + ', because of the plus money prices taken.</li>') if under50_up else '') +
        '<li>Of the ' + str(len(above)) + ' accounts that beat the win rate their own prices required, ' + pct(above_up, len(above)) + ' are up money. Of the '
        + str(len(below)) + ' that did not, ' + pct(below_up, len(below)) + ' are up.</li></ul>'
        '<p>So the question to ask about any record is not how often it wins. It is whether it wins more often than its prices require, over enough picks to matter. Every Watchdog profile shows the win rate needed at that account&rsquo;s own prices next to the win rate it achieved.</p></div></section>\n'
        '<section class="panel edcard"><h2>Method and limits</h2><div class="prose"><ul>'
        '<li>Source: the full graded history of every account whose history reproduces its headline record, the same history Watchdog Pro members see. Picks were posted in public before the start and graded on the final score at the posted price, or a reference price when the post had none, one unit risked.</li>'
        '<li>Price bands use the posted American odds, or the reference price when the post had none. Picks with no price at all, and prices between minus 100 and plus 100, are left out.</li>'
        + ('<li>Picks priced at plus 250 or longer (' + '{:,}'.format(tail['n']) + ' picks) are left out of the charts. An audit on November 3, 2026 compared every price of plus 150 or longer with the market price when it was posted and with the original post: 278 picks whose stored price did not match the bet (mostly player props, futures and combined bets read as a team moneyline) are now held out of every public record until reviewed, with their original posts and grades preserved. Many remaining long shots are in leagues with no market price to check against, so the band stays out until that check is complete.</li>' if tail else '')
        + '<li>These are accounts that post in public on the platforms Watchdog monitors, not all bettors. Results describe the past. They are not a prediction or betting advice.</li></ul></div></section>\n'
        + _research_paths(cappers, kind='worst', link_ids=link_ids) +
        '</div>\n<p class="muted small">Updated ' + nice + '. 21+. Gambling problem? Call 1 800 GAMBLER.</p>\n'
        '<script type="application/ld+json">' + ldj + '</script>')
    with open(os.path.join(site, 'research', 'odds-and-profit.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', 'Why a 70% Win Rate Can Lose Money: Handicapper Odds and ROI | Handicapper Watchdog',
                          'How the odds a handicapper takes decide profit. %s graded public picks by price: win rate, break even rate and ROI.' % '{:,}'.format(total),
                          url, body))
    return True

def sport_study(cappers):
    """Per sport totals over every published account (an account counts in a sport once it has 5 graded picks there)."""
    agg = {}
    for c in _public(cappers):
        for sp, v in (c.get('bs') or {}).items():
            if not isinstance(v, list) or len(v) < 5 or v[1] is None:
                continue
            m = re.fullmatch(r'(\d+)-(\d+)(?:-(\d+))?', str(v[4] or ''))
            if not m:
                continue
            a = agg.setdefault(sp, [0, 0, 0, 0, 0.0, 0, 0])  # picks, w, l, p, units, accounts 50+, of them up
            a[0] += int(v[0] or 0)
            a[1] += int(m[1])
            a[2] += int(m[2])
            a[3] += int(m[3] or 0)
            a[4] += float(v[1])
            if int(v[0] or 0) >= 50:
                a[5] += 1
                a[6] += float(v[1]) > 0
    rows, rest = [], [0, 0, 0, 0, 0.0, 0, 0]
    for sp, a in agg.items():
        if a[1] + a[2] >= 1000:
            rows.append(dict(label=sp, n=a[0], w=a[1], l=a[2], p=a[3], units=a[4], accts=a[5], up=a[6]))
        else:
            rest = [x + y for x, y in zip(rest, a)]
    if rest[1] + rest[2] >= 100:
        rows.append(dict(label='Other leagues', n=rest[0], w=rest[1], l=rest[2], p=rest[3], units=rest[4], accts=rest[5], up=rest[6], other=True))
    for r in rows:
        dec = r['w'] + r['l']
        r['win'], r['roi'] = 100 * r['w'] / dec, 100 * r['units'] / dec
    rows.sort(key=lambda r: (r.get('other', False), -r['roi']))
    return rows


def _write_sport_report(site, meta, nice, org, cappers, link_ids=None):
    """Research: which sports public handicappers make or lose money on. Aggregates only, no account named."""
    rows = sport_study(cappers)
    main = [r for r in rows if not r.get('other')]
    if len(main) < 4:
        return False
    total = sum(r['n'] for r in rows)
    graded = int(meta.get('graded_picks') or 0)
    up = [r for r in main if r['roi'] > 0]
    down = [r for r in main if r['roi'] <= 0]
    lst = lambda rs: ', '.join('%s %+.1f%%' % (_esc(r['label']), r['roi']) for r in rs)
    lead = ''
    if up:
        lead += 'Public picks made money in %s (%s). ' % (' and '.join(_esc(r['label']) for r in up) if len(up) <= 2 else 'these sports', lst(up))
    if down:
        lead += 'They lost money in %s (%s). ' % (' and '.join(_esc(r['label']) for r in down) if len(down) <= 2 else 'every other major sport', lst(down))
    ranked = [r for r in main if r['accts'] >= 10]
    best = max(ranked, key=lambda r: r['up'] / r['accts'])
    worst = min(ranked, key=lambda r: r['up'] / r['accts'])
    pct = lambda a, b: '%d%%' % round(100 * a / b) if b else 'n/a'
    url = 'https://handicapperwatchdog.com/research/sports.html'
    built = str(meta.get('built_at') or '')[:10]
    ldj = json.dumps({'@context': 'https://schema.org', '@type': 'Article', 'headline': 'Which sports do handicappers win and lose money on?', 'url': url,
                      'dateModified': built, 'author': org, 'publisher': org, 'isBasedOn': 'https://handicapperwatchdog.com/data/index.json'}).replace('<', '\\u003c')
    trows = ''.join('<tr><td class="l">%s</td><td>%+.1f%%</td><td>%+.1f</td><td>%.1f%%</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        _esc(r['label']) if r.get('other') else '<a href="../sports/%s.html">%s</a>' % (_sport_slug(r['label']), _esc(r['label'])),
        r['roi'], r['units'], r['win'], '{:,}'.format(r['n']), '%d-%d%s' % (r['w'], r['l'], '-%d' % r['p'] if r['p'] else ''),
        '{:,}'.format(r['accts']), pct(r['up'], r['accts']) if r['accts'] else 'n/a') for r in rows)
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Results by sport</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Watchdog research</div><h1>Which sports do handicappers win and lose money on?</h1>\n'
        '<p class="muted">' + '{:,}'.format(total) + ' independently graded public picks, totaled by sport. Recounted at each site update. Last update ' + nice + '.</p></div></div>\n'
        '<div class="edstack">\n'
        '<section class="panel edcard answer"><h2>The finding</h2><div class="prose"><p>' + lead + '</p><p>Every major sport landed within a few points of break even. '
        'No sport makes the average public pick a meaningful winner, and the gap between sports is far smaller than the gap between individual records inside each one.</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">Return on investment by sport</h2><span class="muted small">Units won divided by wins plus losses</span></div><div class="pb">'
        '<div class="chartwrap" style="overflow:visible">' + _svg_roi(main, 'Return on investment by sport', 440, 84).replace('class="chart"', 'class="chart" style="min-width:0;max-width:560px"', 1) + '</div></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">The numbers</h2></div><div class="tw"><table class="mini"><thead><tr><th class="l">Sport</th><th>ROI</th><th>Units</th><th>Won</th><th>Picks</th><th>Record</th><th>Accounts with 50+ picks</th><th>Of them up</th></tr></thead><tbody>'
        + trows + '</tbody></table></div></section>\n'
        '<section class="panel edcard"><h2>What it means if you buy picks</h2><div class="prose"><ul>'
        '<li><b>' + pct(best['up'], best['accts']) + ' of handicappers with 50 or more ' + _esc(best['label']) + ' picks are up in ' + _esc(best['label'])
        + '</b>, the best share of any major sport. In ' + _esc(worst['label']) + ' it is ' + pct(worst['up'], worst['accts']) + '.</li>'
        '<li>A seller who is up overall can still be losing in the sport you care about. Every Watchdog profile splits the record by sport, so check the sport you plan to bet before you pay.</li>'
        '<li>Win rate alone means little, because the win rate needed depends on the price taken. At minus 110 it is 52.4%; on moneylines it moves with every price. See <a href="odds-and-profit.html">why a 70% win rate can lose money</a>.</li>'
        '<li>A small edge for the crowd is not an edge for any one seller. See <a href="do-hot-handicappers-stay-hot.html">do hot handicappers stay hot</a> before trusting a hot run in any sport.</li></ul></div></section>\n'
        '<section class="panel edcard"><h2>Method and limits</h2><div class="prose"><ul>'
        '<li>Source: the per sport records of every public account Watchdog grades. An account counts in a sport once it has at least 5 graded picks there. That covers ' + '{:,}'.format(total) + ' of ' + '{:,}'.format(graded) + ' graded picks; the rest are accounts with only a handful of picks in a sport.</li>'
        '<li>Picks were posted in public before the start and graded on the final score at the posted price, or a reference price when the post had none, one unit risked. ROI is units won divided by wins plus losses. Pushes are left out of win rates.</li>'
        '<li>Sports with fewer than 1,000 decided picks are combined as other leagues and left out of the chart.</li>'
        '<li>These are accounts that post in public on the platforms Watchdog monitors, not all bettors. Results describe the past. They are not a prediction or betting advice.</li></ul></div></section>\n'
        + _research_paths(cappers, kind='largest', link_ids=link_ids) +
        '</div>\n<p class="muted small">Updated ' + nice + '. 21+. Gambling problem? Call 1 800 GAMBLER.</p>\n'
        '<script type="application/ld+json">' + ldj + '</script>')
    with open(os.path.join(site, 'research', 'sports.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', 'Which Sports Do Handicappers Lose Money On? Results by Sport | Handicapper Watchdog',
                          'Public handicapper results by sport: %s graded picks across NFL, NCAAF, NBA, NHL, MLB and NCAAB with ROI and share of accounts up.' % '{:,}'.format(total),
                          url, body))
    return True


def _roi_luck_html(cappers, pct):
    lk = _luck_study(cappers)
    rows = ''.join('<tr><td class="l">%s picks</td><td>%+.1f%% to %+.1f%%</td></tr>' % ('{:,}'.format(n), mu - w, mu + w) for n, mu, w in lk['band'])
    share = lambda k: ('%.1f%%' % (100.0 * lk[k] / lk['est'])) if lk['est'] else 'n/a'
    return ('<section class="panel"><div class="ph"><h2 style="font-size:18px">How far luck alone can move ROI</h2>'
            '<span class="muted small">A bettor with no edge at minus 110, 95 times in 100</span></div><div class="tw"><table class="mini"><thead><tr><th class="l">Record size</th><th>ROI range from luck alone</th></tr></thead><tbody>'
            + rows.replace('%', '%%') + '</tbody></table></div><div class="pb prose"><p>A bettor who picks at random and always pays minus 110 expects %.1f%% ROI. '
            'The table shows where 95%% of such records land. At 30 picks the range is so wide that a random picker can show a big profit; '
            'it takes several hundred picks before luck stops explaining a strong number.</p>'
            '<p>Of the %s accounts on the board with 100 or more graded picks, %s (%s) are above that luck range for their size, and %s (%s) are below it. '
            'With no skill at all, about 2.5%% would land above by chance. Plus money bettors swing more than this, so for them the range is wider still.</p></div></section>\n') % (
        lk['mu'], '{:,}'.format(lk['est']), '{:,}'.format(lk['above']), share('above'), '{:,}'.format(lk['below']), share('below'))


def _luck_study(cappers):
    """Luck band for a coin flip bettor at minus 110 (win +0.909, lose 1 unit), and how many established records clear it (30 Nov 2026)."""
    mu = 0.5 * (100 / 110.0) - 0.5
    sd = (0.5 * (100 / 110.0) ** 2 + 0.5 - mu * mu) ** 0.5
    band = [(n, 100 * mu, 196 * sd / n ** 0.5) for n in (30, 50, 100, 250, 500, 1000)]
    est = [c for c in cappers if c.get('roi') is not None and (c.get('picks') or 0) >= 100]
    dec = lambda c: max(1, (c.get('w') or 0) + (c.get('l') or 0)) if c.get('w') is not None else c['picks']  # ROI leaves pushes out, so the band uses decided picks
    above = [c for c in est if c['roi'] > 100 * mu + 196 * sd / dec(c) ** 0.5]
    below = [c for c in est if c['roi'] < 100 * mu - 196 * sd / dec(c) ** 0.5]
    return {'mu': 100 * mu, 'band': band, 'est': len(est), 'above': len(above), 'below': len(below)}


def _write_research(site, meta, cappers, link_ids=None):
    """Original research rebuilt from the live board at every build, so every number is current and recountable."""
    st = _research_stats(cappers)
    if not st['rows']:
        return
    folder = os.path.join(site, 'research')
    os.makedirs(folder, exist_ok=True)
    built = str(meta.get('built_at') or '')[:10] or datetime.now(timezone.utc).date().isoformat()
    nice = time.strftime('%B %d, %Y', time.strptime(built, '%Y-%m-%d')).replace(' 0', ' ')
    pct = lambda v: '' if v is None else '%d%%' % round(v * 100)
    sg = lambda v: '' if v is None else ('%+.1f%%' % v)
    org = publisher.ref()
    url = 'https://handicapperwatchdog.com/research/roi-and-sample-size.html'
    b = st['bands']
    lk = _luck_study(cappers)
    small = b[0]
    big = next((x for x in reversed(b) if x['n'] >= 50), b[-1])  # a band of a dozen accounts is too thin to quote
    trows = ''.join('<tr><td class="l">%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s to %s</td><td>%s</td></tr>' % (
        x['label'], '{:,}'.format(x['n']), pct(x['up']), sg(x['med']), sg(x['p10']), sg(x['p90']), pct(x['wild'])) for x in b if x['n'])
    srows = ''.join('<tr><td class="l">%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s to %s</td></tr>' % (
        _esc(sp), n, pct(up), sg(m), sg(a), sg(z)) for sp, n, up, m, a, z in st['sports'][:8])
    ldj = json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'Article', 'headline': "How much does a handicapper's ROI mean after 30 picks?", 'url': url, 'dateModified': built,
         'author': org, 'publisher': org, 'isBasedOn': 'https://handicapperwatchdog.com/data/index.json'}]})  # Dataset item dropped 2026-11-24 (no license chosen; GSC warning).replace('<', '\\u003c')
    body = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">ROI and sample size</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Watchdog research</div><h1>How much does a handicapper&rsquo;s ROI mean after 30 picks?</h1>\n'
        '<p class="muted">Every independently graded account on the board, grouped by how many picks it has. Recounted from the live board at each site update. Last update ' + nice + '.</p></div></div>\n'
        '<div class="edstack">\n'
        '<section class="panel edcard answer"><h2>The finding</h2><div class="prose"><p>Small samples swing wildly. Among accounts with 20 to 49 graded picks, '
        + pct(small['wild']) + ' show an ROI beyond plus or minus 20%, and the middle 80% runs from ' + sg(small['p10']) + ' to ' + sg(small['p90'])
        + '. Among accounts with ' + big['label'] + ', ' + pct(big['wild']) + ' are that extreme and the middle 80% narrows to ' + sg(big['p10']) + ' to ' + sg(big['p90'])
        + '. A big ROI on a short record mostly measures luck, not skill.</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">ROI by sample size</h2></div><div class="tw"><table class="mini"><thead><tr><th class="l">Graded picks</th><th>Accounts</th><th>Up money</th><th>Median ROI</th><th>Middle 80% of ROI</th><th>ROI beyond &plusmn;20%</th></tr></thead><tbody>'
        + trows + '</tbody></table></div></section>\n'
        + _roi_luck_html(cappers, pct) +
        '<section class="panel edcard"><h2>Win rate is not the same as profit</h2><div class="prose"><p>Of ' + '{:,}'.format(st['est'])
        + ' accounts with 100 or more graded picks, ' + str(st['win_down']) + ' win at least 52.4% of their bets and are still down money, and ' + str(st['lose_up'])
        + ' win less than half of their bets and are up. Odds decide that: a record built on favorites needs a higher win rate to profit, and plus money bettors can lose more often than not and still come out ahead. Judge a record by units and ROI at the posted odds, not by wins and losses alone.</p></div></section>\n'
        '<section class="panel"><div class="ph"><h2 style="font-size:18px">By sport, accounts with 50 or more picks in that sport</h2></div><div class="tw"><table class="mini"><thead><tr><th class="l">Sport</th><th>Accounts</th><th>Up money</th><th>Median ROI</th><th>Middle half of ROI</th></tr></thead><tbody>'
        + srows + '</tbody></table></div></section>\n'
        '<section class="panel edcard"><h2>Method and limits</h2><div class="prose"><ul>'
        '<li>Source: the public Watchdog board (<a href="../data/index.json">data/index.json</a>), ' + '{:,}'.format(st['rows']) + ' accounts with graded picks. Anyone can recount these numbers from that file.</li>'
        '<li>A pick counts only if it was posted in public before the game started, graded against the final score at the odds posted. Held, duplicate and unreviewed picks are excluded.</li>'
        '<li>These are accounts that post picks in public on the platforms Watchdog monitors. They are not a random sample of all bettors, and accounts that stop posting keep their record in the data.</li>'
        '<li>Past results are not predictions. Nothing here is betting advice.</li></ul></div></section>\n'
        + _research_paths(cappers, kind='busiest', link_ids=link_ids) +
        '<section class="ctaband"><div><h2>Check a record yourself</h2><p class="muted">Sort the free rankings by sample size, units and ROI.</p></div><p><a class="btn" href="../cappers.html">Open the rankings</a> <a class="btn pro" href="../pricing.html">Watchdog Pro</a></p></section>\n'
        '</div>\n<p class="muted small">Updated ' + nice + '. 21+. Gambling problem? Call 1 800 GAMBLER.</p>\n'
        '<script type="application/ld+json">' + ldj + '</script>')
    faq = [
        ('How many picks before a handicapper record is reliable?',
         'At least a few hundred. At standard minus 110 prices, pure luck can move a 100 pick record about %.0f points of ROI either way, '
         'and a 500 pick record still about %.0f points. Under 100 picks, a big ROI says very little.' % (lk['band'][2][2], lk['band'][4][2])),
        ('What is a good ROI for a sports handicapper?',
         'Anything reliably above zero after the price is good. The median account with %s sits at %s ROI, so a long record a few points above break even '
         'is already better than most. %s' % (big['label'], sg(big['med']), ('None of those accounts shows an ROI beyond plus or minus 20%.' if not big['wild'] else
         'Only %s of those accounts show an ROI beyond plus or minus 20%%.' % pct(big['wild'])))),
        ('Why can a handicapper with a winning record lose money?',
         'Because of the odds. A record built on favorites must win more than half its bets to break even. Of %s accounts with 100 or more graded picks, '
         '%s win at least 52.4%% of their bets and are still down money.' % ('{:,}'.format(st['est']), st['win_down'])),
    ]
    body += ('<script type="application/ld+json">' + json.dumps({'@context': 'https://schema.org', '@type': 'FAQPage', 'url': url, 'mainEntity': [
        {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}).replace('<', '\\u003c') + '</script>')
    body = body.replace('<section class="panel edcard"><h2>Method and limits</h2>', '<section class="panel edcard"><h2>Common questions</h2><div class="prose">' + ''.join(
        '<h3 style="font-size:16px;margin:14px 0 4px">%s</h3><p>%s</p>' % (_esc(q), _esc(a)) for q, a in faq) + '</div></section>\n'
        '<section class="panel edcard"><h2>Method and limits</h2>', 1)
    title = 'Handicapper ROI and Sample Size: What the Data Shows | Handicapper Watchdog'
    desc = 'How ROI spreads by sample size across %s independently graded handicapper accounts. Short records swing wildly. Updated from live data.' % '{:,}'.format(st['rows'])
    with open(os.path.join(folder, 'roi-and-sample-size.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', title, desc, url, body))
    persisted = _write_persist(site, meta, nice, org, cappers, link_ids=link_ids)
    man = _write_today(site, meta, cappers, link_ids=link_ids)
    odds_ok = _write_odds_report(site, meta, nice, org, cappers, link_ids=link_ids)
    sports_ok = _write_sport_report(site, meta, nice, org, cappers, link_ids=link_ids)
    weeks = sorted(man.get('weekly') or [], reverse=True)
    # RESEARCH_STATIC_1205: four dated research pages (Dec 5 2026 snapshot, method and limits on each page) shipped as files
    _rs = os.path.join(HERE, 'research_static')
    if os.path.isdir(_rs):
        os.makedirs(os.path.join(site, 'research'), exist_ok=True)
        for _n in os.listdir(_rs):
            src = os.path.join(_rs, _n)
            dst = os.path.join(site, 'research', _n)
            if _n.endswith('.html'):
                with open(src, encoding='utf-8') as report:
                    html = _chrome_refresh(_research_navigation(report.read()))
                if _n == 'state-of-records.html':
                    html = study_share.state_of_records(html, site, share_cards if SHARE_CARDS else None)
                elif _n == 'state-of-sports-handicapping-2027.html':
                    html = study_share.state_2027(html, site, share_cards if SHARE_CARDS else None)
                with open(dst, 'w', encoding='utf-8', newline='\n') as out:
                    out.write(html)
            else:
                shutil.copy(src, dst)
    tools_url = 'https://handicapperwatchdog.com/research/tools.html'
    tools_faq = (
        ('How do I calculate break-even win rate from American odds?',
         'For negative American odds such as -110, divide the absolute odds by the odds plus 100 (110 / 210 = 52.38%). For positive odds such as +150, divide 100 by the odds plus 100 (100 / 250 = 40.0%).'),
        ('How much do I need to bet to cover a pick service subscription fee?',
         'Divide the monthly subscription fee by expected monthly profit in units. For example, a $100 monthly fee requires +2.0 units of net profit at $50 per unit just to break even before any edge of your own.'),
        ('Why does a small winning sample not prove a handicapper has an edge?',
         'At standard -110 pricing, binomial variance easily swings a 50 or 100 pick record by double digits in ROI. Check the 95% confidence interval and p-value before treating a short streak as skill.'),
    )
    tools_ld = _ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'WebApplication', '@id': tools_url + '#app', 'name': 'Betting Research Tools', 'url': tools_url,
         'description': 'Interactive sports betting calculators for implied probability, expected value, risk and drawdowns, sample size evidence and subscription fee break-even math.',
         'applicationCategory': 'UtilitiesApplication', 'operatingSystem': 'Any', 'isAccessibleForFree': True,
         'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'USD'}, 'publisher': org},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Research', 'item': 'https://handicapperwatchdog.com/research/'},
            {'@type': 'ListItem', 'position': 3, 'name': 'Betting research tools', 'item': tools_url}]},
        {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in tools_faq]}]})
    tools_body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Research</a><span aria-hidden="true">/</span><span aria-current="page">Research tools</span></nav>
<div id="lab"><div class="eyebrow">Watchdog research</div>
<h1>Betting research tools</h1>
<p class="muted">Interactive calculators to test prices, expected value, drawdowns, sample sizes and pick subscription fees. All examples are hypothetical. You can lose your entire stake.</p>
<nav aria-label="Research tools"></nav><section aria-label="Selected tool"></section>
<noscript><p>Enable JavaScript to run the interactive calculators above, or use the formulas and guides below. <a href="../learn/">Read all betting guides</a>.</p></noscript>
</div>
<div class="edstack" style="margin-top:24px">
<section class="panel edcard" id="fees"><h2>What each calculator checks</h2><div class="prose">
<ul>
<li><b>Odds and break-even win rate:</b> Convert American, decimal and fractional odds into implied win probability and sportsbook hold (vig). Standard -110 lines on both sides carry a 4.55% hold and require a 52.38% win rate to break even. See <a href="../learn/break-even-win-rate.html">break-even win rate math</a>.</li>
<li><b>Expected value (EV):</b> Compare your estimated win probability against the posted price to see whether a wager has positive or negative long-run expectation per unit risked.</li>
<li><b>Variance, risk and drawdowns:</b> Even a genuinely profitable bettor experiences extended losing runs. Model expected peak-to-trough swings across a season before choosing a unit size. See <a href="../learn/variance-and-risk.html">how a winning record can hide a painful drawdown</a>.</li>
<li><b>Sample size and statistical evidence:</b> Test whether a claimed win-loss record sits inside what random coin flips produce at 95% confidence, or open our standalone <a href="../luck-calculator.html">lucky or good calculator</a>.</li>
<li><b>Subscription fee break-even (#fees):</b> Add a monthly pick service fee onto your real betting volume and unit size to see the true ROI needed just to pay back the subscription before earning a dollar. Compare real fee math in our <a href="state-of-sports-handicapping-2027.html">2027 State of Sports Handicapping study</a> and <a href="../reviews/compare-paid-pick-services.html">paid pick service comparison</a>.</li>
</ul>
<p>Looking for live graded numbers instead of hypotheticals? Explore the <a href="../cappers.html">established handicapper rankings</a>, <a href="roi-and-sample-size.html">ROI and sample size study</a>, <a href="favorites-vs-underdogs.html">favorites vs underdogs data</a> and <a href="../learn/sportsbook-restrictions.html">sportsbook limits guide</a>.</p>
</div></section>
<section class="panel edcard"><h2>Common questions</h2><div class="faqs">''' + ''.join(
        '<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(a)) for q, a in tools_faq) + '''</div></section>
</div>''' + tools_ld + '''<script src="../research_math.js"></script><script src="../research_tools.js"></script>'''
    tools_page = _document(1, 'research/', 'Betting Research Tools | Handicapper Watchdog',
                           'Interactive calculators to test betting odds, expected value, drawdowns, statistical sample sizes and pick subscription fee break-even math.',
                           tools_url, tools_body)
    tools_page = tools_page.replace('</head>', '<link rel="stylesheet" href="../research_tools.css"></head>')
    with open(os.path.join(folder, 'tools.html'), 'w', encoding='utf-8') as f:
        f.write(tools_page)
    hub = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><span aria-current="page">Research</span></nav>\n'
        '<div class="pagehead"><div><div class="eyebrow">Research</div><h1>Watchdog research</h1>\n'
        '<p class="muted">Original findings from independently graded public picks. Each page is rebuilt from the live board, with the method and limits stated.</p><a class="btn" href="tools.html">Open research tools →</a> <a class="btn ghost" href="../media.html">Cite our data</a></div></div>\n'
        '<h2 class="hubh">Original analysis</h2>\n<section class="featgrid" style="margin-bottom:18px">' +
        '<a class="featcard" href="state-of-sports-handicapping-2027.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>2027 State of Sports Handicapping</b><br>Who was ahead, whether hot starts lasted, and what sellers say about refunds.</p></a>\n' +
        ('<a class="featcard" href="odds-and-profit.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Why a 70% win rate can lose money</b><br>How the price a handicapper takes decides profit, across every graded public pick.</p></a>\n' if odds_ok else '') +
        ('<a class="featcard" href="sports.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Which sports do handicappers win and lose money on?</b><br>Every graded public pick totaled by sport, with the share of accounts up in each.</p></a>\n' if sports_ok else '') +
        '<a class="featcard" href="roi-and-sample-size.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>How much does a handicapper&rsquo;s ROI mean after 30 picks?</b><br>ROI spread by sample size, win rate versus profit, and sport by sport results.</p></a>\n'
        + '<a class="featcard" href="sample-size.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>How many accounts look profitable at each sample size?</b><br>Share of accounts in profit by number of graded picks, against what luck alone produces, with 95% intervals.</p></a>\n'
        + '<a class="featcard" href="hot-hand.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Did October&rsquo;s best records carry into November?</b><br>October leaders against what they did next, with the selection effect and the uncertainty stated.</p></a>\n'
        + '<a class="featcard" href="favorites-vs-underdogs.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Favorites and underdogs: what the pooled records show</b><br>Results by odds band and how much a few big wins carry.</p></a>\n'
        + '<a class="featcard" href="state-of-records.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>State of handicapper records: December 2026</b><br>Where public records stand, and what the data cannot show.</p></a>\n'
        + (('<a class="featcard" href="do-hot-handicappers-stay-hot.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Do hot handicappers stay hot?</b><br>First half of each record against the second half, for every account with 100 or more graded picks.</p></a>\n') if persisted else '') +
        '<a class="featcard" href="../the-board.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>How many handicappers are up?</b><br>The share of established accounts with a winning record.</p></a></section>\n'
        '<h2 class="hubh">Daily and weekly reports</h2>\n<section class="featgrid" style="margin-bottom:18px"><a class="featcard" href="today.html" style="text-decoration:none;color:inherit"><span>&#9679;</span><p><b>Today on the board</b><br>Ranking moves, newly graded picks, streaks with the odds of luck, and league notes. Updated through the day.</p></a>\n'
        + ''.join('<a class="featcard" href="weekly-%s.html" style="text-decoration:none;color:inherit"><span class="arr" aria-hidden="true">&rarr;</span><p><b>Weekly report: week ending %s</b><br>League results, best and worst weeks, and ranking moves.</p></a>\n' % (w, datetime.fromisoformat(w).strftime('%B %d, %Y').replace(' 0', ' ')) for w in weeks[:4]) + '</section>'
        + _research_findings(cappers))
    with open(os.path.join(folder, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_document(1, 'research/', 'Handicapper Research | Handicapper Watchdog',
                          'Original research on public handicapper records: sample size, ROI, win rate and sport results, from independently graded picks.',
                          'https://handicapperwatchdog.com/research/', hub))

def _research_findings(cappers):
    """Key findings for the research hub, recomputed from the published rows on every build (20 Nov 2026)."""
    try:
        rs = _research_stats(cappers)
    except Exception:
        return ''
    est = [c for c in _public(cappers) if (c.get('picks') or 0) >= 100 and c.get('units') is not None]
    if not est:
        return ''
    up = sum(1 for c in est if c['units'] > 0)
    big = sorted(est, key=lambda c: -c['picks'])[0]
    items = ['%d of %d established records (100 or more graded picks) are up money, %d%%.' % (
        up, len(est), round(100.0 * up / len(est)))]
    small = next((b for b in rs['bands'] if b['n'] and b['label'].startswith('20')), None)
    large = next((b for b in rs['bands'] if b['n'] and b['label'].startswith('250')), None)
    if small and large and small['p10'] is not None and large['p10'] is not None:
        items.append('Records with 20 to 49 picks spread from %+.1f%% to %+.1f%% ROI (middle 80%%); records with 250 or more picks from %+.1f%% to %+.1f%%. '
                     'Most of the extreme results belong to small samples.' % (small['p10'], small['p90'], large['p10'], large['p90']))
    if rs.get('win_down'):
        items.append('%d established records win at least 52.4%% of their picks and still lose money, because the prices they take are too short.' % rs['win_down'])
    items.append('The largest record on the board has %s graded picks and sits at %+.1f%% ROI.' % ('{:,}'.format(big['picks']), big.get('roi') or 0))
    return ('<section class="panel edcard"><h2>Key findings right now</h2><div class="prose"><ul>%s</ul>'
            '<p class="muted small">Recomputed from the published board on every update. Method and limits are on each study page.</p></div></section>') % ''.join(
        '<li>%s</li>' % t for t in items)


def _write_learn(site, meta, cappers):
    """Evergreen guides from content/learn.json. {{key}} placeholders take the live board numbers."""
    path = os.path.join(HERE, 'content', 'learn.json')
    if not os.path.isfile(path):
        return
    with open(path, encoding='utf-8') as f:
        learn = json.load(f)
    est = int(meta.get('established') or 0)
    up = int(meta.get('established_up') or 0)
    qual = int(meta.get('qualified') or 0)
    prof = int(meta.get('profitable') or 0)
    med = _median_roi(cappers, 100)
    stats = {
        'tracked': f"{int(meta.get('tracked') or 0):,}", 'graded': f"{int(meta.get('graded_picks') or 0):,}",
        'est': f'{est:,}', 'up': f'{up:,}', 'qual': f'{qual:,}', 'prof': f'{prof:,}',
        'est_pct': str(round(100 * up / est) if est else 0), 'qual_pct': str(round(100 * prof / qual) if qual else 0),
        'med_est': 'n/a' if med is None else '%+.1f%%' % med,
    }
    stats.update(guide_facts.compute(cappers, _research_stats(cappers)['bands']))

    def fill(s):
        return re.sub(r'\{\{(\w+)\}\}', lambda m: stats[m.group(1)], s)

    def ld(data):
        return '<script type="application/ld+json">%s</script>' % json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')

    base = 'https://handicapperwatchdog.com/learn/'
    org = publisher.ref()
    from field_guides import extend
    arts = learn['articles']
    tasks = extend(arts)
    learn['hub'].update(h1='Sports betting guides for consumers',
                        dek='Check a claim, trace a settlement or understand risk with worked examples and primary sources.',
                        description='Learn how to evaluate picks, recognize deceptive offers, understand risk and document a sportsbook dispute.')
    by_slug = {a['slug']: a for a in arts}
    folder = os.path.join(site, 'learn')
    os.makedirs(folder, exist_ok=True)
    for a in arts:
        url = base + a['slug'] + '.html'
        h1, answer = fill(a['h1']), fill(a['answer'])
        faq = [(fill(x['q']), fill(x['a'])) for x in a.get('faq') or []]
        sections = ''.join('<section class="panel edcard essay"><h2>%s</h2><div class="prose">%s</div></section>' % (
            _esc(fill(s['h'])), fill(s['html'])) for s in a['sections'])
        faq_html = ('<section class="panel edcard"><h2>Common questions</h2><div class="faqs">%s</div></section>' % ''.join(
            '<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(ans)) for q, ans in faq)) if faq else ''
        rel = [by_slug[s] for s in a.get('related') or [] if s in by_slug]
        rel_html = ('<section class="edsec"><h2>Related guides</h2><div class="relrow">%s</div></section>' % ''.join(
            '<a class="rel" href="%s.html"><span>%s</span><b>%s</b></a>' % (r['slug'], _esc(r['eyebrow']), _esc(fill(r['h1'])))
            for r in rel)) if rel else ''
        graph = [
            {'@type': 'Article', 'headline': h1, 'description': fill(a['description']), 'mainEntityOfPage': url,
             'dateModified': a.get('updated', learn['updated']), 'author': org, 'publisher': org},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
                {'@type': 'ListItem', 'position': 2, 'name': 'Guides', 'item': base},
                {'@type': 'ListItem', 'position': 3, 'name': h1, 'item': url}]},
        ]
        if faq:
            graph.append({'@type': 'FAQPage', 'mainEntity': [
                {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': ans}} for q, ans in faq]})
        cta = '' if a.get('eyebrow') == 'Consumer guide' else (
            '<section class="ctaband"><div><h2>See the graded records</h2><p class="muted">%s handicappers, %s picks graded from public posts made before the game.</p></div><p><a class="btn" href="../cappers.html">Open the free rankings</a> <a class="btn sm pro" href="../pricing.html">Watchdog Pro</a></p></section>' % (stats['tracked'], stats['graded']))
        body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Guides</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>
<div class="pagehead"><div><div class="eyebrow">%s</div><h1>%s</h1>
<p class="muted">%s</p></div></div>
<div class="edstack">
<section class="panel edcard answer"><h2>The short answer</h2><div class="prose"><p>%s</p></div></section>
%s
%s
%s
%s
</div>
<p class="muted small">Updated %s. Past results are not predictions. 21+. Gambling problem? Call 1 800 GAMBLER.</p>
%s''' % (_esc(h1), _esc(a['eyebrow']), _esc(h1), _esc(fill(a['dek'])), _esc(answer), a.get('case', '') + sections, faq_html,
         cta, rel_html, time.strftime('%B %d, %Y', time.strptime(a.get('updated', learn['updated']), '%Y-%m-%d')).replace(' 0', ' '), ld({'@context': 'https://schema.org', '@graph': graph}))
        html = _document(1, 'learn/', fill(a['title']), fill(a['description']), url, body)
        if a['slug'] == 'are-sports-handicappers-legit' and est and str(meta.get('built_at') or ''):
            html = study_share.legit(html, site, share_cards if SHARE_CARDS else None, stats, up, est, h1, meta['built_at'], url)
        with open(os.path.join(folder, a['slug'] + '.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)
    hub = learn['hub']
    cards = ''.join('<a class="featcard" href="%s.html" style="text-decoration:none;color:inherit"><span>%02d</span><p><b>%s</b><br>%s</p></a>' % (
        a['slug'], i, _esc(fill(a['h1'])), _esc(fill(a['description']))) for i, a in enumerate(arts, 1))
    body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><span aria-current="page">Guides</span></nav>
<div class="pagehead"><div><div class="eyebrow">Guides</div><h1>%s</h1>
<p class="muted">%s</p></div></div>
<section class="featgrid" style="margin-bottom:18px">%s</section>
<p class="muted small">Also read: <a href="../how-we-grade.html">How we grade</a> · <a href="../the-board.html">How many handicappers are up</a> · <a href="../reviews/">Handicapper reviews</a> · <a href="../sportsbooks/">Sportsbook research</a></p>
%s''' % (_esc(hub['h1']), _esc(fill(hub['dek'])), cards, ld({
        '@context': 'https://schema.org', '@graph': [
            {'@type': 'CollectionPage', 'name': 'Handicapper Watchdog guides', 'url': base, 'publisher': org,
             'hasPart': [{'@type': 'Article', 'headline': fill(a['h1']), 'url': base + a['slug'] + '.html'} for a in arts]},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
                {'@type': 'ListItem', 'position': 2, 'name': 'Guides', 'item': base}]}]}))
    body = body.replace('<section class="featgrid"', tasks + '<h2>All guides</h2><section class="featgrid"', 1)
    html = _document(1, 'learn/', hub['title'], fill(hub['description']), base, body)
    with open(os.path.join(folder, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)


def _compare_rows(v2):
    """Paid services whose review states a price, the refund or guarantee terms and what public record was found.
    Every cell is the sentence already sourced on that review; nothing is inferred."""
    rows = []
    for r in sorted(v2.values(), key=lambda x: re.sub(r'^the ', '', x['name'].lower())):
        g = dict(r['glance'])
        price = g.get('Price range seen') or g.get('Price seen') or g.get('Price')
        terms = g.get('Guarantee') or g.get('Refunds')
        record = g.get('Full public record')
        if not (price and terms and record) or re.match(r'(Free\. No paid|No current|Not shown)', price) or record.startswith('Not applicable'):
            continue
        m = re.match(r'(?:(\d+) plays|A single)', g.get('Watchdog graded sample') or '')
        rows.append({'slug': r['slug'], 'name': r['name'], 'kind': r['kind'], 'price': price, 'terms': terms, 'record': record,
                     'graded': int(m.group(1) or 1) if m else 0, 'checked': r['checked'], 'iso': r.get('updated_iso') or r['checked_iso']})
    return rows


def _write_compare(out_reviews, v2):
    rows = _compare_rows(v2)
    if not rows:
        return None
    url = 'https://handicapperwatchdog.com/reviews/compare-paid-pick-services.html'
    title = 'Paid Sports Pick Services Compared: Price, Refunds, Records'
    desc = '%d paid pick services side by side: prices seen, refund and guarantee terms, and the public record we could find for each.' % len(rows)
    graded = sum(1 for r in rows if r['graded'])
    answer = ('We have not verified a complete record for any of these %d services, so we do not name a best one. '
              'For %d of them we graded some plays posted publicly before the game. Those are samples, not full records.' % (len(rows), graded))
    faq = [('Which paid pick service has a verified record?', answer),
           ('Does a guarantee mean I get my money back?', 'Often not. Many of the guarantees listed here pay store credit or extra picks instead of cash. Read the terms before you pay.'),
           ('What should I ask before buying picks?', 'Ask for every past pick with its date, odds and release time, not a list of winners or a recent streak. Then check that the prices were available when the pick went out.')]
    body_rows = ''.join(
        '<tr data-name="%s"><td class="l"><a href="%s.html"><b>%s</b></a><small>%s</small></td><td class="l" data-l="Price">%s</td><td class="l" data-l="Guarantee or refunds">%s</td>'
        '<td class="l" data-l="Public record found">%s</td><td class="l" data-l="Plays we graded">%s</td><td class="l" data-l="Checked">%s</td></tr>' % (
            _esc(r['name'].lower()), r['slug'], _esc(r['name']), _esc(r['kind']), _esc(r['price']), _esc(r['terms']), _esc(r['record']),
            r['graded'] or 'None', _esc(r['checked'])) for r in rows)
    org = publisher.ref()
    ld = json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'Article', 'headline': 'Paid pick services compared', 'description': desc, 'mainEntityOfPage': url,
         'dateModified': max(r['iso'] for r in rows), 'author': org, 'publisher': org},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Reviews', 'item': 'https://handicapperwatchdog.com/reviews/'},
            {'@type': 'ListItem', 'position': 3, 'name': 'Paid pick services compared', 'item': url}]},
        {'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}]},
        ensure_ascii=True).replace('<', '\\u003c')
    body = """<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">Paid services compared</span></nav>
<div class="pagehead"><div><div class="eyebrow">Compare</div><h1>Paid pick services compared</h1>
<p class="sportanswer">%s</p>
<p class="muted">Listed by name, not ranked. Each row comes from our review, where the sources are linked. Prices and terms were read on the date shown and can change.</p></div></div>
%s
<div class="fld revsearch"><label for="cmpq">Find a service</label><input id="cmpq" placeholder="Search a name"></div>
<section class="panel" style="margin-bottom:18px"><div class="tw"><table class="cmp"><thead><tr><th class="l">Service</th><th class="l">Price seen</th><th class="l">Guarantee or refunds</th><th class="l">Public record found</th><th class="l">Plays we graded</th><th class="l">Checked</th></tr></thead><tbody id="cmprows">%s</tbody></table></div><p class="muted pb" id="cmpnone" hidden>No service by that name in this table. <a href="./">Search all reviews</a>.</p></section>
%s
<section class="panel edcard"><h2>Before you pay</h2><div class="faqs">%s</div></section>
%s
<p class="muted small" id="weekly-email">A service is listed when our review has a price, its refund or guarantee terms, and what we found of its record. <a href="./">All reviews</a> · <a href="../how-we-grade.html">How a record is graded</a> · <a href="../learn/">Guides</a> · <a href="../pricing.html">Watchdog Pro</a>. 21+. Gambling problem? Call 1 800 GAMBLER.</p>
<script>
document.getElementById('cmpq').addEventListener('input', function () {
  var q = this.value.trim().toLowerCase(), n = 0;
  document.querySelectorAll('#cmprows tr').forEach(function (el) {
    var hit = !q || el.getAttribute('data-name').indexOf(q) >= 0;
    el.hidden = !hit; n += hit;
  });
  document.getElementById('cmpnone').hidden = n > 0;
});
</script>
<script type="application/ld+json">%s</script>""" % (_esc(answer), pro_card.mid_table(len(rows)), body_rows, comparisons.grid(v2), ''.join(
        '<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(a)) for q, a in faq),
        pro_card.end([('', False)] * 3, heading='Compare them with a tracked record', follow='#weekly-email'), ld)
    html = _document(1, 'reviews/', title, desc, url, body).replace('</head>', '<link rel="stylesheet" href="../review2.css?v=1227b">\n</head>', 1)
    with open(os.path.join(out_reviews, 'compare-paid-pick-services.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    return html


def _write_editorial(site, cappers=None):
    """Reviews and the JustBet page. Facts come from content/*.json. No score without evidence. No affiliate URL."""
    import pathlib
    root = pathlib.Path(HERE) / 'content'
    reviews_path = root / 'reviews.json'
    book_path = root / 'justbet.json'
    if not reviews_path.is_file() or not book_path.is_file():
        return
    reviews = json.loads(reviews_path.read_text(encoding='utf-8'))
    import review_links
    import reviewv2
    v2 = {}
    v2_dir = root / 'reviews_v2'
    if v2_dir.is_dir():
        for fp in sorted(v2_dir.glob('*.json')):
            r2 = json.loads(fp.read_text(encoding='utf-8'))
            r2['title'] = review_links.review_title(r2)
            v2[r2['slug']] = r2
    have = {r['slug'] for r in reviews['reviews']}
    for slug, r2 in v2.items():  # a v2 only review still needs a directory card and services entry
        if slug not in have:
            reviews['reviews'].append({'slug': slug, 'name': r2['name'], 'kind': r2['kind'], 'title': r2['title'], 'description': r2['description'],
                                       'dek': r2['dek'], 'advertised': r2['claims_note'], 'watchdog': r2['our_data']['text'], 'pricing': [r2['pricing_intro']],
                                       'transparency': r2['record'][0], 'customers': r2['customers_intro'], 'strengths': r2['strengths'],
                                       'weaknesses': r2['concerns'], 'related': [], 'sources': r2['sources']})
    for r in reviews['reviews']:
        if r['slug'] in v2:
            r['verdict'] = v2[r['slug']]['status']['label']
            r['dek'] = v2[r['slug']]['dek']
    review_links.match_peers(v2, {r['slug'] for r in reviews['reviews']})
    v2_stats = reviewv2.board_stats(cappers or [])
    logo_path = root / 'review_logos.json'
    v2_ctx = {'logos': json.loads(logo_path.read_text(encoding='utf-8')) if logo_path.is_file() else {}, 'cappers': cappers or [], 'who': _who,
              'labels': {r['slug']: r.get('verdict') for r in reviews['reviews']}, 'v': '?v=1227b',
              'v2': v2, 'heads': review_links.page_heads(site)}  # guides and research pages are already written
    if os.path.isdir(os.path.join(HERE, 'logos')):   # seller logos shown on the review pages
        shutil.copytree(os.path.join(HERE, 'logos'), os.path.join(site, 'logos'), dirs_exist_ok=True)
    book = json.loads(book_path.read_text(encoding='utf-8'))
    out_reviews = os.path.join(site, 'reviews')
    out_books = os.path.join(site, 'sportsbooks')
    os.makedirs(out_reviews, exist_ok=True)
    os.makedirs(out_books, exist_ok=True)

    def paras(items):
        return ''.join('<p>%s</p>' % _esc(x) for x in items)

    def sources(rows):
        lis = []
        for row in rows:
            lis.append('<li><a href="%s" rel="noopener noreferrer">%s</a></li>' % (_esc(row['url']), _esc(row['title'])))
        return '<ul class="src">%s</ul>' % ''.join(lis)

    names = {r['slug']: r['name'] for r in reviews['reviews']}
    marks = _marks(names.values())

    by_slug = {r['slug']: r for r in reviews['reviews']}

    def related(rev):
        bits = []
        for slug in rev.get('related') or []:
            if slug not in names:
                raise SystemExit('review %s links an unknown slug %s' % (rev['slug'], slug))
            label = by_slug[slug].get('verdict') or 'Not rated'
            bits.append((slug, _esc(label), _esc(names[slug])))
        if not bits:
            return ''
        return '<section class="edsec"><h2>Related reviews</h2><div class="relrow">%s</div></section>' % ''.join(
            '<a class="rel" href="%s.html"><span>%s</span><b>%s</b></a>' % pair for pair in bits)

    missing = '''<section class="edsec miss"><h2>What is still missing</h2>
<ul><li>No Watchdog graded record is attached, so the verified record points stay empty.</li>
<li>Figures in the advertise section are quotes from the pages named below.</li>
<li>A price is included only when a page opened on the check date showed it. A reseller price is labeled as one.</li>
<li>There is no independent sample of buyers, so this page stays Not rated.</li></ul></section>'''

    with open(os.path.join(site, 'data', 'services.json'), 'w', encoding='utf-8') as f:
        svc = [{'name': r['name'], 'page': 'reviews/%s.html' % r['slug']} for r in reviews['reviews']]
        try:  # the homepage search also finds sportsbook research pages
            svc += [{'name': b['name'], 'page': 'sportsbooks/%s/' % b['slug'], 'kind': 'Sportsbook review'}
                    for b in json.loads((root / 'sportsbooks.json').read_text(encoding='utf-8')).get('books') or []]
            svc.append({'name': 'JustBet', 'page': 'sportsbooks/justbet.html', 'kind': 'Sportsbook review'})
        except (OSError, ValueError):
            pass
        json.dump(svc, f, separators=(',', ':'))
    cards = []
    written = []
    for rev in reviews['reviews']:
        if rev.get('rating') is not None:
            raise SystemExit('review %s has a score; this edition does not rate without a full evidence file' % rev['slug'])
        canonical = 'https://handicapperwatchdog.com/reviews/%s.html' % rev['slug']
        ld = {
            '@context': 'https://schema.org',
            '@graph': [
                {'@type': 'BreadcrumbList', 'itemListElement': [
                    {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
                    {'@type': 'ListItem', 'position': 2, 'name': 'Reviews', 'item': 'https://handicapperwatchdog.com/reviews/'},
                    {'@type': 'ListItem', 'position': 3, 'name': rev['name'], 'item': canonical},
                ]},
                {'@type': 'Article', 'headline': rev['title'], 'description': rev['description'],
                 'dateModified': rev.get('checked_iso') or reviews.get('checked_iso') or '',
                 'author': publisher.ref(),
                 'publisher': publisher.ref(),
                 'mainEntityOfPage': canonical},
            ],
        }
        verdict = rev.get('verdict') or 'Not rated'
        badge_class = 'scam' if verdict == 'Scam' else 'unrated'
        rev_faq = []
        tm = rev.get('testimonials')
        if tm:
            ld['@graph'][1]['about'] = {'@type': 'Organization', 'name': rev['name']}
            rev_faq = [
                ('Is %s legit?' % rev['name'],
                 'Watchdog has not rated %s. We have not graded its picks, so we cannot say whether it wins. Of the %d customer reviews we read, %d were positive, %d negative and %d mixed, and those reviews are anonymous and unverified.' % (
                     rev['name'], tm['count'], tm['positive'], tm['negative'], tm['mixed'])),
                ('What do customers say about %s?' % rev['name'], tm['points'][0] + ' ' + rev['customers']),
                ('Does Watchdog track %s?' % rev['name'], 'Watchdog has not matched %s to a graded record on the board. This page reviews the service itself.' % rev['name']),
            ]
            ld['@graph'].append({'@type': 'FAQPage', 'mainEntity': [
                {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in rev_faq]})
        detail = v2.get(rev['slug'])
        search = [rev['name'], rev['slug']]
        flags, evidence = [], []
        if detail:
            search.append(reviewv2.host(detail['sources'][detail['pricing_source']]['url']))
            kinds = [entry['type'] for entry in detail['customers']]
            buyers = kinds.count('Customer report')
            if buyers:
                flags.append('buyers')
            if any(kind in ('Forum post', 'Forum allegation') for kind in kinds):
                flags.append('forum')
            pf = reviewv2.performance(detail)
            flags.append(pf['basis'] if pf else 'none')
            evidence.append('%d customer report%s' % (buyers, '' if buyers == 1 else 's') if buyers else 'No separate customer report')
            evidence.append(('%d graded plays' if pf['basis'] == 'tracked' else '%d reconstructed plays') % pf['n'] if pf else 'No Watchdog play log')
            evidence.append('Reviewed ' + detail['checked'])
        cards.append(
            '<a class="rev" data-name="%s" href="%s.html" data-evidence="%s">'
            '<span class="badge %s">%s</span><span class="muted small">%s</span><b>%s</b>'
            '<span class="dekline">%s</span><span class="revproof small">%s</span></a>' % (
                _esc(' '.join(search).lower()), rev['slug'], ' '.join(flags), badge_class, _esc(verdict),
                _esc(rev['kind']), _esc(rev['name']), _esc(rev['dek']), _esc(' · '.join(evidence))))
        if verdict == 'Scam':
            plate = (
                '<aside class="plate scam"><div class="seal" aria-hidden="true"><b>!</b><span>Scam</span></div>'
                '<p class="plate-k">Watchdog verdict</p><p class="plate-v">Scam</p>'
                '<p class="muted small">Checked %s. A verdict on this directory. Not a star rating.</p></aside>'
            ) % _esc(rev.get('checked') or reviews['checked'])
            note = rev.get('disclosure') or reviews['unrated_note']
            tail = (
                '<section class="panel edcard essay" id="corrections"><h2>Corrections</h2><div class="prose">'
                '<p>Three kinds of sentence appear on this page. A documented sentence is what a CapperTek page says, and the page is named. An observed sentence is a count or a label from a page that opened, such as the default leaderboard span. An allegation is another person\'s post. An allegation is not a finding, and a dollar figure or an owner story from those posts is not repeated as fact.</p>'
                '<p>The word scam is Watchdog\'s reading of the documented pages. It is not a statement that a named person committed a crime, and it is not a finding about one seller in the directory.</p>'
                '<p>If a number, a date, or a description of a CapperTek page is wrong, send the correction through the <a href="../contact.html">contact page</a> and point at the CapperTek page that shows otherwise. The article should change when the page it describes has changed.</p>'
                '</div></section>'
            )
            good_h, bad_h = 'What their pages admit', 'Why it is a scam'
        else:
            plate = (
                '<aside class="plate"><div class="seal" aria-hidden="true"><b>NR</b><span>Not rated</span></div>'
                '<p class="plate-k">Watchdog status</p><p class="plate-v">Not rated</p>'
                '<p class="muted small">Checked %s. The four items below are why this page has no number.</p>'
                '<ul class="checks"><li><span>Graded record</span><b>Not in the file</b></li>'
                '<li><span>Advertised record</span><b>Quoted below</b></li>'
                '<li><span>Opened price</span><b>Pricing section</b></li>'
                '<li><span>Buyer sample</span><b>Not in the file</b></li></ul></aside>'
            ) % _esc(rev.get('checked') or reviews['checked'])
            note = reviews['unrated_note']
            tail = missing
            if rev.get('testimonials'):
                note = reviews['customer_note']
                tail = missing.replace('There is no independent sample of buyers, so this page stays Not rated.',
                                       'The customer reviews above are anonymous and unverified, so this page stays Not rated.')
                plate = plate.replace('<span>Buyer sample</span><b>Not in the file</b>', '<span>Buyer sample</span><b>Unverified reviews</b>')
            good_h, bad_h = 'Strengths', 'Weaknesses'
        if verdict == 'Scam':
            answer = (
                '<section class="panel edcard essay answer" id="short-answer"><h2>Is CapperTek a scam?</h2>'
                '<div class="prose"><p>Yes. CapperTek is a scam. This review is of the directory, not of one seller in it. '
                'The green check at the top is a paid advertisement. CapperTek says a public pick is revealed 30 minutes after the event starts, '
                'and the board a new reader sees is the last 30 days. Checked 28 Oct 2026. Watchdog did not buy a pass.</p></div></section>'
            )
        else:
            answer = ''
        faq_html = ('<section class="panel edcard"><h2>Common questions</h2><div class="faqs">%s</div></section>' % ''.join(
            '<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(a)) for q, a in rev_faq)) if rev_faq else ''
        bridge = faq_html + (
            '<section class="panel edcard"><h2>Where this sits</h2><div class="prose">'
            '<p>A named service review is not a Watchdog grade. A pick counts here only when it was posted in public before the start, '
            'and the free board opens at 100 graded picks. <a href="../how-we-grade.html">How a record is graded</a>.</p>'
            '<p><a href="./">All handicapper reviews</a> · <a href="../learn/what-bettors-say-about-handicappers.html">What bettors say about handicappers</a> · '
            '<a href="../learn/scam-handicapper-red-flags.html">Scam red flags</a> · <a href="how-we-rate.html">How a rating would be built</a> · '
            '<a href="../cappers.html">Established rankings</a> · <a href="../the-board.html">How many are up</a> · '
            '<a href="../sportsbooks/">Sportsbook research</a></p></div></section>'
        )
        essay = ''.join(
            '<section class="panel edcard essay"><h2>%s</h2><div class="prose">%s</div></section>' % (
                _esc(sec['h']), paras(sec['p']))
            for sec in (rev.get('sections') or []))
        t = rev.get('testimonials')
        if t:
            voices = ('<section class="panel edcard voices" id="customers"><h2>What customers say</h2>'
                      '<div class="vstats"><div><b>%d</b><span>Reviews read</span></div><div><b class="pos">%d</b><span>Positive</span></div>'
                      '<div><b class="neg">%d</b><span>Negative</span></div><div><b>%d</b><span>Mixed</span></div><div><b class="vspan">%s</b><span>Dates</span></div></div>'
                      '<blockquote class="vquote"><p>&ldquo;%s&rdquo;</p><cite>%s</cite></blockquote>'
                      '<div class="prose"><ul>%s</ul>%s<p>%s</p></div></section>') % (
                          t['count'], t['positive'], t['negative'], t['mixed'], _esc(t['span']), _esc(t['quote']['text']), _esc(t['quote']['when']),
                          ''.join('<li>%s</li>' % _esc(x) for x in t['points']),
                          '<p>%s</p>' % _esc(t['other']) if t.get('other') else '', _esc(rev['customers']))
        else:
            voices = '<section class="panel edcard"><h2>Customer experience</h2><div class="prose"><p>%s</p></div></section>' % _esc(rev['customers'])
        body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>
<header class="edhero">
<div>
<div class="eyebrow">%s</div>
<h1>%s</h1>
<p class="lede">%s</p>
</div>
%s
</header>
<div class="disclosure"><b>How to read this page</b><p class="muted">%s</p></div>
<div class="edstack">
%s
%s
<section class="panel edcard"><h2>What they advertise</h2><div class="prose">%s</div></section>
<section class="panel edcard"><h2>What Watchdog has graded</h2><div class="prose"><p>%s</p></div></section>
<section class="panel edcard"><h2>Pricing</h2><div class="prose">%s</div></section>
<section class="panel edcard"><h2>Transparency</h2><div class="prose"><p>%s</p></div></section>
%s
<div class="split">
<section class="panel edsec good"><h2>%s</h2><div class="prose">%s</div></section>
<section class="panel edsec bad"><h2>%s</h2><div class="prose">%s</div></section>
</div>
%s
%s
%s
</div>
<section class="panel srcpanel"><div class="pb prose"><h2>Sources checked %s</h2>%s
<p class="muted small">A 100 point score is not shown. The rubric is on the <a href="how-we-rate.html">ratings page</a>. Past results are not predictions. 21+.</p>
</div></section>
<script type="application/ld+json">%s</script>''' % (
            _esc(rev['name']), _esc(rev['kind']), _esc(rev.get('h1') or rev['name']), _esc(rev['dek']),
            plate, note, answer, essay,
            paras(rev['advertised']), _esc(rev['watchdog']), paras(rev['pricing']),
            _esc(rev['transparency']), voices,
            good_h, paras(rev['strengths']), bad_h, paras(rev['weaknesses']),
            related(rev), tail, bridge,
            _esc(rev.get('checked') or reviews['checked']), sources(rev['sources']),
            json.dumps(ld, ensure_ascii=True).replace('<', '\\u003c'))
        html = _document(1, 'reviews/', rev['title'], rev['description'],
                         'https://handicapperwatchdog.com/reviews/%s.html' % rev['slug'], body)
        if rev['slug'] in v2:
            html = reviewv2.render(v2[rev['slug']], v2_stats, names, _document, v2_ctx)
        written.append(html)
        with open(os.path.join(out_reviews, rev['slug'] + '.html'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)

    rubric_rows = ''.join(
        '<tr><td class="l">%s</td><td>%d</td><td class="l">%s</td></tr>' % (_esc(r['label']), r['max'], _esc(r['needs']))
        for r in reviews['rubric'])
    rate_body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><a href="./">Reviews</a><span aria-hidden="true">/</span><span aria-current="page">How we rate</span></nav>
<div class="pagehead"><div><div class="eyebrow">Ratings</div><h1>The 100 point Watchdog rating</h1>
<p class="muted">%s</p></div></div>
<section class="panel" style="margin-bottom:18px"><div class="tw"><table class="mini"><thead><tr><th class="l">Part</th><th>Points</th><th class="l">What has to be in the file first</th></tr></thead><tbody>%s</tbody></table></div></section>
<section class="panel" style="margin-bottom:28px"><div class="pb prose"><p>%s</p><p>Sportsbook pages are not given this score. A book is not a handicapper. The sportsbook file has its own method, and a commercial relationship cannot buy a rating. <a href="../sportsbooks/how-we-score/">How we assess sportsbooks</a>. Records on the free board are graded separately. <a href="../how-we-grade.html">How a record is graded</a>. <a href="../cappers.html">Established rankings</a>.</p></div></section>''' % (
        _esc(reviews['unrated_note']), rubric_rows, _esc(reviews['independence']))
    rate_html = _document(1, 'reviews/how-we-rate.html',
                          'How Handicapper Watchdog Rates a Service',
                          'The 100 point Watchdog rating, and why a review stays unrated until the evidence file is complete.',
                          'https://handicapperwatchdog.com/reviews/how-we-rate.html', rate_body)
    written.append(rate_html)
    with open(os.path.join(out_reviews, 'how-we-rate.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(rate_html)

    compare_html = _write_compare(out_reviews, v2)
    if compare_html:
        written.append(compare_html)
    written.extend(comparisons.write(out_reviews, v2, _document, reviewv2.logo, v2_ctx['logos'], v2_ctx['v']))
    index_body = '''<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><span aria-current="page">Reviews</span></nav>
<header class="edhero">
<div>
<div class="eyebrow">Investigations</div>
<h1>Handicapper reviews</h1>
<p class="lede">%s</p>
</div>
<aside class="plate">
<div class="seal" aria-hidden="true"><b>NR</b><span>Not rated</span></div>
<p class="plate-k">This edition</p>
<p class="plate-v">No scores</p>
<p class="muted small">%s reviews. <a href="#why-no-rating">Why there is no number</a> · <a href="how-we-rate.html">How the 100 point rating works</a>.</p>
</aside>
</header>
<div class="revtools">
<div class="fld"><label for="revq">Search reviews</label><input type="search" id="revq" placeholder="Name, site or keyword"></div>
<div class="fld"><label for="revfilter">Evidence in the review</label>
<select id="revfilter"><option value="">All services</option><option value="buyers">Customer reports</option><option value="forum">Forum discussion</option><option value="tracked">Watchdog graded plays</option><option value="reconstructed">Reconstructed records</option><option value="none">No Watchdog play log</option></select></div>
<button class="btn" type="button" id="revreset">Clear filters</button></div>
<p id="revcount" role="status">%s</p>
<details class="disclosure revwhy" id="why-no-rating"><summary>Why there is no numerical rating</summary><p class="muted">%s</p><p class="muted">Customer reports describe first-hand experiences. We count entries, and cannot independently confirm every purchase. A graded sample may cover only public picks.</p></details>
<div class="revgrid" id="revgrid">%s</div>
<section class="proband" style="margin:18px 0;grid-template-columns:1fr auto"><div><span class="lock">Handicapper Watchdog Pro</span><h2>Skip the sales claims. Inspect the graded receipts.</h2><p class="muted" style="margin:0">See who thousands of tracked handicappers across X, Reddit, Covers and betting forums are taking before games start — alongside their complete independently graded history, losses included.</p></div><div style="display:flex;flex-wrap:wrap;gap:8px"><a class="btn pro" data-pro-entry data-offer="reviews_index" href="../betting-board.html">Explore a Finished Game Free</a><a class="btn ghost" data-offer="reviews_pricing" href="../pricing.html">Watchdog Pro ($49.99/mo)</a></div></section>
%s
<p class="muted"><a href="compare-paid-pick-services.html">Paid pick services compared</a>: price, refund terms and public record, side by side.</p>
<p class="muted"><a href="../learn/what-bettors-say-about-handicappers.html">What bettors say about online handicappers</a>: our November 2026 study of 165 customer reviews of 11 services.</p>
<p class="muted small revfoot"><a href="../how-we-grade.html">How a record is graded</a> · <a href="../cappers.html">Established rankings</a> · <a href="../the-board.html">The board</a> · <a href="../sportsbooks/">Sportsbook research</a>.</p>
<script>
(function () {
  const why = document.getElementById('why-no-rating'), openWhy = () => { if (why && location.hash === '#why-no-rating') why.open = true; };
  openWhy(); addEventListener('hashchange', openWhy);
  document.querySelectorAll('a[href="#why-no-rating"]').forEach(a => a.addEventListener('click', () => { if (why) why.open = true; }));
  const query = document.getElementById('revq'), filter = document.getElementById('revfilter');
  const cards = document.querySelectorAll('#revgrid .rev');
  Array.from(filter.options).forEach(function (option) {
    if (option.value && !Array.from(cards).some(el => el.dataset.evidence.split(' ').includes(option.value))) option.remove();
  });
  function refresh() {
    const q = query.value.trim().toLowerCase();
    let shown = 0;
    cards.forEach(function (el) {
      const matches = el.dataset.name.includes(q) || el.textContent.toLowerCase().includes(q);
      el.hidden = !matches || (filter.value !== '' && !el.dataset.evidence.split(' ').includes(filter.value));
      if (!el.hidden) shown++;
    });
    document.getElementById('revcount').textContent = shown ? shown + ' of ' + cards.length + ' services' : 'No matches. Try another name or clear the filters.';
  }
  query.addEventListener('input', refresh);
  filter.addEventListener('change', refresh);
  document.getElementById('revreset').addEventListener('click', function () {
    query.value = filter.value = '';
    refresh();
    query.focus();
  });
  refresh();
})();
</script>''' % ('Find paid picks, newsletters and marketplaces by name or website. Filter by the evidence available for each service.', len(cards), '%d of %d services' % (len(cards), len(cards)), _esc(reviews['unrated_note']), ''.join(cards), comparisons.grid(v2))
    communities = json.loads((root / 'communities.json').read_text(encoding='utf-8'))
    community_html = research_ui.community_comparison(communities)
    if community_html:
        index_body = ('<div id="pick-services"><a class="community-jump" href="#communities">'
                      'Compare betting forums and communities &darr;</a>' + index_body + '</div>' + community_html)
    index_html = _document(1, 'reviews/',
                           'Handicapper Reviews and Investigations | Handicapper Watchdog',
                           reviews['description'],
                           'https://handicapperwatchdog.com/reviews/', index_body)
    written.append(index_html)
    with open(os.path.join(out_reviews, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(index_html)

    import sportsbook_evidence
    sportsbook_evidence.validate_edition(book)
    links, findings = research_ui.findings(book)
    ready = book.get('affiliate_url') or ''
    if book.get('affiliate_enabled'):
        if ready != 'https://www.justbet.co/?aff=BETLEGEND':
            raise SystemExit('refusing an unapproved JustBet URL')
        cta = ('<a class="btn lg pro" href="%s" target="_blank" rel="sponsored nofollow noopener">Join JustBet</a>'
               % ready)
        cta_note = ('This button uses the confirmed JustBet affiliate link. 21+. '
                    'It does not check your age or your location. Watchdog does not issue a bonus.')
    else:
        cta = ''
        cta_note = ''
    book_body = (
        '<nav class="crumbs"><a href="../">Home</a> / <a href="./">Sportsbooks</a> / JustBet</nav>'
        '<header class="bookhero"><div class="bookintro"><p class="eyebrow">Sportsbook review</p>'
        '<h1>JustBet</h1><p class="lede">%s</p><div class="trustrow"><span>Checked %s</span>'
        '<span>Not scored</span><span>21+</span></div>%s%s</div></header>'
        '<div class="disclosure"><b>Affiliate disclosure</b><p>%s</p></div>%s%s'
        '<section class="panel srcpanel" id="evidence"><div class="pb prose"><h2>Sources checked %s</h2>%s'
        '<a href="./how-we-score/">Scoring method</a> · <a href="../about.html#corrections">Corrections</a>'
        '<p>21+. Gambling problem? Call 1-800-GAMBLER.</p>%s</div></section>'
    ) % (_esc(book['dek']), _esc(book['checked']), cta, _esc(cta_note), _esc(book['disclosure']),
         research_ui.research_nav(book, '../', links), findings, _esc(book['checked']),
         research_ui.citations(book['sources']), cta)
    book_html = _document(1, 'sportsbooks/', book['title'], book['description'],
                          'https://handicapperwatchdog.com/sportsbooks/justbet.html', book_body)
    written.append(book_html)
    with open(os.path.join(out_books, 'justbet.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(book_html)
    _write_sportsbook_pages(site, written)
    blob = ''.join(written)
    justbet_join = 'https://www.justbet.co/?aff=BETLEGEND'
    if book.get('affiliate_enabled'):
        cleaned = blob.replace(justbet_join, '')
        if blob.count(justbet_join) != 2:
            raise SystemExit('JustBet join link must be the two approved buttons')
    else:
        cleaned = blob
        if justbet_join in blob:
            raise SystemExit('JustBet join link was written while the button is off')
    if 'aff=' in cleaned or 'BETLEGEND' in cleaned or 'revshare.ag' in cleaned or 'affiliates.justbet' in cleaned.lower():
        raise SystemExit('affiliate tracking URL leaked into the editorial pages')
    if 'aggregateRating' in blob or 'ratingValue' in blob:
        raise SystemExit('a review page carried a numeric rating')


def _nw(n):
    return {5: 'five', 6: 'six', 7: 'seven', 8: 'eight'}.get(n, str(n))


def _cmp_deep(doc, reviews, checked, schema):
    """Comparison page depth: per book standing and an FAQ, every answer composed from the cited cells in content/sportsbooks.json."""
    cell = lambda b, k: ((b.get('compare') or {}).get(k) or 'Not documented on this check').rstrip('.')
    cards = ''.join(
        '<div class="panel" style="padding:14px 16px"><h3 style="font-size:16px;margin:0 0 4px"><a href="../%s/">%s</a></h3>'
        '<p class="muted small" style="margin:0 0 8px">%s</p><p style="margin:0 0 8px">%s</p>'
        '<p class="small" style="margin:0"><b>Watchdog advice</b> %s</p></div>' % (
            b['slug'], _esc(b['name']), _esc(b['status']), _esc(b['dek']),
            _esc(b['compare']['Consumer checkpoint']))
        for b in reviews)
    odds_w = next((w['weight'] for w in doc['weights'] if w['label'].lower().startswith('odds')), None)
    per = lambda k: ' '.join('%s: %s.' % (b['name'], cell(b, k)) for b in reviews)
    faq = [
        ('Which of these sportsbooks is available in the most states?',
         'We cannot rank coverage from a mix of regulator records and partial operator lists. Checked %s. %s A list that was not fully captured is not counted as small; it is counted as unknown.' % (checked, per('State evidence'))),
        ('Which sportsbook has the best odds?',
         'Watchdog has not measured it for any of the %s. Odds and pricing would carry %s of a score, and it needs a dated sample of the same markets at the same time. '
         'Until that exists, no book is called the best price, and no overall score is published.' % (_nw(len(reviews)), ('%d%%' % odds_w) if odds_w else 'a large share')),
        ('Which sportsbooks document limits and self exclusion?', per('Responsible gambling tools')),
        ('What deposit and withdrawal methods do they accept?',
         'Deposits. %s Withdrawals. %s' % (per('Deposit methods'), per('Withdrawal methods'))),
        ('Is there a best sportsbook overall?',
         'Not on this site. An overall number would hide the categories nobody measured. Pick on the facts that matter to you: whether the book is live where you are, '
         'the tools it documents, and the cashier. Then compare prices on the same game across books before every bet.'),
    ]
    ld = json.dumps({'@context': 'https://schema.org', '@type': 'FAQPage', 'url': 'https://handicapperwatchdog.com/sportsbooks/comparison/', 'mainEntity': [
        {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}, ensure_ascii=True).replace('<', '\\u003c')
    return (
        '<section class="panel edcard" style="margin-top:18px"><h2>Where each book stands</h2>'
        '<p class="muted small">Checked %s. Open a review for its evidence.</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:10px">%s</div></section>'
        '<section class="panel edcard" style="margin-top:18px"><h2>How to use this comparison</h2><div class="prose">'
        '<p>Start with state evidence. Check your local regulator and the specific product before relying on a listing.</p>'
        '<p>Compare the scope of account limits and the routes for withdrawing money. Posted processing windows are operator statements. We did not test them.</p>'
        '<p>We did not sample prices. If you follow a handicapper, the odds you receive affect '
        'whether a winning record is a profitable one. See <a href="../../learn/break-even-win-rate.html">the break even win rate guide</a> and '
        '<a href="../../research/odds-and-profit.html">how odds decide profit</a>.</p></div></section>'
        '<section class="panel edcard" style="margin-top:18px"><h2>Sportsbook comparison questions</h2><div class="prose">%s</div></section>'
        '<script type="application/ld+json">%s</script>%s'
    ) % (_esc(checked), cards, ''.join('<h3 style="font-size:16px;margin:14px 0 4px">%s</h3><p>%s</p>' % (_esc(q), _esc(a)) for q, a in faq), ld,
         schema('Sportsbook Comparison', '%s U.S. sportsbooks compared on the facts Watchdog could verify.' % _nw(len(reviews)).capitalize(), 'https://handicapperwatchdog.com/sportsbooks/comparison/', 'Compare'))


def _write_sportsbook_pages(site, written):
    """Sportsbook research pages. Facts come from content/sportsbooks.json. No numeric score."""
    import pathlib
    import sportsbook_evidence
    path = pathlib.Path(HERE) / 'content' / 'sportsbooks.json'
    if not path.is_file():
        return
    doc = json.loads(path.read_text(encoding='utf-8'))
    out = os.path.join(site, 'sportsbooks')
    os.makedirs(out, exist_ok=True)
    books = doc['books']
    by_slug = {b['slug']: b for b in books}
    checked = doc['checked']

    def paras(items):
        return ''.join('<p>%s</p>' % _esc(x) for x in items or [])

    for entry in books:
        sportsbook_evidence.validate_edition(entry)
        if entry['checked_iso'] != doc['checked_iso'] or entry['checked'] != checked:
            raise ValueError('Sportsbook edition dates disagree')
    research_ui.validate(books, 'sportsbook', checked)

    def schema(title, description, canonical, crumb):
        data = {
            '@context': 'https://schema.org',
            '@graph': [
                {'@type': 'BreadcrumbList', 'itemListElement': [
                    {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://handicapperwatchdog.com/'},
                    {'@type': 'ListItem', 'position': 2, 'name': 'Sportsbooks', 'item': 'https://handicapperwatchdog.com/sportsbooks/'},
                    {'@type': 'ListItem', 'position': 3, 'name': crumb, 'item': canonical},
                ]},
                {'@type': 'Article', 'headline': title, 'description': description,
                 'dateModified': doc.get('checked_iso') or '',
                 'author': publisher.ref(),
                 'publisher': publisher.ref(),
                 'mainEntityOfPage': canonical},
            ],
        }
        return '<script type="application/ld+json">%s</script>' % json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')

    def save(folder, title, description, body):
        """folder is empty for /sportsbooks/, or a slug for /sportsbooks/<slug>/index.html."""
        if folder:
            canonical = 'https://handicapperwatchdog.com/sportsbooks/%s/' % folder
            dest_dir = os.path.join(out, folder)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, 'index.html')
            depth = 2
        else:
            canonical = 'https://handicapperwatchdog.com/sportsbooks/'
            dest = os.path.join(out, 'index.html')
            depth = 1
        html = _document(depth, 'sportsbooks/', title, description, canonical, body)
        written.append(html)
        with open(dest, 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)

    weight_rows = ''.join(
        '<tr><td class="l">%s</td><td>%d%%</td><td class="l">%s</td></tr>' % (_esc(w['label']), w['weight'], _esc(w['needs']))
        for w in doc['weights'])
    for book in books:
        if book['kind'] == 'review' and sum(w['weight'] for w in doc['weights']) != 100:
            raise SystemExit('sportsbook weights must add to 100')
        links, sections = sportsbook_evidence.findings_grid(book)
        if book['kind'] == 'review':
            sections += sportsbook_evidence.score_needs(doc)
        jump = research_ui.research_nav(book, '../../', links)
        split = ''
        if book.get('pros') or book.get('cons'):
            split = (
                '<div class="split"><section class="panel edsec good"><h2>What the record supports</h2><div class="prose">%s</div></section>'
                '<section class="panel edsec bad"><h2>What it does not</h2><div class="prose">%s</div></section></div>'
            ) % (paras(book.get('pros')), paras(book.get('cons')))
        rels = []
        for slug in book.get('related') or []:
            other = by_slug.get(slug)
            if not other:
                raise SystemExit('sportsbook %s links an unknown slug %s' % (book['slug'], slug))
            label = 'Status' if other['kind'] == 'status' else 'Not scored'
            rels.append('<a class="rel" href="../%s/"><span>%s</span><b>%s</b></a>' % (slug, label, _esc(other['name'])))
        related = '<section class="edsec"><h2>Related</h2><div class="relrow">%s</div></section>' % ''.join(rels) if rels else ''
        plate = 'Not scored' if book['kind'] == 'review' else 'Not a live book'
        bchk = book.get('checked') or checked
        bfaq = [(x['q'], x['a']) for x in book.get('faq') or []]
        faq_html = ('<section class="edsec"><h2>Questions</h2><div class="faqs">%s</div></section>' % ''.join(
            '<details class="faq"><summary>%s</summary><p>%s</p></details>' % (_esc(q), _esc(a)) for q, a in bfaq)) if bfaq else ''
        faq_ld = ('<script type="application/ld+json">%s</script>' % json.dumps({'@context': 'https://schema.org', '@type': 'FAQPage',
                  'url': 'https://handicapperwatchdog.com/sportsbooks/%s/' % book['slug'], 'mainEntity': [
                      {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in bfaq]},
                  ensure_ascii=True).replace('<', '\\u003c')) if bfaq else ''
        canonical = 'https://handicapperwatchdog.com/sportsbooks/%s/' % book['slug']
        body = (
            '<nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Home</a><span aria-hidden="true">/</span>'
            '<a href="../">Sportsbooks</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>'
            '<header class="edhero"><div><div class="eyebrow">%s</div><h1>%s</h1><p class="lede">%s</p>'
            '<div class="trustrow"><span>Checked %s</span><span>21+</span><span>No signup link</span><span>Documented research</span></div></div>'
            '<aside class="plate">%s<p class="plate-k">Editorial score</p><p class="plate-v">%s</p>'
            '<p class="muted small">%s <a href="../how-we-score/">How a score would be built</a>.</p></aside></header>'
            '<div class="disclosure"><b>Independent research</b><p class="muted">No operator paid for this page. There is no referral link. '
            'Sources were reviewed %s. The date records our reading, not a guarantee that terms remain unchanged. It is not a hands-on test, and a bet is not a plan to make money.</p></div>'
            '%s%s'
            '<section class="panel srcpanel" id="evidence"><div class="pb prose"><h2>Sources checked %s</h2>%s'
            '<p class="muted small">Operator names belong to the operators. Watchdog did not copy logo artwork. '
            '<a href="../">All sportsbook research</a> · <a href="../comparison/">Compare</a> · <a href="../how-we-score/">Scoring method</a> · '
            '<a href="../justbet.html">JustBet</a> · <a href="../../reviews/">Handicapper reviews</a> · '
            '<a href="../../how-we-grade.html">How records are graded</a>. 21+. Gambling problem? Call 1 800 GAMBLER.</p></div></section>%s%s'
        ) % (
            _esc(book['name']),
            'Status' if book['kind'] == 'status' else 'Sportsbook research',
            _esc(book['name']), _esc(book['dek']), _esc(bchk), _mark(book['mark']), plate, _esc(book['status']),
            _esc(bchk), jump + (sportsbook_evidence.assessment(book, bchk) if book["kind"] == "review" else "") + split, sections + faq_html, _esc(bchk), research_ui.citations(book['sources']), related,
            schema(book['title'], book['description'], canonical, book['name']) + faq_ld)
        save(book['slug'], book['title'], book['description'], body)

    method = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Home</a><span aria-hidden="true">/</span>'
        '<a href="../">Sportsbooks</a><span aria-hidden="true">/</span><span aria-current="page">How we score</span></nav>'
        '<div class="pagehead"><div><div class="eyebrow">Method</div><h1>How we assess sportsbooks</h1>'
        '<p class="muted">These proposed weights describe the importance of each category. Method reviewed %s.</p></div></div>'
        '<section class="panel pb prose"><h2>Why we withhold scores</h2><p>We separate dated operator statements from our editorial assessment. We need comparable evidence across all seven categories before publishing an overall rating. Missing evidence never counts as zero and we never redistribute its weight.</p><p>Our reviews lack a simultaneous odds sample. We have also left app usability and service response times untested. We publish what the documents support and link the sources so you can check our work. <a href="../../about.html#corrections">Send a correction with the source and date</a>.</p></section>'
        '<section class="panel" style="margin-bottom:18px"><div class="tw"><table class="cmp"><thead><tr><th class="l">Category</th><th>Weight</th><th class="l">Evidence required before any number</th></tr></thead><tbody>%s</tbody></table></div></section>'
        '<section class="panel" style="margin-bottom:18px"><div class="pb prose">'
        '<p>A documented fact is not converted into points. A license mentioned by the operator, a state on the operator\'s own list, or a help-center article about limits can be reported as a finding. It does not become an 8 out of 10.</p>'
        '<p>Source numbers open the corresponding entry in each review. Regulatory lists establish only the named jurisdiction. A published processing window is a policy statement. Consumer checkpoints are Watchdog advice.</p>'
        '<p>No operator pays for a higher score. A later sponsorship would be labeled on the page and would not move these weights. There is no referral link in this edition. Promotions are quoted only when the operator\'s own terms were read on the check date, and they are the operator\'s offer, not Watchdog\'s.</p>'
        '<p>This is separate from the <a href="../../reviews/how-we-rate.html">handicapper rating</a>, and from <a href="../../how-we-grade.html">how a handicapper record is graded</a>. A book is not a handicapper. The handicapper pages stay unrated for their own reasons.</p>'
        '<p><a href="../">Sportsbook research</a> · <a href="../comparison/">Compare the books</a> · <a href="../espn-bet/">ESPN BET status</a> · <a href="../../learn/sportsbook-restrictions.html">Sportsbook restrictions guide</a> · <a href="../../learn/consumer-disputes.html">Documenting a dispute</a> · <a href="../../reviews/">Handicapper reviews</a> · <a href="../../cappers.html">Rankings</a></p>'
        '</div></section>'
    ) % (_esc(checked), weight_rows)
    save('how-we-score',
         'How Handicapper Watchdog Scores a Sportsbook',
         'The proposed sportsbook weights, and why this edition publishes findings instead of an overall number.',
         method)

    reviews = [b for b in books if b['kind'] == 'review']
    own = [b for b in reviews if b.get('checked') and b['checked'] != checked]
    cmp_chk = checked + ''.join(', and %s on %s' % (b['name'], b['checked']) for b in own)
    compare = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Home</a> / '
        '<a href="../">Sportsbooks</a> / <span aria-current="page">Compare</span></nav>'
        '<div class="pagehead sb-intro"><div><div class="eyebrow">Independent research</div>'
        '<h1>Compare sportsbooks</h1>'
        '<p class="muted">Compare dated operator policies. '
        'Missing details mean we could not confirm a feature. Check current local terms.</p>'
        '<p>No paid placement. No accounts opened or payouts timed. '
        '<a href="../how-we-score/">Why scores are withheld</a> · <a href="../../about.html#corrections">Report a correction</a> · <a href="../../contact.html#complaint">Report a dispute</a></p></div></div>'
    ) + sportsbook_evidence.matrix(doc, reviews)
    compare += _cmp_deep(doc, reviews, cmp_chk, schema)
    save('comparison',
         'Sportsbook Comparison | Handicapper Watchdog',
         'Compare published evidence on DraftKings, FanDuel, bet365, Fanatics, BetMGM and Caesars using regulator and operator records. No paid scores.',
         compare)

    cards = []
    for book in books:
        def _chips(b):
            out = []
            n = len(b.get('states') or [])
            if b['kind'] == 'review' and n:
                out.append('%d %s named%s' % (n, 'jurisdiction' if n == 1 else 'jurisdictions', '' if b.get('states_complete') else ', partial list'))
            m = len(b.get('sources') or [])
            out.append('%d %s' % (m, 'source' if m == 1 else 'sources'))
            out.append('Checked %s' % (b.get('checked') or checked))
            return ''.join('<span>%s</span>' % _esc(x) for x in out)
        states = '|'.join(book.get('states') or [])
        promo = '1' if 'promo' in (book.get('filters') or []) else '0'
        partial = '0' if book.get('states_complete') else '1'
        kind = book['kind']
        cards.append(
            '<a class="sbcard panel" href="%s/" data-kind="%s" data-partial="%s" data-promo="%s" data-states="%s" data-name="%s">'
            '%s<div><b>%s</b><span class="muted small">%s</span><p>%s</p>'
            '<span class="sbchips">%s</span><span class="sbgo">Read the research &rarr;</span></div></a>' % (
                book['slug'], kind, partial, promo, _esc(states), _esc(book['name'].lower()),
                _mark(book['mark']), _esc(book['name']), _esc(book['status']), _esc(book['dek']), _chips(book)))
    state_names = []
    seen = set()
    for book in books:
        for name in book.get('states') or []:
            if name not in seen:
                seen.add(name)
                state_names.append(name)
    options = ''.join('<option>%s</option>' % _esc(n) for n in sorted(state_names))
    withheld = ''.join('<li><b>%s.</b> %s</li>' % (_esc(w['name']), _esc(w['reason'])) for w in doc['withheld'])
    index = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span>'
        '<span aria-current="page">Sportsbooks</span></nav>'
        '<header class="directory-head"><div class="eyebrow">Independent research</div><h1>Sportsbook reviews</h1>'
        '<p>Compare published withdrawal policies, state evidence and account limits. Sources checked '
        + _esc(checked) + '.</p>'
        '<a class="directory-compare" href="comparison/">Compare sportsbooks &rarr;</a>'
        '<details><summary>Evidence and scoring limits</summary><p>%s</p>'
        '<a href="how-we-score/">Why we withhold scores</a> · <a href="../about.html#standards">Editorial standards</a> · '
        '<a href="../about.html#corrections">Corrections</a></details></header>'
        '<section class="sb-key" aria-label="How to read these pages">'
        '<div><span class="sb-basis reg">Regulator record</span><p>A state regulator names the book. It proves that one state and nothing more.</p></div>'
        '<div><span class="sb-basis pub">Published evidence</span><p>The operator says it in its own terms or help pages. It is a policy, not something we tested.</p></div>'
        '<div><span class="sb-basis ed">Watchdog advice</span><p>What we would check on your own account before you deposit. It is our opinion and is labeled that way.</p></div>'
        '</section>'
        '<div class="book-search"><label for="bookquery">Find a sportsbook</label><input type="search" id="bookquery" placeholder="Search by name" aria-controls="sbgrid"></div>'
        '<div class="sbfilters" role="group" aria-label="Filter sportsbooks">'
        '<button type="button" class="on" aria-pressed="true" data-filter="all">All</button>'
        '<button type="button" data-filter="mapped">Full operator list read</button>'
        '<button type="button" data-filter="partial">Partial evidence</button>'
        '<button type="button" data-filter="status">Status notes</button>'
        '</div>'
        '<div class="fld" style="max-width:320px;margin:0 0 14px"><label for="sbstate">State named in our evidence</label>'
        '<select id="sbstate"><option value="">Any state</option>%s</select>'
        '<p class="muted small" id="sbstatehelp">Only documented matches are shown. Coverage is partial. An omitted book may still be available.</p></div>'
        '<p id="bookcount" role="status"></p><div class="sbgrid" id="sbgrid">%s</div>'
        '<section class="panel" style="margin-bottom:18px"><div class="pb prose"><h2>Outside the comparison</h2><ul>%s</ul>'
        '<p><a href="comparison/">Compare the six reviews</a> · <a href="how-we-score/">Scoring method</a> · <a href="justbet.html">JustBet</a> · <a href="../reviews/">Handicapper reviews</a> · <a href="../how-we-grade.html">How handicapper records are graded</a> · <a href="../cappers.html">Rankings</a></p>'
        '</div></section>'
        '<script>'
        '(function () {'
        '  var filter = "all";'
        '  var state = "";'
        '  function apply() {'
        '    var query = document.getElementById("bookquery").value.trim().toLowerCase(), count = 0;'
        '    document.querySelectorAll("#sbgrid .sbcard").forEach(function (card) {'
        '      var kind = card.getAttribute("data-kind");'
        '      var partial = card.getAttribute("data-partial") === "1";'
        '      var promo = card.getAttribute("data-promo") === "1";'
        '      var states = (card.getAttribute("data-states") || "").split("|");'
        '      var ok = filter === "all"'
        '        || (filter === "mapped" && kind === "review" && !partial)'
        '        || (filter === "partial" && partial && kind === "review")'
        '        || (filter === "promo" && promo)'
        '        || (filter === "status" && kind === "status");'
        '      if (state && (kind !== "review" || states.indexOf(state) < 0)) ok = false;'
        '      card.hidden = !ok || !card.dataset.name.includes(query);'
        '      if (!card.hidden) count++;'
        '    });'
        '    document.getElementById("bookcount").textContent = count ? count + (count === 1 ? " result" : " results") : "No matches. Clear the name or change the filters.";'
        '  }'
        '  document.getElementById("bookquery").addEventListener("input", apply);'
        '  apply();'
        '  document.querySelectorAll(".sbfilters button").forEach(function (btn) {'
        '    btn.addEventListener("click", function () {'
        '      filter = btn.getAttribute("data-filter");'
        '      document.querySelectorAll(".sbfilters button").forEach(function (b) { b.classList.toggle("on", b === btn); b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });'
        '      apply();'
        '    });'
        '  });'
        '  document.getElementById("sbstate").addEventListener("change", function () { state = this.value; apply(); });'
        '})();'
        '</script>'
    ) % (_esc(doc['intro']), options, ''.join(cards), withheld)
    save('',
         'Sportsbook Research and Comparison | Handicapper Watchdog',
         'Sportsbook research for DraftKings, FanDuel, bet365, Fanatics, Caesars and BetMGM. Findings only where a source was checked. No numeric scores and no signup links.',
         index)


def _write_legal(site, meta=None):
    """About, privacy, terms, and contact. Indexable. Profiles stay noindex."""
    robots = ''
    pages = (
        ('about.html',
         'About Handicapper Watchdog: Neutral Records and Sourced Reviews',
         'A neutral site: we grade picks posted in public and collect what bettors say about pick sellers, with every source linked. You decide.',
         '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">About</span></nav>
<div class="pagehead"><div><div class="eyebrow">About Handicapper Watchdog</div><h1>Independent research for sports bettors</h1>
<p class="muted">We serve the bettor. We grade public picks, examine sales claims and compare sportsbook policies so readers can check the evidence for themselves.</p></div></div>
<section class="panel" style="margin-bottom:18px"><div class="pb prose">
<h2 id="standards">Editorial standards</h2>
<p>TrustMyRecord operates Handicapper Watchdog. <a href="pricing.html">Watchdog Pro subscriptions</a> fund our work. Nobody can buy a ranking, favorable coverage, a verification label or the removal of a finding. We disclose relevant ownership, compensation and commercial ties on the affected review. Related businesses face the same evidence requirements.</p>
<h3>What counts as evidence</h3>
<p>A posted policy tells us what a company promises. A dated test shows what happened in that test. We cite the original document, identify the date and jurisdiction where relevant, and require regulator records to verify licensing. We distinguish published claims from independently checked results.</p>
<p>We label editorial judgments and attribute consumer reports. An allegation is not a finding. We seek corroboration and offer a right of reply before publishing material criticism. Missing evidence stays visible. We withhold overall scores when required measurements are missing.</p>
<h3 id="labels">What our labels mean</h3>
<ul><li><b>Independently tracked record.</b> Picks posted in public before the game, captured by TrustMyRecord and graded against the final score. The seller has no control over it.</li>
<li><b>Verified.</b> A specific claim we checked against an original source, with the source linked and dated. It covers that claim only, not the business as a whole.</li>
<li><b>Seller claim.</b> Something a seller says about itself that we have not been able to check. We repeat it with attribution and never count it as a record.</li>
<li><b>Customer report.</b> An account from a buyer, attributed and linked. One report is not a pattern.</li>
<li><b>Allegation.</b> A serious claim made by a third party that has not been proven.</li>
<li><b>Not verified.</b> We looked for evidence and could not find enough to confirm or reject the claim.</li></ul>
<h3 id="business">Business and press contact</h3>
<p>For corrections, replies, partnerships, licensing and press, write to <a href="mailto:contact@handicapperwatchdog.com">contact@handicapperwatchdog.com</a> or use the <a href="contact.html">contact form</a>. Writers can find figures, charts and citation help on the <a href="media.html">media page</a>. Subscribers can reach billing support at the same address.</p>
<p><a href="reviews/how-we-rate.html">Pick service criteria</a> · <a href="sportsbooks/how-we-score/">Sportsbook criteria</a> · <a href="how-we-grade.html">Record grading</a></p>
<details class="faq"><summary>How we evaluate betting communities</summary><p>These are proposed weights. Each category needs dated evidence before any score can be awarded.</p><ul>{COMMUNITY}</ul></details>
<h2 id="corrections">Corrections and right of reply</h2>
<p>Readers and businesses can <a href="contact.html">request a correction or submit a reply</a>. Include the page address, exact claim and a link to supporting evidence. Please omit private account and payment details.</p>
<p>We check the original sources and new evidence, flag material uncertainty during review and publish relevant responses with attribution. For material corrections we date the note on the affected page, explain what changed and why, and update related comparisons. We distinguish corrections from later policy changes.</p>
<h2>Why this site exists</h2>
<p>Before you pay a handicapper, you search their name. What comes back is usually their own sales page, a few reviews you cannot trace, and forum threads scattered across ten years. Handicapper Watchdog puts that in one place: what a seller claims, what buyers have said about them, and, where the picks were posted in public, a graded record of how they did.</p>
<h2>What we do</h2>
<h3>1. We keep records of handicappers who post picks for free</h3>
<p>We watch public posts on X, Reddit and betting forums and grade every pick that was posted before the game started. Today that covers {MONITORED} accounts and {GRADED} graded picks. Nobody sends us a record, and nobody can edit one. <a href="how-we-grade.html">How a record is graded</a> · <a href="cappers.html">See the rankings</a></p>
<h3>2. We review the people and services who sell picks</h3>
<p>For each pick seller we read their own pages (prices, guarantees, claims about past results) and then collect what bettors have posted about them: forum threads, Reddit posts, review sites and news reports. Each review lists every source with a link and the date we read it. There are {REVIEWS} reviews on the site now. <a href="reviews/">All handicapper reviews</a></p>
<h3>3. We keep watching</h3>
<p>New posts about pick sellers are collected every week, and the free records update through the day. When new evidence comes in, the review is updated and its date changes, so you can see how fresh it is.</p>
<h2>What we cannot tell you</h2>
<p>We cannot confirm that any single post is true. A post can come from an honest buyer, an angry loser, a rival seller, or someone paid to praise a service. We do not know who is behind most accounts, and we do not pretend to. What we can tell you is what was posted, where, and when.</p>
<p>So every statement on a review page carries a label: <strong>verified</strong> (we checked it ourselves), <strong>seller claim</strong> (the seller says it about itself), <strong>customer report</strong> (a buyer says it happened to them) or <strong>allegation</strong> (a serious claim nobody has proven). An allegation is never repeated as fact.</p>
<h2>Where there is smoke</h2>
<p>One bad post means very little. People lose bets and get angry. A pattern is different. When seven different buyers, on different sites and in different years, describe the same problem (a guarantee that only pays in more picks, a record that changes from page to page, a phone call pushing a bigger package), that tells you something a single post cannot. We show you the whole pattern, good and bad, so you can weigh it yourself.</p>
<p>We also tell you when the evidence itself looks weak: reviews posted in a cluster on the same days, review sites owned by the network that sells the picks, sponsored posts without a label, or simply too few posts to say anything.</p>
<h2>Why you can trust what you read here</h2>
<ul>
<li>No handicapper pays us. We take no advertising, affiliate fees, free picks or placement money from any service we review.</li>
<li>A seller cannot buy a better rank, a badge, a featured row or the removal of a bad post.</li>
<li>We make no picks of our own and run no sportsbook, so we have nothing to sell you on any game.</li>
<li>Our money comes from readers, through Watchdog Pro, which adds full pick logs and deeper research.</li>
<li>Every fact links to its source, so you can check our work.</li>
</ul>
<h2>How to use this site</h2>
<ol>
<li>Look the seller up in our <a href="reviews/">reviews</a> and read the sources, not only our summary.</li>
<li>Ask the seller for every pick from the last 12 months with the line, the odds and the time it was sent. A list of hot streaks is not a record.</li>
<li>Compare their win rate with the win rate their prices need. At standard odds you need about 52.4% just to break even.</li>
<li>Read the guarantee closely. Most pay back in more picks, not money.</li>
<li>Check the free <a href="cappers.html">rankings</a> to see what public handicappers really do over hundreds of picks.</li>
</ol>
<h2>Common questions</h2>
<h3>Is Handicapper Watchdog legit?</h3>
<p>Yes. We are an independent research site. We do not sell picks, and no handicapper pays us. Every review links its sources so you can check what we found.</p>
<h3>Are the customer reviews true?</h3>
<p>We cannot promise that. We report what people posted, label it, and link it. Where many independent posts say the same thing, we say so. Where the evidence is thin or looks staged, we say that too.</p>
<h3>Can a handicapper pay to remove a review?</h3>
<p>No. A seller can correct a wrong fact with a source and can have a reply published. Money does not change a page.</p>
<h3>Do you care whether a handicapper wins or loses?</h3>
<p>No. We grade every public pick the same way and report the result. A winning record and a losing record are both just information.</p>
<h3>Do you sell picks?</h3>
<p>No. Watchdog Pro sells research: full graded pick logs and breakdowns. We make no picks of our own.</p>
<p class="muted small">Past results are not predictions. 21+. Gambling problem? Call 1 800 GAMBLER.</p>
<p><a href="how-we-grade.html">How we grade</a> · <a href="reviews/">Reviews</a> · <a href="cappers.html">Rankings</a> · <a href="pricing.html">Watchdog Pro</a> · <a href="contact.html">Corrections</a></p>
</div></section>'''),
        ('privacy.html',
         'Privacy Policy | Handicapper Watchdog',
         'What Handicapper Watchdog collects on this static site, including the analytics tag, and what it does not collect.',
         '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Privacy</span></nav>
<div class="pagehead"><div><div class="eyebrow">Privacy</div><h1>Privacy policy</h1>
<p class="muted">The free site needs no account. Watchdog Pro accounts are covered by the <a href="pro-privacy.html">Watchdog Pro privacy notice</a>.</p></div></div>
<section class="panel" style="margin-bottom:18px"><div class="pb prose">
<p>Reading the free pages needs no account, name or email. Watchdog Pro asks for an email address. Payments run on Stripe, so card numbers never reach this site. What a Pro account keeps is listed in the <a href="pro-privacy.html">Watchdog Pro privacy notice</a>.</p>
<p>If you arrive from a creator partner link (?ref=CODE), Handicapper Watchdog may set a signed first party attribution cookie (hwd_ref) for up to 60 days so the referring creator is credited if you subscribe. No advertising cookies are set.</p>
<p>Each page loads Google Analytics with the measurement id G-SC607ZYK1F. Google can receive the usual analytics fields for that tag, including the page address, a rough location, and the device. That tag is how visits are counted. Google's own policy is at <a href="https://policies.google.com/privacy" rel="noopener noreferrer">policies.google.com/privacy</a>.</p>
<p id="mobile-app">The standalone Handicapper Watchdog mobile app is separate from this website. It does not use Google Analytics, and it has no ads, no advertising ID and no ad tracking. When the app loads public data from handicapperwatchdog.com, our host Cloudflare receives the IP address and basic device details needed to deliver it. Pages of this website opened from the app follow the website policy above.</p>
<p>The public domain registration uses a privacy service. It does not list a personal name. This policy does not publish a home address.</p>
<p>Handicapper Watchdog does not sell personal information and does not run a marketing list. Pro members get account emails only: sign in links, receipts and billing notices.</p>
<p>Consumer complaints submitted by the contact form are stored as support records for 180 days. Support email is separate. Questions, data requests and corrections go through the <a href="contact.html">contact page</a>, which reaches us by email.</p>
<p class="muted small">Domain registration checked 28 Oct 2026. 21+.</p>
</div></section>'''),
        ('terms.html',
         'Terms of Use | Handicapper Watchdog',
         'Handicapper Watchdog publishes past results. It is not a sportsbook, not betting advice, and not a guarantee.',
         '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Terms</span></nav>
<div class="pagehead"><div><div class="eyebrow">Terms</div><h1>Terms of use</h1>
<p class="muted">Records on this site are past results. They are not a promise about the next game.</p></div></div>
<section class="panel" style="margin-bottom:18px"><div class="pb prose">
<p>You may read the public pages. You may not scrape them in a way that knocks the site over, and you may not present a Watchdog record as your own grade.</p>
<p>Handicapper Watchdog is not a sportsbook, not a handicapper, and not a financial adviser. Nothing on the site is an instruction to bet. Gambling has a cost. 21+. If gambling is a problem, call 1 800 GAMBLER.</p>
<p>Watchdog Pro is a subscription sold on the <a href="pricing.html">pricing page</a> and covered by the <a href="pro-terms.html">Watchdog Pro subscription terms</a>, including billing, cancellation and refunds.</p>
<p>Reviews are opinions grounded in the sources named on each page. A correction path is on the <a href="contact.html">contact page</a>.</p>
</div></section>'''),
        ('contact.html',
         'Contact and Support | Handicapper Watchdog',
         'Contact Handicapper Watchdog for Watchdog Pro support, billing questions and corrections. We reply by email.',
         '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Contact</span></nav>
<div class="pagehead"><div><div class="eyebrow">Contact</div><h1>Support and corrections</h1><a class="case-link" href="#complaint">Report a consumer dispute or update a complaint &rarr;</a>
<p class="muted">Questions about Watchdog Pro, billing, your account, or a record on the site. We reply by email, usually within one business day.</p></div></div>
<section class="panel" style="margin:16px 0 18px"><div class="pb">
<div id="complaint"><div id="follow-up"></div></div>
<form id="cf" class="cform" method="post" action="/api/contact" novalidate>
<noscript>Enable JavaScript to submit this form. Do not send account credentials or payment details.</noscript>
<div class="fld"><label for="cfe">Your email</label><input id="cfe" name="email" type="email" required autocomplete="email" placeholder="you@example.com"></div>
<div class="fld"><label for="cft">Topic</label><select id="cft" name="topic"><option>Watchdog Pro question</option><option>Billing or cancellation</option><option>Sign in problem</option><option>Correction to a record</option><option>Something else</option><option value="Consumer complaint">Consumer complaint</option><option value="Complaint follow-up">Complaint follow-up or reply</option></select></div>
<fieldset id="case-details" hidden disabled>
<legend>Consumer disputes</legend>
<p>Report an issue with a sportsbook, pick service, forum or Watchdog. Your report goes to Watchdog support for review. We cannot order refunds, reverse grades at another company or guarantee a response from that company.</p>
<p class="case-note">TrustMyRecord operates Watchdog. We have a conflict of interest when a report concerns one of our own products. <a href="about.html#corrections">Review and correction policy</a></p>
<div class="case-grid">
<div class="fld"><label for="case-name">Business or community</label><input id="case-name" maxlength="100" required></div>
<div class="fld"><label for="case-kind">Issue</label><select id="case-kind" required><option value="">Choose an issue</option>
<option>Withdrawal or deposit</option><option>Account restriction</option><option>Grading or record</option><option>Subscription or refund</option><option>Advertising or sales claim</option><option>Moderation or impersonation</option><option>Other</option></select></div>
<div class="fld"><label for="case-date">Incident date (if known)</label><input type="date" id="case-date"></div>
<div class="fld"><label for="case-place">State or country (optional)</label><input id="case-place" maxlength="60"></div>
</div>
<div class="fld" id="case-update" hidden><label for="case-ref">Original Watchdog reference</label><input id="case-ref" pattern="[A-Za-z0-9_\\-]{8,64}" title="Use the reference from the Watchdog email, without spaces" maxlength="64" autocomplete="off"><label for="case-stage">What changed?</label><select id="case-stage"><option>Additional evidence</option><option>Business reply</option><option>Still unresolved</option><option>Partially resolved</option><option>Resolved by agreement</option><option>Correction or withdrawal</option></select></div>
<div class="fld"><label for="case-prior">What have you already tried?</label><textarea id="case-prior" maxlength="600" placeholder="Describe prior contact and any response, or say you have not contacted them."></textarea></div>
<div class="fld"><label for="case-proof">Supporting evidence</label><textarea id="case-proof" maxlength="750" placeholder="Describe a dated receipt, published rule or public post. Say if no evidence is available." required></textarea></div>
<div class="fld"><label for="case-goal">Requested outcome</label><input id="case-goal" required maxlength="250"></div>
</fieldset>
<div class="fld"><label for="cfm">Message</label><textarea id="cfm" name="message" required maxlength="4000" placeholder="For a correction, include the Watchdog page, the sentence, and the source that shows otherwise."></textarea></div>
<div class="hp" aria-hidden="true"><label for="cfw">Leave this empty</label><input id="cfw" name="website" tabindex="-1" autocomplete="off"></div>
<section id="case-actions" hidden>
<p>Omit passwords, sign-in links, ID documents, full account numbers and payment details. Use public evidence only. Watchdog stores a support record for 180 days. Support email may remain separately.</p>
<label class="case-consent"><input type="checkbox" id="case-consent">I have removed sensitive details and understand this is a private report to Watchdog. It does not file a complaint with a regulator or authorize publication.</label>
<div id="case-review" hidden><h2>Review your report</h2><pre></pre><button class="btn ghost" type="button" id="case-edit">Edit report</button></div>
</section>
<div><button class="btn" type="submit" disabled>Send message</button></div>
<p id="cfout" class="cfout" role="status" aria-live="polite"></p>
<section id="case-receipt" hidden aria-labelledby="receipt-heading">
<h2 id="receipt-heading">Keep your reference</h2>
<p id="receipt-ids"></p>
<p>This confirms receipt only. Save the original reference for all updates. The download contains reference numbers and a date only.</p>
<button class="btn ghost" type="button" id="receipt-save">Download receipt</button>
<button class="btn ghost" type="button" id="receipt-update">Follow up on this case</button>
</section>
</form>
</div></section>
<section class="panel" style="margin-bottom:18px"><div class="pb prose">
<h2>How a dispute is reviewed</h2>
<ol><li><b>Intake.</b> Save the reference. A submission is a report, not a finding.</li>
<li><b>Review.</b> We check the timeline against dated evidence. If we need more information or permission to share details, we ask by email.</li>
<li><b>Reply.</b> Businesses can submit their account of events. We check the sender and supporting documentation before relying on a reply.</li>
<li><b>Outcome.</b> An agreement reported by one party stays unverified until we can corroborate the outcome. If the evidence conflicts, the issue can remain unresolved. Either party can submit new evidence.</li></ol>
<h2>Following up on a dispute</h2>
<p>Keep your reference and the original evidence. <a href="#follow-up">Send an update, response or correction</a> with that reference. A reference identifies a message. It does not establish identity or prove a claim.</p>
<p>We distinguish a reported outcome from an independently verified resolution. We review documents and seek a response before publishing material criticism. Never include private evidence in a public post.</p>
<h2>Billing, fast</h2>
<p>Manage or cancel Watchdog Pro any time from <a href="account.html">your account</a>. That opens Stripe's billing portal, where you can switch plans, update your card and download invoices. Canceling keeps Pro until the end of the period you paid for.</p>
<h2>Corrections</h2>
<p>If a page states a number, a date, or a description of someone else's site, and that description is wrong, the correction needs three things: the Watchdog page, the sentence, and the source page that shows otherwise.</p>
<p>An allegation from a forum stays labeled as that person's post. A correction can ask for a clearer label. It does not turn the post into a finding, and it does not turn a denial into a finding either, unless a document is attached.</p>
<p><a href="reviews/cappertek.html#corrections">CapperTek corrections</a> · <a href="about.html">About</a> · <a href="privacy.html">Privacy</a></p>
</div></section>
<script src="pro.js"></script>
<script src="contact.js?v=6"></script></div></section>'''),
    )
    meta = meta or {}
    rdir = os.path.join(site, 'reviews')
    nrev = len([f for f in os.listdir(rdir) if f.endswith('.html') and f != 'index.html']) if os.path.isdir(rdir) else 0
    fills = {'{MONITORED}': '{:,}'.format(meta.get('monitored') or 0), '{GRADED}': '{:,}'.format(meta.get('graded_picks') or 0), '{REVIEWS}': str(nrev)}
    fills['{COMMUNITY}'] = ''.join(
        '<li><b>%s (%d%%)</b>: %s</li>' % (_esc(label), weight, _esc(evidence))
        for label, weight, evidence in research_ui.COMMUNITY_CRITERIA)
    for name, title, desc, body in pages:
        for k, v in fills.items():
            body = body.replace(k, v)
        html = _document(0, name, title, desc, 'https://handicapperwatchdog.com/' + name, body, robots)
        with open(os.path.join(site, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)
    from tools import media_page
    if meta.get('built_at'):
        media_page.write(site, _document, meta, nrev)


def _write_pro_legal(site):
    """Watchdog Pro subscription terms and privacy notice: drafts for owner review (docs/LEGAL_REVIEW.md), noindex and
    out of the sitemap until approved. The public terms.html and privacy.html stay as they are."""
    drafts = (
        ('pro-terms.html', 'Subscription terms', 'Watchdog Pro Subscription Terms | Handicapper Watchdog',
         'The terms for a Watchdog Pro subscription: billing, renewal, cancellation, refunds and acceptable use.'),
        ('pro-privacy.html', 'Privacy notice', 'Watchdog Pro Privacy Notice | Handicapper Watchdog',
         'What a Watchdog Pro subscription collects, the sign in cookie, and the providers that run the service.'),
    )
    for name, crumb, title, desc in drafts:
        src = os.path.join(HERE, 'content', name)
        if not os.path.isfile(src):
            continue
        with open(src, encoding='utf-8') as f:
            article = f.read().strip()
        body = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span>'
                '<a href="pricing.html">Watchdog Pro</a><span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>\n%s'
                '<script src="pro.js"></script>') % (crumb, article)
        html = _document(0, name, title, desc, 'https://handicapperwatchdog.com/' + name, body, 'noindex')
        with open(os.path.join(site, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(html)


def _indexable_profile_ids(site, cappers):
    """Return profile ids whose built page is indexable (no noindex tag), or None if profiles are not built yet."""
    from tools import capper_slugs
    found_any = False
    ids = set()
    for r in _public(cappers):
        path = os.path.join(site, capper_slugs.file_of(r))
        if os.path.isfile(path):
            found_any = True
            if not _noindex(path):
                ids.add(r['id'])
    return ids if found_any else None


def stamp_public_pages(site):
    """Fill the public pages with masked rankings so Google can read them without JavaScript.

    Profile, account, and compare pages stay noindex and out of the sitemap.
    Handles, slugs, and post text are never written.
    """
    with open(os.path.join(site, 'data', 'index.json'), encoding='utf-8') as f:
        doc = json.load(f)
    meta, cappers = doc.get('meta') or {}, doc.get('cappers') or []
    lastmod = str(meta.get('built_at') or '')[:10]
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', lastmod):
        lastmod = datetime.now(timezone.utc).date().isoformat()
    # Keep homepage HTML compact and prevent crawl equity from bleeding into noindex profiles.
    home_link_ids = _indexable_profile_ids(site, cappers)
    pages = {
        'index.html': {
            'coverage': _home_coverage(cappers), 'live': _live(meta), 'board': _ranked(cappers, RANK_FIRST, link_ids=home_link_ids), 'sports': _sports(cappers),
            'reality': _reality(meta, cappers), 'pending': _esc(_pending(meta)),
            'jsonld': _itemlist(cappers, 'https://handicapperwatchdog.com/', 'Top established handicappers by units', link_ids=home_link_ids),
            'top': _home_top(cappers, link_ids=home_link_ids), 'books': _home_books(), 'bookdate': _home_book_date(), 'recent': _home_reviews(), 'stats': _home_stats(meta, cappers),
            'top3': _home_top3(cappers, link_ids=home_link_ids), 'books3': _home_books3(), 'bookchk': _home_book_date().strip().rstrip('.'), 'sportbar': _home_sportbar(cappers),
        },
        'cappers.html': {
            'fresh': _fresh(meta), 'rows': _ranked(cappers, 100000, link_ids=home_link_ids), 'pending': _esc(_pending(meta)),
            'sportnav': _sport_nav(cappers), 'alerts': _rank_alerts(),
            'jsonld': _itemlist(cappers, 'https://handicapperwatchdog.com/cappers.html', 'Established handicapper rankings', link_ids=home_link_ids),
        },
    }
    for filename, slots in pages.items():
        path = os.path.join(site, filename)
        if not os.path.isfile(path):
            continue
        with open(path, encoding='utf-8', newline='') as f:
            html = f.read()
        for name, inner in slots.items():
            html = _fill(filename, html, name, inner, _MARKERS[filename])
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(html)
    FOOTER_SPORTS[:] = [(_sport_slug(s), s) for s in _sport_pages(cappers)]  # only sport pages this build writes
    _write_guides(site, meta, cappers)
    _write_404(site)
    from tools import luck_page
    luck_page.write(site, _document, publisher.ref())
    _write_pending(site, meta)
    _write_board(site)
    _write_learn(site, meta, cappers)
    _write_research(site, meta, cappers, link_ids=home_link_ids)
    _write_sport_pages(site, cappers, link_ids=home_link_ids)
    _write_editorial(site, cappers)
    _write_legal(site, meta)
    import newsroom
    newsroom.write(site, _document)
    _write_pro_legal(site)
    _write_retired_rating(site)
    _link_reviews_back(site)
    _seo_pass(site)
    _write_sitemap(site, lastmod)
    if SHARE_CARDS:  # after the sitemap: a new picture never makes a page look newly edited
        import article_cards
        article_cards.apply(site)
    import buyer_reports   # off unless HWD_BUYER_REPORTS=1: needs the owner's yes and the API switched on first
    if buyer_reports.on():
        buyer_reports.apply(site, _document, buyer_reports.names_from(os.path.join(HERE, 'content', 'reviews_v2')))


def _link_reviews_back(site):
    """Guides, research and sport pages point back to the reviews they are about."""
    import review_links
    v2 = {}
    for name in sorted(os.listdir(os.path.join(HERE, 'content', 'reviews_v2'))):
        if name.endswith('.json'):
            with open(os.path.join(HERE, 'content', 'reviews_v2', name), encoding='utf-8') as f:
                rev = json.load(f)
            v2[rev['slug']] = rev
    review_links.link_back(site, v2)


def _publish_light_data(site):
    """Runs after the static pages are stamped. The public index keeps what rankings need; the homepage gets a small file of its own."""
    path = os.path.join(site, 'data', 'index.json')
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    meta, rows = doc['meta'], doc['cappers']
    # The public table and interactive filters must start with the same qualifiers.
    # Never expand the public sport sample beyond the existing disclosure limit.
    leaders = set()
    sports = []
    for sp in sorted(_sport_depth(rows)):
        top = _sport_leaders(rows, sp)[:_SPORT_PUBLIC_LIMIT]
        if top:
            sports.append(sp)
            leaders.update((r['id'], sp) for _, r, _ in top)
    keep = ('id', 'w', 'l', 'p', 'picks', 'win_pct', 'units', 'roi', 'streak', 'last_pick', 'first_pick', 'profile', 'basic', 'tier', 'r7', 'r30', 'sports', 'name', 'src', 'link', 'u')
    slim = []
    for r in rows:
        s = {k: r[k] for k in keep if k in r}
        s['bs'] = {k: v for k, v in (r.get('bs') or {}).items() if (r['id'], k) in leaders}
        if r['picks'] >= 100 and r.get('spark'):
            s['spark'] = r['spark']
        slim.append(s)
    cut = (datetime.now(timezone.utc) - timedelta(days=21)).strftime('%Y-%m-%d')
    pick = {}

    def top(rule, key, n=6):
        for r in sorted((r for r in slim if rule(r)), key=key)[:n]:
            pick[r['id']] = r
    top(lambda r: r['picks'] >= 100 and r.get('units') is not None, lambda r: -r['picks'], 100000)
    top(lambda r: r.get('r30') and r['r30']['picks'] >= 10, lambda r: -r['r30']['net'])
    top(lambda r: r.get('r7') and r['r7']['picks'] >= 5, lambda r: -r['r7']['net'])
    top(lambda r: r['picks'] >= 50 and r.get('roi') is not None, lambda r: -r['roi'])
    top(lambda r: (r.get('first_pick') or '') >= cut and r['picks'] >= 10 and (r.get('units') or 0) > 0, lambda r: -r['units'])
    top(lambda r: r.get('r30') and r['r30']['picks'] > 0, lambda r: -r['r30']['picks'])
    home_meta = {k: meta.get(k) for k in ('built_at', 'tracked', 'monitored', 'graded_picks', 'live', 'halves', 'established', 'established_up')}
    home_meta['first_pick'] = min((r['first_pick'] for r in slim if r.get('first_pick')), default=None)
    home = {'meta': home_meta, 'cappers': [dict(r, bs={}) for r in sorted(pick.values(), key=lambda r: -r['picks'])],
            'nets': sorted(round(r['r30']['net'], 2) for r in slim if r.get('r30') and r['r30']['picks'] >= 20 and r['r30'].get('net') is not None)}
    with open(os.path.join(site, 'data', 'home.json'), 'w', encoding='utf-8') as f:
        json.dump(home, f, separators=(',', ':'))
    with open(os.path.join(site, 'data', 'ids.json'), 'w', encoding='utf-8') as f:
        json.dump({'sports': sports, 'ids': [[r['id'], r['picks'], '%d-%d%s' % (r['w'], r['l'], '-%d' % r['p'] if r['p'] else '')] + ([r['name']] if r.get('name') else []) + ([r['u']] if r.get('name') and r.get('u') else []) for r in slim]}, f, separators=(',', ':'))
    doc['cappers'] = slim
    doc['meta'] = {k: v for k, v in meta.items() if k != 'odds_study'}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, separators=(',', ':'))


PROFILE_INDEX_MIN = 100  # 20 Nov 2026: only established samples are indexable (thin template pages hurt the whole site)
DIRECTORY_MIN = 20  # the directory still lists every account with a real sample

# --- HWD_PREVIEW_SEO (OFF unless the environment sets HWD_PREVIEW_SEO=1; the default build never touches this block) ---
SEO_PREVIEW = os.environ.get('HWD_PREVIEW_SEO') == '1'


FULL = {}  # {id: ungated profile} for the size of record the index gate looks at. Memory only: the splits are Pro, never written to a public file.
FULL_MIN = 50


def _seo_plan(site, index):
    """Quality-gated indexing decisions and unique profile content (tools/profile_quality.py, tools/profile_seo.py)."""
    sys.path.insert(0, os.path.join(HERE, 'tools'))
    import profile_quality
    import profile_seo
    today = datetime.now(timezone.utc).date()
    try:
        today = datetime.strptime(os.environ.get('HWD_SEO_TODAY') or '', '%Y-%m-%d').date()
    except ValueError:
        pass
    state_path = os.path.join(HERE, '.cache', 'seo_index_state.json')
    try:
        with open(state_path, encoding='utf-8') as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    profile_seo.set_context(index)
    plan = profile_quality.plan(index, lambda cid: FULL.get(cid) or _public_profile(site, cid), _who, today, state)
    if os.environ.get('HWD_SEO_SAVE_STATE') == '1':
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        profile_quality.save_state(plan, state_path)
    return plan, profile_seo


def _seo_related(r, index, plan):
    """Up to 4 indexable profiles in the same sport and tier (stable order), for the profile page."""
    top = (r.get('sports') or [None])[0]
    pool = [p for p in index if p['id'] != r['id'] and plan.get(p['id'], {}).get('index') and top in (p.get('sports') or [])[:2] and p.get('tier') == r.get('tier')]
    pool.sort(key=lambda p: (-p['picks'], p['id']))
    start = int(hashlib.md5(r['id'].encode()).hexdigest(), 16) % max(len(pool), 1)
    return [pool[(start + k) % len(pool)] for k in range(min(4, len(pool)))]
def _seo_links(site, index):
    """Internal links pass (reviews, sport pages, research pages, profiles); see tools/seo_links.py."""
    plan, _gen = _seo_plan(site, index)
    sys.path.insert(0, os.path.join(HERE, 'tools'))
    import seo_links
    return seo_links.apply(site, index, plan, _who)
# --- end HWD_PREVIEW_SEO ---


def _day(iso):
    try:
        d = datetime.strptime(iso[:10], '%Y-%m-%d')
    except (TypeError, ValueError):
        return None
    return '%d %s %d' % (d.day, d.strftime('%b'), d.year)


def _board_stats(index):
    """Reference numbers for comparing one account with every other established account."""
    est = [r for r in index if r.get('picks', 0) >= PROFILE_INDEX_MIN and r.get('units') is not None]
    rois = sorted(r['roi'] for r in est if r.get('roi') is not None)
    return {'n': len(est), 'rois': rois,
            'med_roi': rois[len(rois) // 2] if rois else None,
            'by_units': {r['id']: i + 1 for i, r in enumerate(sorted(est, key=lambda x: -x['units']))}}


def _ordinal(k):
    return '%d%s' % (k, 'th' if 10 <= k % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th'))


def _profile_read(r, c, rec_s, units_s, roi_s, board=None):
    """What this record actually says, written only from this account's own public numbers (data/index.json).
    Every sentence is chosen by the data, so no two established profiles read the same (20 Nov 2026)."""
    if not r.get('picks'):
        return ''
    n, wp, roi = r['picks'], r.get('win_pct'), r.get('roi')
    out = []
    weeks = None
    try:
        days = (datetime.strptime(r['last_pick'][:10], '%Y-%m-%d') - datetime.strptime(r['first_pick'][:10], '%Y-%m-%d')).days
        weeks = max(days / 7.0, 1.0)
    except (KeyError, TypeError, ValueError):
        pass
    if weeks:
        pace = n / weeks
        out.append('%s has %s graded pick%s over about %d week%s, roughly %s a week%s.' % (
            c, f'{n:,}', '' if n == 1 else 's', round(weeks), '' if round(weeks) == 1 else 's', ('%.0f' % pace) if pace >= 2 else ('%.1f' % pace),
            ', including all qualifying wins and losses in the tracked sample' if pace >= 40 else
            ', a light card where every pick moves the record' if pace < 5 else ''))
    if wp is not None and roi is not None:
        out.append('The win rate is %.1f%% across %s decisions. Pushes do not enter that percentage. '
                   'The return on priced stakes is %s. A single break-even threshold only applies when every selection has the same odds.' %
                   (wp, format(r['w'] + r['l'], ','), roi_s))
    if board and board.get('n') and r.get('units') is not None and roi is not None and n >= PROFILE_INDEX_MIN:
        rank = board['by_units'].get(r['id'])
        if rank:
            better = 100.0 * sum(1 for x in board['rois'] if x < roi) / len(board['rois'])
            out.append('Among the %d accounts with %d or more graded picks it ranks %s by units, and its ROI beats %d%% of them%s.' % (
                board['n'], PROFILE_INDEX_MIN, _ordinal(rank), round(better),
                ' (the middle account is at %+.1f%%)' % board['med_roi'] if board.get('med_roi') is not None else ''))
    sp = [x for x in (r.get('spark') or []) if isinstance(x, (int, float))]
    if len(sp) >= 8 and not SEO_PREVIEW:  # HWD_PREVIEW_SEO: the 25 point spark understates peak and drawdown; the stats table and prose use the full ledger
        peak, cur, low = max(sp), sp[-1], min(sp)
        at = sp.index(peak)
        dd = max(max(sp[:k + 1]) - sp[k] for k in range(len(sp)))
        phase = 'early in the record' if at < len(sp) / 3 else 'midway through' if at < 2 * len(sp) / 3 else 'late in the record'
        if peak > 0 and cur < peak - 1:
            out.append('The running units total peaked at %+.1f %s and now sits %.1f units below that high.' % (peak, phase, peak - cur))
        elif cur > 0 and cur >= peak - 1:
            out.append('The running units total is at or near its high (%+.1f), so the record is finishing stronger than it started.' % cur)
        elif peak <= 0:
            out.append('The running units total never got above break even; its low point was %+.1f.' % low)
        if dd >= 5:
            out.append('The deepest slide from a high point was %.1f units, the swing a follower would have had to sit through.' % dd)
    r30 = r.get('r30') or {}
    if r30.get('picks', 0) >= 15 and r30.get('roi') is not None and roi is not None:
        d = r30['roi'] - roi
        if abs(d) >= 3:
            out.append('The last 30 days (%d-%d over %d picks, %+.1f%% ROI) are running %s than the full record by %.1f points of ROI.' % (
                r30.get('w', 0), r30.get('l', 0), r30['picks'], r30['roi'], 'hotter' if d > 0 else 'colder', abs(d)))
        else:
            out.append('The last 30 days (%d-%d, %+.1f%% ROI) look much like the full record.' % (r30.get('w', 0), r30.get('l', 0), r30['roi']))
    if n < 300:
        link = '<a href="learn/sample-size.html">why %s pick%s is still a small sample</a>' % (f'{n:,}', '' if n == 1 else 's')
    elif wp is not None and roi is not None and (wp >= 52.4) != (roi >= 0):
        link = '<a href="learn/units-and-roi.html">why win rate and ROI can disagree</a>'
    else:
        link = '<a href="learn/break-even-win-rate.html">the break even win rate behind these numbers</a>'
    paras = ''.join('<p>%s</p>' % _esc(t) for t in out)
    return ('<section class="edsec profread"><h2>What the %s record shows</h2>%s<p class="muted small">Read more: %s.</p></section>') % (
        rec_s, paras, link)


PUBLIC_LEDGER_MAX = 10  # same cap as tools/verify_boundary.py: the free ledger never holds more


def _public_profile(site, cid):
    """The FREE profile file this build already publishes at data/p/<id>.json. Profile pages may only show
    what is in it, so the page can never reveal more than the public JSON does."""
    try:
        with open(os.path.join(site, 'data', 'p', cid + '.json'), encoding='utf-8') as f:
            p = json.load(f)
    except (OSError, ValueError):
        return {}
    return p if p.get('detail') else {}


def _profile_recent(pub, c):
    """Most recent graded picks (already public in data/p, already shown by capper.js), in the HTML so a
    crawler that does not run scripts sees them too. Graded games only: never pending picks or post text."""
    rows = [x for x in (pub.get('ledger') or [])[:PUBLIC_LEDGER_MAX] if x.get('r') in ('W', 'L', 'P')]
    if not rows:
        return ''
    res = {'W': 'Win', 'L': 'Loss', 'P': 'Push'}
    trs = ''.join('<tr><td class="l">%s</td><td class="l">%s</td><td class="l">%s</td><td class="l">%s</td><td>%s</td><td>%s</td><td class="hm">%s</td></tr>' % (
        _esc(_day(x.get('d')) or ''), _esc(x.get('sp') or ''), _esc(x.get('m') or ''), _esc(x.get('pk') or ''),
        ('%+d' % x['o']) if isinstance(x.get('o'), (int, float)) else 'n/a', res[x['r']], _esc(x.get('f') or '')) for x in rows)
    return ('<section class="sec"><h2>Most recent graded picks</h2><p class="muted small">The %d most recent graded picks for %s.</p><div class="tw"><table class="mini ledger"><thead><tr><th class="l">Date</th><th class="l">Sport</th>'
            '<th class="l">Game</th><th class="l">Pick</th><th>Odds</th><th>Result</th><th class="hm">Final</th></tr></thead><tbody>%s</tbody></table></div></section>') % (
                len(rows), c, trs)


def _profile_facts(r, pub, c, sport_slugs):
    """Record facts from public fields only (data/index.json and the free data/p file). No prose filler:
    every sentence is a number this account produced, and it is omitted when the number is missing."""
    if not r.get('picks'):
        return ''
    o = pub.get('overview') or {}
    st = o.get('streaks') or {}
    items = []
    first, last = _day(r.get('first_pick')), _day(r.get('last_pick'))
    if first and last:
        items.append('Graded from %s to %s.' % (first, last))
    if st.get('longest_win') or st.get('longest_loss'):
        items.append('Longest winning streak %d, longest losing streak %d%s.' % (
            int(st.get('longest_win') or 0), int(st.get('longest_loss') or 0), ', current streak %s' % _esc(st['current']) if st.get('current') else ''))
    if isinstance(o.get('avg_odds'), (int, float)) and o.get('avg_odds'):
        items.append('Typical price %+d, %s.' % (o['avg_odds'], 'mostly plus money' if o['avg_odds'] > 0 else 'heavy favorites' if o['avg_odds'] <= -150 else 'close to standard -110 pricing' if o['avg_odds'] <= -105 else 'near even money'))
    sp = [s for s in (r.get('sports') or []) if s]
    if sp:
        items.append('Graded in %s.' % ', '.join(
            ('<a href="sports/%s.html">%s</a>' % (sport_slugs[s], _esc(s))) if s in sport_slugs else _esc(s) for s in sp))
    if not items:
        return ''
    return ('<section class="edsec proffacts"><h2>Record facts for %s</h2><ul>%s</ul></section>') % (
        c, ''.join('<li>%s</li>' % t for t in items))


OLD_SLUGS = {}  # {earlier address: id}, filled by main()


def _write_profile_pages(site, index):
    """One real URL per account: handicappers/<name>/ (handicappers/<id>.html while the name is not on file). capper.js fills the page in; the headline record is in the HTML for search."""
    root = 'https://handicapperwatchdog.com/'
    folder = os.path.join(site, 'handicappers')
    os.makedirs(folder, exist_ok=True)
    from tools import capper_slugs
    if SHARE_CARDS:
        os.makedirs(os.path.join(site, 'og'), exist_ok=True)
    with open(os.path.join(HERE, 'capper.html'), encoding='utf-8') as f:
        shell = f.read().replace('\r\n', '\n')
    ranked = sorted((r for r in index if r['picks'] >= DIRECTORY_MIN), key=lambda r: -r['picks'])
    if not ranked:
        return
    board = _board_stats(index)
    seo_plan, seo_gen = _seo_plan(site, index) if SEO_PREVIEW else ({}, None)  # HWD_PREVIEW_SEO
    if SEO_PREVIEW:  # the gate's own set, so no page sends its crawl links to noindexed profiles
        indexable = [r for r in ranked if seo_plan.get(r['id'], {}).get('index')] or ranked
    else:
        indexable = [r for r in ranked if r['picks'] >= PROFILE_INDEX_MIN] or ranked
    iplace = {r['id']: i for i, r in enumerate(indexable)}
    place = {r['id']: i for i, r in enumerate(ranked)}
    try:
        sport_slugs = {s: _sport_slug(s) for s in _sport_pages(index)}  # the sport pages this build writes
    except Exception:
        sport_slugs = {}

    def code(r):
        return r['id'][:6].upper()

    def record(r):
        return '%d-%d%s' % (r['w'], r['l'], '-%d' % r['p'] if r['p'] else '')

    def units(r):
        return 'n/a' if r.get('units') is None else '%+.2f' % r['units']

    def roi(r):
        return 'n/a' if r.get('roi') is None else '%+.1f%%' % r['roi']

    names = collections.Counter(_who_long(r) for r in index if r['picks'] >= PROFILE_INDEX_MIN)
    for n, r in enumerate(index):
        cid, c = r['id'], code(r)
        w, wl = _who(r), _who_long(r)  # public name, or the Watchdog ID while the name is not on file
        if names.get(wl, 0) > 1 and r.get('src'):
            wl = '%s on %s' % (wl, r['src'])  # two established accounts share a name: keep titles and h1 unique
        graded = r['picks'] > 0
        url = root + capper_slugs.path_of(r)
        sports = ', '.join((r.get('sports') or [])[:4])
        if graded:
            title = '%s Record: %s, %s Units' % (wl, record(r), units(r))
            desc = '%s: %s graded picks, record %s, %s units, %s ROI%s. Graded by Handicapper Watchdog.'
            full = desc % (wl, f"{r['picks']:,}", record(r), units(r), roi(r), ' in ' + sports if sports else '')
            desc = full if len(full) <= 158 else desc % (wl, f"{r['picks']:,}", record(r), units(r), roi(r), '')
        else:
            title = '%s: No Graded Picks Yet' % wl
            desc = '%s is monitored by Handicapper Watchdog. No pick has been graded yet.' % wl
        start = iplace.get(cid, place.get(cid, 0) % len(indexable))
        peers = [indexable[(start + k) % len(indexable)] for k in range(1, 7)]
        peers = [p for p in peers if p['id'] != cid]
        kpis = ''.join('<div class="kv"><b>%s</b><span>%s</span></div>' % (_esc(a), b) for a, b in (
            (record(r), 'Record'), (units(r), 'Net units'), (roi(r), 'ROI'), (f"{r['picks']:,}", 'Graded picks')))
        body = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><a href="handicappers/">Handicappers</a>'
                '<span aria-hidden="true">/</span><span aria-current="page">%s</span></nav>'
                '<div class="pagehead"><div><div class="eyebrow">%s</div><h1 class="idc">%s</h1><p class="muted">%s</p>%s</div></div>'
                '<div class="kvgrid">%s</div>%s') % (
                    _esc(w), _esc('Tracked on ' + r['src'] if r.get('src') else 'Watchdog ID'), _esc(wl), _esc(desc),
                    '<p class="muted small">Public account: <a href="%s" rel="nofollow noopener" target="_blank">%s on %s</a></p>' % (
                        _esc(r['link']), _esc(w), _esc(r['src'])) if r.get('link') and r.get('src') else '', kpis,
                    '<p class="muted small splitlock"><a href="pricing.html">Sport, bet type, price and season splits are in Watchdog Pro</a>.</p>' if graded else '')
        pub = _public_profile(site, cid)
        body += _profile_recent(pub, _esc(w))  # inside #prof: capper.js replaces it with the same public ledger when scripts run
        facts = _profile_facts(r, pub, _esc(w), sport_slugs) + _profile_read(r, _esc(wl), record(r), units(r), roi(r), board)
        # Retain a numerical explanation outside the client-replaced #prof.
        summary = (pub or {}).get('summary') or {}
        risk = summary.get('risked')
        priced = summary.get('priced')
        if (summary.get('id') == cid and summary.get('picks') == r['picks']
                and summary.get('units') == r.get('units') and r.get('roi') is not None
                and isinstance(priced, int) and 0 < priced <= r['picks']
                and isinstance(risk, (int, float)) and risk > 0 and r.get('units') is not None
                and abs(r['units'] / risk * 100 - r['roi']) <= .0051 + .51 / risk):
            facts += ('<section class="edsec"><h2>How this return was calculated</h2>'
                      '<p>Prices were available for %s of %s grades. The other %s count toward the record only. '
                      'Watchdog divides %s net units by %.2f units risked to calculate %s ROI. '
                      'Displayed amounts are rounded. A priced push returns its stake.</p>'
                      '<p><a href="how-we-grade.html">Check the grading and reference price rules</a></p></section>') % (
                          f'{priced:,}', f"{r['picks']:,}", f"{r['picks'] - priced:,}", units(r), risk, roi(r))
        seo_blk = None
        if SEO_PREVIEW and graded and pub and r.get('picks', 0) >= 20:  # HWD_PREVIEW_SEO: server-rendered unique stats + FAQ + related profiles
            seo_blk = seo_gen.block(r, pub, w)
            rel = _seo_related(r, index, seo_plan)
            facts += seo_blk['html'] + ('<section class="edsec profrel"><h2>Similar records</h2><p>%s</p></section>' % ' '.join(
                '<a href="handicappers/%s.html">%s (%s)</a>' % (p['id'], _esc(_who(p)), record(p)) for p in rel) if rel else '')
        more = (('<div class="wrap profkeep">%s</div>' % facts) if facts else '') + (
                '<section class="wrap profmore" aria-label="More handicapper records"><h2>More graded records</h2><p>%s</p>'
                '<p><a href="handicappers/">Handicapper directory</a> · <a href="cappers.html">Rankings</a> · <a href="how-we-grade.html">How we grade</a></p></section>') % ' '.join(
                    '<a href="handicappers/%s.html">%s (%s)</a>' % (p['id'], _esc(_who(p)), record(p)) for p in peers)
        graph = [{'@type': 'ProfilePage', 'url': url, 'name': title, 'description': desc,
                  'isPartOf': {'@type': 'WebSite', 'name': 'Handicapper Watchdog', 'url': root},
                  'mainEntity': dict({'@type': 'Person', 'name': wl, 'identifier': cid}, **({'sameAs': r['link']} if r.get('link') else {}))},
                 {'@type': 'BreadcrumbList', 'itemListElement': [
                     {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': root},
                     {'@type': 'ListItem', 'position': 2, 'name': 'Handicappers', 'item': root + 'handicappers/'},
                     {'@type': 'ListItem', 'position': 3, 'name': w, 'item': url}]}]
        # ProfilePage wants full ISO 8601 date-times; a bare date is flagged "Invalid datetime value" in GSC (2026-11-24).
        _dt = lambda v: v + 'T00:00:00-08:00' if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v)) else v
        if r.get('last_pick'):
            graph[0]['dateModified'] = _dt(r['last_pick'])
        if r.get('first_pick'):
            graph[0]['dateCreated'] = _dt(r['first_pick'])
        if seo_blk:  # HWD_PREVIEW_SEO
            graph.append(seo_blk['faq_ld'])
        ld = '<script type="application/ld+json">%s</script>' % json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=True).replace('<', '\\u003c')
        # A profile still titled by its #CODE (name not on file) stays out of the index: those thin hash pages
        # showed up as brand sitelinks in Google (SEO evaluation 30 Nov 2026).
        robots = '' if r['picks'] >= PROFILE_INDEX_MIN and not _who(r).startswith('#') else '<meta name="robots" content="noindex,follow">\n'
        if SEO_PREVIEW:  # HWD_PREVIEW_SEO: the quality gate decides, not the pick count alone
            robots = '' if seo_plan.get(cid, {}).get('index') else '<meta name="robots" content="noindex,follow">\n'
        page = shell
        page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<base href="%s">' % ('../../' if r.get('u') else '../'), 1)
        page = re.sub(r'<title>.*?</title>', lambda m: '<title>%s</title>' % _esc(title), page, count=1)
        page = re.sub(r'<meta name="robots" content="noindex">\n', lambda m: robots, page, count=1)
        page = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m.group(1) + _esc(desc), page, count=1)
        page = re.sub(r'(<meta property="og:title" content=")[^"]*', lambda m: m.group(1) + _esc(title), page, count=1)
        page = re.sub(r'(<meta property="og:description" content=")[^"]*', lambda m: m.group(1) + _esc(desc), page, count=1)
        page = page.replace('<meta property="og:type" content="website">', '<meta property="og:type" content="profile">\n<meta property="og:url" content="%s">\n<link rel="canonical" href="%s">' % (url, url), 1)
        page = page.replace('</head>', ld + '\n</head>', 1)
        # HWD_SHARE_CARDS: an established profile shares its own record card. The set is wider than the indexed one on purpose:
        # a profile that turns noindex keeps the card address it already shared (no new 404).
        if SHARE_CARDS and graded and (not robots or (r['picks'] >= PROFILE_INDEX_MIN and not w.startswith('#'))):
            try:
                share_cards.card(r, w, os.path.join(site, 'og', cid + '.png'))
                page = page.replace('https://handicapperwatchdog.com/og-card.png', root + 'og/%s.png' % cid)
                page = re.sub(r'(<meta property="og:image:alt" content=")[^"]*', lambda m: m.group(1) + _esc('%s graded record on Handicapper Watchdog: %s, %s units, %s ROI.' % (wl, record(r), units(r), roi(r))), page, count=1)
            except Exception as e:
                print('share card skipped for %s: %s' % (cid, e))
        page = page.replace('<body data-page="capper">', '<body data-page="capper" data-cid="%s">' % cid, 1)
        page = page.replace('<main class="wrap" id="prof"><div class="skel" style="max-width:420px;margin:60px auto"></div></main>',
                            '<main class="wrap" id="prof">%s</main>\n%s' % (body, more), 1)
        assert 'data-cid' in page and more in page
        out = os.path.join(site, capper_slugs.file_of(r))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(page)
    n = capper_slugs.write_stubs(site, {r['id']: r['u'] for r in index if r.get('u')}, OLD_SLUGS)
    print('readable profile addresses: %d stubs at old addresses' % n)

    # Directory: the indexed records are in the HTML. Every other account is reached through search and paging, which read
    # data/directory.json only when asked for, so the page never ships a thousand links again.
    listed = [[r['id'], _who(r), record(r), r['picks'], units(r), roi(r)] + ([r['u']] if r.get('u') else []) for r in sorted(index, key=lambda r: -r['picks'])]
    with open(os.path.join(site, 'data', 'directory.json'), 'w', encoding='utf-8') as f:
        json.dump(listed, f, separators=(',', ':'))
    trs = ''.join('<tr><td class="l">%d</td><td class="l"><a href="%s">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td class="hm">%s</td></tr>' % (
        i + 1, r['u'] + '/' if r.get('u') else r['id'] + '.html', _esc(_who(r)), record(r), f"{r['picks']:,}", units(r), roi(r)) for i, r in enumerate(indexable))
    floor = min(r['picks'] for r in indexable) // 50 * 50 or DIRECTORY_MIN
    body = ('<nav class="crumbs" aria-label="Breadcrumb"><a href="../">Home</a><span aria-hidden="true">/</span><span aria-current="page">Handicappers</span></nav>'
            '<div class="pagehead"><div><div class="eyebrow">Directory</div><h1>Handicapper directory</h1>'
            '<p class="muted">The %s handicappers with the deepest graded records, %s or more picks each, listed by sample size and not by results. '
            'Search below reaches all %s tracked accounts, or open <a href="../cappers.html?min=0">the rankings</a>.</p></div></div>'
            '<div class="dirtools" id="dirTools" hidden><label class="dirsearch"><span>Find a handicapper</span>'
            '<input id="dirQ" type="search" autocomplete="off" placeholder="Name or Watchdog ID"></label>'
            '<div class="dirsets" role="group" aria-label="Which accounts to list">'
            '<button type="button" data-min="-1" aria-pressed="true">Deepest records</button>'
            '<button type="button" data-min="%d" aria-pressed="false">%d+ picks</button>'
            '<button type="button" data-min="0" aria-pressed="false">All accounts</button></div></div>'
            '<div class="tw"><table class="recordDirectory" id="dirTable"><thead><tr><th class="l">#</th><th class="l">Handicapper</th><th>Record</th><th>Picks</th><th>Units</th><th class="hm">ROI</th></tr></thead><tbody>%s</tbody></table></div>'
            '<div class="dirpager" id="dirPager" hidden><button type="button" id="dirPrev">Previous</button><span id="dirInfo" aria-live="polite"></span><button type="button" id="dirNext">Next</button></div>'
            '<p class="muted small dirmore">Not sure how to read a record? Start with <a href="../how-we-grade.html">how we grade</a>, '
            '<a href="../learn/sample-size.html">how many picks prove anything</a> and our <a href="../reviews/">pick service reviews</a>.</p>'
            '<script src="../directory.js?v=1225r" defer></script>') % (
                f'{len(indexable):,}', f'{floor:,}', f'{len(index):,}', DIRECTORY_MIN, DIRECTORY_MIN, trs)
    html = _document(1, 'cappers.html', 'Handicapper Directory: Graded Records | Watchdog',
                     'Sports handicappers with the deepest graded records, sorted by sample size. Search every tracked account and open its record and latest graded results.',
                     root + 'handicappers/', body)
    with open(os.path.join(folder, 'index.html'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)


SEO_TITLES = {
    'index.html': 'Verify a Handicapper Before You Pay for Picks | Watchdog',
    'learn/index.html': 'Sports Betting Guides: Judging Handicappers | Watchdog',
    'learn/closing-line-value.html': 'Closing Line Value (CLV): The Best Test of a Bettor',
    'learn/consumer-disputes.html': 'How to Document a Sportsbook Dispute | Watchdog',
    'learn/variance-and-risk.html': 'Betting Variance and Drawdown Explained | Watchdog',
    'learn/verified-handicapper-records.html': 'What a Verified Handicapper Record Should Really Mean',
    'learn/what-bettors-say-about-handicappers.html': 'What Bettors Say About Online Handicappers: 165 Reviews',
    'research/odds-and-profit.html': 'Why a 70% Win Rate Can Lose Money: Odds and ROI Data',
    'research/sports.html': 'Which Sports Do Handicappers Lose Money On? Data by Sport',
    'research/roi-and-sample-size.html': 'Handicapper ROI and Sample Size: What the Data Shows',
    'research/today.html': 'Today on the Board: Handicapper Moves and Streaks',
    'reviews/cappertek.html': 'CapperTek Review: Is CapperTek a Scam? | Watchdog',
    'reviews/index.html': 'Handicapper Reviews and Customer Reports | Watchdog',
}
SEO_DESCRIPTIONS = {
    'index.html': 'Before you pay for picks, verify the record. Handicapper Watchdog captures public picks before games start, grades them and keeps the full history.',
    'cappers.html': 'Independently graded handicapper rankings by units, ROI, win rate and form. Public names where available. Filter by sport, timeframe and sample size.',
    'pricing.html': 'Watchdog Pro is $49.99/mo or $499 once for lifetime access: complete graded pick logs, eligible pending picks, filters, comparisons and a daily watchlist.',
    'learn/index.html': 'Plain guides to judging a sports handicapper: break even win rates, units and ROI, sample size, closing line value, verified records and scam red flags.',
    'learn/consumer-disputes.html': 'How to document and escalate a sportsbook dispute: preserve the ticket and house rules, submit a written complaint and follow regulator procedures.',
    'learn/sportsbook-restrictions.html': 'Why a sportsbook rejects or limits a bet: tell refused wagers, personal limits, verification holds and settlement disputes apart with clear records.',
    'learn/variance-and-risk.html': 'How a winning betting record can still hide a painful drawdown. Understand variance, bankroll swings and why final profit omits the path.',
    'reviews/index.html': 'Reviews of named handicappers and pick marketplaces: what they advertise, prices we could read, what customers say, and why Watchdog has not scored them.',
    'reviews/otl-sports.html': 'OTL Sports review: Lock Club and Investment packages, buyer reports on releases and pricing, and why Watchdog has not verified a full record.',
    'sportsbooks/index.html': 'Original sportsbook research for DraftKings, FanDuel, bet365, Fanatics and BetMGM. Findings only where a source was checked. No scores and no signup links.',
    'sportsbooks/justbet.html': 'JustBet sportsbook review from pages JustBet publishes. Dated quotations only. Registration is off, and quoted bonuses are not a Watchdog offer.',
    'sportsbooks/bet365-review/index.html': "The 18 states and D.C. on bet365's U.S. state page, what it says about live betting and a new customer offer, and what was not measured. Checked 27 Oct 2026.",
    'sportsbooks/fanatics-review/index.html': 'Where Fanatics says its sportsbook is live, how FanCash is described, and why two welcome headlines were not quoted as one offer. Checked 27 Oct 2026.',
    'sportsbooks/fanduel-review/index.html': "FanDuel's map of sportsbook states versus FanDuel Predicts, plus limit tools and cashier rules from its help center. No numeric score. Checked 27 Oct 2026.",
}
if os.environ.get('HWD_OPEN_PICKS') == '0':
    SEO_DESCRIPTIONS['pricing.html'] = SEO_DESCRIPTIONS['pricing.html'].replace('open contest picks and consensus, ', '')
SEO_PAGE_TYPES = {'about.html': 'AboutPage', 'contact.html': 'ContactPage', 'research/index.html': 'CollectionPage', 'sportsbooks/index.html': 'CollectionPage',
                  'reviews/index.html': 'CollectionPage', 'the-board.html': 'CollectionPage', 'picks.html': 'CollectionPage', 'sports/index.html': 'CollectionPage', 'news/index.html': 'CollectionPage'}
SEO_SECTIONS = {'reviews': 'Reviews', 'learn': 'Guides', 'research': 'Research', 'sports': 'Sports', 'sportsbooks': 'Sportsbooks', 'news': 'News'}


def _seo_finish(site):
    """Last pass over every indexable page: length limits on titles and descriptions, article og type, and complete JSON-LD."""
    from tools import editorial_paths
    editorial_paths.apply(site)
    root = 'https://handicapperwatchdog.com/'
    org = publisher.ref()
    for folder, _dirs, names in os.walk(site):
        for name in names:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, site).replace(os.sep, '/')
            if not name.endswith('.html') or _noindex(path):
                continue
            with open(path, encoding='utf-8', newline='') as f:
                html = f.read()
            title, desc = SEO_TITLES.get(rel), SEO_DESCRIPTIONS.get(rel)
            if title:
                html = re.sub(r'<title>.*?</title>', lambda m: '<title>%s</title>' % _esc(title), html, count=1, flags=re.S)
                html = re.sub(r'(<meta (?:property="og:title"|name="twitter:title") content=")[^"]*', lambda m: m.group(1) + _esc(title), html)
            if desc:
                html = re.sub(r'(<meta (?:name="description"|property="og:description"|name="twitter:description") content=")[^"]*', lambda m: m.group(1) + _esc(desc), html)
            parts = rel.split('/')
            article = len(parts) > 1 and parts[0] in ('reviews', 'learn', 'research', 'sportsbooks') and parts[-1] != 'index.html' or rel.endswith('-review/index.html')
            if article:
                html = html.replace('<meta property="og:type" content="website">', '<meta property="og:type" content="article">', 1)
            og_img_m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
            page_img = og_img_m.group(1) if og_img_m else (root + 'og-card.png')
            if 'application/ld+json' not in html:
                t = re.search(r'<title>(.*?)</title>', html, re.S)
                d = re.search(r'<meta name="description" content="([^"]*)"', html)
                c = re.search(r'<link rel="canonical" href="([^"]*)"', html)
                if t and c:
                    name_ = unescape(t.group(1)).split(' | ')[0]
                    page = {'@type': SEO_PAGE_TYPES.get(rel, 'WebPage'), 'name': name_, 'url': c.group(1), 'publisher': org,
                            'isPartOf': {'@type': 'WebSite', 'name': 'Handicapper Watchdog', 'url': root}}
                    if d:
                        page['description'] = unescape(d.group(1))
                    crumbs = [('Home', root)]
                    if parts[0] in SEO_SECTIONS and rel != parts[0] + '/index.html':
                        crumbs.append((SEO_SECTIONS[parts[0]], root + parts[0] + '/'))
                    crumbs.append((name_, c.group(1)))
                    if rel == 'about.html':
                        page['mainEntity'] = publisher.full()
                    graph = [page, {'@type': 'BreadcrumbList', 'itemListElement': [
                        {'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u} for i, (n, u) in enumerate(crumbs)]}]
                    if rel == 'reviews/index.html':
                        links = re.findall(r'<a class="rev" data-name="[^"]*" href="([^"]+)"', html)
                        names_ = re.findall(r'<a class="rev"[^>]*>.*?<b>(.*?)</b>', html, re.S)
                        graph.append({'@type': 'ItemList', 'itemListElement': [
                            {'@type': 'ListItem', 'position': i + 1, 'name': unescape(n), 'url': root + 'reviews/' + h}
                            for i, (h, n) in enumerate(zip(links, names_))]})
                    tag = '<script type="application/ld+json">%s</script>' % json.dumps(
                        {'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=True).replace('<', '\\u003c')
                    html = html.replace('</head>', tag + '\n</head>', 1)
            else:
                # Ensure every Article node carries image and datePublished, and every non-home page carries BreadcrumbList.
                has_crumb = '"BreadcrumbList"' in html
                def _enrich_ld(m):
                    raw = m.group(1)
                    try:
                        doc = json.loads(raw)
                    except ValueError:
                        return m.group(0)
                    nodes = doc.get('@graph', [doc]) if isinstance(doc, dict) else doc
                    changed = False
                    for node in nodes:
                        if isinstance(node, dict) and node.get('@type') == 'Article':
                            if not node.get('image'):
                                node['image'] = page_img
                                changed = True
                            if not node.get('datePublished') and node.get('dateModified'):
                                node['datePublished'] = node['dateModified']
                                changed = True
                    if not changed:
                        return m.group(0)
                    return '<script type="application/ld+json">%s</script>' % json.dumps(doc, ensure_ascii=True).replace('<', '\\u003c')
                html = re.sub(r'<script type="application/ld\+json">(.*?)</script>', _enrich_ld, html, flags=re.S)
                if not has_crumb and rel != 'index.html':
                    t = re.search(r'<title>(.*?)</title>', html, re.S)
                    c = re.search(r'<link rel="canonical" href="([^"]*)"', html)
                    if t and c:
                        name_ = unescape(t.group(1)).split(' | ')[0]
                        crumbs = [('Home', root)]
                        if parts[0] in SEO_SECTIONS and rel != parts[0] + '/index.html':
                            crumbs.append((SEO_SECTIONS[parts[0]], root + parts[0] + '/'))
                        crumbs.append((name_, c.group(1)))
                        crumb_tag = '<script type="application/ld+json">%s</script>' % json.dumps(
                            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                                {'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u} for i, (n, u) in enumerate(crumbs)]},
                            ensure_ascii=True).replace('<', '\\u003c')
                        html = html.replace('</head>', crumb_tag + '\n</head>', 1)
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(html)


_PROFILE_A = re.compile(r'<a\b[^>]*?href="(?:[^"]*?/)?handicappers/([0-9a-f]{10})\.html(?:#[^"]*)?"[^>]*>(.*?)</a>', re.S)


def _unlink_missing_profiles(site):
    """Carried forward pages (weekly reports) can name an account whose profile was later removed, which left 404 links.
    Any link to handicappers/<id>.html with no file in this build is reduced to its text. Returns {page: [ids]}."""
    hdir = os.path.join(site, 'handicappers')
    have = set(f[:-5] for f in os.listdir(hdir) if f.endswith('.html')) if os.path.isdir(hdir) else set()
    fixed = {}
    for root, _, files in os.walk(site):
        for fn in files:
            if not fn.endswith('.html'):
                continue
            path = os.path.join(root, fn)
            with open(path, encoding='utf-8') as f:
                html = f.read()
            gone = []

            def sub(m):
                if m.group(1) in have:
                    return m.group(0)
                gone.append(m.group(1))
                return '<span class="gone">%s</span>' % m.group(2)
            out = _PROFILE_A.sub(sub, html)
            if gone:
                with open(path, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(out)
                fixed[os.path.relpath(path, site).replace(os.sep, '/')] = gone
    for page, ids in sorted(fixed.items()):
        print('unlinked %d removed profile link(s) on %s: %s' % (len(ids), page, ', '.join(sorted(set(ids)))))
    return fixed


# HWD_CSP=1: GitHub Pages cannot send response headers, so the two protections a page can declare for itself go in the
# head: a content security policy (which scripts, styles, fonts and connections the page may use) and a referrer policy.
# Clickjacking protection and HSTS need real headers and are not possible from here.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://*.googletagmanager.com; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
       "img-src 'self' data: https:; connect-src 'self' https://api.handicapperwatchdog.com "
       "https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com https://*.g.doubleclick.net https://www.google.com; "
       "frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self' https://api.handicapperwatchdog.com; "
       "upgrade-insecure-requests")


# One time lifetime membership copy. OFF unless HWD_LIFETIME=1, which needs the owner's approval together with the
# live Stripe price: until then every page keeps the monthly and yearly wording exactly as it is.
_LIFETIME_COPY = (
    ('$49.99 a month, or $499 a year.', '$49.99 a month, or $499 once for lifetime access.'),
    ('Watchdog Pro is $49.99 a month or $499 a year:', 'Watchdog Pro is $49.99 a month or $499 once for lifetime access:'),
    ('<b>$49.99 monthly or $499 yearly.</b> Both plans include', '<b>$49.99 monthly or $499 once for lifetime access.</b> Both include'),
    ('<p class="muted small">Renews automatically. Turn off renewal in',
     '<p class="muted small">Monthly renews automatically. Lifetime is one payment with no renewal. Turn off monthly renewal in'),
    ('<div class="plan"><div class="eyebrow">Annual</div><div class="amt"><b>$499</b><span>a year</span></div>',
     '<div class="plan"><div class="eyebrow">Lifetime</div><div class="amt"><b>$499</b><span>once</span></div>'),
    ('<p>Twelve months at $49.99 is $599.88. Annual is $499, so the year costs $100.88 less. That is $41.58 a month, billed once.</p>',
     '<p>Full access with one payment. No renewal. Save $100.88 compared with 12 monthly payments of $49.99.</p>'),
    ('<button class="btn ghost full" type="button" data-plan="annual" disabled>Subscribe yearly, $499</button>',
     '<button class="btn ghost full" type="button" data-plan="lifetime" disabled>Get lifetime access, $499</button>'),
    ("'<p>$49.99 a month or $499 a year. Past results, not predictions.</p>", "'<p>$49.99 a month or $499 once for lifetime access. Past results, not predictions.</p>"),
    ('$49.99 a month or $499 a year', '$49.99 a month or $499 once for lifetime access'),
    ('$49.99 a month, or $499 a year', '$49.99 a month, or $499 once for lifetime access'),
    ('<span>a month, or $499 a year</span>', '<span>a month, or $499 once for lifetime</span>'),
)


def _lifetime_copy(site):
    if os.environ.get('HWD_LIFETIME') != '1':
        return 0
    changed = 0
    for name in ('pricing.html', 'pending-picks.html', 'betting-board.html', 'index.html', 'board.html', 'the-board.html', 'capper.js'):
        path = os.path.join(site, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as fh:
            doc = fh.read()
        new = doc
        for old, rep in _LIFETIME_COPY:
            new = new.replace(old, rep)
        if new != doc:
            with open(path, 'w', encoding='utf-8', newline='') as fh:
                fh.write(new)
            changed += 1
    return changed


def _security_meta(site):
    if os.environ.get('HWD_CSP') != '1':
        return
    tag = ('<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="%s">\n'
           '<meta name="referrer" content="strict-origin-when-cross-origin">' % CSP)
    n = 0
    for root, _, files in os.walk(site):
        for fn in files:
            if not fn.endswith('.html'):
                continue
            path = os.path.join(root, fn)
            with open(path, encoding='utf-8') as f:
                html = f.read()
            if 'Content-Security-Policy' in html:
                continue
            new = re.sub(r'<meta charset="utf-8"\s*/?>', lambda m: tag, html, count=1, flags=re.I)
            if new != html:
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(new)
                n += 1
    print('security meta on %d pages' % n)


def finish_retention(site, index, counts, baked_at, slugs, meta):
    """After the sitemap is written, so a changing count never makes a page look newly edited."""
    from tools import capper_slugs, llms, luck_page, review_live
    luck_page.finish(site, len(_established(index)), meta)
    if counts and baked_at:
        n = apply_badges(site, index, counts, baked_at, capper_slugs.file_of)
        print('pending counts shown on %d profiles' % n)
    print('live number boxes on %d review pages' % review_live.write(site, index, _who, counts, baked_at))
    llms.write(site, index, _who, meta)
    print('readable links written into %d pages' % capper_slugs.link_pages(site, slugs))
    # Retire audited aliases only after every internal link has its final address.
    capper_slugs.retire_excluded_aliases(site, slugs)


def main():
    raw = extract(get(BASE + '?cb=' + secrets.token_hex(4)), '__ATW_DATA')
    if raw is None:  # 30 Nov 2026: TMR moved the board data out of the page into atw-board.json
        raw = json.loads(get(BASE + 'atw-board.json?cb=' + secrets.token_hex(4)))
    rows = [x for x in raw.get('handicappers', []) if x.get('source') in ALLOWED]  # every account gets a profile page
    graded_rows = sum(1 for x in rows if int(x.get('graded') or 0) > 0)
    if graded_rows < 100:
        sys.exit('only %d rows: refusing to publish a short board' % graded_rows)
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(SITE, exist_ok=True)
    for name in os.listdir(SITE):  # empty it in place: a preview server may be holding the folder open
        path = os.path.join(SITE, name)
        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    os.makedirs(os.path.join(SITE, 'data', 'p'))
    if PRO_KEY:
        os.makedirs(os.path.join(SITE, 'data', 'x'))
    sealed = 0
    for f in STATIC:
        if os.path.exists(os.path.join(HERE, f)):
            shutil.copy(os.path.join(HERE, f), SITE)
    if os.path.exists(os.path.join(HERE, 'partners', 'index.html')):
        os.makedirs(os.path.join(SITE, 'partners'), exist_ok=True)
        shutil.copy(os.path.join(HERE, 'partners', 'index.html'), os.path.join(SITE, 'partners', 'index.html'))
    if os.environ.get('HWD_OPEN_PICKS') == '0':
        no_contest_js(SITE)
    # HWD_BOARD=1 publishes the Pro board (staging until the owner approves it for production). Off by default.
    with_board = os.environ.get('HWD_BOARD') == '1'
    board_public, board_pro, demo_ledgers = {}, {}, {}
    dash_cube, dash_through = {}, ''  # dashboard rankings: per account totals by sport|bet type and timeframe
    dash_cuts = [window_cut(d) for d in (90, 30, 7)]
    board_cut = window_cut(BOARD_DAYS)
    if with_board:
        for f in ('pro-board.html', 'pro-board.js'):
            shutil.copy(os.path.join(HERE, f), SITE)
    if os.environ.get('HWD_CONV') == '1':   # conversion preview script, absent from the default build
        shutil.copy(os.path.join(HERE, 'conv.js'), SITE)

    now = time.time()
    fetched = failed = published = unreconciled = behind = 0
    # Cache invalidation: a profile is refetched whenever the tracker's record for that account changed (a late grade
    # changes it without a new post), and otherwise once a day. Changed records go first and get their own larger budget,
    # so a busy grading night never leaves them behind routine refreshes. A small sidecar holds each entry's signature.
    sig_path = os.path.join(os.path.dirname(CACHE), 'sigs.json')
    try:
        with open(sig_path, encoding='utf-8') as f:
            sigs = json.load(f)
    except Exception:
        sigs = {}
    sig_of = lambda x: [x.get('record'), int(x.get('graded') or 0), x.get('units'), x.get('last_pick_at')]
    ckey = lambda x: hashlib.sha1(x['slug'].encode()).hexdigest()

    def urgency(x):
        e = sigs.get(ckey(x))
        if not e or e[0] != sig_of(x):
            return 0
        return 1 if now - e[1] > PROFILE_TTL * 4 else 2
    rows.sort(key=lambda x: (urgency(x), -int(x['graded'])))
    index, halves, odds_study, odds_accts = [], [], {}, []
    sample_full = sample_rank = None
    changed_budget = int(os.environ.get('HWD_MAX_FETCH_CHANGED', str(max(MAX_FETCH, 1000))))
    for x in rows:
        s = summary(x)
        if not s['picks']:  # monitored, nothing graded: no research to fetch, the page says so and fills in on the first grade
            s.update(units=None, roi=None, win_pct=None, profile=True, basic=1, tier=tier(0), bs={})
            with open(os.path.join(SITE, 'data', 'p', s['id'] + '.json'), 'w', encoding='utf-8') as f:
                json.dump(minimal_profile(s, 'no_grades'), f, separators=(',', ':'))
            s.pop('by_sport')
            index.append(s)
            continue
        cpath = os.path.join(CACHE, ckey(x) + '.json')
        cached = None
        if os.path.exists(cpath):
            with open(cpath, encoding='utf-8') as f:
                cached = json.load(f)
            if cached.get('sig') and ckey(x) not in sigs:
                sigs[ckey(x)] = [cached['sig'], cached.get('fetched', 0)]
        sig = sig_of(x)
        changed = cached is None or cached.get('sig') != sig
        # A saved history that no longer matches the ranked record (a regrade, void or late grade the tracker's research file
        # had not picked up when it was last read) is read again on every build until the two agree.
        behind_cache = cached is not None and not describes((cached.get('research') or {}).get('overview'), s)
        changed = changed or behind_cache
        stale = changed or now - cached.get('fetched', 0) > PROFILE_TTL * 4
        if stale and fetched < (changed_budget if changed else MAX_FETCH):
            try:
                research = fetch_research(x['slug'])
                if research:
                    cached = {'last_pick_at': x.get('last_pick_at'), 'sig': sig, 'fetched': now, 'research': research}
                    with open(cpath, 'w', encoding='utf-8') as f:
                        json.dump(cached, f, separators=(',', ':'))
                    sigs[ckey(x)] = [sig, now]
                fetched += 1
                time.sleep(0.15)
            except Exception as e:
                failed += 1
                print('fetch failed', type(e).__name__, file=sys.stderr)
        if cached:
            prof = build_profile(x, cached['research'])
            hist = prof.pop('_hist')
            ov = cached['research'].get('overview') or {}
            # One account, one record: rankings, profile, charts, sport and bet type tables, dashboard windows and watchlists are
            # all published from the same graded history, or no breakdown is published for that account until they agree.
            current = describes(ov, s)
            # The ranked record is authoritative. It never takes numbers from a history file: an older copy would undo a void or regrade.
            if prof['reconciled'] and not current:
                behind += 1
            if prof['reconciled'] and current:
                reconcile_display(s, prof, hist)
                prof['summary'] = {k: v for k, v in s.items() if k not in ('by_sport', 'source', 'handle', 'slug')}
                prof['summary']['tier'] = tier(s['picks'])
                s.update({k: v for k, v in prof.pop('extra').items()})
                prof['summary'].update({k: s[k] for k in ('r7', 'r30', 'r90', 'r365', 'first_pick', 'months', 'months_up', 'unpriced')})
                prof['detail'] = True
                acct = [0, 0, 0, 0.0, 0.0, 0.0]  # decided, wins, priced decided, implied sum, risk, pl
                for h in hist:
                    band = price_band(h.get('odds'))
                    if band is None or h.get('result') not in ('won', 'lost', 'push'):
                        continue
                    tail = band == '+250 or longer'
                    b = odds_study.setdefault(band, [0, 0, 0, 0.0, 0.0, 0.0])  # picks, wins, losses, implied sum, risk, pl
                    b[0] += 1
                    risk, pl = float(h.get('risk') or 0), float(h.get('pl') or 0)
                    b[4] += risk
                    b[5] += pl
                    if h['result'] != 'push':
                        b[1 if h['result'] == 'won' else 2] += 1
                        b[3] += implied(h['odds'])
                    if tail:
                        continue
                    if h['result'] != 'push':
                        acct[0] += 1
                        acct[1] += h['result'] == 'won'
                        acct[3] += implied(h['odds'])
                    acct[4] += risk
                    acct[5] += pl
                if acct[0] >= 100:
                    odds_accts.append([acct[0], round(100 * acct[1] / acct[0], 1), round(100 * acct[3] / acct[0], 1), round(100 * acct[5] / acct[0], 2)])
                if len(hist) >= 100:  # anonymous research input: first half vs second half ROI, no ids kept
                    h1, h2 = agg(hist[:len(hist) // 2]), agg(hist[len(hist) // 2:])
                    if h1['roi'] is not None and h2['roi'] is not None:
                        halves.append([h1['roi'], h2['roi']])
                drill = prof.pop('_drill', None) or {}
                # 25 Dec 2026 (owner): the record, curve, streaks and 10 latest graded picks are public. Every split, the full
                # graded log and the drilldown are Pro: they are sealed below and gate_public() takes them out of the public file.
                deep = {k: prof[k] for k in DEEP_KEYS if k in prof}
                candidate = preview_candidate(s, hist, prof, deep, sample_rank, BUILD_AT)
                if candidate:
                    sample_rank, sample_full = candidate
                deep['summary'], deep['windows'] = prof['summary'], prof.get('windows')
                prof['gated'] = True
                prof['ledger'] = (prof.get('ledger') or [])[:LEDGER_N]
                if PRO_KEY:
                    with open(os.path.join(SITE, 'data', 'x', s['id'] + '.bin'), 'w') as f:
                        f.write(seal_daily('capper:' + s['id'], {'ledger': [ledger_row(h) for h in hist[::-1]], 'deep': deep, 'drill': drill}))
                    sealed += 1
                if PRO_KEY:  # the Pro dashboard filters every account by sport, bet type and timeframe
                    cube, form = {}, []
                    runs, sport_runs = [[0.0, 0.0, 0.0] for _ in range(4)], {}  # DISCOVERY_20261210: [units, peak, deepest drop] per window
                    for h in hist:  # oldest first
                        r = ledger_row(h)
                        if r['r'] not in ('W', 'L', 'P'):
                            continue
                        form.append(r['r'])
                        dash_through = max(dash_through, r['d'] or '')
                        slot = cube.setdefault('%s|%s' % (r['sp'] or 'Other', r['mk'] or 'Other'), [0] * 16)
                        for w, cut in enumerate([''] + dash_cuts):
                            if cut and not (r['d'] and cut <= r['d'] <= BUILD_DAY.isoformat()):
                                continue
                            slot[w * 4 + 'WLP'.index(r['r'])] += 1
                            slot[w * 4 + 3] += float(r['pl'] or 0)
                            for run in (runs[w], sport_runs.setdefault(r['sp'] or 'Other', [[0.0, 0.0, 0.0] for _ in range(4)])[w]):
                                run[0] += float(r['pl'] or 0)
                                run[1] = max(run[1], run[0])
                                run[2] = max(run[2], run[1] - run[0])
                    if len(form) >= 10:
                        dash_cube[s['id']] = {'f': ''.join(form[-10:]),
                                              'm': [s.get('months') or 0, s.get('months_up') or 0],
                                              'dd': [round(run[2], 2) for run in runs],
                                              'ds': {sp: [round(run[2], 2) for run in v] for sp, v in sport_runs.items()},
                                              'k': {k: [round(v, 4) if i % 4 == 3 else v for i, v in enumerate(a)] for k, a in cube.items()}}
                if tier(s['picks']) == 'established':
                    graded = [r for r in prof['ledger'] if r.get('r') in ('W', 'L', 'P')]
                    if graded and with_board:
                        board_public[s['id']] = graded
                    if PRO_KEY:
                        recent = [r for r in (ledger_row(h) for h in hist[::-1]) if r['d'] and board_cut <= r['d'] <= BUILD_DAY.isoformat() and r['r'] in ('W', 'L', 'P')]
                        if recent:
                            board_pro[s['id']] = recent
                if os.environ.get('HWD_ROLLING_DEMO') == '1' and hist:
                    demo_ledgers[s['id']] = [r for r in (ledger_row(h) for h in hist[::-1]) if r['d'] and r['d'] < BUILD_DAY.isoformat() and r['r'] in ('W', 'L', 'P')]
                if s['picks'] >= FULL_MIN:
                    FULL[s['id']] = dict(prof)
                gate_public(prof)
                with open(os.path.join(SITE, 'data', 'p', s['id'] + '.json'), 'w', encoding='utf-8') as f:
                    json.dump(prof, f, separators=(',', ':'))
                s['profile'] = True
                published += 1
            elif not prof['reconciled']:
                unreconciled += 1
        if not s.get('profile'):
            with open(os.path.join(SITE, 'data', 'p', s['id'] + '.json'), 'w', encoding='utf-8') as f:
                json.dump(minimal_profile(s, 'queued' if not cached else 'updating' if prof['reconciled'] else 'unreconciled'), f, separators=(',', ':'))
            s['profile'] = True
            s['basic'] = 1
        s['tier'] = tier(s['picks'])
        s['bs'] = {k: [v['picks'], None if v['units'] is None else round(float(v['units']), 2), v['roi'], v['win_pct'], v['record']]
                   for k, v in s.pop('by_sport').items() if (v['picks'] or 0) >= 5}
        index.append(s)

    try:
        with open(sig_path, 'w', encoding='utf-8') as f:
            json.dump(sigs, f, separators=(',', ':'))
    except OSError:
        pass
    index.sort(key=lambda s: -s['picks'])  # fetch order is by urgency; the published index keeps the size order
    qual = [s for s in index if s['picks'] >= 20 and s['units'] is not None]
    roll = {}
    for s in index:
        if s['picks'] >= 20 and s['units'] is not None and s.get('source'):
            bucket = roll.setdefault(s['source'], [0, 0])
            bucket[0] += 1
            if s['units'] > 0:
                bucket[1] += 1
    by_platform = [{'name': k, 'n': v[0], 'up': v[1]} for k, v in sorted(roll.items(), key=lambda kv: -kv[1][0])]
    index = [public_row(s) for s in index]
    from tools import capper_slugs
    slugs, old = capper_slugs.assign(index, os.path.join(HERE, '.cache', 'slugs.json'))
    OLD_SLUGS.update(old)
    pend = fetch_pending() if PRO_KEY and os.environ.get('HWD_PENDING_FEED') == '1' else None
    meta = {'built_at': BUILD_AT.isoformat(timespec='seconds'),
            'newest_pick': max((s['last_pick'] or '' for s in index), default=None),
            'tracked': sum(1 for s in index if s['picks'] > 0), 'monitored': len(index),
            'graded_picks': sum(s['picks'] for s in index), 'qualified': len(qual),
            'profitable': sum(1 for s in qual if s['units'] > 0), 'min_graded': 100, 'profiles': len(index),
            'by_platform': by_platform,
            'established': sum(1 for s in index if s['picks'] >= 100 and s['units'] is not None),
            'established_up': sum(1 for s in index if s['picks'] >= 100 and (s['units'] or 0) > 0),
            'halves': sorted(halves),
            'odds_study': {'bands': {k: [v[0], v[1], v[2], round(v[3], 3), round(v[4], 2), round(v[5], 2)] for k, v in odds_study.items()},
                           'accts': sorted(odds_accts)},
            'live': live_stats(),
            'pro': {'ledgers': sealed, 'pending_feed': pend is not None,
                    'pending_count': sum(len(v) for v in pend['by_id'].values()) if pend else None,
                    'pending_baked_at': pend['board_baked_at'] if pend else None}}
    counts = {}
    if PRO_KEY and pend is not None:
        meta['pro']['pending_source'] = pend['source']
        board = pending_board(pend, index)  # every tracked account with a pick that has not started
        from tools import board_preview
        board_preview.write_data(HERE, SITE, board, pend['board_baked_at'],
                                 ledgers=demo_ledgers if os.environ.get('HWD_ROLLING_DEMO') == '1' else None,
                                 index={'cappers': index} if os.environ.get('HWD_ROLLING_DEMO') == '1' else None)  # counts + settled demo only; live picks go in the sealed file below
        counts = pending_counts(board)
        meta['pro']['pending_count'] = len(board)  # only picks tied to a tracked ID are published
        with open(os.path.join(SITE, 'data', 'x', 'pending.bin'), 'w') as f:
            f.write(seal_daily('pending', {'source':pend['source'], 'baked_at': pend['board_baked_at'], 'built_at': meta['built_at'], 'picks': board}))
        with open(os.path.join(SITE, 'data', 'x', 'live.bin'), 'w') as f:   # read by hwd-api only: /api/pro/key never gives out this key
            f.write(seal_daily('live', live_context(index, SLUG_IDS, pend['by_id'], meta['built_at']), gz=True))
    meta['pro']['contest'] = os.environ.get('HWD_OPEN_PICKS') != '0'
    if PRO_KEY:   # one sealed file, so the Pro dashboard and board load with one key request instead of one per account
        with open(os.path.join(SITE, 'data', 'x', 'board.bin'), 'w') as f:
            f.write(seal_daily('board', {'days': BOARD_DAYS, 'ledgers': board_pro, 'cube': dash_cube, 'through': dash_through, 'cuts': dict(zip((90, 30, 7), dash_cuts))}, gz=True))
        print('dashboard: %d accounts with filterable records, graded through %s' % (len(dash_cube), dash_through))
    from tools import board_preview as _bp_settled
    _bp_settled.write_settled_proof(SITE, index, board_pro, meta['built_at'], today_iso=BUILD_DAY.isoformat())
    if with_board:
        meta['pro']['board_days'] = BOARD_DAYS
        with open(os.path.join(SITE, 'data', 'ledgers_public.json'), 'w', encoding='utf-8') as f:
            json.dump(board_public, f, separators=(',', ':'))
        print('pro board: %d accounts public, %d Pro, %d Pro rows' % (len(board_public), len(board_pro), sum(map(len, board_pro.values()))))
    # HWD_OPEN_PICKS=0 keeps the contest open picks file out of a build (staging uses it: open picks stay disabled there).
    if PRO_KEY and os.environ.get('HWD_OPEN_PICKS') != '0':  # Pro only: pending picks of the top 100 contest handicappers + consensus. Last good copy kept in .cache.
        try:
            sys.path.insert(0, os.path.join(HERE, 'tools'))
            import contest_top
            cp = os.path.join(HERE, '.cache', 'contest_top.bin')  # sealed: the Actions cache of a public repo is not private
            top = None
            old = os.path.join(HERE, '.cache', 'contest_top.json')
            if os.path.exists(old):
                os.remove(old)  # unsealed copy left by earlier builds
            try:
                top = contest_top.fetch_top(100)
            except Exception as e:
                print('contest_top fetch failed:', type(e).__name__)
            if top:
                os.makedirs(os.path.dirname(cp), exist_ok=True)
                with open(cp, 'w') as f:
                    f.write(seal('contest-cache', top))
            elif os.path.exists(cp):
                top = unseal('contest-cache', open(cp).read())
                top = top if 'sports' in top else None
                if contest_top.MAINTENANCE:
                    top = None
                if top and not 0 <= time.time() - datetime.fromisoformat(top['fetched_at'].replace('Z','+00:00')).timestamp() < 6 * 3600:
                    top = None  # stale picks are never shown
            if top:
                with open(os.path.join(SITE, 'data', 'x', 'consensus.bin'), 'w') as f:
                    f.write(seal_daily('consensus', top))
            elif contest_top.MAINTENANCE:
                # The source is down, not us: say so wherever the feature is offered instead of showing an empty box.
                meta['pro']['contest_source'] = 'maintenance'
                pp = os.path.join(SITE, 'pricing.html')
                if os.path.exists(pp):
                    ph = open(pp, encoding='utf-8').read()
                    ph = ph.replace('<div class="feat"><b>Open contest picks</b>', '<div class="feat"><b>Open contest picks</b> <span class="badge">Source site in maintenance today</span>', 1)
                    with open(pp, 'w', encoding='utf-8') as f:
                        f.write(ph)
        except Exception as e:
            print('contest_top skipped:', type(e).__name__)
    with open(os.path.join(SITE, 'data', 'index.json'), 'w', encoding='utf-8') as f:
        json.dump({'meta': meta, 'cappers': index}, f, separators=(',', ':'))
    # AUTH_EMBED_1205 (preview, OFF by default): free record widget files. Set HWD_PREVIEW_EMBED=1 to publish /embed/.
    if os.environ.get('HWD_PREVIEW_EMBED') == '1' and os.path.isdir(os.path.join(HERE, 'embed')):
        shutil.copytree(os.path.join(HERE, 'embed'), os.path.join(SITE, 'embed'), dirs_exist_ok=True)
        import subprocess
        subprocess.run([sys.executable, os.path.join(HERE, 'tools', 'embed_gen.py'), SITE], check=True)
    if not sample_full:
        # Never retain a prior build's example when the new snapshot lacks evidence.
        with open(os.path.join(SITE, 'data', 'sample.json'), 'w', encoding='utf-8') as f:
            json.dump({}, f)
    if sample_full:
        for k in ('teams_backing', 'teams_fading'):
            sample_full[k] = sorted(sample_full.get(k) or [], key=lambda x: -(x.get('picks') or 0))[:6]
        for k in ('conference_backing', 'division_backing', 'sport_detail', 'roi_curve', 'rolling_win', 'curve_dates', 'recent_vs_lifetime'):
            sample_full.pop(k, None)
        with open(os.path.join(SITE, 'data', 'sample.json'), 'w', encoding='utf-8') as f:
            json.dump(sample_full, f, separators=(',', ':'))
    _write_profile_pages(SITE, index)
    _unlink_missing_profiles(SITE)
    for what, iso, a in stale_checks():
        print("STALE CHECK DATE: %s checked %s, %d days ago; schedule a re-check (dates move only after a real re-check)" % (what, iso, a))
    stamp_public_pages(SITE)
    _seo_finish(SITE)
    finish_retention(SITE, index, counts, pend and pend['board_baked_at'], slugs, meta)
    capper_slugs.publish(SITE, slugs, os.path.join(HERE, '.cache', 'slugs.json'))
    _lifetime_copy(SITE)
    from tools.offer_availability import apply_availability
    apply_availability(SITE, bool(pend and meta['pro']['pending_count']))
    _security_meta(SITE)
    _publish_light_data(SITE)
    # The installable web app, built in its own project. Copied last and unchanged: noindex, not in the sitemap.
    shutil.rmtree(os.path.join(SITE, 'app'), ignore_errors=True)
    shutil.copytree(os.path.join(HERE, 'app'), os.path.join(SITE, 'app'))
    no_page = [s['id'] for s in index if not os.path.exists(os.path.join(SITE, 'data', 'p', s['id'] + '.json'))]
    if no_page:
        sys.exit('%d accounts have no profile page: refusing to publish' % len(no_page))
    print('accounts %d, graded %d, fetched %d, failed %d, detailed %d, unreconciled %d, behind %d' % (len(index), meta['tracked'], fetched, failed, published, unreconciled, behind))


if __name__ == '__main__':
    main()
