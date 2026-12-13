"""Offline publication and lead isolation checks. Run from repository root."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
import sys
import json
import shutil
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build
import newsroom as desk
from tools import news_discovery as leads


def rejection(root):
    try:
        desk.read_news(root)
    except ValueError:
        return
    raise AssertionError('Unexpected publication')


def preview(root, site):
    # Fixture dates never enter the production content folder.
    shutil.copy(desk.ROOT / 'news.json', root)
    p = root / 'news.json'
    raw = p.read_bytes().replace(b'\r\n', b'\n')
    rows = json.loads(raw)
    rejection(root)
    manifest = dict(approved_sha256=desk.sha256(raw).hexdigest(),
                    published={r['id']: r['checked'] for r in rows})
    (root / 'news-release.json').write_text(json.dumps(manifest))
    desk.write(site, build._document, root)
    feed = ET.parse(site / 'news/feed.xml')
    ids = [i.text.split('#')[1] for i in feed.findall('.//item/link')]
    assert len(ids) == len(set(ids)) == len(rows)
    assert set(ids) == set(manifest['published'])
    p.write_bytes(raw + b' ')
    rejection(root)
    print('Private candidate', manifest['approved_sha256'])


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        site = root / 'site'
        site.mkdir()
        preview(root, site)
    for code, body in [(403, b'Blocked'), (200, b'<html>Challenge</html>'),
                       (200, b'<table><tr><td><a href="https://invalid.example/press-release/a">Offsite</a></td></tr></table>')]:
        with patch.object(leads.requests, 'get', return_value=Mock(status_code=code, content=body)):
            try:
                leads.discover('NV releases', leads.INDEXES['NV releases'])
            except ValueError:
                continue
            raise AssertionError('Invalid discovery result')
    print('News gates and discovery checks passed')
