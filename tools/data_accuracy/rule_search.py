"""Search conjunctive structural rules on a TRAIN half; report on VALIDATION half only for rules chosen on train.
Excludes picks already held by the alt rule. usage: python rule_search.py <pop> <review_dir> [seed]"""
import sys, os, collections, itertools, random, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from score_sample import load
import filters as F
def feats(p):
    gap = p["market_gap"]; ctx, _ = context(p, 150)
    return {"plat": p["platform"], "lg": p["league"], "mk": p["market"], "ostat": p["ostat"], "wc": p["wager_class"],
            "gap": "none" if gap is None else "0" if gap == 0 else "small" if abs(gap) <= 0.5 else "big",
            "uw": bool(p["units_wording"]), "len": "s" if p["rawlen"] < 120 else "m" if p["rawlen"] < 300 else "l",
            "odds": p["odds"] is not None, "line": p["line"] is not None, "coll": p["league"] in ("NCAAB", "NCAAF"),
            "parl": bool(F.PARLAY_RE.search(F._t(ctx))), "q": "?" in (p["frag"] or ""), "ml": p["market"] == "moneyline"}
def load_rows(pop, rd):
    P = {p["id"]: p for p in load_pop(pop)}; L, S, G = load(rd); out = []
    for r in S["rows"]:
        p = P[r["id"]]
        if p["wager_class"] in ("alt", "probable_teaser", "teaser"): continue
        f = feats(p); f["_s"] = r["stratum"]; out.append((r["id"], f, L[r["id"]]["label"], p))
    return out, S["meta"]
def split(rows, seed): rnd = random.Random(seed); ids = sorted(r[0] for r in rows); rnd.shuffle(ids); tr = set(ids[:len(ids) // 2]); return [r for r in rows if r[0] in tr], [r for r in rows if r[0] not in tr]
def match(f, rule): return all(f[k] == v for k, v in rule)
def stats(rows, rule):
    m = [r for r in rows if match(r[1], rule)]
    return len(m), sum(r[2] == "wrong" for r in m), sum(r[2] == "correct" for r in m)
if __name__ == "__main__":
    rows, M = load_rows(sys.argv[1], sys.argv[2]); seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1205
    tr, va = split(rows, seed)
    keys = ["plat", "lg", "mk", "ostat", "wc", "gap", "uw", "len", "odds", "line", "coll", "parl", "q", "ml"]
    vals = {k: sorted({str(r[1][k]) for r in rows}) for k in keys}; cand = []
    for n in (1, 2, 3):
        for ks in itertools.combinations(keys, n):
            seen = {}
            for r in tr:
                rule = tuple((k, r[1][k]) for k in ks)
                if rule in seen: continue
                nn, w, c = stats(tr, rule); seen[rule] = 1
                if nn >= 10 and w / nn >= 0.07 and w >= 3: cand.append((w / nn, nn, w, c, rule))
    cand.sort(key=lambda x: (-x[0], -x[1]))
    print("train n", len(tr), "wrong", sum(r[2] == "wrong" for r in tr), "| val n", len(va), "wrong", sum(r[2] == "wrong" for r in va))
    for pr, nn, w, c, rule in cand[:25]:
        vn, vw, vc = stats(va, rule)
        print("rule %-70s TRAIN n=%d wrong=%d correct=%d | VAL n=%d wrong=%d correct=%d" % (rule, nn, w, c, vn, vw, vc))
