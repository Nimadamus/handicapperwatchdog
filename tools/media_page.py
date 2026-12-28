"""/media.html: how to cite our data, the live counts, the 2027 study figures and the press contact. Written by build.py.
Live counts come from this build's meta. Study figures are read from tools/study_2027 and stay fixed to its date."""
import datetime
import html
import json
import os
import re
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = 'https://handicapperwatchdog.com/'
STUDY = ROOT + 'research/state-of-sports-handicapping-2027.html'
_E = lambda s: html.escape(str(s), quote=True)

JS = """<script>
document.querySelectorAll('.md [data-copy]').forEach(function (b) {
  b.addEventListener('click', function () {
    var say = document.getElementById(b.getAttribute('data-say'));
    function set(t) { say.textContent = t; }
    if (navigator.clipboard) navigator.clipboard.writeText(b.getAttribute('data-copy')).then(function () { set('Copied.'); setTimeout(function () { set(''); }, 2500); }, function () { set('Copy failed. Select the text and copy it.'); });
    else set('Copy failed. Select the text and copy it.');
  });
});
</script>"""
CSS = """<style>
.md .q{border-top:1px solid var(--line);padding:14px 0}.md .q:first-of-type{border-top:0}.md .q p{margin:0 0 8px}.md .q .btn{margin-right:8px}
.md figure{margin:0 0 18px}.md figure img{width:100%;height:auto;display:block}.md{margin-top:14px}.md .prose a,.md .small a,.md figcaption a{color:#9ec7f5;text-decoration:underline;text-underline-offset:3px}.md figcaption{margin-top:8px;color:var(--muted);font-size:13.5px}
.md .shot{overflow-x:auto;border:1px solid var(--line);border-radius:14px}.md .swipe{display:none}@media(max-width:560px){.md figure img{min-width:640px}.md .swipe{display:inline}}
.md .prose p{overflow-wrap:anywhere}</style>"""


def _quote(i, text, source):
    full = '%s Source: %s' % (text, source)
    return '<div class="q"><p>%s</p><button class="btn sm ghost" type="button" data-copy="%s" data-say="s%d">Copy with source</button><span id="s%d" role="status" class="muted small"></span></div>' % (_E(text), _E(full), i, i)


def _tall(c):
    with open(os.path.join(os.path.dirname(HERE), 'research_static', c), encoding='utf-8') as f:
        return int(re.search(r'viewBox="0 0 1200 (\d+)"', f.read(400)).group(1))


def _day(ts):
    """Pacific calendar day of the build stamp, the same day the study uses."""
    t = datetime.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    t = (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).astimezone(ZoneInfo('America/Los_Angeles'))
    return '%s %d, %d' % (t.strftime('%B'), t.day, t.year)


def write(site, document, meta, reviews):
    f = json.load(open(os.path.join(HERE, 'study_2027', 'figures.json'), encoding='utf-8'))
    s = json.load(open(os.path.join(HERE, 'study_2027', 'sellers.json'), encoding='utf-8'))
    n = lambda v: '{:,}'.format(int(v or 0))
    day = _day(meta['built_at'])
    est, up = int(meta.get('established') or 0), int(meta.get('established_up') or 0)
    cite = 'Handicapper Watchdog, "2027 State of Sports Handicapping," December 27, 2026, ' + STUDY
    a, big, h, m = f['all'], f['size']['100+'], f['halves']['q1'], s['monthly']
    kp = ''.join('<div class="kpi"><b>%s</b><span>%s</span></div>' % x for x in (
        (n(meta.get('graded_picks')), 'public picks graded'), (n(est), 'accounts with 100+ graded picks'),
        ('%s of %s' % (n(up), n(est)), 'of those are ahead'), (n(reviews), 'sellers and services reviewed')))
    quotes = [
        ('Of %d public handicapper accounts with 100 or more graded picks, %d were ahead (%.0f%%).' % (big['accts'], big['up'], 100 * big['up'] / big['accts']), cite),
        ('%s public picks won %.1f%% of decided bets and still lost %.1f%% of the money risked.' % (n(a['picks']), a['win'], abs(a['roi'])), cite),
        ('The %d accounts with the best first half averaged a return of %+.1f%% in that half and %+.1f%% in the next.' % (h['n'], h['h1'], h['h2']), cite),
        ('Of %d pick sellers and services reviewed, %d advertise money back if the picks lose, and %d state no refunds.' % (s['reviews'], s['policy']['cash_if_lose'], s['policy']['no_refunds']), cite),
        ('The median monthly price among %d reviewed sellers with a comparable monthly plan is $%d.' % (m['n'], m['median']), cite)]
    charts = (('state-2027-roi-distribution.svg', 'Accounts by return, %d of %d ahead' % (big['up'], big['accts'])), ('state-2027-hot-starts.svg', 'First and second half returns by starting rank'),
              ('state-2027-fee-test.svg', 'Accounts whose average month won more than $100'))
    body = CSS + '''<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Media and citations</span></nav>
<div class="pagehead"><div><div class="eyebrow">For journalists, writers and podcasts</div><h1>Cite our data</h1>
<p class="muted">Independent numbers on sports handicappers: public picks graded against final scores, and sourced reviews of pick sellers.</p></div></div>
<div class="edstack md">
<section class="panel"><div class="ph"><h2 style="font-size:18px">Live counts</h2></div><div class="kpis k4">%s</div><div class="pb prose"><p>As of %s. These change through the day, so give the date when you quote them. For a fixed figure, use the study below.</p></div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">Ready to quote</h2></div><div class="pb"><p class="muted small">From the <a href="research/state-of-sports-handicapping-2027.html">2027 State of Sports Handicapping</a>, games from September 11 through December 27, 2026. These figures will not change.</p>%s</div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">How to credit us</h2></div><div class="pb prose">
<p><b>In an article:</b> According to Handicapper Watchdog, which grades public betting picks, followed by the figure and a link to the page it came from.</p>
<p><b>On a podcast:</b> &ldquo;Data from Handicapper Watchdog, at handicapperwatchdog.com.&rdquo;</p>
<p><b>In a reference list:</b> %s</p>
<p>You may quote our figures and republish the charts below, free, with credit and a link. Please keep the dates and the number of accounts or picks with each figure.</p></div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">Charts</h2></div><div class="pb">%s<p class="muted small">Embed codes and the data files are on the <a href="research/state-of-sports-handicapping-2027.html">study page</a>.</p></div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">Please get these right</h2></div><div class="pb prose"><ul>
<li>The graded records are <b>public posts</b>. They are not the paid picks of the sellers we review.</li>
<li>&ldquo;Not verified&rdquo; means we could not confirm a claim. It is not an accusation.</li>
<li>&ldquo;Ahead&rdquo; means units above zero when every pick risks the same amount. It is a past result, not a forecast.</li>
<li>One unit is one equal sized bet. ROI is units won or lost divided by units risked.</li></ul>
<p>More detail: <a href="how-we-grade.html">how we grade</a>, <a href="about.html#standards">editorial standards</a> and <a href="about.html#corrections">corrections</a>.</p></div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">More research</h2></div><div class="pb prose"><ul>
<li><a href="research/do-hot-handicappers-stay-hot.html">Do hot handicappers stay hot?</a></li><li><a href="research/roi-and-sample-size.html">ROI and sample size</a></li><li><a href="learn/are-sports-handicappers-legit.html">Are sports handicappers legit?</a></li><li><a href="reviews/">All reviews of pick sellers</a></li></ul></div></section>
<section class="panel"><div class="ph"><h2 style="font-size:18px">Press contact</h2></div><div class="pb prose">
<p>Write to <a href="mailto:contact@handicapperwatchdog.com">contact@handicapperwatchdog.com</a> with your question and deadline. We can check a figure before you publish it.</p>
<p><b>About us.</b> Handicapper Watchdog grades public betting picks and reviews pick sellers. It is operated by TrustMyRecord. Both sell subscriptions, and TrustMyRecord hosts people who sell picks. Nobody can buy a ranking or a review.</p></div></section>
</div>%s''' % (kp, day, ''.join(_quote(i, t, c) for i, (t, c) in enumerate(quotes)), _E(cite),
              ''.join('<figure><div class="shot" tabindex="0" role="group" aria-label="%s"><img src="research/%s" alt="%s" width="1200" height="%d" loading="lazy"></div><figcaption><span class="swipe">Swipe the chart to see all of it. </span>%s. <a href="research/%s" download>Download SVG</a></figcaption></figure>' % (_E(t), c, _E(t), _tall(c), _E(t), c) for c, t in charts), JS)
    assert '\u2014' not in body and '\u2013' not in body
    page = document(0, 'media.html', 'Media and Citations: Cite Our Handicapper Data | Watchdog',
                    'Quote our handicapper data with the right date and source: live counts, study figures, free charts and a press contact.', ROOT + 'media.html', body)
    with open(os.path.join(site, 'media.html'), 'w', encoding='utf-8', newline='\n') as out:
        out.write(page)
