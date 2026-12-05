"""Validate verify_text on labelled picks with an honest train/validation split (by id, seed 1205).
Usage: python eval_verify.py pop.jsonl.gz win.jsonl.gz labels_all.jsonl [--half train|val|all] [--show N]"""
import sys, json, gzip, random, collections
from common import load_pop, wilson
from verify_text import verify, detector_flags

def load_win(path):
    W = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for l in f:
            d = json.loads(l); W[d["id"]] = d.get("win")
    return W

def load_labels(path):
    L = {}
    for l in open(path, encoding="utf-8"):
        if l.strip():
            d = json.loads(l); L[d["id"]] = d
    return L

def halves(ids, seed=1205):
    ids = sorted(ids); r = random.Random(seed); r.shuffle(ids); h = len(ids) // 2
    return set(ids[:h]), set(ids[h:])

def pr(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None; r = tp / (tp + fn) if tp + fn else None
    return p, r

def fmt(x):
    return "n/a" if x is None else "%.1f%%" % (100 * x)

def evaluate(rows, title):
    """rows: list of (id, label, category, status, tags, reasons)"""
    wrong = [r for r in rows if r[1] == "wrong"]; corr = [r for r in rows if r[1] == "correct"]
    print("== %s: n=%d wrong=%d correct=%d ambiguous=%d" % (title, len(rows), len(wrong), len(corr), sum(r[1] == "ambiguous" for r in rows)))
    tab = collections.Counter((r[3], r[1]) for r in rows)
    for st in ("verified", "unverifiable", "contradicted"):
        w, c, a = tab[(st, "wrong")], tab[(st, "correct")], tab[(st, "ambiguous")]
        n = w + c + a
        print("  %-13s n=%5d wrong=%3d correct=%5d amb=%3d  wrong-rate=%s" % (st, n, w, c, a, fmt(w / n if n else None)))
    for name, sel in (("contradicted", lambda r: r[3] == "contradicted"), ("contradicted+unverifiable", lambda r: r[3] != "verified")):
        tp = sum(1 for r in wrong if sel(r)); fp = sum(1 for r in corr if sel(r)); fn = len(wrong) - tp
        p, rc = pr(tp, fp, fn)
        lo, hi = wilson(tp, tp + fp)
        print("  flag=%-26s TP=%3d FP(correct)=%4d FN=%3d  precision=%s [%s-%s] recall=%s" % (name, tp, fp, fn, fmt(p), lo, hi, fmt(rc)))
    # dedicated detectors vs their category
    CAT = {"alt_line": ("alt_line", "teaser/alt_line"), "not_a_pick": ("not_a_pick", "recap", "third_party", "odds_listing"),
           "parlay_leg": ("parlay_leg",), "wrong_league_team": ("wrong_league", "wrong_team", "wrong_game"), "field_mismatch": ("wrong_period", "wrong_line", "wrong_market")}
    for tag, cats in CAT.items():
        flagged = [r for r in rows if tag in r[4]]
        tp_any = sum(1 for r in flagged if r[1] == "wrong")          # flagged and wrong (any category)
        tp_cat = sum(1 for r in flagged if r[1] == "wrong" and r[2] in cats)
        fp = sum(1 for r in flagged if r[1] == "correct")
        cat_total = sum(1 for r in wrong if r[2] in cats)
        print("  detector %-18s flagged=%4d  wrong(any)=%3d wrong(own class)=%3d correct=%4d precision(any wrong)=%s  recall(own class %d)=%s" % (
            tag, len(flagged), tp_any, tp_cat, fp, fmt(tp_any / len(flagged) if flagged else None), cat_total, fmt(tp_cat / cat_total if cat_total else None)))

if __name__ == "__main__":
    pop = {p["id"]: p for p in load_pop(sys.argv[1])}; W = load_win(sys.argv[2]); L = load_labels(sys.argv[3])
    show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
    ids = [i for i in L if i in pop]
    tr, va = halves(ids)
    rows = []
    for i in ids:
        st, rs, _ = verify(pop[i], W.get(i))
        rows.append((i, L[i]["label"], L[i].get("category", ""), st, detector_flags(rs), rs))
    print("labelled in population: %d of %d labels" % (len(ids), len(L)))
    evaluate([r for r in rows if r[0] in tr], "TRAIN half")
    evaluate([r for r in rows if r[0] in va], "VALIDATION half")
    evaluate(rows, "ALL")
    if show:
        # false-negative wrongs (verified) on TRAIN only, for rule inspection
        n = 0
        for r in rows:
            if r[0] in tr and r[1] == "wrong" and r[3] == "verified":
                p = pop[r[0]]; print("FN", r[0], r[2], p["selection"], p["market"], p["line"], p["odds"], "|", (p["frag"] or "")[:90].replace("\n", " / ")); n += 1
                if n >= show: break
