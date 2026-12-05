# HWD DATA ACCURACY RESULTS (2026-12-05, impl-data-1205) - READ ONLY, nothing changed in production

Source of truth: box 137.220.40.95 /srv/wd-data/app/records_test.db (mode=ro). Extract 12/05: 116,348 public picks (pop.jsonl.gz). Tools: ~/hwd-impl-data/tools/data_accuracy/.

## 1. Sitewide audit (two independent implementations: A = SQL on live box, B = Python on extract)
Agree (A/B): public counted 116,291/116,266 (live drift +25 pending since extract; settled 115,735 both), duplicates exact 0/0, line-move 0/0, ML+spread same team 0/0,
cross-account identical text 123 shas (9,192/9,191 picks), alt/teaser flagged in DB 1,058/1,058, props counted 900/900, NHL structural issues 128/128, start >96h after post 2,380/2,380,
grade mismatch (regrade from final scores) 5/5 (spread only; ML big leagues 0, totals 0), units mismatch 0, posted after start 0, no event 0.
Reconciled: pending-with-final-event A 23 vs B 3 and stale pending A 22 vs B 3 = snapshot skew (live DB has newer pending picks; the 3 old ones match, id 274772 present in both). NOT a logic difference.
Settled with null units 57,486 = picks with no stated odds (not an error; ROI = units/(W+L) counts them as W/L with no units, verified formula build.roi_from). ML win rate by odds bucket is monotone and sane (audit_py.json).
Candidate CSVs: audit_py/candidates_*.csv (full structural lists) and candidates/ (hold lists below).

## 2. Fresh sample (seed 20261205, n=1,229 settled public, excludes 1 Dec labels, 60 calibration items)
Strict wrong (alt/teaser counted wrong): unweighted 64/1,229 = 5.21% (Wilson 4.1-6.6), STRATUM-WEIGHTED 2.30% +-0.98 (headline). Ambiguous 32 = 2.60% (1.85-3.65), weighted 2.29% +-1.02.
Bet-faithful view (explicit alt/teaser posts not counted wrong): unweighted 33/1,229 = 2.69%, weighted 2.06%.
By stratum wrong: alt_teaser 44/145 = 30.3%; ML 13/262 = 5.0%; spread 5/366 = 1.4%; total 1/246 = 0.4%; team_total 0/182; prop 1/28. League: NFL 7.8%, NCAAB 6.5%, NCAAF 5.8%, NBA 5.5%, NHL 3.8%, MLB 3.3%, OTHER 1.8%.
Platform: covers 8.7% (25/287), x 4.1%, reddit 4.4%, therx 2.9%. Account size: 1-49 picks 8.7%, 50-199 5.2%, 200-999 1.9%.
Wrong categories: teaser/alt_line 17, alt_line 14, not_a_pick 11, parlay_leg 10, wrong_team 4, wrong_league 4, wrong_period 2, wrong_market 1, wrong_line 1.
Calibration vs 1 Dec gold: 46/60 exact agreement, 14/18 gold-wrong caught, 0/32 gold-correct called wrong (labeller is conservative).
Vs 1 Dec (2.1% wrong unweighted, 1.35% weighted): NOT like-for-like (1 Dec sample was not alt-oversampled and ruled differently on alt). Do not claim improvement or regression from the two numbers.

## 3. Systemic fixes, DRY RUN (filters.py, eval_filters.py; hold candidates only)
Text-regex filters (alt words, parlay words, recap/non-pick phrases, tail phrases, odds sanity, market confusion) were tested on the sample: precision 0-11% (flag 291 correct picks to catch ~49 wrong, 29% of picks held).
They are NOT recommended for holds; kept for review lists only. Only the stored wager_class carries signal.
Hold rule = wager_class alt (434 picks pop), probable_teaser (225); review-only probable_alt (399): candidates/hold_candidates_alt.csv, hold_candidates_probable_teaser.csv, review_candidates_probable_alt.csv.
Held on sample (alt+probable_teaser): 90 picks (0.61% of population), 49 were labelled correct (false positive 4.3% of correct picks), strict wrong 64 -> 39 caught 25.
Strict weighted wrong 2.30% -> 2.00% (unweighted 5.21% -> 2.19%, CI 1.5-3.2). Faithful weighted 2.06% -> 2.00%.
Duplicate-key hardening (dup_key, mlspread_key) already yields 0 duplicates; tests cover keys. Odds sanity: 0 wrong caught in 13 flagged; no gate proposed.
## Target >=99.5% (<=0.5% wrong): NOT REACHED. Measured weighted accuracy ~97.7% now, ~98.0% after holds.
Remaining gap (~1.5-2 pts) is individual-pick errors no regex catches: not_a_pick 11, parlay_leg 10, wrong team/league/period/market/line 12 (mostly 'unchecked' wager_class, small accounts 1-49 picks 8.7%, Covers 8.7%).
Needs per-source review or a parser/LLM re-read of those sources; I did not claim projected fix beyond the measured numbers above.

## Tests / files
python -m unittest tests.test_filters (6 OK). Scripts: common.py build_sample.py filters.py audit_py.py audit_sql.py score_sample.py eval_filters.py reason_stats.py make_candidates.py monthly_audit.py.
Monthly: extract_pop.py on box -> scp pop.jsonl.gz -> python monthly_audit.py <dir> ; label review/batch*.txt ; python monthly_audit.py <dir> --score.
Evidence: review1205/ (labels), score_1205.json, audit_sql.json, audit_py/, candidates/. Commit shas: see git log impl-data-1205.

# ADDENDUM 12/05 (round 2): closing the gap to 99.5%
## Structural signals (study of 64 wrong / 32 ambiguous; tools rule_search.py, guard_search.py, reason_stats.py)
Fields tested: wager_class, platform, league, market, ostat (odds stated?), market_gap (line vs market line), text length, units wording, line/odds present, parlay/question/advice/recap words in context, account tier. Non-alt wrongs left after the alt hold: 25 of 1,139 (not_a_pick 11, parlay_leg 10, wrong team/league/period/market/line ~12 overlapping with alt classes).
- Only wager_class carries signal (alt 49% wrong, probable_teaser 25%, probable_alt 9%, straight 0.7%, unchecked 3.2%).
- Units wording present (309 picks): 2 wrong (0.6%) vs 6.7% without; odds unknown 6.5% wrong vs stated 4.2%; but both are confounded with alt and not usable as holds (they cover ~75% of picks).
- Exhaustive 1-3 feature conjunction search on the TRAIN half (split by id, seed 1205, 569 picks / 13 wrong, alt-held picks removed): only rules with precision <=25% exist. Best: covers+moneyline (TRAIN n=12 wrong=3; VAL n=16 wrong=2, 13 correct). Others: unknown-odds ML mid-length TRAIN 5/35, VAL 0/18 (does not validate).
- Text guards (strict regexes for named parlays, leg words, question marks, advice phrases, recap phrases) on train/val: parlay_named TRAIN 3/35 wrong, VAL 2/36; question 1/22, 1/24; advice 1/16, 1/23; recap 1/10, 0/5. Precision 3-9%: they hold ~20 correct picks per wrong pick. No hold rule with acceptable false positives exists for the remaining wrong classes.
## Rule sets, validated (rules fixed before the held-out set; final_eval.py)
R1 = hold wager_class alt + probable_teaser (+teaser). R2 = R1 + Covers moneyline unchecked.
R1 strict: TRAIN weighted 2.75->2.41, VAL 1.84->1.63 (VAL false positive on correct 4.6%, precision of held = 12/39 wrong); ALL1205 2.30->2.00; pop affected 0.61%.
R2 strict: VAL 1.84->1.34 but holds 3.82% of population and 7.4% of correct picks; HELD-OUT shows it adds only 2 extra wrong caught for 18 extra correct held: REJECT R2.
## Held-out check: fresh sample seed 20261206, n=597 (excl. all prior labels, floor 8 per stratum), labelled by 4 new agents (no calibration items; labeller drift possible, ambiguous 4.4% vs 2.6% before)
Wrong 28/597 = 4.69% (3.3-6.7) unweighted, weighted 2.67% +-1.34; ambiguous weighted 4.59% +-1.96. Categories: alt_line 13, not_a_pick 8, wrong_league 2, parlay_leg 2, wrong_team 2, wrong_market 1.
R1 on held-out strict: weighted 2.67 -> 2.33 (held 30 = 0.62% of population, 12 correct held = 2.2% of correct, 15 of 28 wrong caught). Faithful view: 2.34 -> 2.33.
## Verdict: >=99.5% is NOT reachable by holding. Honest numbers: weighted wrong ~2.0-2.3% before and after R1 (both samples); after R1 still ~2.0-2.3% wrong, i.e. ~97.7-98.0% accurate.
Holding would need to remove ~75% of the wrong picks that sit in the unchecked/straight classes with no separating field; that costs ~20 correct picks per wrong one. Only a per-pick re-read (parser or LLM adjudicator) can fix not_a_pick, parlay_leg, wrong_team/league, since the evidence is semantic text ("Feast Five" parlay name, "UC Santa Barbara" vs "Cal", "devils-130nhl"). Its achievable accuracy is NOT VERIFIED: the labellers matched 14/18 gold-wrong in calibration (78% recall), so a reader of that quality would remove at most ~3/4 of the 1.7% non-alt error, ending near 1.0% wrong, still above 0.5%.
## Parser patch: NOT written. The production parser/grader source lives on the box (/srv/wd-data/app), not in this worktree (only the static site + build tooling are here), so a patch could not be made or replay-tested against real code without touching production paths. Delivered instead: replay harness (rule_search.py, guard_search.py, final_eval.py) that scores any guard function on the labelled picks with train/validation split, plus spec for the re-read: input = pick + 300 chars of source; flag parlay/ticket naming, group-record/recap, question/advice, team-name vs league mismatch; output = review_required candidate only.
Files added: rule_search.py guard_search.py final_eval.py (eval_filters.py gained `only` arg; build_sample.py gained --floor). Evidence: review1205b/, score_1205b.json, prior_labels/.

# ROUND 3 (12/05): source-text verification, policy options on a fresh sample (all read only, nothing applied)
## Verdict: 99.5% is NOT reached by any option. Best measured: included-set accuracy 98.1-98.2% (A1/A2), no-exclusion 97.76%.
## Fresh sample seed 20261207, n=843 (excl. 2,115 prior labelled), 5 labelling agents, 40 calibration items
Calibration: 18/18 gold-correct kept correct (0 false wrong); gold-wrong caught 8/14 (3 -> ambiguous, 3 -> correct), so labelled wrong rates are a FLOOR; true wrong is likely higher.
No-exclusion accuracy: wrong 28/843 = 3.32% (CI 2.31-4.76) unweighted; stratum-weighted wrong 2.24% +-0.99 (accuracy 97.76%); ambiguous weighted 3.59%. Counting ambiguous as wrong: accuracy 94.17%.
Categories of wrong: alt_line 10, not_a_pick 6, parlay_leg 5, wrong_period 2, wrong_market 2, wrong_league 2, wrong_odds 1.
## Checker (verify_text.py) over ALL 116,348 public picks: verified 76,931 (66.1%), unverifiable 38,736 (33.3%), contradicted 681 (0.59%). Top reasons: team_not_named_near_fragment 17,433, notpick_text 7,043, parlay_text 6,708, result_mark 6,524, record_row 2,138, alt_text 1,283, odds_absent 214, line_absent 195.
## Checker validation. Labelled set (2,958 labelled in population, train/val split by id seed 1205, ALL half shown): verified wrong-rate 0.8% (14/1,829), unverifiable 6.9% (76/1,103), contradicted 15.4% (4/26).
 flag contradicted: precision 16.7% (4 of 24 non-ambiguous), recall 4.3%. flag non-verified: precision 7.4%, recall 85.1%.
 FRESH out-of-sample: contradicted TP 1 of 28 wrong, FP 8 (precision 11%, recall 3.6%); non-verified TP 17 of 28 (recall 61%), FP 277 (precision 5.8%). The fresh sample is weaker than the labelled set (the checker was tuned on labelled picks); the fresh figures are the honest ones.
## Dedicated detectors (precision = flagged that are labelled wrong; fresh sample / all labelled)
 alt_line (alt_text, alt wager_class): fresh 12 of 56 wrong (21%), labelled 56 of 288 (19%); recall of its own class 100% labelled. Alt text inside the pick's own fragment: 64% precision (25 of 39 labelled; validation half 16 of 24 = 67%, 134 picks = 0.12% of population).
 not_a_pick (notpick/result/record text): fresh 2 of 122 (1.6%), labelled 19 of 409 (4.6%). parlay_leg: fresh 5 of 44 (11%), labelled 12 of 203 (5.9%). wrong_league_team: fresh 4 of 127 (3%), labelled 16 of 372 (4.3%). field_mismatch: fresh 1 of 14, labelled 3 of 49 (6%).
 Only alt text has useful precision. The others flag mostly correct picks.
## Option table, fresh sample, stratum weighted (accuracy = wrong only | wrong+ambiguous counted wrong)
 No exclusion: included acc 97.76 | 94.17, coverage 100%.
 A1a exclude contradicted (681): acc 97.88 | 94.36, coverage 98.86%, excluded 1.14%, accuracy of excluded 87.2 | 77.0.
 A1b + alt evidence: acc 98.15 | 94.62, coverage 97.11%, excluded 2.89%, accuracy of excluded 84.7 | 79.0.
 A1c + parlay/not_a_pick detectors: acc 98.20 | 94.19, coverage 79.13%, excluded 20.87%, accuracy of excluded 96.1 | 94.1 (excluding mostly correct picks, no gain).
 A2 exclude all non-verified: acc 98.06 | 94.85, coverage 65.03%, excluded 34.97%, accuracy of excluded 97.2 | 92.9. 11 wrong remain in the verified class (5 not_a_pick, 2 wrong_league, 2 wrong_market, 1 wrong_period, 1 parlay_leg) where text cannot separate them.
 So even dropping a third of picks leaves ~2% wrong: excluding hides correct picks without fixing accuracy. Not recommended as a headline.
## Option B (parser patch, NOT applied): patches/post_guards_20261205.patch against /srv/wd-data/app/parse_rules.py (copy in impl/data/parser_src). Holds picks whose own fragment names alt line/ladder/bought point/teaser (held to review, never dropped). Replay on 2,958 labelled stored fragments (replay_guard.py): TRAIN 9/15 wrong, VALIDATION 16/24 wrong, ALL 25/39 (64%), recall of all labelled wrong 27% (25/94). 134 of 116,348 public picks match (0.12%). Effect on the fresh sample NOT VERIFIED for this exact guard; the broader A1b (alt evidence anywhere) gave +0.4 points (97.76 -> 98.15), so this narrower guard gives less. Not 99.5.
 Parser cannot be replayed end to end here (needs the box events and captures); the patch is a post-parse filter on parsed picks, syntax checked. Historical picks need the candidate CSV approved per pick.
## Odds screen (independent of the checker; odds_screen.py): 57,743 public picks carry stored odds. Stored odds implausible (|odds|<100 or >3000): 3. Stored odds differing from a single signed price in the fragment: 0. Checker hard flag 'odds_absent' (stated price not in text): 214 on the full population, 6 among labelled picks. Odds are not a material error source (1 wrong_odds in the fresh sample).
## Duplicates (dup_detect.py, text similarity >= 0.9 plus same event/market/side/period): same-account line moves 0, same-account same line 0 (structural check holds). Cross-account reposts: 1,965 pairs / 1,872 picks (1.6% of population; 1,124 pairs outside covers_koc); identical-text groups across accounts 276 groups / 1,261 picks. 321 pairs have the same handle on two platforms (therx/covers/predictem), likely true double counts of one bettor: candidates/r3_dup_same_handle_cross_account.csv. Others (different handles posting a template at the same minute, e.g. a shared contest pick) need per-pick review; not labelled here, so no accuracy claim.
## Candidates for per-pick approval (impl/data/candidates/): r3_contradicted_text.csv (681; labelled precision low, review not bulk), r3_alt_in_fragment_guard.csv (134), r3_alt_text_anywhere.csv (2,098), r3_dup_same_handle_cross_account.csv (321 pairs), odds_screen_flags.csv (3).
## Gap to 99.5%: ~2% wrong, mostly not_a_pick/parlay_leg/alt_line parsed from posts that look like straight picks; needs a per-pick re-read (LLM or human) of the parse, which no text rule here substitutes for.
Files added: verify_text.py eval_verify.py reason_flag_stats.py show_flagged.py dup_detect.py odds_screen.py replay_guard.py fresh_options.py make_r3_candidates.py patches/post_guards_20261205.patch. Evidence: review1207/ (labels, score.json, options.json), verify_full.jsonl.gz, dups/, labels_all_r3.jsonl.
