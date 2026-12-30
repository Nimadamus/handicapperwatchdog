# Handicapper Watchdog Conversion and Checkout Release Record

> **Purpose:** Durable ledger separating **Implemented**, **Tested**, **Merged**, **Deployed**, and **Production Verified** states for Watchdog Pro checkout, express wallet, tracking, and regression work. Never mark a row **Deployed** or **Production Verified** until live production checks pass after merge to `main`.

## Release Ledger

| ID | Change Summary | Branch / Base | Implemented | Tested | Merged to `main` | Deployed | Production Verified |
|---|---|---|---|---|---|---|---|
| **HWD-DEC29-QW** | Dec 29 quick wins (`4e7267b`): lifetime copy, above the fold plans, checkout modal, board first welcome email (`backend/core.mjs`), single review CTA. Static site live on `4e7267b`; `hwd-api` (`backend/core.mjs`) deployed together with P0 on `e7cf60c` (`cf=7ffca537`). | `origin/main` (`4e7267b` / `e7cf60c`) | Yes | Yes | Yes (`4e7267b` / `e7cf60c`) | Yes (static `run=52644495943`; `hwd-api` `cf=7ffca537`) | Yes (2026-12-30) |
| **HWD-P0-2** | Remove redundant pre Stripe `#buyerDialog` modal (`pricing.js`, `build.py`), add Sign in link to `.planfoot`, remove distracting Stripe `Creator code (optional, no discount)` custom input while preserving 60 day `?ref=CODE` cookie and API `creator_code` attribution (`backend/core.mjs`), fix `account.js` `?next=pricing` persistence and churned user `Reactivate Watchdog Pro` CTA, fix `/api/me` offline guard. | `origin/main` (`e7cf60c`) | Yes | Yes (112 backend + 43 Playwright E2E) | Yes (`e7cf60c`) | Yes (Pages `run=52745579162`; `hwd-api` `cf=7ffca537`) | Yes (2026-12-30) |
| **HWD-P0-3** | Unlock Stripe automatic express payment options (Apple Pay, Google Pay, Link, Card) on $499 Lifetime by removing `payment_method_types[0]='card'` (`backend/core.mjs`). | `origin/main` (`e7cf60c`) | Yes | Yes (`partners.test.mjs` + Playwright E2E) | Yes (`e7cf60c`) | Yes (Pages `run=52745579162`; `hwd-api` `cf=7ffca537`) | Yes (2026-12-30) |
| **HWD-P0-5** | Capture header (`nav\|header_pro`), nav (`nav\|pricing`), and footer (`footer\|pro`) pricing clicks in `track.js`, mirror `board_*`/`plan_*`/`checkout_*` stages to GA4, add `data-offer` tags across 11 untagged CTAs, add GA4 + `../track.js` to `partners/index.html`, include Lifetime paid orders in `tools/hwd_metrics.py`. | `origin/main` (`e7cf60c`) | Yes | Yes (`test_ev.mjs` + Playwright E2E) | Yes (`e7cf60c`) | Yes (Pages `run=52745579162`; `hwd-api` `cf=7ffca537`) | Yes (2026-12-30) |
| **HWD-CI-REG** | Permanent CI enforced checkout regression workflow (`.github/workflows/checkout-regression.yml`), live post-deploy three-proof verifier (`tools/verify_production_release.py` + `.github/workflows/checkout-live-verification.yml`), and offline Playwright suite (`tests/checkout_regression.py`). | `origin/main` (`e7cf60c`) | Yes | Yes (43/43 PASS + 112/112 backend) | Yes (`e7cf60c`) | Yes (CI `run=52745579060`; Pages `run=52745579162`) | Yes (2026-12-30) |
| **HWD-P0-VERIFY** | Non-checkout/`[skip ci]` verifier fix (`cf15351`), cross-service Watchdog→HWD API board-preview & betting-board live probes, actionable P0 GitHub Issue alerts on CI regression/recovery, and binding `docs/DEPLOYMENT_COMPLETION_STANDARD.md`. | `origin/main` (`b601ca1`) | Yes | Yes (112 backend + 43 Playwright + 6 non-bypass unit) | Yes (`b601ca1`) | Yes (CI `run=52804103576`; Pages `run=52804103623`; Live `run=52804739568`) | Yes (2026-12-30) |
| **HWD-EMAIL-STRAT** | Complete 3-step abandoned-checkout recovery flow (`backend/conversion-emails.mjs`, wired in `backend/core.mjs` for `/api/checkout`, `checkout.session.expired`, `/api/conv-emails/run`, signed one-click `/api/conv-emails/unsub`, paid/lifetime suppression, 400d dedup, zero discounts). Strictly gated by `HWD_CONV_EMAILS=on` (default OFF). | `origin/main` (default OFF; `hwd-api` deploy & activation await approval) | Yes | Yes (`backend/conversion-emails.test.mjs` 6/6 PASS, 0 live sends) | Yes (default OFF) | **No (OFF / NOT SENT — awaits activation approval)** | **No** |

## Preserved Safeguards Verified on `p0-conversion-fixes-1230`
- External handicapper profile links (`s.link` in `capper.js`) remain publicly visible and clickable for logged out visitors.
- Partner referral attribution (60 day `?ref=CODE` cookie, `creator_code` override, 35% commission lifecycle, `allow_promotion_codes` disabled, zero buyer PII in `/api/partners/me`) verified by `backend/partners.test.mjs` (8/8 PASS).
- Security, `BILLING_LIVE` guard, CSRF origin checks, signed webhook replay protection, and duplicate subscription refund/blocking verified by `backend/test.mjs` (97/97 PASS).
- Brand isolation verified across `backend/` and `partners/index.html`.

## Production Verification Gate (Completed 2026-12-30)
- [x] Merge `p0-conversion-fixes-1230` into `main` and push (`e7cf60c0cf8b`).
- [x] Confirm GitHub Actions `Checkout & Partner Regression` (`run=52745579060`) and `Build and deploy` (`run=52745579162`) pass green on `main`.
- [x] Deploy updated `backend/core.mjs` Cloudflare Pages Functions (`hwd-api`, `cf=7ffca537`, `https://7ffca537.hwd-api.pages.dev`).
- [x] Smoke verify live `pricing.html`, `account.html`, `cappers.html`, `reviews/the-jewish-sharp.html`, and `partners/index.html` on desktop and mobile, confirming 1-click live Stripe Checkout open (`$49.99/mo` and `$499` Lifetime), no Stripe custom code box, and public external handicapper links.
