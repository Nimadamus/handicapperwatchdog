# A/B test spec (conversion preview). Code: conv.js `HWDAB`. OFF by default.
Enable on a device only: `?ab=1` sets localStorage hwd_ab (`?ab=0` clears). Also requires conv.js to ship (build env HWD_CONV=1) and hwd_conv flag on. Without these nothing is assigned, nothing changes.
Assignment: 50/50 per visitor, sticky in localStorage (hwd_ab_assign), no server state, no cookies.
Tests (independent, one variable each; run sequentially, not together, to keep n readable):
1. headline (pricing h1): control "Research the record, then see what comes next" vs action "Free shows the proof. Pro gives you the tools."
2. preview_rows (pricing preview ledger): control 4 rows vs 8 rows (window.HWD_PV_ROWS read by pricing.js).
3. annual_first: control annual card first (current) vs monthly card first. Prices unchanged.
Needed before a real run (NOT built, needs approval): beacon + Stripe checkout metadata carry `ab` = AB.tag() (e.g. "headline=action"); worker `evc:` key would add the tag; analysis = checkout_started / human visitors per arm (human class from evc), 95% CI, no peeking before n >= 400 human pricing views per arm.
Primary metric: checkout_started per human pricing view. Guardrail: refunds/cancellations within 24 h per arm (see cancellation notes). Traffic reality: about 1,400 landings per 30 days, so one test needs weeks; start with annual_first or preview_rows, not all three.
