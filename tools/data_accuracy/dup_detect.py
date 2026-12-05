"""Near-duplicate detection over the full public population (READ ONLY). Text similarity, not just structural keys.
 (a) same_account_line_move : one account, same event/market/side/period/player, >1 counted pick (line or odds differ)
 (b) same_account_same_bet  : same as (a) but identical line (true double count)
 (c) cross_account_repost   : different accounts, same event/market/side/period, posts with high text similarity (difflib)
 (d) cross_account_same_text: different accounts, identical normalized post text (first 250 chars), regardless of event
Usage: python dup_detect.py pop.jsonl.gz out_dir"""
import sys, re, csv, os, collections, difflib
from common import load_pop

def norm_text(s):
    s = (s or "").lower()
    s = re.sub(r"https?://\S+|@\w+|#\w+", " ", s)
    s = re.sub(r"[^a-z0-9+\-. ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def bet_key(p):
    return (p["event_id"], p["market"], p["side"], p["team_side"], p["period"], p["player_name"])

def run(pop, out):
    os.makedirs(out, exist_ok=True)
    P = [p for p in pop if p["event_id"]]
    G = collections.defaultdict(list)
    for p in P:
        G[bet_key(p)].append(p)
    rows_a, rows_b, rows_c = [], [], []
    for k, g in G.items():
        if len(g) < 2:
            continue
        by_acct = collections.defaultdict(list)
        for p in g:
            by_acct[p["acct"]].append(p)
        for a, gp in by_acct.items():
            if len(gp) > 1:
                lines = {p["line"] for p in gp}
                for p in gp:
                    (rows_a if len(lines) > 1 else rows_b).append((k, p))
        if len(by_acct) > 1:
            accts = list(by_acct)
            seen = set()
            for i in range(len(accts)):
                for j in range(i + 1, len(accts)):
                    for p in by_acct[accts[i]]:
                        for q in by_acct[accts[j]]:
                            tp, tq = norm_text(p["raw"])[:600], norm_text(q["raw"])[:600]
                            if not tp or not tq:
                                continue
                            r = difflib.SequenceMatcher(None, tp, tq).quick_ratio()
                            if r >= 0.9:
                                r = difflib.SequenceMatcher(None, tp, tq).ratio()
                            if r >= 0.9 and (p["id"], q["id"]) not in seen:
                                seen.add((p["id"], q["id"])); rows_c.append((round(r, 3), p, q))
    # (d) same normalized text, different accounts
    T = collections.defaultdict(list)
    for p in pop:
        t = norm_text(p["raw"])[:250]
        if len(t) >= 60:
            T[t].append(p)
    rows_d = []
    for t, g in T.items():
        if len({p["acct"] for p in g}) > 1:
            rows_d.append(g)
    def w(name, header, rows):
        with open(os.path.join(out, name), "w", newline="", encoding="utf-8") as f:
            c = csv.writer(f); c.writerow(header); c.writerows(rows)
    def pr(p):
        return [p["id"], p["handle"], p["platform"], p["league"], p["market"], p["selection"], p["line"], p["odds"], p["status"], p["posted_at"], p["post_url"]]
    H = ["id", "handle", "platform", "league", "market", "selection", "line", "odds", "status", "posted_at", "post_url"]
    w("dup_same_acct_line_move.csv", ["group_event"] + H, [[k[0]] + pr(p) for k, p in rows_a])
    w("dup_same_acct_same_line.csv", ["group_event"] + H, [[k[0]] + pr(p) for k, p in rows_b])
    w("dup_cross_acct_repost.csv", ["similarity"] + ["a_" + h for h in H] + ["b_" + h for h in H], [[r] + pr(p) + pr(q) for r, p, q in rows_c])
    w("dup_cross_acct_same_text.csv", ["text_prefix"] + H, [[norm_text(g[0]["raw"])[:80]] + pr(p) for g in rows_d for p in g])
    summ = {
        "same_acct_line_move_picks": len(rows_a), "same_acct_line_move_groups": len({(p["acct"], k) for k, p in rows_a}),
        "same_acct_same_line_picks": len(rows_b), "same_acct_same_line_groups": len({(p["acct"], k) for k, p in rows_b}),
        "cross_acct_repost_pairs": len(rows_c), "cross_acct_repost_picks": len({p["id"] for _, p, q in rows_c} | {q["id"] for _, p, q in rows_c}),
        "cross_acct_same_text_groups": len(rows_d), "cross_acct_same_text_picks": sum(len(g) for g in rows_d),
    }
    return summ

if __name__ == "__main__":
    import json
    s = run(load_pop(sys.argv[1]), sys.argv[2]); print(json.dumps(s, indent=1))
