# Pro pending picks

## What ships (25 Dec 2026, owner decision)
The live Pro board on `top-picks.html` shows every pick the Watchdog export (`/api/hwd/pending`, schema 1, the feed behind the TrustMyRecord Pro board)
lists for a tracked account while the game has not started. No minimum record and no 36 hour limit. Prices are as posted by the handicapper and the page says so.
Picks exist only in `data/x/pending.bin`, sealed with the daily Pro key. Public files carry counts only (`pend: {n, t, at}` on the top 50 profiles).
Switches: `HWD_PENDING_FEED=1` and the `HWD_EXPORT_TOKEN` secret. `HWD_OPEN_PICKS` is unrelated: it controls the separate Covers contest file.
Code: `tools/ranked_pending.py` (validation), `tools/retention.py` (board and counts), `ranked-pending.js` (the page), `tools/check_pending_build.py` (release check).

# Older design: pending picks review (flagged, default OFF)

Status: design plus a mock-data preview. Nothing here ships in the default build. Decision on record: pending picks were removed from the public site
(commit 1ce4b46, PENDING_OFF 14 Nov 2026) and are shown only on the TrustMyRecord Pro board. This spec does not reverse that: it defines the one
conditional way a Pro-only review could exist later, and how it stays safe.

## Flag behaviour
- `window.HWD_PENDING_REVIEW === true` is set only by `python tools/pro_preview_build.py <sample> <out> --pending`. Default build: flag absent,
  `pro-pending.js` not in build.py STATIC, no pending data in any public file. A build without `--pending` writes no `pending-mock.json`.
- The tab shows a Pro-only notice to free sessions and the review to Pro sessions.
- Production would need: an owner decision, a Pro-gated encrypted feed (the existing `pending.bin` pattern, key HMAC(HWD_PRO_KEY,'pending')) and the
  same validation re-run at render time.

## Data contract (one pick)
Whitelist, in this order: `id, capper, league, matchup, bet_type, selection, line, odds, units, start, posted_at, source_post`.
Anything else is dropped by `sanitizePending`. `parse_confidence`, `held_for_review`, `flag` and `mock` are inputs to validation and are never exposed.
Missing values stay null: odds, line or units are never filled in.

## Eligibility (validatePending, reason codes)
- Platform of the account is one of X, Covers, Reddit, TheRX, Predictem, Sportsbook Review (`platform_not_allowed`).
- Account has 100+ graded picks (`sample_below_min`) and tier established or developing (`tier_not_eligible`).
- Parser confidence at least 0.85 (`parser_confidence_low`); a held or flagged pick is excluded (`held_for_review`).
- Start time present and in the future (`no_start_time`, `game_started`): a pick disappears the moment the game starts.
- Posted within 36 hours (`no_post_time`, `too_old`).
- `source_post` is a public https link to the original post, host not in the block list: trustmyrecord.com, t.me, discord, patreon, whop
  (`no_public_source_link`, `private_or_paid_source`).
- Odds between -2000 and +2000 with absolute value 100 or more (`odds_out_of_range`); line within the per-league maximum (`line_out_of_range`).
- Core fields present (`missing_core_field`); on the takedown list (`taken_down`).
- Same account, same game, same side by moneyline plus spread counts once (`duplicate_same_side`), the same rule as graded consensus.

## Privacy
Public handle and public post only. No screenshots, paid or private group content, DMs, emails or contact data: any field whose name matches
screenshot, image, photo, paid, private, dm, group, telegram, discord, email, phone or real name rejects the pick (`private_field:*`).
The view links out to the original post; it never copies the post body or any image.

## Freshness
Validation runs at render time against the clock, not at build time. Age cap 36 h; hidden at game start. Preview uses a fixed `as_of` in the mock.

## Takedown
A capper or pick id on the takedown list is rejected (`taken_down`) at the next render. Preview keeps the list in the Pro user's localStorage; production
would read the same list from the feed so a takedown request removes the account within one feed refresh. Removal requests go to the contact address
already on the site.

## Pending consensus
`consensus(rows, {includePending:true})` is opt-in and used only inside this tab. The public consensus tab, digest and alerts never include pending.
Alert dispatch ignores pending events unless `allowPending` is passed, and the dispatcher is dry-run only.

## How the TMR Pro board enforces the same (routes/proBoard.js)
External `atw:` records only, TMR-origin exclusion, flagged picks dropped, `start > now`, `shapePicks` whitelist, public identity masked with an HMAC key,
follow limit 25, no emails exposed. The Watchdog review mirrors these rules so the two products cannot disagree.

## Mock data
`pending-mock.json` is built only with `--pending`: fictional games, `mock:true` on every row, 6 valid picks and 10 deliberately bad ones
(low confidence, started, too old, t.me source, odds out of range, held, screenshot field, small account, duplicate ML+spread, line out of range).
Tested in `tests/pro_lib.test.js`.
