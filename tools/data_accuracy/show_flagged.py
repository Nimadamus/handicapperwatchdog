"""Print flagged picks of a given status/label for inspection. Usage: show_flagged.py pop win labels half status [label] [n]"""
import sys
from common import load_pop
from eval_verify import load_win, load_labels, halves
from verify_text import verify
pop = {p["id"]: p for p in load_pop(sys.argv[1])}; W = load_win(sys.argv[2]); L = load_labels(sys.argv[3])
half, status = sys.argv[4], sys.argv[5]
lab = sys.argv[6] if len(sys.argv) > 6 else "any"; N = int(sys.argv[7]) if len(sys.argv) > 7 else 25
ids = [i for i in L if i in pop]; tr, va = halves(ids)
S = tr if half == "train" else va if half == "val" else set(ids)
n = 0
for i in ids:
    if i not in S: continue
    st, rs, _ = verify(pop[i], W.get(i))
    if st == status and (lab == "any" or L[i]["label"] == lab):
        p = pop[i]
        print(i, L[i]["label"], L[i].get("category", ""), rs[:3], "|", p["league"], p["selection"], p["market"], p["line"], p["odds"], "|", (p["frag"] or "")[:100].replace("\n", " / "))
        n += 1
        if n >= N: break
