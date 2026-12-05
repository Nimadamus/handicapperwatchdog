"""Shared helpers for the HWD data-accuracy audit (READ ONLY analysis of a population extract).
Population = public counted picks: eligible, review ok, not duplicate, status in pending/won/lost/push,
account stage != excluded_aggregator (same rule as export_tracked.py / sample_check.py W)."""
import gzip, json, math, re, datetime as dt

BIG = {"NFL", "NBA", "NHL", "MLB", "NCAAF", "NCAAB"}
FINAL = ("final", "closed", "complete", "completed", "status_final", "post", "ft")


def load_pop(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round(100 * (c - h) / d, 2), round(100 * (c + h) / d, 2)


def lg(x):
    return x if x in BIG else "OTHER"


def mkind(p):
    wc, m = p.get("wager_class"), p.get("market") or ""
    if wc in ("probable_teaser", "alt", "probable_alt", "teaser"):
        return "alt_teaser"
    if m == "moneyline":
        return "ML"
    if m in ("spread", "total", "team_total"):
        return m
    if m.startswith("player_"):
        return "prop"
    return "other"


def stratum(p):
    return lg(p["league"]) + "|" + mkind(p)


def asize(n):
    return "1-49" if n < 50 else "50-199" if n < 200 else "200-999" if n < 1000 else "1000+"


def pts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def toks(team, abbr):
    t = set()
    if team:
        w = team.split(); t.add(w[-1].lower()); t.add(" ".join(w[:-1]).lower())
        if len(w) > 2:
            t.add(" ".join(w[-2:]).lower())
    if abbr:
        t.add(abbr.lower())
    return {x for x in t if len(x) >= 2}


def mention(text, team, abbr):
    tl = (text or "").lower()
    return any(re.search(r"(?<![a-z])" + re.escape(x) + r"(?![a-z])", tl) for x in toks(team, abbr))


def num_in(text, v):
    if v is None:
        return None
    s = "%g" % abs(v)
    text = (text or "").replace("\u2212", "-")
    if re.search(r"(?<![\d.])" + re.escape(s) + r"(?![\d])", text):
        return True
    if s.endswith(".5") and re.search(r"(?<!\d)" + re.escape(s[:-2]) + "\u00bd", text):
        return True
    return False


def win_units(o):
    return 100 / abs(o) if o < 0 else o / 100


def regrade(p):
    """Independent re-grade from stored final score. Returns (status|None, how)."""
    if p["hs"] is None or str(p["estatus"]).lower() not in FINAL:
        return None, "no_final:%s" % p["estatus"]
    h, a = p["hs"], p["aws"]; m = p["market"]; side = p["side"]; line = p["line"]
    if p["period"] != "game":
        try:
            ls = json.loads(p["ls"] or "{}")
        except Exception:
            ls = {}
        n = {"f5": 5, "1h": 1 if p["league"] == "NCAAB" or p["league"] not in ("NFL", "NCAAF", "NBA", "WNBA") else 2}.get(p["period"])
        if not n or len(ls.get("home", [])) < n or len(ls.get("away", [])) < n or p["league"] not in ("MLB", "NFL", "NCAAF", "NBA", "NCAAB", "WNBA"):
            return None, "period_no_linescore:%s" % p["period"]
        h, a = sum(ls["home"][:n]), sum(ls["away"][:n])
    if m == "moneyline":
        if side not in ("home", "away"):
            return None, "side?"
        mine, opp = (h, a) if side == "home" else (a, h)
        if mine == opp and p["league"] not in BIG and p["league"] != "WNBA":
            return "lost", "ml_3way_draw"
        return ("won" if mine > opp else "lost" if mine < opp else "push"), "ml"
    if m == "spread":
        if side not in ("home", "away") or line is None:
            return None, "side/line?"
        mine, opp = (h, a) if side == "home" else (a, h); d = mine + line - opp
        return ("won" if d > 0 else "lost" if d < 0 else "push"), "spread"
    if m == "total":
        if line is None or side not in ("over", "under"):
            return None, "line?"
        t = h + a; d = (t - line) if side == "over" else (line - t)
        return ("won" if d > 0 else "lost" if d < 0 else "push"), "total"
    if m == "team_total":
        tsd = p["team_side"]
        if tsd not in ("home", "away") or line is None or side not in ("over", "under"):
            return None, "tt?"
        t = h if tsd == "home" else a; d = (t - line) if side == "over" else (line - t)
        return ("won" if d > 0 else "lost" if d < 0 else "push"), "team_total"
    return None, "prop_or_other"


def context(p, w=300):
    raw = p.get("raw") or ""; frag = (p.get("frag") or "").strip()
    i = raw.find(frag[:60]) if frag else -1
    if i >= 0:
        return raw[max(0, i - w): i + len(frag) + w], True
    return raw[:900], False


def event_str(p):
    return "%s @ %s" % (p["away"], p["home"]) if p.get("home") else None
