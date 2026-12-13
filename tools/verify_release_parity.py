"""Read-only release check for an editorial RC built on a pinned Pages snapshot.

python tools/verify_release_parity.py ARTIFACT.zip SHA256 STAGED_SITE
Use the digest from the successful production run. This accepts identical sealed
files only, never a separately encrypted refresh or a stale profile cache.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import zipfile


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def paths(site):
    return {p.relative_to(site).as_posix() for p in site.rglob('*') if p.is_file()}


def verify(archive, expected, site):
    sha = hashlib.sha256()
    with archive.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1048576), b''):
            sha.update(chunk)
    require(sha.hexdigest() == expected.removeprefix('sha256:'), 'Wrong Pages archive')
    remaining = paths(site)
    tags = re.compile(rb'<(?:link|meta)\b[^>]*(?:canonical|robots|googlebot)[^>]*>', re.I)
    assets = {'home.css', 'style.css', 'app.js'}
    # Search is an additional static asset, never a replacement data feed.
    search = site / 'site-search.js'
    source = Path(__file__).resolve().parents[1] / search.name
    require(search.is_file() and not search.is_symlink() and
            search.read_bytes().replace(b'\r\n', b'\n') == source.read_bytes().replace(b'\r\n', b'\n'),
            'Expected the release search script')
    assets.add(search.name)
    hashes = {}
    pages = 0
    with zipfile.ZipFile(archive) as z, z.open('artifact.tar') as stream, tarfile.open(fileobj=stream, mode='r|*') as tar:
        for member in tar:
            if member.isdir():
                continue
            name = member.name.removeprefix('./')
            require(member.isfile() and name in remaining, 'Unexpected or missing path: ' + name)
            remaining.remove(name)
            file = site / name
            require(not file.is_symlink() and file.resolve().is_relative_to(site.resolve()), 'Unsafe staging path')
            before = tar.extractfile(member).read()
            after = file.read_bytes()
            if name.endswith('.html'):
                pages += 1
                require(tags.findall(before) == tags.findall(after), 'Metadata changed: ' + name)
                if name.startswith('handicappers/'):
                    # Only the exact shared script insertion is new in Phase 2.
                    if name == 'handicappers/index.html':
                        anchor = b'<header class="top">'
                        insert = b'<script defer src="../site-search.js"></script>'
                    else:
                        anchor = b'</head>'
                        insert = b'<script defer src="site-search.js"></script>\n'
                    expected_page = before if insert in before else before.replace(anchor, insert + anchor, 1)
                    require(after == expected_page, 'Profile changed beyond search: ' + name)
            elif name not in assets:
                require(before == after, 'Protected file differs: ' + name)
            if name.startswith('data/'):
                hashes[name] = digest(after)
    remaining.discard(search.name)
    require(not remaining, 'Extra files: ' + str(sorted(remaining)[:5]))
    doc = json.loads((site / 'data/index.json').read_bytes())
    rows = doc['cappers']
    meta = doc['meta']
    ids = {r['id'] for r in rows}
    graded = {r['id'] for r in rows if r['picks']}
    require(len(ids) == len(rows), 'Duplicate account ID')
    require({f'data/p/{i}.json' for i in ids} == {n for n in hashes if n.startswith('data/p/')}, 'Profile set mismatch')
    logs = {n for n in hashes if re.fullmatch(r'data/x/[0-9a-f]{10}\.bin', n)}
    require(logs == {f'data/x/{i}.bin' for i in graded}, 'Missing or extra sealed account ledgers')
    require(len(logs) == meta['pro']['ledgers'], 'Ledger count mismatch')
    require(all(not r.get('basic') and r['profile'] for r in rows if r['picks']), 'Incomplete graded profile')
    require(sum(r['picks'] for r in rows) == meta['graded_picks'], 'Pick count mismatch')
    return dict(built_at=meta['built_at'], accounts=len(ids), ledgers=len(logs), graded_picks=meta['graded_picks'],
                data_files=len(hashes), pages=pages, archive_sha256=sha.hexdigest(),
                data_sha256=digest(json.dumps(hashes, sort_keys=True).encode()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('sha256')
    parser.add_argument('site', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.sha256, args.site), indent=2))
