"""Keep sales claims aligned with artifacts available in the current site build."""
from pathlib import Path

def apply_availability(site,ranked):
    site=Path(site)
    contest=(site/'data/x/consensus.bin').is_file()
    for name in ('index.html','pricing.html','top-picks.html','pending-picks.html','top-picks.js','account.js','pricing.js','track.js','conv.js','pro.js'):
        path=site/name
        if not path.is_file():continue
        s=path.read_text(encoding='utf8')
        if name=='pricing.html':
            s=s.replace('on every profile','on profiles with enough graded results')
            s=s.replace('Click any stat row','Click supported stat rows')
            s=s.replace('Handicapper names and links to their public accounts','Handicapper names and public links where available')
        if name in ('top-picks.html','pending-picks.html') and not ranked:
            s=s.replace('<script src="ranked-pending.js"></script>','')
        if not contest:
            for old,new in (
                ('Open contest picks are listed by contest rank and record, without usernames.', 'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'),
                ('Open picks from the top 100 of each sport&rsquo;s public Covers King of Covers contest leaderboard, refreshed about every 30 minutes.', 'Covers contest entries appear only when the source is available.'),
                ('Open picks and consensus from Covers contest leaders','Live pre-game betting board from tracked accounts'),
                ('open contest picks and consensus, ',''),
                ('Pro opens the dashboard, open contest picks, ','Pro opens the dashboard, '),
                ('complete pick logs, open contest picks and a daily dashboard','complete pick logs and a daily dashboard'),
                ('watchlist results and contest consensus','watchlist results'),
                ('Open picks and your watchlist are on your dashboard','Your watchlist is on your dashboard'),
                (' has the open contest picks, your watchlist and its results.', ' has your watchlist and its results.'),
                ('Open contest picks</a>', 'Contest availability</a>'),
                ('<b>Open contest picks</b>', '<b>Covers contest picks currently unavailable</b>'),
                ('Open contest picks depend on Covers availability.', 'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'),
                ('Contest picks depend on Covers availability.', 'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'),
                ('Open picks and consensus from the top 100 of each Covers contest leaderboard</td><td>No</td><td>Yes</td>', 'Covers contest picks and consensus</td><td>No</td><td>Unavailable</td>'),
                ('4. Open contest picks and your dashboard','4. Your dashboard'),
                ('Open picks from the top 100 of each sport&rsquo;s public Covers King of Covers leaderboard, and how many agree on each side.', 'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'),
                ('Open picks from the top 100 of each sport&rsquo;s public Covers King of Covers contest leaderboard, and where they agree. Refreshed about every 30 minutes.', 'Covers contest picks are currently unavailable. These are separate from tracked forum posts.'),
                ('Sign in to a Watchdog Pro account to see the top handicapper picks.', 'Sign in to check your Pro account.'),
                ('Top handicapper picks are part of Watchdog Pro.', 'Review a sample of the contest view below.'),
                ('See plans from $49.99/month','See graded history plans'),
            ):
                s=s.replace(old,new)
        if name=='account.js' and not ranked:  # no pending feed in this build: do not offer it
            s=s.replace(' has the pending picks, your watchlist',' has your watchlist').replace('<a class="btn ghost" href="top-picks.html">Pending picks</a>','')
        if name=='pricing.html' and ranked:
            s=s.replace('Scheduled picks from tracked accounts are available in Pro when eligible picks are published.', 'Monthly and lifetime Pro include eligible ranked picks before scheduled start. Availability varies by sport and time.')
        path.write_bytes(s.encode('utf8'))
