// node tests/picks_page.test.js               fixed example data: which picks the page lists, its totals and its failure message
// node tests/picks_page.test.js <site_dir>    the same page on a full data copy (data/index.json + data/p/*.json of the SAME build)
// A local build refreshes index.json but only some profiles, so its newest picks can be missing. That is reported as STALE DATA, not as a page fault.
const A = require('assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const code = fs.readFileSync(path.join(__dirname, '..', 'picks.js'), 'utf8');
async function page(read) {
  const els = { picksRoot: { innerHTML: '' }, pkBody: { innerHTML: '', className: '' } };
  let open = 0, last = Date.now();
  const fetch = async (u) => { open++; const d = read(u.split('?')[0]); await null; open--; last = Date.now(); return { ok: d !== null, json: async () => d }; };
  vm.runInNewContext(code, { document: { getElementById: (id) => els[id] || null }, fetch, AbortController, setTimeout, clearTimeout, Date, Math, String, Object, console });
  for (let i = 0; i < 600 && (/^$/.test(els.pkBody.innerHTML) || open || Date.now() - last < 60); i++) await new Promise((r) => setTimeout(r, 50));
  return els.pkBody.innerHTML;
}
const rowsOf = (h) => ((h.match(/<tbody>.*<\/tbody>/s) || [''])[0].match(/<tr>/g) || []).length;

(async () => {
  const dir = process.argv[2];
  if (dir) {
    const read = (u) => { const p = path.join(dir, u); return fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : null; };
    const h = await page(read), n = rowsOf(h);
    if (!n) {
      const est = read('data/index.json').cappers.filter((r) => r.profile && r.tier === 'established' && r.last_pick).sort((a, b) => b.last_pick.localeCompare(a.last_pick)).slice(0, 40);
      const newest = est.map((r) => ((read('data/p/' + r.id + '.json') || {}).ledger || []).reduce((m, g) => (g.d > m ? g.d : m), '')).sort().pop();
      console.log(newest < new Date(Date.parse(est[0].last_pick) - 2 * 864e5).toISOString().slice(0, 10)
        ? 'STALE DATA: the index runs to ' + est[0].last_pick + ' but the profile files end ' + (newest || 'nowhere') + '. Use data from one complete build.' : 'FAIL: no rows on current data');
      process.exit(1);
    }
    A(!/pending/i.test(h)); console.log('picks page:', n, 'rows |', h.match(/<p class="muted small">(.*?)<\/p>/)[1], '\nPASS'); return;
  }
  const c = (id, x) => ({ id, name: 'N' + id, profile: 1, tier: 'established', last_pick: '2026-12-06', units: 5, picks: 200, w: 110, l: 90, p: 0, ...x });
  const g = (d, r, pl, x) => ({ d, r, pl, sp: 'NBA', pk: 'Heat +1.5', m: 'Heat @ Pacers', o: -110, f: '101-99', ...x });
  const data = {
    'data/index.json': { cappers: [c('a'), c('b'), c('small', { tier: 'developing' }), c('old', { last_pick: '2026-10-01' })] },
    'data/p/a.json': { ledger: [g('2026-12-06', 'W', 0.91), g('2026-12-04', 'L', -1), g('2026-12-03', 'W', 9)] },
    'data/p/b.json': { ledger: [g('2026-12-05', 'P', 0, { pk: '<b>x</b>' })] },
    'data/p/none.json': { ledger: [] }, 'data/p/small.json': { ledger: [g('2026-12-06', 'W', 50)] }, 'data/p/old.json': { ledger: [g('2026-12-06', 'W', 50)] },
  };
  const h = await page((u) => (u in data ? data[u] : null));
  A.equal(rowsOf(h), 3);                                                  // graded, last two days, established accounts only
  A(/3 graded picks from 2 established records/.test(h), h.slice(0, 300)); // only accounts that have a row are counted
  A(/Together: 1-1-1, −0\.09 units/.test(h));
  A(!/Still open|<b>x<\/b>/.test(h) && h.includes('&lt;b&gt;x'));
  data['data/index.json'].cappers.push(c('none'), c('gone'));
  data['data/p/a.json'].ledger.push(g('2026-12-06', null, 0, { pk: 'Still open' }));
  const partial = await page((u) => (u in data ? data[u] : null));
  A.equal(rowsOf(partial), 1); // only b has a complete ledger
  A(partial.includes('3 of 4 profiles could not load') && partial.includes('Combined totals withheld'));
  A(!/Still open|Together:/.test(partial));
  A(/could not be loaded/.test(await page(() => null)));                  // a failed load says so
  console.log('picks page: ok');
})().catch((e) => { console.error(e); process.exit(1); });
