"""Write hold-candidate CSVs for Nima's per-pick approval (nothing is changed in production). usage: python make_candidates.py <pop> <outdir>"""
import sys, os, csv, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_pop
import filters as F
def main(pop, out):
    os.makedirs(out, exist_ok=True); n = {}
    P = [p for p in load_pop(pop) if p["platform"] != "covers_koc"]
    sets = {"hold_candidates_alt": ("alt",), "hold_candidates_probable_teaser": ("probable_teaser", "teaser"), "review_candidates_probable_alt": ("probable_alt",)}
    for name, cl in sets.items():
        rows = [p for p in P if F.hold_alt(p, cl)]
        with open(os.path.join(out, name + ".csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["pick_id", "account_id", "handle", "league", "market", "selection", "line", "odds", "status", "wager_class", "post_url"])
            for p in rows: w.writerow([p["id"], p["acct"], p["handle"], p["league"], p["market"], p["selection"], p["line"], p["odds"], p["status"], p["wager_class"], p["post_url"]])
        n[name] = len(rows)
    return n
if __name__ == "__main__": print(main(sys.argv[1], sys.argv[2]))
