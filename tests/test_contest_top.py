"""python tests/test_contest_top.py   Covers contest pages: picks are read with their game, side and line, and a failed page is tried again."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import contest_top as C

ROW = ('<tr><td>%s</td><td> %s vs. %s </td><td>%s</td><td>%s</td></tr>')
div = lambda xs: ''.join('<div>\n %s\n </div>' % x for x in xs)
mk = lambda xs: ''.join('<div><div data-market-id="1-a">\n%s\n </div></div>' % x for x in xs)
PAGE = '<table><thead><tr><th>Date</th></tr></thead><tbody>' + ROW % ('Dec 7', 'MIA', 'IND', div(['MIA', 'Under']), mk(['MIA +1.5', 'Under 236.5'])) + '</tbody></table>'
assert C.parse_pending(PAGE) == [{'d': 'Dec 7', 'm': 'MIA vs IND', 'pick': 'MIA +1.5', 'side': 'MIA'}, {'d': 'Dec 7', 'm': 'MIA vs IND', 'pick': 'Under 236.5', 'side': 'Under'}]
assert C.parse_pending('<table><tbody></tbody></table>') == []

calls = []


class Page:
    def read(self):
        return b'ok'


def flaky(fails):
    def f(req, timeout):
        calls.append(1)
        if len(calls) <= fails:
            raise TimeoutError()
        return Page()
    return f


C.time.sleep = lambda s: None
C.urllib.request.urlopen = flaky(2)
assert C._get('/x') == 'ok' and len(calls) == 3
calls.clear()
C.urllib.request.urlopen = flaky(9)
try:
    C._get('/x')
    raise SystemExit('a page that always fails must raise')
except TimeoutError:
    assert len(calls) == 3
print('contest_top: ok')
