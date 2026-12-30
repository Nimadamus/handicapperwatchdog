"""Require checkout coverage before Pages, even on a scheduled retry."""
import os
import time
from verify_production_release import REPO, api_json, evaluate_regression_coverage


def decision(sha, runs, coverage=evaluate_regression_coverage):
    # GitHub lists most recent runs first. A rerun in progress supersedes old results.
    runs = [r for r in runs if r.get("event") in ("push", "workflow_dispatch")
            and r.get("head_branch") == "main"]
    current = next((r for r in runs if r.get("head_sha") == sha), None)
    if current:
        if current["status"] != "completed":
            return "wait", str(current["id"])
        return ("allow" if current["conclusion"] == "success" else "deny"), str(current["id"])
    ok, why = coverage(sha, runs, api_get=api_json)
    return ("allow" if ok else "wait"), why


def main():
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise SystemExit("Only main may publish Pages")
    url = f"https://api.github.com/repos/{REPO}/actions/workflows/checkout-regression.yml/runs?branch=main&per_page=30"
    for attempt in range(40):
        result, reason = decision(os.environ["GITHUB_SHA"], api_json(url)["workflow_runs"])
        print(result, reason, flush=True)
        if result == "allow":
            return
        if result == "deny":
            raise SystemExit("Checkout regression failed. Inspect the listed run before retrying.")
        if attempt < 39:
            time.sleep(20)
    raise SystemExit("Checkout coverage unproven. Run checkout-regression.yml on main and retry.")


if __name__ == "__main__":
    main()
