"""One ROI rule on every computed page: units / (wins + losses), pushes out, unpriced picks count in the record.
Runs the real code of build.py and dashboard.js on the same rows.   python tests/roi_rule_test.py"""
import json, os, random, re, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); os.chdir(ROOT)
import build

JS = r"""
const fs = require('fs'), src = fs.readFileSync('dashboard.js', 'utf8'), rows = JSON.parse(fs.readFileSync(0, 'utf8'));
const cut = (n) => { const i = src.indexOf('  function ' + n + '('); let d = 0, j = src.indexOf('{', i); for (let k = j; ; k++) { if (src[k] === '{') d++; if (src[k] === '}' && !--d) return src.slice(i, k + 1); } };
const el = { innerHTML: '' }, S = { follows: [], by: {}, opened: {}, shown: 0 }, THEAD = '';
const run = (x) => { const f = new Function('filtered', '$', 'S', 'THEAD', 'rec', 'cls', 'sg', 'cells',
    cut('tally') + '\n' + cut('paintRows') + '\npaintRows();');
  f(() => x, () => el, S, THEAD, (w, l, p) => [w, l, p].join('-'), () => '', (v, d, s) => v.toFixed(6) + s, () => ''); const m = /ROI (-?[\d.]+)%/.exec(el.innerHTML); return m ? +m[1] : null; };
console.log(JSON.stringify({ dash: run(rows), push: run(rows.filter(r => r.result === 'P')) }));
"""


def main():
    random.seed(8)
    hist = []
    for i in range(400):
        res = random.choice(['won', 'lost', 'won', 'push'])
        odds = random.choice([-150, -110, 120, 130, 140, None])
        pl = 0 if odds is None or res == 'push' else -1 if res == 'lost' else round(100 / -odds if odds < 0 else odds / 100, 4)
        hist.append({'result': res, 'odds': odds, 'risk': 0 if odds is None else 1, 'pl': pl, 'sport': 'NFL', 'market': 'Spread', 'pick': 'A -3',
                     'matchup': 'A @ B', 'game': '2026-%02d-%02dT20:00:00Z' % (1 + i // 40, 1 + i % 28), 'posted': '2026-01-01T00:00:00Z'})
    w, l = (sum(h['result'] == k for h in hist) for k in ('won', 'lost'))
    net = sum(h['pl'] for h in hist)
    want = 100 * net / (w + l)
    assert abs(want - 100 * net / sum(h['risk'] for h in hist)) > .1, 'sample does not tell the two rules apart'
    assert build.agg(hist)['roi'] == round(want, 2)
    x = build.profile_extras(hist, {})
    assert x['roi_curve'][-1] == round(want, 1), (x['roi_curve'][-1], want)
    rows = [{'result': h['result'][0].upper(), 'pl': h['pl'], 'stake': h['risk']} for h in hist]
    out = json.loads(subprocess.run(['node', '-e', JS], input=json.dumps(rows), capture_output=True, text=True, encoding='utf-8', check=True).stdout)
    assert abs(out['dash'] - want) < 1e-5, (out, want)
    assert out['push'] is None
    # odds research page: 60 wins, 50 losses, 10 pushes, +6 units is 5.5% (6 / 110), never 5.0% (6 / 120)
    bands = {b[0]: [120, 60, 50, 55.0, 120.0, 6.0] for b in build.PRICE_BANDS}
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + '/research')
        from pathlib import Path
        assert build._write_odds_report(Path(d), {'odds_study': {'bands': bands, 'accts': [[110, 54.5, 50.0, 5.45]] * 60}}, 'x', {}, []) is not False
        page = ''.join(p.read_text(encoding='utf-8') for p in Path(d).rglob('*.html'))
    assert '+5.5%' in page and '+5.0%' not in page
    print('PASS roi rule: build aggregate, ROI over time, dashboard table, odds research; ROI %.2f%%' % want)


main()
