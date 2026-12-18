from tools.hwd_retention import DAY, paid_cohorts
import unittest

class PaidCohort(unittest.TestCase):
    def test_exclusions(self):
        self.assertIsNone(paid_cohorts([], [], "monthly", 100*DAY)["paid_cycle_rate_by_day_38"])

    def test_first_payment_and_cycle(self):
        subs, invoices = [], []
        for sid,age,value,plan in [("a",56,4999,"monthly"), ("b",40,4999,"monthly"),
                                   ("c",2,4999,"monthly"), ("d",3,0,"monthly"),
                                   ("e",42,49900,"annual"), ("f",0,4999,"monthly")]:
            t=(100-age)*DAY
            subs.append(dict(id=sid,created=t,canceled_at=t+121,items=dict(data=[dict(price=dict(id=plan))])))
            invoices.append(dict(subscription=sid,created=t,amount_paid=value,billing_reason="subscription_create"))
        for sid,age in [("a",26),("a",25),("b",1)]:
            invoices.append(dict(parent=dict(subscription_details=dict(subscription=sid)),
                                 created=(100-age)*DAY,amount_paid=4999,billing_reason="subscription_cycle"))
        d=paid_cohorts(subs,invoices,"monthly",100*DAY)
        self.assertEqual(d["paid_monthly_starts_aged_1_to_30d"],1)
        self.assertEqual(d["recorded_early_cancellations"],1)
        self.assertEqual(d["paid_monthly_starts_aged_38_to_90d"],2)
        self.assertEqual(d["paid_cycle_rate_by_day_38"],0.5)
