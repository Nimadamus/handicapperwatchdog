"""Round 3 candidate CSVs for per-pick approval (nothing applied). usage: python make_r3_candidates.py pop verify_full labels outdir"""
import sys, os, csv, json, gzip
from common import load_pop
from replay_guard import guard_holds
pop = {p["id"]: p for p in load_pop(sys.argv[1])}
V = {}
for l in gzip.open(sys.argv[2], "rt", encoding="utf-8"):
    d = json.loads(l); V[d["id"]] = d
L = {}
for l in open(sys.argv[3], encoding="utf-8"):
    if l.strip(): d = json.loads(l); L[d["id"]] = d
H = ["id", "handle", "platform", "league", "market", "selection", "line", "odds", "status", "posted_at", "post_url", "reasons", "label_if_any", "fragment"]
def row(i):
    p = pop[i]; return [i, p["handle"], p["platform"], p["league"], p["market"], p["selection"], p["line"], p["odds"], p["status"], p["posted_at"], p["post_url"], ";".join(V[i]["reasons"][:4]), L.get(i, {}).get("label", ""), (p["frag"] or "")[:160].replace("\n", " / ")]
sets = {
    "r3_contradicted_text.csv": [i for i in V if i in pop and V[i]["status"] == "contradicted"],
    "r3_alt_in_fragment_guard.csv": [i for i in pop if guard_holds(pop[i]["frag"])],
    "r3_alt_text_anywhere.csv": [i for i in V if i in pop and any(r.startswith("alt_text") or r.startswith("wager_class") for r in V[i]["reasons"])],
}
for name, ids in sets.items():
    with open(os.path.join(sys.argv[4], name), "w", newline="", encoding="utf-8") as f:
        c = csv.writer(f); c.writerow(H); c.writerows(row(i) for i in ids if i in V)
    print(name, len(ids))
