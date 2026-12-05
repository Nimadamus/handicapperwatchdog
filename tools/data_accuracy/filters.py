"""Systemic classifier filters for public-pick accuracy. Pure functions, no I/O, no DB writes.
Each filter takes a pick dict (population-extract keys, see extract_pop.py) and returns a reason string or None.
They only PROPOSE holds (candidate lists); nothing here changes production records."""
import re
from common import context, num_in

def _t(s):
    return (s or "").replace("−", "-").replace("’", "'")

# ---------- alt line / teaser ----------
ALT_CLASSES = {"alt", "probable_alt", "probable_teaser", "teaser"}
TEASER_RE = re.compile(r"\bteaser\b|\btease\b|\b6\s*pt\b|\b6\.5\s*pt\b|\b10\s*pt\b", re.I)
ALT_RE = re.compile(r"\balt(?:ernate|ernative)?\.?\s*(?:line|spread|total|run\s*line|puck\s*line)|\balt\s+(?:line|spread|total)\b|\bladder\b|\bbuy(?:ing)?\s+(?:a\s+)?(?:half\s*)?point\b|\bbought\s+(?:a\s+)?half\b", re.I)
# standard-line plausibility: |spread| beyond these is almost always an alt/ladder rung or a mis-parse
SPREAD_MAX = {"NFL": 21, "NCAAF": 45, "NBA": 20, "NCAAB": 30, "NHL": 2.5, "MLB": 2.5}

def alt_teaser(p):
    if p.get("wager_class") in ALT_CLASSES:
        return "wager_class:" + p["wager_class"]
    ctx, _ = context(p, 200)
    c = _t(ctx)
    if TEASER_RE.search(c):
        return "teaser_word"
    if ALT_RE.search(c):
        return "alt_word"
    if p.get("market") == "spread" and p.get("line") is not None and p["league"] in SPREAD_MAX and abs(p["line"]) > SPREAD_MAX[p["league"]]:
        return "spread_out_of_range"
    if p["league"] == "NHL" and p.get("market") == "spread" and p.get("line") is not None and abs(p["line"]) not in (1.5, 0.5):
        return "nhl_puckline_nonstandard"
    if p["league"] == "MLB" and p.get("market") == "spread" and p.get("line") is not None and abs(p["line"]) not in (1.5, 0.5):
        return "mlb_runline_nonstandard"
    return None

# ---------- parlay / prop slips ----------
PARLAY_RE = re.compile(r"\bparlay|\bsgp\b|\bsame\s*game\b|\bprizepicks?\b|\bunderdog\s*fantasy\b|\bpick\s*['’]?em\b|\bslip\b|\b\d\s*-?\s*leg\b|\blegs?\b|\bround\s*robin\b|\bticket\b|\bcombo\b", re.I)

def parlay_leg(p):
    ctx, _ = context(p, 250)
    m = PARLAY_RE.search(_t(ctx))
    if m:
        return "parlay_word:" + m.group(0).lower().strip()
    if p.get("bet_type") not in (None, "straight"):
        return "bet_type:" + str(p["bet_type"])
    return None

# ---------- recaps / non-picks ----------
RECAP_RE = re.compile(r"\brecap\b|\bresults?\b|\byesterday'?s?\b|\bgraded\b|\bcashed\b|\bhit\b|\bwent\s+\d+\s*-\s*\d+|\brecord\b|\bwinners?\b|\blast\s+night\b|\bw\s*[:\-]\s*\d|\bwon\b|\blost\b|\bbeat\b|\bcovered\b|\bfinal\b", re.I)
MARK_RE = re.compile(r"[✅❌✔✖\U0001F7E2\U0001F534]|\((?:W|L|P)\)|\b(?:WIN|LOSS|WON|LOST|PUSH|CASHED|HIT|MISS)\b\s*[!.✅]?\s*$", re.I)
NONPICK_RE = re.compile(r"not\s+bets?\b|not\s+a\s+(?:bet|play|pick)|\bno\s+bet\b|\bqualifiers?\b|\bwhich\s+(?:one|side)\b|\bwho\s+(?:are\s+you|do\s+you)\b|\bpoll\b|\bshould\s+i\b|\bat\s+your\s+own\s+risk\b|\bstayed\s+off\b|\bkept\s+me\s+off\b|\bfade\b.*\bme\b|\bthoughts\?|\bwould\s+you\b|\bany\s+(?:thoughts|takes)\b|\bi\s+(?:wish|should\s+have)\b|\bline\s+(?:move|moved|movement)\b|\bflipped\s+to\b|\bopened\s+at\b|\bcurrently\b.*\bat\b|\bliving\s+on\b|\bnot\s+playing\b|\bpass(?:ing)?\b|\bno\s+play\b", re.I)
LEAN_RE = re.compile(r"\blean(?:s|ing)?\b|\bbetter\s+off\b|\bwould\s+take\b|\bi'?d\s+take\b|\bif\s+you\b|\byou\s+(?:could|should|can)\b|\bhonorable\b", re.I)

def recap_nonpick(p):
    frag = _t(p.get("frag"))
    ctx, found = context(p, 120)
    c = _t(ctx)
    if MARK_RE.search(frag):
        return "result_mark_in_fragment"
    m = NONPICK_RE.search(c)
    if m:
        return "nonpick_phrase:" + m.group(0).lower()
    if "?" in frag:
        return "question_in_fragment"
    m = LEAN_RE.search(c)
    if m:
        return "lean_or_advice:" + m.group(0).lower()
    near = c
    if re.search(r"\b(?:recap|results?\s+(?:from|of)|yesterday'?s?\s+(?:picks|results|plays)|picks\s+record|record\s*:)\b", near, re.I):
        return "recap_header"
    return None

# ---------- aggregator / repost / tailing ----------
TAIL_RE = re.compile(r"\btail(?:ing|ed)\b|\bfading\b|\bcapper\s+tracked\b|\bpicks\s+from\b|\bvia\s+@|\bRT\s+@|\bcredit\s*:?\s*@|\bh/t\b|\bhat\s*tip\b|\bconsensus\b|\bsharp\s+money\b|\bbetting\s+splits?\b|\bpublic\s+(?:bets?|money)\b|\btop\s+picks\s+from\b", re.I)
AGG_HANDLE_RE = re.compile(r"tracked|tracker|consensus|splits|capper|cappers|picks?bot|\bbot\b|alerts?|aggregat|bestbets|tipster|tailing|leaderboard", re.I)

def aggregator_signal(p):
    ctx, _ = context(p, 400)
    m = TAIL_RE.search(_t(ctx))
    if m:
        return "tail_phrase:" + m.group(0).lower().strip()
    if AGG_HANDLE_RE.search(p.get("handle") or ""):
        return "handle:" + AGG_HANDLE_RE.search(p["handle"]).group(0).lower()
    return None

# ---------- odds sanity ----------
def odds_sanity(p):
    o = p.get("odds")
    if o is None:
        return None
    if p.get("ostat") == "stated":
        if -100 < o < 100:
            return "odds_inside_dead_zone"
        m = p.get("market")
        if m in ("spread", "total", "team_total") and (o > 400 or o < -600):
            return "odds_implausible_for_line_market"
        if m == "moneyline" and (o > 3000 or o < -5000):
            return "odds_extreme_ml"
        if o > 0:
            ctx, _ = context(p, 60)
            c = _t(ctx)
            s = "%d" % o
            if re.search(r"(?<![\d.])-\s?" + s + r"(?!\d)", c) and not re.search(r"(?<![\d.\-])\+?\s?" + s + r"(?!\d)", c):
                return "odds_sign_flipped_vs_text"
        if not num_in(_t(p.get("frag")) + " " + _t(context(p, 60)[0]), o):
            return "stated_odds_not_in_text"
    return None

# ---------- market / period / league confusion ----------
TT_RE = re.compile(r"\bteam\s+(?:total|goals|score|points|runs)\b|\bTT\b|\b(?:o|u)\s?\d", re.I)
PL_RE = re.compile(r"\bPL\b|\bpuck\s*line\b|\brun\s*line\b|\bRL\b", re.I)
PER_RE = re.compile(r"\b1H\b|\bfirst\s+half\b|\b1st\s+half\b|\bHT\b|\bhalf\s*time\b|\bF5\b|\bfirst\s+5\b|\b1Q\b|\b1st\s+quarter\b|\b2H\b|\bsecond\s+half\b|\bfirst\s+period\b|\b1P\b|\b2H\b|\bF3\b", re.I)
LEAGUE_HINT = {"EUROLEAGUE": r"euro\s*league|euroleague", "WNBA": r"\bWNBA\b", "CFL": r"\bCFL\b", "NCAAW": r"\bNCAAW\b|women'?s", "MLS": r"\bMLS\b", "UFC": r"\bUFC\b|\bMMA\b"}

def market_confusion(p):
    frag = _t(p.get("frag"))
    ctx, _ = context(p, 40)
    c = _t(frag + " " + ctx)
    m = p.get("market"); per = p.get("period")
    if m == "total" and re.search(r"\bteam\s+(?:total|goals|score|points|runs)\b|\bTT\b", c, re.I):
        return "text_team_total_recorded_total"
    if m == "moneyline" and PL_RE.search(c):
        return "text_line_market_recorded_ml"
    if per == "game" and PER_RE.search(frag):
        return "period_word_in_fragment_recorded_game"
    if per != "game" and not PER_RE.search(c):
        return "recorded_period_not_in_text"
    if p.get("line") is not None and re.search(r"\d/\d|\d\.\d{2}\b", frag) and p["market"] in ("total", "spread"):
        return "split_or_quarter_line"
    lg = p.get("league")
    for k, rx in LEAGUE_HINT.items():
        if re.search(rx, c, re.I) and k != lg:
            return "league_hint:" + k
    return None

# ---------- duplicate keys ----------
def dup_key(p):
    """Strongest key: same account, event, market, period, side, team side. Line is excluded so line moves = one pick."""
    return (p["acct"], p.get("event_id"), p["market"], p["period"], p.get("side"), p.get("team_side"))

def mlspread_key(p):
    return (p["acct"], p.get("event_id"), p.get("side")) if p["market"] in ("moneyline", "spread") and p.get("side") in ("home", "away") and p["period"] == "game" else None

ALL = {"alt_teaser": alt_teaser, "parlay_leg": parlay_leg, "recap_nonpick": recap_nonpick, "aggregator_signal": aggregator_signal,
       "odds_sanity": odds_sanity, "market_confusion": market_confusion}

# ---------- tuned (dry-run) set ----------
# Tuning on the 1205 sample (n=1,229) showed the text-regex filters above have 0-11% precision (they flag mostly correct picks),
# so they stay available for review lists but are NOT used for holds. Only the stored wager_class carries signal.
HOLD_CLASSES = {"alt": ("alt",), "alt+probable_teaser": ("alt", "probable_teaser"), "all_alt_classes": ("alt", "probable_alt", "probable_teaser", "teaser")}

def hold_alt(p, classes=("alt", "probable_teaser", "teaser")):
    return ("wager_class:" + p["wager_class"]) if p.get("wager_class") in classes else None

TIGHT = {"alt_teaser_class": hold_alt}
