"""Unified ROI rule across HWD and TMR Watchdog: net units / priced risked units x 100.
Unpriced picks (no posted price and no reference price) count in W-L-P record and sample size,
contribute 0 to units and 0 to risked units, and are excluded from ROI. Rows with 0 priced picks
or thin price coverage (<5 priced or <50% priced) return None (n/a) for ROI.
Runs build.py, analytics.js (via Node), and dashboard.js on the same rows.
  python tests/roi_rule_test.py
"""
import json, os, random, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); os.chdir(ROOT)
import build

JS_DASH = r"""
const fs = require('fs'), src = fs.readFileSync('dashboard.js', 'utf8'), rows = JSON.parse(fs.readFileSync(0, 'utf8'));
const cut = (n) => { const i = src.indexOf('  function ' + n + '('); let d = 0, j = src.indexOf('{', i); for (let k = j; ; k++) { if (src[k] === '{') d++; if (src[k] === '}' && !--d) return src.slice(i, k + 1); } };
const roiStart = src.indexOf('  var roi = function');
const roiEnd = src.indexOf('};', roiStart) + 2;
const roiDecl = src.slice(roiStart, roiEnd);
const run = new Function('rows', cut('tally') + '\n' + roiDecl + '\nconst t = tally(rows); return roi(t.w, t.l, t.net, t.risked, t.n);');
console.log(JSON.stringify({
  dash: run(rows),
  unpricedOnly: run(rows.filter(r => r.stake === 0)),
  pushOnly: run([{ result: 'P', pl: 0, stake: 1 }]),
}));
"""

JS_ANALYTICS = r"""
const HWDA = require('./analytics.js');
const fs = require('fs');
const rows = JSON.parse(fs.readFileSync(0, 'utf8'));
const s = HWDA.summarize(rows);
const thin = HWDA.summarize([
  { r: 'W', o: -110, u: 1, pl: 0.91 },
  { r: 'W', o: -110, u: 1, pl: 0.91 },
  ...Array.from({ length: 10 }, () => ({ r: 'L', o: null, u: 0, pl: 0 })),
]);
console.log(JSON.stringify({ roi: s.roi, risked: s.risked, priced: s.priced, thinRoi: thin.roi }));
"""


def main():
    # 1. Exact SnowsPicks cross-site reconciliation (478-203-1, +54.64u, 593 priced / 682 graded)
    assert build.roi_from(478, 203, 54.64, risked=593, picks=682) == 9.21
    assert round(build.roi_from(478, 203, 54.64, risked=593, picks=682), 1) == 9.2
    # SnowsPicks NBA (81-37, +8.09u, 111 priced / 118 graded) & MLB (27-22, -4.99u, 48 priced / 49 graded)
    assert round(build.roi_from(81, 37, 8.09, risked=111, picks=118), 1) == 7.3
    assert round(build.roi_from(27, 22, -4.99, risked=48, picks=49), 1) == -10.4
    # Unpriced league (UCL: 31-12, 0 priced) -> None (never 0.0%)
    assert build.roi_from(31, 12, 0.0, risked=0, picks=43) is None
    # Thin-price safeguard (<5 priced or <50% priced) -> None
    assert build.roi_from(20, 11, 1.82, risked=2, picks=31) is None
    assert build.roi_from(20, 11, 4.0, risked=10, picks=31) is None

    # 2. Mixed priced, unpriced, reference-priced, and push history across build.py, analytics.js, dashboard.js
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
    risked = sum(h['risk'] for h in hist)
    want = 100 * net / risked
    assert abs(want - 100 * net / (w + l)) > .1, 'sample must distinguish priced-risk from W+L'
    assert build.agg(hist)['roi'] == round(want, 2)
    x = build.profile_extras(hist, {})
    assert x['roi_curve'][-1] == round(want, 1), (x['roi_curve'][-1], want)

    # dashboard.js parity
    dash_rows = [{'result': h['result'][0].upper(), 'pl': h['pl'], 'stake': h['risk']} for h in hist]
    out_dash = json.loads(subprocess.run(['node', '-e', JS_DASH], input=json.dumps(dash_rows), capture_output=True, text=True, encoding='utf-8', check=True).stdout)
    assert abs(out_dash['dash'] - want) < 1e-4, (out_dash, want)
    assert out_dash['unpricedOnly'] is None
    assert out_dash['pushOnly'] == 0.0

    # analytics.js parity
    an_rows = [{'r': h['result'][0].upper(), 'o': h['odds'], 'u': h['risk'], 'pl': h['pl']} for h in hist]
    out_an = json.loads(subprocess.run(['node', '-e', JS_ANALYTICS], input=json.dumps(an_rows), capture_output=True, text=True, encoding='utf-8', check=True).stdout)
    assert abs(out_an['roi'] - round(want, 2)) < 0.02, (out_an, want)
    assert out_an['thinRoi'] is None

    # odds research report: 120 risked, +6 units = +5.0% ROI
    bands = {b[0]: [120, 60, 50, 55.0, 120.0, 6.0] for b in build.PRICE_BANDS}
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + '/research')
        from pathlib import Path
        assert build._write_odds_report(Path(d), {'odds_study': {'bands': bands, 'accts': [[110, 54.5, 50.0, 5.45]] * 60}}, 'x', {}, []) is not False
        page = ''.join(p.read_text(encoding='utf-8') for p in Path(d).rglob('*.html'))
    assert '+5.0%' in page
    print('PASS unified ROI rule: SnowsPicks +9.2%%, build.py + analytics.js + dashboard.js parity, ROI %.2f%%' % want)


main()
