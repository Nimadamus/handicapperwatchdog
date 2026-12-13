"""Check the generated edition and the complete claim-to-source mapping."""
import csv
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


def verify(root):
    doc = json.loads(Path('content/sportsbooks.json').read_bytes())
    justbet = json.loads(Path('content/justbet.json').read_bytes())
    rows = []
    matrix = BeautifulSoup((root / 'comparison/index.html').read_bytes(), 'html.parser')
    for i, book in enumerate(doc['books'] + [justbet]):
        path = 'justbet.html' if book is justbet else book['slug'] + '/index.html'
        html = BeautifulSoup((root / path).read_bytes(), 'html.parser')
        assert book['checked'] in html.get_text() and not html.select('a[href*="aff="]')
        for n, src in enumerate(book['sources'], 1):
            assert html.select_one(f'#citation-{n} a')['href'] == src['url']
        for section in book['sections']:
            for ref in section['references']:
                assert html.select_one(f'a[href="#citation-{ref}"]')
            rows.append([book['name'], section['title'], section['basis'], book['checked_iso'],
                         ' '.join(section['body']), *[book['sources'][r-1]['url'] for r in section['references']]])
        if book['kind'] != 'review':
            continue
        for j, key in enumerate(doc['compare_keys']):
            cell = matrix.select_one(f'[data-topic="{j}"] [data-book="{i}"]')
            assert cell.p.get_text() == book['compare'][key]
            assert cell.small.get_text() == book['checked']
            links = [a['href'] for a in cell.select('.sb-refs a')]
            refs = book['references'][key]
            assert links == ([f"../{book['slug']}/#citation-{n}" for n in refs] or ['../how-we-score/'])
            assert all(html.find(id=urlsplit(link).fragment) for link in links if '#' in link)
            basis = {'Consumer checkpoint': 'Editorial assessment', 'Editorial score': 'Methodology'}.get(key, 'Documentary finding')
            rows.append([book['name'], key, basis, book['checked_iso'], cell.p.get_text(),
                         *([book['sources'][r-1]['url'] for r in refs] or ['https://handicapperwatchdog.com/sportsbooks/how-we-score/'])])
    return rows


if __name__ == '__main__':
    rows = verify(Path(sys.argv[1]) / 'sportsbooks')
    if len(sys.argv) > 2:
        with open(sys.argv[2], 'w', encoding='utf-8-sig', newline='') as out:
            writer = csv.writer(out)
            writer.writerow(['Book', 'Topic', 'Basis', 'Checked', 'Finding', 'Source 1', 'Source 2', 'Source 3'])
            writer.writerows(rows)
    print(len(rows), 'review sections and comparison entries checked')
