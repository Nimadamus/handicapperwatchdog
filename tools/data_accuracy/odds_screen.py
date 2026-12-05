"""Odds screen, independent of verify_text: compare stored odds with signed American prices in the stored fragment; implausible stored odds.
usage: python odds_screen.py pop.jsonl.gz verify_full.jsonl.gz labels_all.jsonl [out.csv]"""
import sys, re, json, gzip, csv, collections
from common import load_pop
pop = load_pop(sys.argv[1])
V = {}
for l in gzip.open(sys.argv[2], "rt", encoding="utf-8"):
    d = json.loads(l); V[d["id"]] = d
L = {}
for l in open(sys.argv[3], encoding="utf-8"):
    if l.strip(): d = json.loads(l); L[d["id"]] = d
PR = re.compile(r"(?<![\d.\w])([+\-−])\s?(\d{3,4})(?![\d.])")
tot = collections.Counter(); rows = []
for p in pop:
    o = p["odds"]
    if o is None: tot["no_stored_odds"] += 1; continue
    tot["with_odds"] += 1
    flag = None
    if abs(o) < 100 or abs(o) > 3000: flag = "implausible_stored"
    else:
        f = (p["frag"] or "").replace("−", "-")
        if re.search(r"\d\.\d{2,3}\b", f) and not PR.search(f): pass
        else:
            ps = {int(s.replace("−", "-") + n) for s, n in PR.findall(f)}
            if ps and o not in ps and -o not in ps and len(ps) == 1: flag = "stored_differs_from_single_price"
    if flag:
        tot[flag] += 1; rows.append((p["id"], p["handle"], p["league"], o, flag, V.get(p["id"], {}).get("status"), L.get(p["id"], {}).get("label", ""), (p["frag"] or "")[:100].replace("\n", " / ")))
lab = [r for r in rows if r[6]]
print(dict(tot)); print("flagged", len(rows), "labelled-flagged", len(lab), collections.Counter(r[6] for r in lab))
print("verify_full odds reasons:", sum(1 for d in V.values() for r in d["reasons"] if r.startswith("odds_")))
labp = {i for i in L};
print("labelled picks with odds_* hard flag in verify:", sum(1 for i in L if i in V and any(r.startswith("odds_") for r in V[i]["reasons"])))
if len(sys.argv) > 4:
    with open(sys.argv[4], "w", newline="", encoding="utf-8") as f:
        c = csv.writer(f); c.writerow(["id", "handle", "league", "stored_odds", "flag", "text_status", "label", "fragment"]); c.writerows(rows)
