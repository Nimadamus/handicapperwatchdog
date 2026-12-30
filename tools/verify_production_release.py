"""Three-proof production deployment verifier and CI release-record guard for Handicapper Watchdog.

Enforces the mandatory three-proof release standard permanently in CI and post-deploy verification:
  1. Production commit hash verified on origin/main (and Cloudflare Pages `hwd-api` when checked locally)
  2. Successful deployment receipts (GitHub Actions `Build and deploy` + `Checkout & Partner Regression`)
  3. Live production HTTP verification against https://handicapperwatchdog.com and https://api.handicapperwatchdog.com

Modes:
  python tools/verify_production_release.py --check-ledger
      Offline CI gate: fails if docs/CONVERSION_RELEASE_RECORD.md marks any row Deployed or
      Production Verified without a valid Git commit SHA, a deployment receipt ID, and a live
      verification date (YYYY-MM-DD).

  python tools/verify_production_release.py --live [--sha <commit>] [--wrangler-check] [--out receipt.json]
      Live 3-proof verifier: checks GitHub commit ancestry, GitHub Actions receipts, optional
      Cloudflare Pages `hwd-api` production SHA, and live production URLs. Exits non-zero if
      any proof fails.
"""
import argparse
import datetime
import fnmatch
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
LEDGER = ROOT / "docs" / "CONVERSION_RELEASE_RECORD.md"
REPO = "Nimadamus/handicapperwatchdog"
SITE = "https://handicapperwatchdog.com"
API = "https://api.handicapperwatchdog.com"
UA = {"User-Agent": "HWD-Release-Verifier/1.0"}

SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
RECEIPT_RE = re.compile(r"(?:run=\d+|cf=[0-9a-f]{8}|pages\.dev|N/A \(static only\))", re.IGNORECASE)
DATE_RE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")

# Mirrors .github/workflows/checkout-regression.yml paths plus build-time checkout helpers.
# Any commit (including automated or [skip ci] commits) touching one of these paths MUST have
# a passing Checkout & Partner Regression run at or after that commit.
PROTECTED_CHECKOUT_PATTERNS = (
    "dashboard.js",
    "directory.js",
    "picks.js",
    "pro-board.html",
    "research_tools.js",
    "review2.css",
    "review2.js",
    "tests/test_cx_sprint12.py",
    "tests/test_send_daily.py",
    "tests/test_send_digest.py",
    "tools/luck_page.py",
    "tools/send_daily.py",
    "tools/send_digest.py",
    "backend/**",
    "api-pages/**",
    "build.py",
    "pricing.js",
    "betting-board.js",
    "account.js",
    "account.html",
    "track.js",
    "pro.js",
    "capper.js",
    "capper.html",
    "cappers.html",
    "explore.js",
    "index.html",
    "partners/**",
    "reviewv2.py",
    "tools/review_live.py",
    "tools/hwd_metrics.py",
    "tools/offer_availability.py",
    "tools/board_preview.py",
    "tools/retention.py",
    "tests/checkout_regression.py",
    "tests/release_checkout.py",
    "tests/test_verify_production_release.py",
    "tools/verify_production_release.py",
    "docs/CONVERSION_RELEASE_RECORD.md",
    ".github/workflows/public-pro-journey.yml",
    ".github/workflows/refresh.yml",
    "tools/pages_checkout_gate.py",
    "tests/test_pages_checkout_gate.py",
    "tests/public_checkout_smoke.py",
    "tests/test_checkout_evidence.py",
    "tools/hwd_checkout_evidence.py",
    "tests/checkout_edges.py",
    ".github/workflows/checkout-regression.yml",
    ".github/workflows/checkout-live-verification.yml",
)


def path_matches_any(rel_path, patterns=PROTECTED_CHECKOUT_PATTERNS):
    norm = rel_path.replace("\\", "/").removeprefix("./")
    for pat in patterns:
        if pat.endswith("/**"):
            prefix = pat[:-3]
            if norm == prefix or norm.startswith(prefix + "/"):
                return True
        elif fnmatch.fnmatch(norm, pat):
            return True
    return False


def changed_files_between(base_sha, head_sha, repo_dir=ROOT, api_get=None):
    """Return (ok, changed_files, detail) between ancestor base_sha and head_sha.

    Uses local git diff first (untruncated). Falls back to GitHub compare API and fails
    closed if the API response hits its 300-file truncation cap.
    """
    if base_sha == head_sha:
        return True, [], "identical"
    if repo_dir and (pathlib.Path(repo_dir) / ".git").exists():
        anc = subprocess.run(
            ["git", "-C", str(repo_dir), "merge-base", "--is-ancestor", base_sha, head_sha],
            capture_output=True, text=True, timeout=20,
        )
        if anc.returncode == 0:
            diff = subprocess.run(
                ["git", "-C", str(repo_dir), "diff", "--name-only", f"{base_sha}..{head_sha}"],
                capture_output=True, text=True, timeout=30,
            )
            if diff.returncode == 0:
                files = [ln.strip() for ln in diff.stdout.splitlines() if ln.strip()]
                return True, files, f"git diff ({len(files)} file(s))"
    if api_get is None:
        return False, [], f"unable to inspect diff {base_sha[:12]}..{head_sha[:12]} without local git or API"
    cmp_data = api_get(f"https://api.github.com/repos/{REPO}/compare/{base_sha}...{head_sha}")
    status = cmp_data.get("status", "")
    if status not in ("identical", "ahead"):
        return False, [], f"{base_sha[:12]} is not an ancestor of {head_sha[:12]} (status={status})"
    raw_files = cmp_data.get("files") or []
    if len(raw_files) >= 300:
        return False, [], f"GitHub compare hit 300-file truncation limit for {base_sha[:12]}..{head_sha[:12]}; local git history required"
    files = [f["filename"] for f in raw_files if f.get("filename")]
    return True, files, f"github compare ({len(files)} file(s))"


def evaluate_regression_coverage(target_sha, reg_runs, repo_dir=ROOT, api_get=None):
    """Fail-closed check proving target_sha is covered by a passing Checkout & Partner Regression run.

    If target_sha (or any commit after the last passing regression run) modifies ANY protected
    checkout/partner path â€” even via an automated or [skip ci] commit â€” this returns (False, ...).
    """
    candidates = [
        w for w in reg_runs
        if w.get("status") == "completed" and w.get("conclusion") == "success" and w.get("head_sha")
    ]
    if not candidates:
        return False, "no completed/success Checkout & Partner Regression run found on main"
    if not target_sha:
        w = candidates[0]
        return True, f"run={w['id']} sha={w['head_sha'][:12]} updated={w.get('updated_at', '')}"

    last_err = None
    for w in candidates:
        reg_sha = w["head_sha"]
        if reg_sha == target_sha or reg_sha.startswith(target_sha) or target_sha.startswith(reg_sha):
            return True, f"run={w['id']} sha={reg_sha[:12]} updated={w.get('updated_at', '')} (exact match)"
        ok, files, detail = changed_files_between(reg_sha, target_sha, repo_dir=repo_dir, api_get=api_get)
        if not ok:
            last_err = f"run={w['id']} sha={reg_sha[:12]}: {detail}"
            continue
        touched = sorted({f for f in files if path_matches_any(f)})
        if not touched:
            return (
                True,
                f"run={w['id']} sha={reg_sha[:12]} covers {target_sha[:12]} (0 protected checkout files changed; {detail})",
            )
        sample = ", ".join(touched[:5]) + (f" (+{len(touched) - 5} more)" if len(touched) > 5 else "")
        return (
            False,
            f"protected checkout files changed since last passing Checkout & Partner Regression "
            f"(run={w['id']} sha={reg_sha[:12]}): {sample}",
        )
    return False, last_err or f"no passing Checkout & Partner Regression ancestor found for {target_sha[:12]}"


def check_ledger():
    if not LEDGER.is_file():
        print(f"[FAIL] Release record missing: {LEDGER}")
        return False
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    in_table = False
    headers = []
    errors = []
    checked = 0
    for lineno, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("|") and "ID" in s and "Deployed" in s:
            headers = [c.strip().lower() for c in s.strip("|").split("|")]
            in_table = True
            continue
        if in_table:
            if not s.startswith("|"):
                in_table = False
                continue
            if set(s.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
                continue
            cols = [c.strip() for c in re.split(r"(?<!\\)\|", s.strip("|"))]
            if len(cols) != len(headers):
                errors.append(f"L{lineno}: column count mismatch ({len(cols)} != {len(headers)})")
                continue
            row = dict(zip(headers, cols))
            rid = row.get("id", f"L{lineno}")
            deployed = row.get("deployed", "").lower()
            verified = row.get("production verified", "").lower()
            merged = row.get("merged to `main`", "")
            combined_proof = " ".join([
                row.get("branch / base", ""),
                merged,
                row.get("deployed", ""),
                row.get("production verified", ""),
                row.get("deploy receipt", ""),
            ])
            checked += 1
            claims_live = deployed.startswith("yes") or verified.startswith("yes")
            if claims_live:
                if not SHA_RE.search(combined_proof):
                    errors.append(f"{rid} (L{lineno}): marked Deployed/Verified without a production commit SHA")
                if not RECEIPT_RE.search(combined_proof):
                    errors.append(f"{rid} (L{lineno}): marked Deployed/Verified without a deployment receipt (run=<id> / cf=<id>)")
                if verified.startswith("yes") and not DATE_RE.search(combined_proof):
                    errors.append(f"{rid} (L{lineno}): marked Production Verified without a YYYY-MM-DD live verification date")
    if checked == 0:
        print("[FAIL] No release ledger rows parsed from docs/CONVERSION_RELEASE_RECORD.md")
        return False
    if errors:
        for e in errors:
            print(f"[FAIL] {e}")
        return False
    print(f"[PASS] Release ledger 3-proof policy verified ({checked} rows checked)")
    return True


def http_get(url, timeout=20):
    hdrs = dict(UA)
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok and "api.github.com" in url:
        hdrs["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "ignore")


def api_json(url):
    _, body = http_get(url, timeout=20)
    return json.loads(body)


def verify_live(sha=None, wrangler_check=False, out_path=None):
    results = {
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "repo": REPO,
        "target_sha": sha,
        "proof1_commit": {},
        "proof2_receipts": {},
        "proof3_live": {},
        "ok": False,
    }
    failures = []

    def record(bucket, key, ok, detail):
        bucket[key] = {"ok": bool(ok), "detail": detail}
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] {key}: {detail}", flush=True)
        if not ok:
            failures.append(f"{key}: {detail}")

    # PROOF 1: Production commit hash on origin/main (+ optional Cloudflare hwd-api SHA)
    try:
        main_commit = api_json(f"https://api.github.com/repos/{REPO}/commits/main")
        main_sha = main_commit["sha"]
        record(results["proof1_commit"], "github_main_head", True, main_sha)
        if sha:
            cmp_data = api_json(f"https://api.github.com/repos/{REPO}/compare/{sha}...main")
            st = cmp_data.get("status", "")
            ok = st in ("identical", "ahead")
            record(results["proof1_commit"], "sha_in_origin_main", ok, f"{sha[:12]} vs main ({main_sha[:12]}): status={st}")
    except Exception as e:
        record(results["proof1_commit"], "github_main_head", False, str(e))

    if wrangler_check:
        try:
            r = subprocess.run(
                ["npx", "wrangler@3", "pages", "deployment", "list", "--project-name", "hwd-api"],
                cwd=str(ROOT / "api-pages"),
                capture_output=True,
                text=True,
                timeout=30,
                shell=True,
            )
            txt = r.stdout + "\n" + r.stderr
            m = re.search(r"Production\s*â”‚\s*main\s*â”‚\s*([0-9a-f]{7,40})\s*â”‚\s*(https://[^\sâ”‚]+)", txt)
            if m:
                cf_sha, cf_url = m.group(1), m.group(2)
                ok = True if not sha else sha.startswith(cf_sha) or cf_sha.startswith(sha[:7])
                record(results["proof1_commit"], "cloudflare_hwd_api_sha", ok, f"source={cf_sha} url={cf_url}")
                results["proof2_receipts"]["cloudflare_hwd_api_deploy"] = {"ok": ok, "detail": f"cf={cf_url.split('//')[1].split('.')[0]} ({cf_url})"}
            else:
                record(results["proof1_commit"], "cloudflare_hwd_api_sha", False, "could not parse Production row from wrangler output")
        except Exception as e:
            record(results["proof1_commit"], "cloudflare_hwd_api_sha", False, str(e))

    # PROOF 2: Successful GitHub Actions deployment receipts (workflow-specific queries so
    # frequent 30-min scheduled builds never evict Checkout & Partner Regression receipts).
    try:
        build_runs = api_json(
            f"https://api.github.com/repos/{REPO}/actions/workflows/refresh.yml/runs?branch=main&per_page=20"
        ).get("workflow_runs", [])
        target_prefix = (sha or "")[:12]
        build_run = next(
            (w for w in build_runs if w["status"] == "completed" and w["conclusion"] == "success"
             and (not target_prefix or w["head_sha"].startswith(target_prefix))),
            None,
        )
        record(
            results["proof2_receipts"],
            "gh_pages_build_and_deploy",
            build_run is not None,
            f"run={build_run['id']} sha={build_run['head_sha'][:12]} updated={build_run['updated_at']}" if build_run else f"no completed/success Build and deploy run for {target_prefix or 'main'}",
        )
        reg_runs = api_json(
            f"https://api.github.com/repos/{REPO}/actions/workflows/checkout-regression.yml/runs?branch=main&per_page=20"
        ).get("workflow_runs", [])
        reg_ok, reg_detail = evaluate_regression_coverage(sha, reg_runs, repo_dir=ROOT, api_get=api_json)
        record(results["proof2_receipts"], "gh_checkout_regression", reg_ok, reg_detail)
    except Exception as e:
        record(results["proof2_receipts"], "gh_actions_query", False, str(e))

    # PROOF 3: Live production URL verification
    checks = [
        ("live_pricing_html", f"{SITE}/pricing.html", [
            ("Save $100.88" in "{body}", "lifetime copy present"),
            ("id=\"buyerDialog\"" not in "{body}", "pre-Stripe #buyerDialog removed"),
            ("account.html?next=pricing" in "{body}", "Sign in link present in plan footer"),
        ]),
    ]
    # Run explicit HTTP probes cleanly
    try:
        st, pricing_html = http_get(f"{SITE}/pricing.html")
        has_lt = "Save $100.88" in pricing_html
        no_dlg = 'id="buyerDialog"' not in pricing_html
        has_signin = "account.html?next=pricing" in pricing_html
        record(results["proof3_live"], "live_pricing_html",
               st == 200 and has_lt and no_dlg and has_signin,
               f"HTTP {st}, lifetime_copy={has_lt}, no_buyerDialog={no_dlg}, signin_link={has_signin}")
    except Exception as e:
        record(results["proof3_live"], "live_pricing_html", False, str(e))

    try:
        st, pricing_js = http_get(f"{SITE}/pricing.js")
        record(results["proof3_live"], "live_pricing_js",
               st == 200 and "buyerDialog" not in pricing_js and "checkout_error" in pricing_js,
               f"HTTP {st}, no_buyerDialog={'buyerDialog' not in pricing_js}, checkout_error_tracked={'checkout_error' in pricing_js}")
    except Exception as e:
        record(results["proof3_live"], "live_pricing_js", False, str(e))

    try:
        st, account_js = http_get(f"{SITE}/account.js")
        has_react = "Reactivate Watchdog Pro" in account_js
        has_next = "hwd_next" in account_js and "pricing: 'pricing.html'" in account_js
        record(results["proof3_live"], "live_account_js",
               st == 200 and has_react and has_next,
               f"HTTP {st}, reactivate_cta={has_react}, hwd_next_pricing={has_next}")
    except Exception as e:
        record(results["proof3_live"], "live_account_js", False, str(e))

    try:
        st, track_js = http_get(f"{SITE}/track.js")
        record(results["proof3_live"], "live_track_js",
               st == 200 and "nav|header_pro" in track_js and "footer|pro" in track_js,
               f"HTTP {st}, nav_header_pro={'nav|header_pro' in track_js}, footer_pro={'footer|pro' in track_js}")
    except Exception as e:
        record(results["proof3_live"], "live_track_js", False, str(e))

    try:
        st, partners_html = http_get(f"{SITE}/partners/")
        has_track = "../track.js" in partners_html
        has_ga4 = "G-SC607ZYK1F" in partners_html
        record(results["proof3_live"], "live_partners_page",
               st == 200 and has_track and has_ga4,
               f"HTTP {st}, track_js={has_track}, ga4={has_ga4}")
    except Exception as e:
        record(results["proof3_live"], "live_partners_page", False, str(e))

    try:
        st, health = http_get(f"{API}/api/health")
        hd = json.loads(health)
        record(results["proof3_live"], "live_api_health",
               st == 200 and hd.get("ok") is True and hd.get("billing") == "live",
               f"HTTP {st} body={health.strip()}")
    except Exception as e:
        record(results["proof3_live"], "live_api_health", False, str(e))

    # Cross-service Watchdog -> HWD API -> Betting Board pipeline check
    try:
        st, board_html = http_get(f"{SITE}/betting-board.html")
        has_js = "betting-board.js" in board_html
        record(results["proof3_live"], "live_betting_board_page",
               st == 200 and has_js,
               f"HTTP {st}, betting_board_js={has_js}")
    except Exception as e:
        record(results["proof3_live"], "live_betting_board_page", False, str(e))

    try:
        st, bp_body = http_get(f"{API}/api/public/board-preview")
        bp = json.loads(bp_body)
        totals = bp.get("totals") or {}
        has_fields = bool(bp.get("baked_at")) and isinstance(totals.get("picks"), int) and isinstance(totals.get("games"), int)
        record(results["proof3_live"], "live_api_board_preview",
               st == 200 and has_fields,
               f"HTTP {st}, picks={totals.get('picks')}, games={totals.get('games')}, baked_at={bp.get('baked_at')}")
    except Exception as e:
        record(results["proof3_live"], "live_api_board_preview", False, str(e))

    results["ok"] = len(failures) == 0
    if out_path:
        pathlib.Path(out_path).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results["ok"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-ledger", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--sha", default=None)
    ap.add_argument("--wrangler-check", action="store_true")
    ap.add_argument("--attempts", type=int, default=1)
    ap.add_argument("--delay", type=int, default=15)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    ok = True
    if args.check_ledger:
        ok = check_ledger() and ok
    if args.live:
        live_ok = False
        for attempt in range(1, max(1, args.attempts) + 1):
            if attempt > 1:
                print(f"\n--- Retry {attempt}/{args.attempts} after {args.delay}s ---", flush=True)
                time.sleep(args.delay)
            if verify_live(sha=args.sha, wrangler_check=args.wrangler_check, out_path=args.out):
                live_ok = True
                break
        ok = live_ok and ok
    if not args.check_ledger and not args.live:
        ap.error("Specify --check-ledger and/or --live")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
