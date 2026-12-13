"""Editorial components for existing book files and approved community research."""
from datetime import date
from html import escape as esc
from urllib.parse import urlsplit
import re

COMMUNITY_CRITERIA = (
    ("Moderation", 25, "Published rules and dated examples of enforcement"),
    ("Commercial transparency", 20, "Ownership records, advertising terms and sponsorship labels"),
    ("Authenticity", 15, "A dated sample of original posts and their edit histories"),
    ("Scam prevention", 15, "Reporting procedures and documented moderator actions"),
    ("Access and usefulness", 10, "Observed search, archive access and membership restrictions"),
    ("Privacy", 10, "Account deletion rules and published data practices"),
    ("Complaint handling", 5, "Documented responses and outcomes"),
)


def validate(rows, category, checked=""):
    seen = set()
    for row in rows:
        slug = row["slug"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in seen:
            raise ValueError(f"Invalid or duplicate {category} identifier: {slug}")
        seen.add(slug)
        if not (row["name"].strip() and row["dek"].strip() and row["sources"]
                and row["sections"] and (row.get("checked") or checked).strip()):
            raise ValueError(f"Incomplete research: {slug}")
        for source in row["sources"]:
            url = urlsplit(source["url"])
            if url.scheme != "https" or not url.hostname or not source["title"].strip():
                raise ValueError(f"Invalid citation: {slug}")
        for section in row["sections"]:
            if not section["title"].strip() or not section["body"] or not all(
                    isinstance(p, str) and p.strip() for p in section["body"]):
                raise ValueError(f"Empty finding: {slug}")
            if category == "community":
                if not row.get("disclosure", "").strip():
                    raise ValueError(f"Missing disclosure: {slug}")
                refs = section.get("references")
                if (section.get("basis") not in ("Published policy", "Observed practice", "Editorial assessment")
                        or not refs or any(type(i) is not int or not 1 <= i <= len(row["sources"]) for i in refs)):
                    raise ValueError(f"Unattributed finding: {slug}")


def findings(row, scope=""):
    links, blocks = [], []
    for i, section in enumerate(row["sections"], 1):
        title = esc(section["title"])
        links.append(f'<a href="#{scope}finding-{i}">{title}</a>')
        basis = section.get("basis")
        if not basis and title in ("Verdict", "Who it may suit"):
            basis = "Editorial assessment"
        label = f'<div class="eyebrow">{esc(basis)}</div>' if basis else ""
        text = "".join(f'<p>{esc(p)}</p>' for p in section["body"])
        refs = "".join(f'<a href="#{scope}citation-{n}">Source {n}</a> ' for n in section.get("references", []))
        blocks.append(f'<section class="edsec" id="{scope}finding-{i}">{label}<h2>{title}</h2>'
                      f'<div class="prose">{text}{refs}</div></section>')
    return "".join(links), "".join(blocks)


def research_nav(row, prefix, links, scope=""):
    count = len(row["sources"])
    return (f'<nav class="research-nav" aria-label="Review sections">'
            f'<a href="#{scope}evidence">{count} source{"s" if count != 1 else ""}</a>'
            f'<a href="{prefix}about.html#standards">Editorial standards</a>'
            f'<a href="{prefix}about.html#corrections">Request a correction</a>'
            f'<details><summary>Jump to a finding</summary><div>{links}</div></details></nav>')


def citations(rows, scope=""):
    return '<ol class="src">' + ''.join(
        f'<li id="{scope}citation-{i}"><a href="{esc(s["url"])}" rel="noopener noreferrer">{esc(s["title"])}</a></li>'
        for i, s in enumerate(rows, 1)) + '</ol>'


def community_directory(rows):
    """Return embeddable content only. No routes are registered by this renderer."""
    approved = [r for r in rows if r.get("approved") is True]
    validate(approved, "community")
    cards, articles = [], []
    for row in approved:
        name, slug = esc(row["name"]), row["slug"]
        scope = f"community-{slug}-"
        links, body = findings(row, scope)
        cards.append(f'<a class="panel community-entry" href="#{slug}"><b>{name}</b><p>{esc(row["dek"])}</p></a>')
        articles.append(
            f'<article class="community-review" id="{slug}"><a href="#communities">↑ Compare communities</a><h2>{name}</h2><p>Checked {esc(row["checked"])} · Unscored</p>'
            f'<p class="community-owner">{esc(row["disclosure"])}</p>{research_nav(row, "../", links, scope)}{body}'
            f'<section id="{scope}evidence"><h2>Sources</h2>{citations(row["sources"], scope)}</section></article>')
    return "".join(cards), "".join(articles)


def community_comparison(rows):
    """Use one set of dated findings for full reviews and the topic selector."""
    public = sorted((r for r in rows if r.get("approved") is True), key=lambda r: r["name"].casefold())
    cards, articles = community_directory(public)
    if not public:
        return ""
    topics = [item[0] for item in COMMUNITY_CRITERIA]
    for row in public:
        if [part["title"] for part in row["sections"]] != topics + ["What to check next"]:
            raise ValueError("Inconsistent community criteria")
        if any(date.fromisoformat(s["checked"]).strftime("%d %b %Y") != row["checked"]
               for s in row["sources"]):
            raise ValueError("Source dates disagree with the community review")
        if "TrustMyRecord operates Handicapper Watchdog" not in row["disclosure"]:
            raise ValueError("Missing ownership disclosure")
        if row["slug"] == "trustmyrecord" and "our own product" not in row["disclosure"]:
            raise ValueError("Missing related-party disclosure")
    groups = []
    for i, topic in enumerate(topics):
        entries = []
        for row in public:
            part = row["sections"][i]
            slug = row["slug"]
            entries.append(
                f'<div><h4><a href="#{slug}">{esc(row["name"])}</a></h4>'
                f'<small>{esc(part["basis"])} · {esc(row["checked"])}</small>'
                f'<p>{esc(part["body"][0])}</p>'
                f'<a href="#community-{slug}-finding-{i+1}">Review evidence &rarr;</a></div>')
        groups.append(f'<section class="community-topic"><h3>{esc(topic)}</h3>'
                      f'<div>{"".join(entries)}</div></section>')
    options = "".join(f'<option value="{i}">{esc(k)}</option>' for i, k in enumerate(topics))
    criteria = "".join(f'<li><b>{esc(k)} · {w}%</b> {esc(m)}</li>' for k, w, m in COMMUNITY_CRITERIA)
    return (
        '<section id="communities" aria-labelledby="community-title">'
        '<a href="#pick-services">↑ Pick service reviews</a>'
        '<div class="eyebrow">Community research</div><h2 id="community-title">Betting forums and communities</h2>'
        '<p class="community-owner"><b>Ownership disclosure</b> TrustMyRecord operates Handicapper Watchdog. '
        'We are reviewing our own product alongside other communities. The same criteria apply to all four. '
        'Reviews appear alphabetically. No paid placement or scores.</p>'
        '<p>Compare what happens to a posted pick, how promotions are handled and where to report a problem. '
        'Our document review cannot establish consistent enforcement or complaint outcomes.</p>'
        f'<div class="community-cards">{cards}</div>'
        '<details class="community-method"><summary>Evidence, scoring and corrections</summary>'
        '<p>Policies describe what publishers say. Observations cover only the cited examples. '
        'These proposed weights require comparable evidence before scoring. Missing information stays unknown.</p>'
        f'<ul>{criteria}</ul><p><a href="../about.html#corrections">Corrections and right of reply</a> · '
        '<a href="../contact.html">Submit evidence</a>. Send the review URL, disputed finding, date and public source. '
        'Omit personal and payment details. Material corrections are dated and reflected in the comparison.</p></details>'
        '<div id="community-compare"><label hidden>Compare by topic '
        f'<select aria-controls="community-findings">{options}</select></label>'
        f'<div id="community-findings" aria-live="polite">{"".join(groups)}</div></div>'
        f'{articles}</section><script defer src="../community-review.js"></script>')
