"""Reproducible stratified accuracy sample of PUBLIC picks + labelling batches.
usage: python build_sample.py <pop.jsonl.gz> <outdir> [seed] [target] [--exclude labels_glob] [--calib calib_rows.json|gold.json]
Public = population extract minus pending and covers_koc. Strata = league(big6/OTHER) x market kind (same as 1 Dec)."""
import sys, os, json, glob, random, collections, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
ap = argparse.ArgumentParser()
ap.add_argument("pop"); ap.add_argument("out"); ap.add_argument("--seed", type=int, default=20261205)
ap.add_argument("--target", type=int, default=1230); ap.add_argument("--exclude", default="")
ap.add_argument("--calib", default=""); ap.add_argument("--floor", type=int, default=25); ap.add_argument("--batches", type=int, default=4); ap.add_argument("--ncalib", type=int, default=60); ap.add_argument("--win", default="")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
P = [p for p in load_pop(a.pop) if p["status"] != "pending" and p["platform"] != "covers_koc"]
excl = set()
for f in glob.glob(a.exclude) if a.exclude else []:
    for l in open(f, encoding="utf-8"):
        if l.strip(): excl.add(int(json.loads(l)["id"]))
WIN = {}
if a.win:
    import gzip
    for l in gzip.open(a.win, "rt", encoding="utf-8"):
        d = json.loads(l); WIN[d["id"]] = d.get("win")
acct_n = collections.Counter(p["acct"] for p in P)
pop = collections.defaultdict(list)
for p in P: pop[stratum(p)].append(p["id"])
N = len(P)
elig = {k: [i for i in v if i not in excl] for k, v in pop.items()}
random.seed(a.seed)
alloc = {k: min(len(elig[k]), a.floor) for k in pop}
rest = a.target - sum(alloc.values())
for k in pop: alloc[k] = min(len(elig[k]), alloc[k] + round(rest * len(pop[k]) / N))
byid = {p["id"]: p for p in P}
rows = []
for k in sorted(pop):
    for i in random.sample(sorted(elig[k]), alloc[k]):
        p = byid[i]; ctx, found = context(p)
        w = WIN.get(i)
        if w:
            fr = (p["frag"] or "").strip(); j = w.find(fr[:60]) if fr else -1
            if j >= 0: ctx, found = w[max(0, j - 300): j + len(fr) + 300], True
        rg, how = regrade(p) if p["status"] != "pending" else (None, "pending")
        rows.append({"id": i, "stratum": k, "acct_size": asize(acct_n[p["acct"]]), "acct_n": acct_n[p["acct"]], "handle": p["handle"], "platform": p["platform"],
                     "account_id": p["acct"], "league": p["league"], "market": p["market"], "period": p["period"], "selection": p["selection"], "side": p["side"],
                     "line": p["line"], "odds": p["odds"], "odds_status": p["ostat"], "status": p["status"], "units": p["units"], "wager_class": p["wager_class"],
                     "event": event_str(p), "score": ("%s-%s" % (p["aws"], p["hs"])) if p["hs"] is not None else None, "start": p["start"], "posted_at": p["posted_at"],
                     "post_url": p["post_url"], "fragment": (p["frag"] or "")[:300], "ctx": ctx[:900], "frag_found": found, "regrade": rg, "regrade_how": how})
meta = {"seed": a.seed, "target": a.target, "N_public": N, "excluded_prior": len(excl), "alloc": alloc, "pop": {k: len(v) for k, v in pop.items()},
        "acct_size_pop": dict(collections.Counter(asize(acct_n[p["acct"]]) for p in P)), "platform_pop": dict(collections.Counter(p["platform"] for p in P))}
calib = []
if a.calib:
    cr, cg = a.calib.split("|")
    crow = {r["id"]: r for r in json.load(open(cr, encoding="utf-8"))["rows"]}
    G = json.load(open(cg, encoding="utf-8"))
    gold = {}
    for k, lab in (("wrong", "wrong"), ("amb", "ambiguous"), ("ok", "correct")):
        for i in G[k]: gold[int(i)] = lab
    for i, lab in gold.items():
        r = crow.get(i)
        if not r: continue
        calib.append({"id": i, "gold": lab, "stratum": "CALIB", "handle": r["handle"], "platform": r["platform"], "league": r["league"], "market": r["market"],
                      "period": r["period"], "selection": r["selection"], "line": r["line"], "odds": r["odds"], "odds_status": r["odds_status"], "status": r["status"],
                      "event": r["event"], "score": r["score"], "start": r["start"], "posted_at": r["posted_at"], "fragment": r["fragment"], "ctx": r["ctx"]})
    random.Random(a.seed + 1).shuffle(calib); calib = calib[:a.ncalib]
json.dump({"meta": meta, "rows": rows}, open(os.path.join(a.out, "sample_1205.json"), "w", encoding="utf-8"), ensure_ascii=False)
json.dump(calib, open(os.path.join(a.out, "calib_1205_gold.json"), "w", encoding="utf-8"), ensure_ascii=False)
allitems = [dict(r, gold=None) for r in rows] + calib
random.Random(a.seed + 2).shuffle(allitems)
def fmt(r):
    return ("=== PICK %d | @%s (%s) | posted %s\nRECORDED: %s | %s | period=%s | selection=%s | line=%s | odds=%s (%s) | game=%s start %s | graded=%s final(away-home)=%s\nFRAGMENT: %s\nPOST TEXT (window): %s\n"
            % (r["id"], r["handle"], r["platform"], r["posted_at"], r["league"], r["market"], r["period"], r["selection"], r["line"], r["odds"], r["odds_status"],
               r.get("event"), r.get("start"), r["status"], r.get("score"), r["fragment"], (r["ctx"] or "").replace("\n", " / ")))
nb = a.batches; per = (len(allitems) + nb - 1) // nb
for b in range(nb):
    open(os.path.join(a.out, "batch%d.txt" % (b + 1)), "w", encoding="utf-8").write("\n".join(fmt(r) for r in allitems[b * per:(b + 1) * per]))
print("N_public", N, "excluded", len(excl), "sample", len(rows), "calib", len(calib), "per batch", per)
