"""Integrated Sprint 1-2 CX & retention verification suite for Handicapper Watchdog.

Verifies:
  1. All CX changes covered by PROTECTED_CHECKOUT_PATTERNS.
  2. send_daily.py routes Pro morning emails to /betting-board.html (not legacy /pending-picks.html).
  3. send_digest.py keeps Watchdog Pro upgrade block OFF by default (HWD_DIGEST_PRO_CTA!=1)
     and renders a truthful, zero-discount upgrade block when HWD_DIGEST_PRO_CTA=1.
  4. dashboard.js exposes the #alrt pregame pick alerts toggle wired to POST /api/alerts.
  5. review2.css keeps .sidepro visible on 13"/14" laptop heights (>580px).
  6. review2.js generalizes #researchCost beyond 10 hardcoded slugs and links to betting-board.html.
  7. betting-board.js shows Lifetime ($499) in sealedView & demo CTA, and supports multi-league demos.
  8. research_tools.js, directory.js, picks.js, and tools/luck_page.py include tracked Pro/Board CTAs.
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import verify_production_release as vpr  # noqa: E402
import send_digest  # noqa: E402
import send_daily  # noqa: E402


def check_release_coverage():
    # The two branches are integrated. Every CX path must now trigger release checks.
    paths = ['betting-board.js', 'dashboard.js', 'directory.js', 'picks.js', 'pro-board.html', 'research_tools.js', 'review2.css', 'review2.js', 'tests/test_cx_sprint12.py', 'tests/test_send_daily.py', 'tests/test_send_digest.py', 'tools/luck_page.py', 'tools/send_daily.py', 'tools/send_digest.py']
    for path in paths:
        assert vpr.path_matches_any(path), path
        assert ("- '" + path + "'") in (ROOT / ".github/workflows/checkout-regression.yml").read_text(), path


def check_files():
    dash = (ROOT / "dashboard.js").read_text(encoding="utf-8")
    assert 'id="alrt"' in dash, "dashboard.js missing #alrt pregame alert toggle"
    assert "/api/alerts" in dash, "dashboard.js missing POST /api/alerts wiring"
    assert "setPregameAlerts" in dash, "dashboard.js missing setPregameAlerts handler"

    r2css = (ROOT / "review2.css").read_text(encoding="utf-8")
    assert "@media (max-height:580px){.sidepro{display:none}}" in r2css
    assert "@media (max-height:760px){.sidepro{display:none}}" not in r2css

    r2js = (ROOT / "review2.js").read_text(encoding="utf-8")
    assert "var kind = known[slug] || 'seller';" in r2js
    assert 'style="display:none" data-offer="review_fee"' not in r2js
    assert "../betting-board.html" in r2js

    bb = (ROOT / "betting-board.js").read_text(encoding="utf-8")
    assert "$499 once" in bb, "betting-board.js sealedView/demo CTA missing Lifetime option"
    assert "demoList" in bb and "demoFor(" in bb, "betting-board.js missing multi-league demo support"

    rt = (ROOT / "research_tools.js").read_text(encoding="utf-8")
    for key in ("value", "exposure", "evidence", "drawdown", "fees", "prices", "history"):
        assert f"{key}:" in rt
    assert "research_tools_" in rt and "../betting-board.html" in rt

    dir_js = (ROOT / "directory.js").read_text(encoding="utf-8")
    assert "dirProBand" in dir_js and 'data-offer="directory_band"' in dir_js

    picks_js = (ROOT / "picks.js").read_text(encoding="utf-8")
    assert 'href="betting-board.html"' in picks_js and 'href="pricing.html"' in picks_js

    luck = (ROOT / "tools" / "luck_page.py").read_text(encoding="utf-8")
    assert 'class="btn pro" data-offer="luck_calc" data-pro-entry href="pricing.html"' in luck
    assert 'href="betting-board.html"' in luck

    pro_board = (ROOT / "pro-board.html").read_text(encoding="utf-8")
    assert 'href="betting-board.html"' in pro_board and 'href="dashboard.html"' in pro_board

    daily_src = (ROOT / "tools" / "send_daily.py").read_text(encoding="utf-8")
    assert "betting-board.html" in daily_src and "pending-picks.html" not in daily_src


def check_digest_flag():
    acct = {"follows": ["a"], "reviews": False, "unsub": "https://x/u"}
    by_id = {
        "a": {
            "id": "a", "name": "TestCapper", "src": "X",
            "w": 110, "l": 90, "picks": 200, "units": 12.5,
            "r7": {"picks": 8, "w": 6, "l": 2, "net": 3.5},
        }
    }
    wb = send_digest.board(list(by_id.values()))
    os.environ.pop("HWD_DIGEST_PRO_CTA", None)
    off_body = send_digest.body_for(acct, by_id, [], wb)
    assert "pricing.html" not in off_body and "betting-board.html" not in off_body
    os.environ["HWD_DIGEST_PRO_CTA"] = "1"
    try:
        on_body = send_digest.body_for(acct, by_id, [], wb)
        assert "pricing.html" in on_body and "betting-board.html" in on_body
        assert "$49.99/month" in on_body and "$499 once" in on_body
        assert "free trial" not in on_body.lower() and "discount" not in on_body.lower()
        assert on_body.endswith("https://x/u")
    finally:
        os.environ.pop("HWD_DIGEST_PRO_CTA", None)


if __name__ == "__main__":
    check_release_coverage()
    check_files()
    check_digest_flag()
    print("HWD CX Sprint 1-2 verification: ALL PASSED")
