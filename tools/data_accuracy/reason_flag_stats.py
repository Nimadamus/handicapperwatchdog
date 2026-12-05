"""Per-reason-prefix flag stats on the TRAIN half (used to choose which soft flags go into the hold set)."""
import sys, collections
from common import load_pop
from eval_verify import load_win, load_labels, halves
from verify_text import verify
if __name__ == "__main__":
    pop = {p["id"]: p for p in load_pop(sys.argv[1])}; W = load_win(sys.argv[2]); L = load_labels(sys.argv[3])
    half = sys.argv[4] if len(sys.argv) > 4 else "train"
    ids = [i for i in L if i in pop]; tr, va = halves(ids); S = tr if half == "train" else va if half == "val" else set(ids)
    c = collections.defaultdict(lambda: [0, 0, 0, 0])
    for i in ids:
        if i not in S: continue
        st, rs, _ = verify(pop[i], W.get(i)); lab = L[i]["label"]
        for k in {r.split(":")[0].split("_marker")[0] if not r.startswith(("alt_text", "wager_class")) else r.split(":")[0] + ":" + (r.split(":")[1] if r.startswith("wager_class") else "") for r in rs}:
            c[k][0] += 1; c[k][1] += lab == "wrong"; c[k][2] += lab == "correct"; c[k][3] += lab == "ambiguous"
    for k, (n, w, co, am) in sorted(c.items(), key=lambda x: -x[1][0]):
        print("%-45s n=%4d wrong=%3d correct=%4d amb=%3d prec=%.1f%%" % (k, n, w, co, am, 100 * w / n))
