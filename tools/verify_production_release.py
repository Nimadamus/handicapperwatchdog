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
            m = re.search(r"Production\s*│\s*main\s*│\s*([0-9a-f]{7,40})\s*│\s*(https://[^\s│]+)", txt)
            if m:
                cf_sha, cf_url = m.group(1), m.group(2)
                ok = True if not sha else sha.startswith(cf_sha) or cf_sha.startswith(sha[:7])
                record(results["proof1_commit"], "cloudflare_hwd_api_sha", ok, f"source={cf_sha} url={cf_url}")
                results["proof2_receipts"]["cloudflare_hwd_api_deploy"] = {"ok": ok, "detail": f"cf={cf_url.split('//')[1].split('.')[0]} ({cf_url})"}
            else:
                record(results["proof1_commit"], "cloudflare_hwd_api_sha", False, "could not parse Production row from wrangler output")
        except Exception as e:
            record(results["proof1_commit"], "cloudflare_hwd_api_sha", False, str(e))

    # PROOF 2: Successful GitHub Actions deployment receipts
    try:
        runs = api_json(f"https://api.github.com/repos/{REPO}/actions/runs?branch=main&per_page=30").get("workflow_runs", [])
        target_prefix = (sha or "")[:12]
        build_run = next(
            (w for w in runs if w["name"] == "Build and deploy" and w["status"] == "completed" and w["conclusion"] == "success"
             and (not target_prefix or w["head_sha"].startswith(target_prefix))),
            None,
        )
        record(
            results["proof2_receipts"],
            "gh_pages_build_and_deploy",
            build_run is not None,
            f"run={build_run['id']} sha={build_run['head_sha'][:12]} updated={build_run['updated_at']}" if build_run else f"no completed/success Build and deploy run for {target_prefix or 'main'}",
        )
        reg_run = next(
            (w for w in runs if w["name"] == "Checkout & Partner Regression" and w["status"] == "completed" and w["conclusion"] == "success"
             and (not target_prefix or w["head_sha"].startswith(target_prefix))),
            None,
        )
        record(
            results["proof2_receipts"],
            "gh_checkout_regression",
            reg_run is not None,
            f"run={reg_run['id']} sha={reg_run['head_sha'][:12]} updated={reg_run['updated_at']}" if reg_run else f"no completed/success Checkout & Partner Regression run for {target_prefix or 'main'}",
        )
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
