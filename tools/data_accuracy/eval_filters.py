"""Dry-run the filters on a labelled sample: per-filter recall on wrong picks, false-positive rate on correct picks,
and projected accuracy (stratum weighted) if flagged picks were held.
usage: python eval_filters.py <pop.jsonl.gz> <review_dir> [out.json] [--set a,b,c]"""
import sys, os, json, collections, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import filters as F
from score_sample import load

def weighted(rows, M, pred):
    byS = collections.defaultdict(list)
    for r in rows: byS[r["stratum"]].append(r)
    tot = sum(M["pop"][s] for s in byS)
    est = sum(M["pop"][s] / tot * sum(pred(r) for r in v) / len(v) for s, v in byS.items())
    var = sum((M["pop"][s] / tot) ** 2 * (lambda p, n: p * (1 - p) / max(n - 1, 1))(sum(pred(r) for r in v) / len(v), len(v)) for s, v in byS.items())
    return round(100 * est, 2), round(196 * math.sqrt(var), 2)

def run(pop_path, review_dir, use=None, alt_policy="strict", only=None):
    P = {p["id"]: p for p in load_pop(pop_path)}
    L, S, G = load(review_dir)
    R = [r for r in S["rows"] if r["id"] in P and (only is None or r["id"] in only)]
    for r in R:
        p = P[r["id"]]; r["lab"] = L[r["id"]]["label"]; r["cat"] = L[r["id"]].get("category") or ""
        r["flags"] = {k: fn(p) for k, fn in F.ALL.items()}
        r["flags"] = {k: v for k, v in r["flags"].items() if v}
    def is_wrong(r):
        if r["lab"] != "wrong": return False
        if alt_policy == "faithful" and r["cat"] in ("alt_line", "teaser/alt_line"): return False
        return True
    res = {"n": len(R), "alt_policy": alt_policy, "wrong": sum(map(is_wrong, R)), "filters": {}}
    for k in F.ALL:
        fl = [r for r in R if k in r["flags"]]
        tp = sum(is_wrong(r) for r in fl); fp = sum(r["lab"] == "correct" for r in fl)
        res["filters"][k] = {"flagged": len(fl), "wrong_caught": tp, "of_wrong": res["wrong"], "correct_flagged": fp, "of_correct": sum(r["lab"] == "correct" for r in R),
                             "precision": round(tp / len(fl), 3) if fl else None, "fp_rate_on_correct_pct": round(100 * fp / max(1, sum(r["lab"] == "correct" for r in R)), 2)}
    use = use or list(F.ALL)
    held = lambda r: any(k in r["flags"] for k in use)
    res["use"] = use
    res["before_unweighted"] = {"wrong": res["wrong"], "pct": round(100 * res["wrong"] / len(R), 2), "ci95": wilson(res["wrong"], len(R))}
    res["before_weighted"] = weighted(R, S["meta"], is_wrong)
    kept = [r for r in R if not held(r)]
    kw = sum(is_wrong(r) for r in kept)
    res["held"] = len(R) - len(kept); res["held_pct"] = round(100 * res["held"] / len(R), 2)
    res["held_correct"] = sum(r["lab"] == "correct" for r in R if held(r)); res["held_ambiguous"] = sum(r["lab"] == "ambiguous" for r in R if held(r))
    res["held_wrong"] = sum(is_wrong(r) for r in R if held(r))
    res["after_unweighted"] = {"wrong": kw, "pct": round(100 * kw / len(kept), 2), "ci95": wilson(kw, len(kept))}
    # weighted after: held rows count as removed from both numerator and denominator within stratum
    byS = collections.defaultdict(list)
    for r in R: byS[r["stratum"]].append(r)
    M = S["meta"]; num = den = 0.0
    for s, v in byS.items():
        keep = [r for r in v if not held(r)]
        w = M["pop"][s] / len(v)
        num += w * sum(is_wrong(r) for r in keep); den += w * len(keep)
    res["after_weighted_pct"] = round(100 * num / den, 2)
    res["fp_rate_on_correct_pct"] = round(100 * res["held_correct"] / sum(r["lab"] == "correct" for r in R), 2)
    res["remaining_wrong"] = [(r["id"], r["cat"], r["handle"], (r["fragment"] or "")[:60]) for r in kept if is_wrong(r)]
    res["weighted_population_held_pct"] = round(100 * (1 - den / sum(M["pop"][s] for s in byS)), 2)
    return res, R

if __name__ == "__main__":
    pop, rd = sys.argv[1], sys.argv[2]
    use = None
    if "--set" in sys.argv: use = sys.argv[sys.argv.index("--set") + 1].split(",")
    for pol in ("strict", "faithful"):
        res, R = run(pop, rd, use, pol)
        print(json.dumps({k: v for k, v in res.items() if k != "remaining_wrong"}, indent=0)[:3500])
        print("REMAINING", res["remaining_wrong"][:40])
