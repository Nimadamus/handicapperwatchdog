"""Final rule-set evaluation: TRAIN half / VALIDATION half of the 1205 sample (split by id, seed 1205) and the held-out 600 sample.
Rule sets are fixed BEFORE looking at the held-out set. usage: python final_eval.py <pop> <review1205> [<heldout_dir>]"""
import sys, os, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filters as F, eval_filters as E
from score_sample import load
RULES = {
 "R1_alt+probable_teaser": lambda p: F.hold_alt(p, ("alt", "probable_teaser", "teaser")),
 "R2_R1+covers_ml_unchecked": lambda p: F.hold_alt(p, ("alt", "probable_teaser", "teaser")) or ("covers_ml" if p["platform"] == "covers" and p["market"] == "moneyline" and p["wager_class"] == "unchecked" else None),
}
def line(tag, r):
    print("%-26s n=%d held=%d (%.1f%% sample, %.2f%% pop-weighted) held_correct=%d fp_on_correct=%.1f%% wrong %d->%d | unweighted %.2f%%->%.2f%% | weighted %.2f%%->%.2f%%" % (
        tag, r["n"], r["held"], r["held_pct"], r["weighted_population_held_pct"], r["held_correct"], r["fp_rate_on_correct_pct"], r["wrong"], r["wrong"] - r["held_wrong"],
        r["before_unweighted"]["pct"], r["after_unweighted"]["pct"], r["before_weighted"][0], r["after_weighted_pct"]))
if __name__ == "__main__":
    pop, rd = sys.argv[1], sys.argv[2]; ho = sys.argv[3] if len(sys.argv) > 3 else None
    L, S, G = load(rd); ids = sorted(r["id"] for r in S["rows"]); rnd = random.Random(1205); rnd.shuffle(ids)
    halves = {"TRAIN": set(ids[:len(ids) // 2]), "VAL": set(ids[len(ids) // 2:]), "ALL1205": set(ids)}
    for pol in ("strict", "faithful"):
        print("== alt policy", pol)
        for rn, fn in RULES.items():
            F.ALL.clear(); F.ALL["hold"] = fn
            for hn, hs in halves.items(): line(rn + "/" + hn, E.run(pop, rd, None, pol, hs)[0])
            if ho: line(rn + "/HELDOUT600", E.run(pop, ho, None, pol)[0])
