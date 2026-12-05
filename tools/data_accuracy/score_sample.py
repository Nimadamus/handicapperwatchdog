"""Score a labelled sample: calibration, wrong%/ambiguous% with Wilson 95% CI overall + by stratum, stratum-weighted estimate.
usage: python score_sample.py <review_dir> [out.json]   (review_dir has sample_*.json, calib_*_gold.json, labels*.jsonl)"""
import sys, os, json, glob, math, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import wilson

def load(review_dir):
    L = {}
    for f in sorted(glob.glob(os.path.join(review_dir, "labels*.jsonl"))):
        for ln in open(f, encoding="utf-8"):
            if ln.strip():
                j = json.loads(ln); L[int(j["id"])] = j
    S = json.load(open(glob.glob(os.path.join(review_dir, "sample_*.json"))[0], encoding="utf-8"))
    G = json.load(open(glob.glob(os.path.join(review_dir, "calib_*_gold.json"))[0], encoding="utf-8"))
    return L, S, G

def rate(rows, lab):
    k = sum(r["lab"] == lab for r in rows); n = len(rows)
    return {"k": k, "n": n, "pct": round(100 * k / n, 2) if n else None, "ci95": wilson(k, n)}

def score(review_dir):
    L, S, G = load(review_dir)
    R = S["rows"]; M = S["meta"]
    for r in R:
        r["lab"] = L.get(r["id"], {}).get("label"); r["cat"] = L.get(r["id"], {}).get("category") or ""
    out = {"labelled": sum(r["lab"] is not None for r in R), "n": len(R)}
    cm = collections.Counter((g["gold"], L[g["id"]]["label"]) for g in G if g["id"] in L)
    out["calibration"] = {"n": sum(cm.values()), "exact_agree": sum(v for (a, b), v in cm.items() if a == b), "matrix_gold_vs_label": {"%s>%s" % k: v for k, v in cm.items()},
                          "gold_wrong_caught": sum(1 for g in G if g["gold"] == "wrong" and g["id"] in L and L[g["id"]]["label"] == "wrong"),
                          "gold_wrong_n": sum(1 for g in G if g["gold"] == "wrong"),
                          "gold_correct_called_wrong": sum(1 for g in G if g["gold"] == "correct" and g["id"] in L and L[g["id"]]["label"] == "wrong"),
                          "gold_correct_n": sum(1 for g in G if g["gold"] == "correct")}
    out["wrong"] = rate(R, "wrong"); out["ambiguous"] = rate(R, "ambiguous")
    pop = M["pop"]; byS = collections.defaultdict(list)
    for r in R: byS[r["stratum"]].append(r)
    tot = sum(pop[s] for s in byS)
    for lab in ("wrong", "ambiguous"):
        est = sum(pop[s] / tot * sum(r["lab"] == lab for r in v) / len(v) for s, v in byS.items())
        var = sum((pop[s] / tot) ** 2 * ((sum(r["lab"] == lab for r in v) / len(v)) * (1 - sum(r["lab"] == lab for r in v) / len(v)) / max(len(v) - 1, 1)) for s, v in byS.items())
        out["weighted_" + lab] = {"pct": round(100 * est, 2), "plusminus95": round(196 * math.sqrt(var), 2)}
    for key, fn in (("league", lambda r: r["stratum"].split("|")[0]), ("market", lambda r: r["stratum"].split("|")[1]), ("platform", lambda r: r["platform"]), ("acct_size", lambda r: r["acct_size"])):
        g = collections.defaultdict(list)
        for r in R: g[fn(r)].append(r)
        out["by_" + key] = {k: {"wrong": rate(v, "wrong"), "amb": rate(v, "ambiguous")} for k, v in sorted(g.items())}
    out["wrong_categories"] = collections.Counter(r["cat"] for r in R if r["lab"] == "wrong").most_common()
    out["wrong_ids"] = [r["id"] for r in R if r["lab"] == "wrong"]
    return out, R

if __name__ == "__main__":
    o, R = score(sys.argv[1])
    if len(sys.argv) > 2: json.dump(o, open(sys.argv[2], "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    for k, v in o.items():
        if k != "wrong_ids": print(k, v)
