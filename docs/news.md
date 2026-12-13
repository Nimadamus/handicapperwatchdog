# News desk

Monitor the Massachusetts commission news feed and enforcement register manually. Automated discovery is limited to Nevada and Pennsylvania.

Run python tools/news_discovery.py locally with requests and beautifulsoup4. The local queue is ~/.hwd/news-leads.sqlite. Query leads by discovered descending. Dates there are retrieval times. Pennsylvania titles come from URL slugs. A nonzero result requires manual source review for each affected index. A repeat URL and title may conceal a changed document. Reopen the source before publication. Never copy the queue into the site.

Review the underlying public records, dates, jurisdiction, case status, replies and any corrections. Attribute findings precisely. Obtain a response before new material criticism. Disclose ownership and related interests. Decline paid coverage. Keep opinion in analysis. Never publish unreviewed generated text. Link to the exact primary document. Preserve a dated, visible correction in the record and keep the original publication date and anchor.

Run python tests/news_candidate.py for a private fixture build. Approval is a human decision. The digest only pins the reviewed bytes. After approval, record the digest in content/news-release.json under approved_sha256 and add a published object mapping each reviewed ID to its actual first publication date in UTC (YYYY-MM-DD). Preserve prior dates. For later corrections update the check date and allow a check after publication while preserving the original publication date. Rebuild before releasing. The production build rejects a missing manifest, unlisted entries and modified copy. Never commit draft copy to the public repository.

RSS readers use /news/feed.xml. No outbound email, subscriber data or paid services are required.
