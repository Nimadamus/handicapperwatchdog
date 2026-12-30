# Handicapper Watchdog Conversion and Checkout Release Record

> **Purpose:** Durable ledger separating **Implemented**, **Tested**, **Merged**, **Deployed**, and **Production Verified** states for Watchdog Pro checkout, express wallet, tracking, and regression work. Never mark a row **Deployed** or **Production Verified** until live production checks pass after merge to `main`.

## Release Ledger

| ID | Change Summary | Branch / Base | Implemented | Tested | Merged to `main` | Deployed | Production Verified |
|---|---|---|---|---|---|---|---|
| **HWD-DEC29-QW** | Dec 29 quick wins (`4e7267b`): lifetime copy, above the fold plans, checkout modal, board first welcome email (`backend/core.mjs`), single review CTA. Static site live on `4e7267b`; `hwd-api` (`backend/core.mjs`) remained on `cf17e43` until the P0 release deploy. | `origin/main` (`4e7267b`) | Yes | Yes | Yes (`4e7267b`) | Yes (static `run=52644495943`; `hwd-api` pending P0 deploy) | Yes (static 2026-12-30; `hwd-api` pending) |
| **HWD-P0-2** | Remove redundant pre Stripe `#buyerDialog` modal (`pricing.js`, `build.py`), add Sign in link to `.planfoot`, remove distracting Stripe `Creator code (optional, no discount)` custom input while preserving 60 day `?ref=CODE` cookie and API `creator_code` attribution (`backend/core.mjs`), fix `account.js` `?next=pricing` persistence and churned user `Reactivate Watchdog Pro` CTA, fix `/api/me` offline guard. | `p0-conversion-fixes-1230` (on `origin/main` `4e7267b`) | Yes | Yes (112 backend + 43 Playwright E2E) | **No** (awaiting approval) | **No** | **No** |
| **HWD-P0-3** | Unlock Stripe automatic express payment options (Apple Pay, Google Pay, Link, Card) on $499 Lifetime by removing `payment_method_types[0]='card'` (`backend/core.mjs`). | `p0-conversion-fixes-1230` | Yes | Yes (`partners.test.mjs` + Playwright E2E) | **No** (awaiting approval) | **No** | **No** |
| **HWD-P0-5** | Capture header (`nav\|header_pro`), nav (`nav\|pricing`), and footer (`footer\|pro`) pricing clicks in `track.js`, mirror `board_*`/`plan_*`/`checkout_*` stages to GA4, add `data-offer` tags across 11 untagged CTAs, add GA4 + `../track.js` to `partners/index.html`, include Lifetime paid orders in `tools/hwd_metrics.py`. | `p0-conversion-fixes-1230` | Yes | Yes (`test_ev.mjs` + Playwright E2E) | **No** (awaiting approval) | **No** | **No** |
| **HWD-CI-REG** | Permanent CI enforced checkout regression workflow (`.github/workflows/checkout-regression.yml`) + offline Playwright suite (`tests/checkout_regression.py`) covering desktop 1440px and mobile 390px across Monthly, Lifetime, Annual, guards, attribution, account reactivation, public external handicapper links, and partner brand isolation. | `p0-conversion-fixes-1230` | Yes | Yes (43/43 PASS + 112/112 backend) | **No** (awaiting approval) | **No** | **No** |
| **HWD-EMAIL-STRAT** | Automated conversion and abandoned checkout email blueprint (Flows A to C, strict suppression rules, zero discounts). | Strategy blueprint only | Blueprint only | N/A | N/A | **No (OFF / NOT SENT)** | **No** |

## Preserved Safeguards Verified on `p0-conversion-fixes-1230`
- External handicapper profile links (`s.link` in `capper.js`) remain publicly visible and clickable for logged out visitors.
- Partner referral attribution (60 day `?ref=CODE` cookie, `creator_code` override, 35% commission lifecycle, `allow_promotion_codes` disabled, zero buyer PII in `/api/partners/me`) verified by `backend/partners.test.mjs` (8/8 PASS).
- Security, `BILLING_LIVE` guard, CSRF origin checks, signed webhook replay protection, and duplicate subscription refund/blocking verified by `backend/test.mjs` (97/97 PASS).
- Brand isolation verified across `backend/` and `partners/index.html`.

## Production Verification Gate (To Complete After Approved Deploy)
- [ ] Merge `p0-conversion-fixes-1230` into `main` and push.
- [ ] Confirm GitHub Actions `Checkout & Partner Regression` (`checkout-regression.yml`) and `Build and deploy` (`refresh.yml`) pass green on `main`.
- [ ] Deploy updated `backend/core.mjs` Worker / Pages Functions (`api.handicapperwatchdog.com`).
- [ ] Smoke verify live `pricing.html`, `account.html`, `capper.html`, and `partners/index.html` on desktop and mobile, confirming 1 click Stripe Checkout open, Lifetime express wallet options, no Stripe custom code box, and public external handicapper links.
