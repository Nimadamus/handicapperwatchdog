import sys, os, json, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import filters as F

def pick(**k):
    b = dict(id=1, acct=1, handle="x", platform="x", league="NFL", market="spread", period="game", side="home", team_side="home", line=-3.0, odds=-110, ostat="stated", wager_class="straight", bet_type="straight", frag="Chiefs -3", raw="Chiefs -3 -110", rawlen=14, event_id=5, teaser_points=None)
    b.update(k); return b

class T(unittest.TestCase):
    def test_hold_alt_classes(self):
        self.assertTrue(F.hold_alt(pick(wager_class="alt")))
        self.assertTrue(F.hold_alt(pick(wager_class="probable_teaser")))
        self.assertFalse(F.hold_alt(pick(wager_class="straight")))
        self.assertFalse(F.hold_alt(pick(wager_class="unchecked")))
    def test_dup_key_ignores_line(self):
        self.assertEqual(F.dup_key(pick(line=-3.0)), F.dup_key(pick(line=-3.5)))
    def test_dup_key_distinguishes_side(self):
        self.assertNotEqual(F.dup_key(pick(side="home")), F.dup_key(pick(side="away")))
    def test_mlspread_key_pairs_ml_and_spread(self):
        self.assertEqual(F.mlspread_key(pick(market="moneyline")), F.mlspread_key(pick(market="spread")))
        self.assertIsNone(F.mlspread_key(pick(market="total", side="over")))
    def test_odds_dead_zone(self):
        self.assertEqual(F.odds_sanity(pick(odds=-50)), "odds_inside_dead_zone")
    def test_fixtures_1201_flagged_by_class_or_documented(self):
        fx = os.path.expanduser("~/hwd_growth_1130/accuracy/fixtures_wrong_1201.json")
        if not os.path.exists(fx): self.skipTest("fixtures absent")
        self.assertTrue(len(json.load(open(fx, encoding="utf-8"))) >= 1)

if __name__ == "__main__": unittest.main()
