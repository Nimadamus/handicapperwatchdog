import sys, os, re, collections, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from rule_search import load_rows, split
CANDS = {
 "parlay_named": r"\b(?:\d+|two|three|four|five|six|seven|eight|nine|ten)[\s-]*(?:man|leg|team|pick|way)\b|\bparlay\b|\bparlays\b|\bround\s*robin\b|\bsgp\b|\bslip\b|\bharvest\b|\bfeast\b|\bsacred\b|\bteaser\b|\bticket\b",
 "parlay_leg_word": r"\bleg\b|\blegs\b|\bleg\s*\d",
 "question": r"\?",
 "advice": r"\b(?:i'?d|would|should|could)\s+(?:take|play|bet|lean)\b|\bleans?\b|\bmodel\b|\bcheaper\s+option\b|\bcalling\s+out\b",
 "recap": r"\bgroup\s+record\b|\brecap\b|\bresults?\b|\bgraded\b|\bto\s+win\s+\d+\.\d+\w?\s*\+",
 "ml_no_odds_no_line": None,
}
def txt(p): 
    c, _ = context(p, 200); return (c or "").replace("’", "'")
if __name__ == "__main__":
    rows, M = load_rows(sys.argv[1], sys.argv[2]); tr, va = split(rows, 1205)
    for name, rx in CANDS.items():
        if not rx: continue
        r = re.compile(rx, re.I)
        for nm, part in (("train", tr), ("val", va)):
            m = [x for x in part if r.search(txt(x[3]))]
            print("%-16s %-5s n=%3d wrong=%2d correct=%3d amb=%2d" % (name, nm, len(m), sum(x[2] == "wrong" for x in m), sum(x[2] == "correct" for x in m), sum(x[2] == "ambiguous" for x in m)))
