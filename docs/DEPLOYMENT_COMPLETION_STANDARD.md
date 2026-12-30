# Handicapper Watchdog Deployment & Completion Standard

This rule is permanently enforced by CI (`tools/verify_production_release.py --check-ledger`, `.github/workflows/checkout-regression.yml`, and `.github/workflows/checkout-live-verification.yml`).

## Definition of Done (No Local-Only Completion Claims)

A task, fix, or improvement **MAY NOT** be reported as complete, shipped, or deployed merely because code was written or committed in a local branch or worktree. Every change passes through five explicit states recorded in the single authoritative ledger (`docs/CONVERSION_RELEASE_RECORD.md`):

1. **Developed / Tested** — Implemented locally with automated regression tests passing.
2. **Merged** — Fast-forwarded or merged onto `origin/main` (commit SHA recorded).
3. **Deployed** — Every affected runtime component is deployed with a recorded receipt:
   - Static site: GitHub Actions `Build and deploy` (`run=<id>`).
   - Backend API (`backend/` / `api-pages/`): Cloudflare Pages `hwd-api` (`cf=<id>`).
   - Watchdog upstream feed (`trustmyrecord-backend:watchdog-service` on `bl-prod-2`): container rebuild + `/healthz` + `production_gate.open == true`.
4. **Production Verified** — `python tools/verify_production_release.py --live --sha <commit>` passes against live `https://handicapperwatchdog.com` and `https://api.handicapperwatchdog.com` after deployment (YYYY-MM-DD date recorded).
5. **Blocked / Disabled** — Explicitly marked `No (OFF / NOT SENT)` or `Blocked` with the concrete owner/external blocker.

## Automated Regression Guardrails

- Any commit touching checkout, pricing, partner attribution, or verification files (even with `[skip ci]`) must be covered by a passing `Checkout & Partner Regression` run; `tools/verify_production_release.py` fails closed on unverified changes.
- Post-deploy live verification runs after every `Build and deploy` and automatically opens/updates a `[P0] HWD Pro Live Checkout Verification Regression` GitHub Issue on any failure (and auto-closes on recovery).
- Worktrees must be pruned or reconciled once their commits are merged; never leave unmerged worktrees undocumented.
