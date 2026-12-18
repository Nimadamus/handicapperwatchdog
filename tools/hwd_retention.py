"""Paid monthly cohorts. Only aggregate counts leave this module."""
DAY = 86400


def subscription_id(inv):
    sub = inv.get("subscription") or ((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription")
    return sub.get("id") if isinstance(sub, dict) else sub


def paid_cohorts(subs, invoices, monthly, now):
    by_id = {s["id"]: s for s in subs if s["items"]["data"][0]["price"]["id"] == monthly}
    starts, cycles = {}, {}
    for inv in invoices:
        sid = subscription_id(inv)
        if sid not in by_id or (inv.get("amount_paid") or 0) <= 0:
            continue
        if inv.get("billing_reason") == "subscription_create":
            starts[sid] = (inv.get("status_transitions") or {}).get("paid_at") or inv["created"]
        elif inv.get("billing_reason") == "subscription_cycle":
            cycles[sid] = min(cycles.get(sid, now), (inv.get("status_transitions") or {}).get("paid_at") or inv["created"])
    recent = [sid for sid,t in starts.items() if now-30*DAY <= t <= now-DAY]
    mature = [sid for sid,t in starts.items() if now-90*DAY <= t <= now-38*DAY]
    def early(sid):
        sub = by_id[sid]
        return bool(sub.get("canceled_at") and 0 <= sub["canceled_at"]-sub["created"] < DAY)
    paid_again = sum(0 < cycles[sid]-starts[sid] <= 38*DAY for sid in mature if sid in cycles)
    return dict(paid_monthly_starts_aged_1_to_30d=len(recent),
                recorded_early_cancellations=sum(early(sid) for sid in recent),
                paid_monthly_starts_aged_38_to_90d=len(mature),
                paid_cycle_by_day_38=paid_again,
                paid_cycle_rate_by_day_38=round(paid_again/len(mature),4) if mature else None)
