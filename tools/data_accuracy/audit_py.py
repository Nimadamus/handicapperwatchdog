"""Sitewide audit, implementation B (Python on the population extract). READ ONLY.
usage: python audit_py.py <pop.jsonl.gz> <out_dir>  -> audit_py.json (counts) + candidates_<class>.csv (pick ids + reason)"""
import sys, os, json, csv, collections, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import filters as F

def main(pop_path, outdir, now=None):
    os.makedirs(outdir, exist_ok=True)
    P = [p for p in load_pop(pop_path) if p["platform"] != "covers_koc"]
    now = now or dt.datetime.now(dt.timezone.utc)
    C = {}; cand = collections.defaultdict(list)
    def put(cls, p, why=""):
        cand[cls].append((p["id"], p["acct"], p["handle"], p["league"], p["market"], p["selection"], p["line"], p["odds"], p["status"], why))
    C["population_public_counted"] = len(P)
    C["settled"] = sum(p["status"] != "pending" for p in P)
    C["pending"] = sum(p["status"] == "pending" for p in P)
    # duplicates
    g = collections.defaultdict(list)
    for p in P: g[F.dup_key(p) + (p["line"],)].append(p)
    ex = [v for v in g.values() if len(v) > 1 and v[0].get("event_id")]
    C["dup_exact_groups"] = len(ex); C["dup_exact_extra_picks"] = sum(len(v) - 1 for v in ex)
    for v in ex:
        for p in sorted(v, key=lambda x: x["id"])[1:]: put("dup_exact", p, "same acct/event/market/period/side/line as pick %d" % min(x["id"] for x in v))
    g2 = collections.defaultdict(list)
    for p in P: g2[F.dup_key(p)].append(p)
    lm = [v for v in g2.values() if len(v) > 1 and v[0].get("event_id") and len({x["line"] for x in v}) > 1]
    C["dup_line_move_groups"] = len(lm); C["dup_line_move_extra_picks"] = sum(len(v) - 1 for v in lm)
    for v in lm:
        for p in sorted(v, key=lambda x: x["id"])[1:]: put("dup_line_move", p, "same side, different line (line change = one pick)")
    g3 = collections.defaultdict(list)
    for p in P:
        k = F.mlspread_key(p)
        if k and k[1]: g3[k].append(p)
    ms = [v for v in g3.values() if {x["market"] for x in v} >= {"moneyline", "spread"}]
    C["ml_plus_spread_same_team_groups"] = len(ms); C["ml_plus_spread_extra_picks"] = len(ms)
    for v in ms:
        for p in v:
            if p["market"] == "moneyline": put("ml_spread_same_team", p, "spread on same team same event also counted")
    gs = collections.defaultdict(set)
    for p in P:
        if p["sha"]: gs[p["sha"]].add(p["acct"])
    xs = {s for s, a in gs.items() if len(a) > 1}
    C["cross_account_same_text_shas"] = len(xs); C["cross_account_same_text_picks"] = sum(1 for p in P if p["sha"] in xs)
    for p in P:
        if p["sha"] in xs: put("cross_account_repost", p, "identical post text in %d accounts" % len(gs[p["sha"]]))
    ge = collections.defaultdict(set)
    for p in P:
        if p["event_id"] and p["market"] in ("spread", "moneyline", "total") and p["period"] == "game":
            ge[(p["event_id"], p["market"], p["side"], p["line"], p["posted_at"][:13])].add(p["acct"])
    # structural
    for p in P:
        lgue, m, o = p["league"], p["market"], p["odds"]
        if lgue == "NHL":
            if m == "spread" and p["line"] is not None and abs(p["line"]) not in (1.5, 0.5): put("nhl_issue", p, "puckline_nonstandard:%s" % p["line"])
            elif m == "total" and p["line"] is not None and not (4.0 <= p["line"] <= 8.5) and p["period"] == "game": put("nhl_issue", p, "total_out_of_range:%s" % p["line"])
            elif m == "moneyline" and p["ostat"] == "stated" and o is not None and (o > 1200 or o < -1000): put("nhl_issue", p, "ml_odds_extreme:%s" % o)
            elif m == "team_total" and p["line"] is not None and not (1.5 <= p["line"] <= 5.5): put("nhl_issue", p, "team_total_out_of_range:%s" % p["line"])
        for cls, fn in F.ALL.items():
            why = fn(p)
            if why: put("filter_" + cls, p, why)
        if p["wager_class"] in F.ALT_CLASSES: put("alt_teaser_flagged_in_db", p, p["wager_class"])
        if p["teaser_points"]: put("teaser_points_set", p, str(p["teaser_points"]))
        if (p["market"] or "").startswith("player_"): put("prop_counted", p, p["market"])
        # team mention
        if m in ("moneyline", "spread") and p["home"] and p["side"] in ("home", "away"):
            t, a = (p["home"], p["home_abbr"]) if p["side"] == "home" else (p["away"], p["away_abbr"])
            ctx, _ = context(p, 300)
            if not mention(ctx, t, a):
                put("selection_team_not_in_text", p, "recorded %s; opp in text=%s" % (t, mention(ctx, *((p["away"], p["away_abbr"]) if p["side"] == "home" else (p["home"], p["home_abbr"])))))
        # timing / stale
        pa, st = pts(p["posted_at"]), pts(p["start"])
        if pa and st:
            h = (st - pa).total_seconds() / 3600
            if h < 0: put("posted_after_start", p, "%.1fh after start" % -h)
            if h > 96: put("start_gt_96h_after_post", p, "%.0fh" % h)
        if p["status"] == "pending" and st and (now - st).total_seconds() > 48 * 3600: put("stale_pending", p, "start %s" % p["start"])
        if p["status"] in ("won", "lost", "push") and str(p["estatus"]).lower() not in FINAL: put("settled_event_not_final", p, str(p["estatus"]))
        if p["status"] == "pending" and str(p["estatus"]).lower() in FINAL: put("pending_but_event_final", p, str(p["estatus"]))
        if not p["event_id"]: put("no_event", p, "")
        if p["status"] != "pending":
            g_, how = regrade(p)
            if g_ is not None and g_ != p["status"]: put("grade_mismatch", p, "%s vs stored %s (%s)" % (g_, p["status"], how))
            if p["ostat"] == "stated" and o is not None:
                exp = round(win_units(o), 4) if p["status"] == "won" else -1.0 if p["status"] == "lost" else 0.0
                if p["units"] is None or abs(exp - p["units"]) > 0.011: put("units_mismatch", p, "expected %s stored %s" % (exp, p["units"]))
            if p["status"] in ("won", "lost") and p["units"] is None: put("settled_units_null", p, "odds_status=%s" % p["ostat"])
    # odds vs result
    bucket = collections.defaultdict(lambda: [0, 0])
    for p in P:
        if p["status"] in ("won", "lost") and p["ostat"] == "stated" and p["odds"] is not None and p["market"] == "moneyline":
            o = p["odds"]; b = "<=-300" if o <= -300 else "-299..-150" if o <= -150 else "-149..-100" if o <= -100 else "+100..+199" if o < 200 else "+200..+399" if o < 400 else "+400..+749" if o < 750 else "+750+"
            bucket[b][0] += p["status"] == "won"; bucket[b][1] += 1
    C["ml_win_rate_by_odds"] = {b: {"w": w, "n": n, "win_pct": round(100 * w / n, 1), "ci95": wilson(w, n)} for b, (w, n) in sorted(bucket.items())}
    # ROI math: per account units/(W+L)
    acc = collections.defaultdict(lambda: [0, 0, 0.0, 0])
    for p in P:
        a = acc[p["acct"]]
        if p["status"] == "won": a[0] += 1
        elif p["status"] == "lost": a[1] += 1
        if p["units"] is not None: a[2] += p["units"]
    C["accounts"] = len(acc)
    C["roi_formula"] = "units/(W+L)*100, pushes excluded (build.roi_from); accounts with W+L>=50: %d" % sum(1 for a in acc.values() if a[0] + a[1] >= 50)
    # aggregate account-level aggregator signal: share of an account's picks with tail words
    sh = collections.defaultdict(lambda: [0, 0])
    for p in P:
        sh[p["acct"]][1] += 1
        if F.TAIL_RE.search(context(p, 400)[0].replace("’", "'")): sh[p["acct"]][0] += 1
    agg_accts = [a for a, (k, n) in sh.items() if n >= 5 and k / n >= 0.5]
    C["accounts_majority_tail_phrases"] = len(agg_accts)
    ha = {p["acct"]: p["handle"] for p in P}
    for p in P:
        if p["acct"] in agg_accts: put("aggregator_account_majority_tail", p, "account %s %d/%d posts with tail/repost words" % (ha[p["acct"]], *sh[p["acct"]]))
    for cls, rows in cand.items():
        C["class_" + cls] = len(rows)
        with open(os.path.join(outdir, "candidates_%s.csv" % cls), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["pick_id", "account_id", "handle", "league", "market", "selection", "line", "odds", "status", "reason"]); w.writerows(rows)
    C["by_league"] = dict(collections.Counter(p["league"] for p in P).most_common(12))
    json.dump(C, open(os.path.join(outdir, "audit_py.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return C

if __name__ == "__main__":
    C = main(sys.argv[1], sys.argv[2])
    for k, v in C.items():
        if k not in ("ml_win_rate_by_odds", "by_league"): print(k, v)
    for k, v in C["ml_win_rate_by_odds"].items(): print("ML", k, v)
