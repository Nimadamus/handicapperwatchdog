"""Option A evaluation on the fresh labelled sample (stratum weighted). Reports accuracy of included, coverage, excluded share,
accuracy of excluded, and no-exclusion accuracy; ambiguous both excluded-from-wrong and counted-as-wrong.
usage: python fresh_options.py pop.jsonl.gz win.jsonl.gz review_dir"""
import sys, os, json, collections, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_pop, wilson
from eval_verify import load_win
from score_sample import load
from verify_text import verify, detector_flags

pop = {p["id"]: p for p in load_pop(sys.argv[1])}; W = load_win(sys.argv[2])
L, S, G = load(sys.argv[3]); R = S["rows"]; P = S["meta"]["pop"]
for r in R:
    p = pop.get(r["id"]); r["lab"] = L[r["id"]]["label"]; r["cat"] = L[r["id"]].get("category") or ""
    st, rs, _ = verify(p, W.get(r["id"])); r["st"] = st; r["rs"] = rs; r["tags"] = detector_flags(rs)
    r["alt"] = ("alt_line" in r["tags"]) or ("alt_text" in rs) or r.get("wager_class") in ("alt", "probable_alt", "teaser", "probable_teaser")
byS = collections.defaultdict(list)
for r in R: byS[r["stratum"]].append(r)
tot = sum(P[s] for s in byS)

def wshare(sel):  # weighted share of population selected
    return sum(P[s] / tot * sum(1 for r in v if sel(r)) / len(v) for s, v in byS.items())
def wbad(sel, bad):  # weighted share of population selected AND bad
    return sum(P[s] / tot * sum(1 for r in v if sel(r) and bad(r)) / len(v) for s, v in byS.items())
def unw(sel, bad):
    rows = [r for r in R if sel(r)]; k = sum(1 for r in rows if bad(r)); return k, len(rows)

def report(name, excl):
    out = {}
    for badname, bad in (("wrong", lambda r: r["lab"] == "wrong"), ("wrong+amb", lambda r: r["lab"] in ("wrong", "ambiguous"))):
        inc = lambda r: not excl(r)
        cov = wshare(inc); ex = 1 - cov
        wi = wbad(inc, bad) / cov if cov else 0; we = wbad(excl, bad) / ex if ex else 0
        ki, ni = unw(inc, bad); ke, ne = unw(excl, bad)
        out[badname] = dict(acc_included=round(100 * (1 - wi), 2), coverage=round(100 * cov, 2), excluded_share=round(100 * ex, 2),
                            acc_excluded=round(100 * (1 - we), 2), unweighted_inc=(ki, ni, wilson(ki, ni)), unweighted_exc=(ke, ne))
    print(name); [print("  ", k, v) for k, v in out.items()]
    return out

res = {}
res["none"] = report("NO EXCLUSION", lambda r: False)
res["A1 contradicted"] = report("A1a contradicted only", lambda r: r["st"] == "contradicted")
res["A1 contradicted+alt"] = report("A1b contradicted + alt evidence", lambda r: r["st"] == "contradicted" or r["alt"])
res["A1c +parlay/notpick"] = report("A1c contradicted+alt+parlay/not_a_pick detector", lambda r: r["st"] == "contradicted" or r["alt"] or "parlay_leg" in r["tags"] or "not_a_pick" in r["tags"])
res["A2 non-verified"] = report("A2 all non-verified (contradicted+unverifiable)", lambda r: r["st"] != "verified")
# checker precision/recall on fresh (true out-of-sample)
for nm, sel in (("contradicted", lambda r: r["st"] == "contradicted"), ("non-verified", lambda r: r["st"] != "verified")):
    w = [r for r in R if r["lab"] == "wrong"]; tp = sum(1 for r in w if sel(r)); fp = sum(1 for r in R if r["lab"] == "correct" and sel(r))
    print("FRESH flag", nm, "TP", tp, "of", len(w), "wrong; FP(correct)", fp, "precision", round(tp / (tp + fp), 3) if tp + fp else None, "recall", round(tp / len(w), 3))
for tag in ("alt_line", "not_a_pick", "parlay_leg", "wrong_league_team", "field_mismatch"):
    f = [r for r in R if tag in r["tags"]]; k = sum(1 for r in f if r["lab"] == "wrong"); c = sum(1 for r in f if r["lab"] == "correct")
    print("FRESH detector", tag, "flagged", len(f), "wrong", k, "correct", c, "amb", len(f) - k - c)
print("status table", collections.Counter((r["st"], r["lab"]) for r in R))
print("wrong that are verified:", [(r["id"], r["cat"], r["rs"][:2]) for r in R if r["lab"] == "wrong" and r["st"] == "verified"])
json.dump({k: v for k, v in res.items()}, open(os.path.join(sys.argv[3], "options.json"), "w"), indent=1, default=str)
