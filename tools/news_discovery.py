"""Fetch public leads into an editor's private queue. No publication permissions."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urljoin, urlsplit
import requests
from bs4 import BeautifulSoup

MANUAL_ONLY = {
    'MA news': 'https://massgaming.com/feed/',
    'MA penalties': 'https://massgaming.com/regulations/noncompliance-enforcement-actions/',
}
INDEXES = {
    'PA releases': 'https://gamingcontrolboard.pa.gov/news-and-transparency/press-release',
    'NV releases': 'https://www.gaming.nv.gov/about-us/press-releases-public-statements/',
}


def discover(label, url):
    if INDEXES.get(label) != url:
        raise ValueError('Manual monitoring only')
    response = requests.get(url, timeout=18, allow_redirects=False)
    if response.status_code != 200 or len(response.content) > 5000000:
        raise ValueError('Check response size or status %d' % response.status_code)
    doc = BeautifulSoup(response.content, 'html.parser')
    selector = 'a[href*="/press-release/"]'
    items = [(a['href'], a.get_text(' ', strip=True)) for a in doc.select(selector)]
    leads = {}
    for path, title in items:
        if not path or not title:
            continue
        link = urljoin(url, path)
        target = urlsplit(link)
        if target.scheme == 'https' and target.netloc == urlsplit(url).netloc:
            if label == 'PA releases':
                title = target.path.rstrip('/').split('/')[-1].replace('-', ' ')
            leads[link] = ' '.join(title.split())[:500]
    if not leads:
        raise ValueError('No valid entries. Inspect source manually.')
    return leads


def main():
    folder = Path.home() / '.hwd'
    folder.mkdir(exist_ok=True, mode=0o700)
    failed = False
    with sqlite3.connect(folder / 'news-leads.sqlite') as db:
        db.execute("""CREATE TABLE IF NOT EXISTS leads
            (source TEXT, url TEXT, title TEXT, discovered TEXT,
             PRIMARY KEY(url,title))""")
        for name, url in INDEXES.items():
            try:
                rows = discover(name, url)
            except (requests.RequestException, ValueError) as exc:
                print(name, 'manual check required', exc, file=sys.stderr)
                failed = True
                continue
            before = db.total_changes
            db.executemany('INSERT OR IGNORE INTO leads VALUES (?,?,?,?)',
                           [(name, link, title, datetime.now(timezone.utc).isoformat())
                            for link, title in rows.items()])
            print(name, len(rows), 'found,', db.total_changes-before, 'new or revised')
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
