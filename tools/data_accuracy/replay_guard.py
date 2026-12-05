"""Replay test for Option B (parser guard post_guards_20261205). Applies the guard predicate to stored fragments of labelled picks
(not a full re-parse). Reports held picks by label on train/validation halves and over the full population.
usage: python replay_guard.py pop.jsonl.gz labels.jsonl"""
import sys, re, json, collections
from common import load_pop, wilson
from eval_verify import load_labels, halves

# same regexes as the patch (patches/post_guards_20261205.patch)
G_ALT = re.compile(r"\balt(?:ernate|ernative)?\.?\s*-?\s*(?:line|spread|total|run\s*line|puck\s*line)|\balt\s*-?\s*line|\balternate\b|\bladder\b|\bbuy(?:ing)?\s+(?:a\s+)?(?:half\s*)?point\b|\bbought\s+(?:a\s+)?half\b|\bteaser\b|\btzr\b", re.I)

def guard_holds(frag):
    return bool(G_ALT.search(frag or ""))

if __name__ == "__main__":
    pop = {p["id"]: p for p in load_pop(sys.argv[1])}; L = load_labels(sys.argv[2])
    ids = [i for i in L if i in pop]; tr, va = halves(ids)
    for nm, S in (("TRAIN", tr), ("VALIDATION", va), ("ALL", set(ids))):
        c = collections.Counter(L[i]["label"] for i in ids if i in S and guard_holds(pop[i]["frag"]))
        n = sum(c.values()); w = sum(1 for i in ids if i in S and L[i]["label"] == "wrong")
        print(nm, "held", n, dict(c), "precision(wrong)=%s" % (round(c["wrong"] / n, 3) if n else None), "recall=%d/%d" % (c["wrong"], w), "wilson", wilson(c["wrong"], n))
    held = sum(1 for p in pop.values() if guard_holds(p["frag"]))
    print("full population held", held, "of", len(pop), "= %.2f%%" % (100 * held / len(pop)))
