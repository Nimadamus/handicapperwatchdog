import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from pages_checkout_gate import decision


class TestGate(unittest.TestCase):
    def test_release_order(self):
        def run(sha, state="completed", result="success", event="push"):
            return dict(id=1, head_sha=sha, status=state, conclusion=result, head_branch="main", event=event)
        old = run("old")
        for rows, covered, expected in [
            ([run("current", "in_progress"), old], True, "wait"),
            ([run("current", result="failure"), old], True, "deny"),
            ([run("current", result="cancelled")], True, "deny"),
            ([run("current")], False, "allow"),
            ([run("current", event="pull_request")], False, "wait"),
            ([old], True, "allow"),
            ([old], False, "wait"),
            ([], False, "wait"),
        ]:
            with self.subTest(rows=rows, covered=covered):
                self.assertEqual(decision("current", rows, lambda *a, **k: (covered, "fixture"))[0], expected)


if __name__ == "__main__":
    unittest.main()
