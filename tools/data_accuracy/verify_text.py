"""Source-text verification checker (READ ONLY analysis). For each public pick, re-reads the stored source post text
(window around the stored fragment, full text, from extract_win.py) and tests the stored fields against it.
Status: contradicted (text conflicts with a stored field) / unverifiable (text raises a doubt we cannot settle, or the
stored field is not supported by the text) / verified (every stored claim found, no doubt flag). Reasons are listed.
Usage: python verify_text.py pop.jsonl.gz win.jsonl.gz out.jsonl.gz"""
import re, sys, gzip, json
from common import load_pop, toks

import unicodedata
def _n(s):
    s = unicodedata.normalize("NFKC", s or "")   # bold/italic math digits and letters -> plain
    return s.replace("−", "-").replace("–", "-").replace("’", "'")

# ------------------------------------------------------------------ text helpers
def windows(p, win):
    """returns (frag, near, ctx, prevline, found). near = frag +-120, ctx = frag +-350."""
    frag = _n((p.get("frag") or "").strip())
    text = _n(win if win else (p.get("raw") or ""))
    i = text.find(frag) if frag else -1
    if i < 0 and frag:
        i = text.find(frag[:40])
    if i < 0:
        return frag, frag, text[:700], "", False, text
    j = i + len(frag)
    prev = text[max(0, i - 200):i].split("\n")
    prevline = next((l for l in reversed(prev[:-1]) if l.strip()), "") if len(prev) > 1 else ""
    return frag, text[max(0, i - 120): j + 120], text[max(0, i - 350): j + 350], prevline, True, text

NUM = r"(?<![\d.])%s(?![\d])"
def has_num(text, v):
    if v is None:
        return None
    s = "%g" % abs(v)
    if re.search(NUM % re.escape(s), text):
        return True
    if s.endswith(".5"):
        b = re.escape(s[:-2])
        # 9 1/2, 9½, 14' (apostrophe = half), 9-1/2
        if re.search(r"(?<![\d.])" + b + r"(?:\s?½|\s?-?\s?1/2|,5|\s?['′](?!\w))", text):
            return True
        if s == "0.5" and re.search(r"(?<![\d])\.5(?!\d)", text):
            return True
    if s.endswith(".25") and re.search(r"(?<![\d])" + re.escape(s[:-3]) + r"\.25|\.25", text) and s.startswith("0."):
        return True
    if abs(v) == 0.5 and "½" in text:
        return True
    return False

PRICE = re.compile(r"(?<![\d.])([+-]\s?\d{3,4})(?![\d.]|\s?%)")
def prices(text):
    out = []
    for m in PRICE.finditer(text):
        try:
            v = int(m.group(1).replace(" ", ""))
        except Exception:
            continue
        if abs(v) >= 100:
            out.append(v)
    return out

# ------------------------------------------------------------------ league evidence
LG_TOK = [
    (r"\bnhl\b|#nhl|\bhockey\b", "NHL"), (r"\bnba\b|#nba", "NBA"), (r"\bnfl\b|#nfl", "NFL"), (r"\bmlb\b|#mlb|\bbaseball\b", "MLB"),
    (r"\bncaaf\b|\bcfb\b|college football", "NCAAF"), (r"\bncaab\b|\bcbb\b|college basketball|\bcollege hoops\b", "NCAAB"),
    (r"\bcfl\b", "CFL"), (r"\batp\b|\bwta\b|\btennis\b", "TENNIS"), (r"\bufc\b|\bmma\b", "MMA"), (r"\bwnba\b", "WNBA"),
    (r"\bepl\b|\bsoccer\b|\bla liga\b|\bserie a\b|\bbundesliga\b|\bmls\b|\bucl\b", "SOCCER"),
]
LG_EQUIV = {"NCAAF": {"NCAAF"}, "NCAAB": {"NCAAB"}, "NFL": {"NFL"}, "NBA": {"NBA"}, "NHL": {"NHL"}, "MLB": {"MLB"},
            "WNBA": {"WNBA", "NBA"}, "CFL": {"CFL"}}
SOCCER = {"EPL", "UCL", "MLS", "SERIEA", "LALIGA", "BUNDESLIGA", "LIGUE1", "UEL", "SOCCER", "EREDIVISIE", "LIGAMX"}

def league_tokens(text):
    t = text.lower(); out = set()
    for rx, lg in LG_TOK:
        if re.search(rx, t):
            out.add(lg)
    return out

def league_conflict(p, near, prevline):
    """text near the fragment names a different league than the stored one (and not the stored one)."""
    stored = p.get("league") or ""
    toks_ = league_tokens(near + "\n" + prevline)
    if not toks_:
        return None
    st = "SOCCER" if stored in SOCCER else stored
    if st in toks_ or (st == "NCAAF" and "CFL" in toks_ and False):
        return None
    if st == "WNBA" and "NBA" in toks_:
        return None
    # college stored but text only says NFL/NBA etc. is common wording ("NFL week") -> only count sport mismatches
    bad = toks_ - {st}
    return "league_text:" + "/".join(sorted(bad)) + "!=" + stored

# ------------------------------------------------------------------ team evidence
QUAL = r"(?:poly|state|st\b|tech|santa|central|east(?:ern)?|west(?:ern)?|north(?:ern)?|south(?:ern)?|a&m|am\b|baptist|christian|intl|international|atlantic|carolina|florida|michigan|kentucky|illinois|mexico)"
def team_info(p, near, ctx):
    sel = p.get("selection") or ""; m = p.get("market") or ""
    if m.startswith("player_") or m in ("total",) or sel.lower().startswith(("over", "under")):
        return None, None
    side = p.get("side"); tside = p.get("team_side")
    home, away = p.get("home"), p.get("away")
    ha, aa = (p.get("abbrs") or [None, None])[:2] if isinstance(p.get("abbrs"), list) else (None, None)
    mine = toks(sel, None)
    def hit(tokset, t):
        tl = t.lower()
        return any(re.search(r"(?<![a-z])" + re.escape(x) + r"(?![a-z])", tl) for x in tokset)
    n_sel = hit(mine, near)
    # opponent tokens (from the event)
    opp = None
    if side in ("home", "away") and home and away:
        opp = away if side == "home" else home
    n_opp = hit(toks(opp, None), near) if opp else False
    # qualifier conflict: "cal poly" vs stored "California ...", "florida st" vs "Florida Gators"
    qual = None
    short = [x for x in mine if " " not in x and len(x) >= 3]
    for x in short:
        mm = re.search(r"(?<![a-z])" + re.escape(x) + r"\s+(" + QUAL + r")", near.lower())
        if mm and mm.group(1).strip() not in sel.lower():
            qual = x + " " + mm.group(1)
    return (n_sel, n_opp), qual

# ------------------------------------------------------------------ doubt regexes
ALT_RE = re.compile(r"\balt(?:ernate|ernative)?\.?\s*-?\s*(?:line|spread|total|run\s*line|puck\s*line)|\balt\s*-?\s*line|\balt[-\s]?line@|\balternate\b|\bladder\b|\bbuy(?:ing)?\s+(?:a\s+)?(?:half\s*)?point\b|\bbought\s+(?:a\s+)?half\b|\bteaser\b|\btzr\b|\b\d{1,2}\s*-?\s*pt\s*(?:teaser|tzr)\b|\balt\b", re.I)
PARLAY_HDR = re.compile(r"\bparlay|\bsgp\b|\bsame\s*game\b|\bpick\s*['’]?em\b|\bslip\b|\b\d\s*-?\s*(?:leg|man|team|pick|pack|way)\b|\blegs?\b|\bround\s*robin\b|\bticket\b|\bcombo\b|\bfeast\b|\bharvest\b|\bsacred\b|\bacca(?:s|\b)|\baccumulator\b|\bcashes\b|\blotto\b|\bmega\b|\bprizepicks?\b|\bunderdog\b.*\bfantasy\b|\bmulti\b", re.I)
SLASH_JOIN = re.compile(r"[A-Za-z][A-Za-z .]+\s*[-+]?\d+(?:\.\d)?\s*/\s*[A-Za-z][A-Za-z .]+\s*[-+]?\d+(?:\.\d)?|\s&\s[A-Za-z]|\s\+\s[A-Za-z]{3,}\s*[-+]?\d")
NOTPICK = re.compile(
    r"\bnot\s+(?:a\s+)?(?:bets?|plays?|picks?)\b|\bno\s+bet\b|\bprojection|\bmodel\s+(?:probability|has|says|leans)|\bchance\s+to\s+cover|\balgorithm\b|\bprojected\b|\bwhich\s+(?:one|side|game)\b|\bpoll\b|\bshould\s+i\b|\bwould\s+you\b|\bany\s+(?:thoughts|takes)\b|\bwho\s+(?:are\s+you|do\s+you)\b|\bif\s+(?:you(?:'re)?\s+)?tailing\b|\btailing\b|\bi\s+(?:wish|should\s+have)\b|\bline\s+(?:move|moved|movement)\b|\bflipped\s+to\b|\bopened\s+at\b|\bnot\s+playing\b|\bno\s+play\b|\bstayed\s+off\b|\bwho\s+wins\b|\bpredictions?\b|\bevery\s+\w+\s+game\b|\bfor\s+every\b|\bdo\s+not\s+exist\b|\bnonexistent\b|\bcan\s+someone\b|\bnew\s+to\s+this\b|\bfade\b|\bwould\s+take\b|\bi'?d\s+take\b|\blean(?:s|ing)?\b|\bcheaper\s+option\b|\bif\s+you\s+(?:want|like|could)\b|\ballowed\b.*\blast\b|\bL\d+\b.*\b\d+\s*/\s*\d+\b|\bwhat\s+i\s+make\b", re.I)
RESULT_MARK = re.compile(r"[✅❌✔✖\U0001F7E2\U0001F534]|\bW\s*[+-]\s*\d|\bL\s*[+-]\s*\d|\((?:W|L|P)\)|\b(?:cashed|cashes|graded|recap|results?|went\s+\d+-\d+|last\s+night|yesterday)\b|\(\s*[+-]\d+(?:\.\d+)?\s*u\s*\)|[+-]\d+(?:\.\d+)?\s*u\s*\)|\bwin\s*$|\bloss\s*$", re.I)
RECORD_ROW = re.compile(r"\b\d+-\d+(?:-\d+)?\b.*[+-]\d{3}\b|\b\d+\s*-\s*\d+\s+yesterday\b|\btotal\b.*u\b|[+-]\d+(?:\.\d+)?\s*u\b.*[+-]\d+(?:\.\d+)?\s*u\s+total", re.I)
PERIOD_MARK = re.compile(r"(?<![a-z0-9])(1q|2q|3q|4q|q[1-4]|1st\s+quarter|first\s+quarter|1h|2h|first\s+half|1st\s+half|second\s+half|2nd\s+half|f5|first\s+5|1st\s+5|1st\s+period|first\s+period|1st\s+inning|first\s+inning|nrfi|yrfi)(?![a-z0-9])", re.I)
FULL_MARK = re.compile(r"\bfg\b|\bfull\s+game\b|\bgame\b|\bfull\b", re.I)
QUESTION = re.compile(r"\?")

PARLAY_ODDS_ALL = re.compile(r"\+\s?\d[\d,]{3,}")  # +1302 style combined price

def verify(p, win=None):
    frag, near, ctx, prevline, found, text = windows(p, win)
    hard, soft, ok = [], [], []
    if not text.strip():
        return "unverifiable", ["no_source_text"], {}
    if not found:
        soft.append("fragment_not_found_in_text")
    m = p.get("market") or ""; line = p.get("line"); odds = p.get("odds")
    # ---- line number present
    if line is not None and m in ("spread", "total", "team_total") or (line is not None and m.startswith("player_")):
        if line == 0:
            pass
        else:
            h = has_num(frag, line)
            if h:
                ok.append("line_in_fragment")
            elif has_num(near, line):
                ok.append("line_near_fragment")
            elif found:
                hard.append("line_absent:%g" % line)
    # ---- odds
    pr_frag = prices(frag); pr_near = prices(near)
    if odds is not None and p.get("ostat") == "stated":
        if has_num(near, odds) or has_num(ctx, odds):
            ok.append("odds_present")
        elif found:
            # decimal odds text (e.g. 'ODDS: 2.65') is a different format
            if not re.search(r"\b\d\.\d{2}\b", near):
                hard.append("odds_absent:%d" % odds)
    if odds is None and pr_frag and m in ("moneyline",):
        soft.append("price_in_text_not_stored")
    if odds is not None and p.get("ostat") == "stated" and pr_frag and odds not in pr_frag and -odds not in pr_frag and found:
        # stored price differs from every price in the fragment
        hard.append("odds_differs_from_fragment:%s" % ",".join(map(str, pr_frag[:3])))
    # ---- period
    pm = PERIOD_MARK.search(frag) or (PERIOD_MARK.search(prevline) if prevline and len(prevline.strip()) <= 14 else None)
    if pm:
        if (p.get("period") or "game") == "game" and not (FULL_MARK.search(frag) and not re.search(r"\bgame\s+(?:1h|1q|f5)", frag, re.I)):
            hard.append("period_marker_%s_but_stored_game" % pm.group(1).lower())
    elif (p.get("period") or "game") != "game":
        if not PERIOD_MARK.search(near):
            soft.append("stored_period_%s_not_in_text" % p.get("period"))
    # ---- league
    lc = league_conflict(p, frag + " " + prevline, "")
    if lc:
        hard.append(lc)
    else:
        lc2 = league_conflict(p, near, "")
        if lc2 and p.get("league") in ("NCAAF", "NCAAB") and ("NFL" in lc2 or "NBA" in lc2):
            pass  # 'NFL week' wording near a college pick is common; do not treat as hard
        elif lc2:
            soft.append(lc2)
    # ---- team
    ti, qual = team_info(p, near, ctx)
    if qual:
        soft.append("team_qualifier_in_text:" + qual)
    if ti is not None:
        n_sel, n_opp = ti
        if n_sel:
            ok.append("team_named")
        elif n_opp:
            soft.append("opponent_named_not_selection")
        else:
            soft.append("team_not_named_near_fragment")
    # ---- soft: alt / teaser / parlay / not a pick
    if ALT_RE.search(near) or ALT_RE.search(prevline):
        soft.append("alt_text:" + (ALT_RE.search(near) or ALT_RE.search(prevline)).group(0).lower())
    wc = p.get("wager_class")
    if wc in ("alt", "probable_teaser", "teaser"):
        soft.append("wager_class:" + wc)
    elif wc == "probable_alt":
        soft.append("wager_class:probable_alt")
    if PARLAY_HDR.search(ctx):
        soft.append("parlay_text:" + PARLAY_HDR.search(ctx).group(0).lower().strip())
    if SLASH_JOIN.search(frag):
        soft.append("joined_legs_in_fragment")
    if p.get("bet_type") not in (None, "straight"):
        soft.append("bet_type:%s" % p.get("bet_type"))
    mpr = PARLAY_ODDS_ALL.search(near)
    if mpr and odds is None:
        soft.append("combined_price_near:" + mpr.group(0))
    # list of >=5 ML lines under a ticket-ish header
    lines = [l for l in text.split("\n") if l.strip()]
    ml_lines = sum(1 for l in lines if re.search(r"\bml\b|\bmoneyline\b", l, re.I))
    if ml_lines >= 5 and PARLAY_HDR.search(text):
        soft.append("ml_list_%d_under_ticket_header" % ml_lines)
    mn = NOTPICK.search(near)
    if mn:
        soft.append("notpick_text:" + mn.group(0).lower().strip())
    if QUESTION.search(frag):
        soft.append("question_in_fragment")
    if RESULT_MARK.search(frag) or RESULT_MARK.search(near):
        soft.append("result_mark:" + (RESULT_MARK.search(frag) or RESULT_MARK.search(near)).group(0).lower().strip())
    if RECORD_ROW.search(near):
        soft.append("record_row")
    status = "contradicted" if hard else "unverifiable" if soft else "verified"
    return status, hard + soft, {"hard": hard, "soft": soft, "ok": ok}

# detector tags used by the dedicated per-class reports
def detector_flags(reasons):
    tags = set()
    for r in reasons:
        if r.startswith(("alt_text", "wager_class:alt", "wager_class:probable_teaser", "wager_class:teaser", "wager_class:probable_alt")):
            tags.add("alt_line")
        if r.startswith(("parlay_text", "joined_legs", "bet_type", "combined_price", "ml_list")):
            tags.add("parlay_leg")
        if r.startswith(("notpick_text", "question_in", "result_mark", "record_row")):
            tags.add("not_a_pick")
        if r.startswith(("league_text", "team_qualifier", "opponent_named", "team_not_named")):
            tags.add("wrong_league_team")
        if r.startswith(("line_absent", "odds_absent", "odds_differs", "period_marker", "stored_period")):
            tags.add("field_mismatch")
    return tags

def run(pop_path, win_path, out_path):
    W = {}
    with gzip.open(win_path, "rt", encoding="utf-8") as f:
        for l in f:
            d = json.loads(l); W[d["id"]] = d
    n = 0
    with gzip.open(out_path, "wt", encoding="utf-8") as o:
        for p in load_pop(pop_path):
            w = W.get(p["id"], {}).get("win")
            st, rs, _ = verify(p, w)
            o.write(json.dumps({"id": p["id"], "status": st, "reasons": rs}, ensure_ascii=False) + "\n"); n += 1
    return n

if __name__ == "__main__":
    print(run(sys.argv[1], sys.argv[2], sys.argv[3]))
