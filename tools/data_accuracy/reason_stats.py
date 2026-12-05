"""Per-reason precision of each filter on the labelled sample (tuning aid)."""
import sys, os, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import filters as F
from score_sample import load
P = {p["id"]: p for p in load_pop(sys.argv[1])}
L, S, G = load(sys.argv[2])
st = collections.defaultdict(lambda: [0, 0, 0, 0])
for r in S["rows"]:
    p = P.get(r["id"]); lab = L[r["id"]]["label"]
    if not p: continue
    for k, fn in F.ALL.items():
        w = fn(p)
        if w:
            a = st[(k, w.split(":")[0])]; a[0] += 1; a[1] += lab == "wrong"; a[2] += lab == "correct"; a[3] += lab == "ambiguous"
for (k, w), (n, wr, c, am) in sorted(st.items(), key=lambda x: -x[1][1]):
    print("%-18s %-34s n=%3d wrong=%2d correct=%3d amb=%d prec=%.2f" % (k, w, n, wr, c, am, wr / n))
