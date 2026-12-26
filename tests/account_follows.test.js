// node tests/account_follows.test.js <site_dir_with_data/index.json>: runs account.js signed in with 3 followed ids
// (2 real from the index, 1 unknown) and checks the "Records you follow" cards: 2 cards, unknown id skipped, no pending.
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[2], idx = JSON.parse(fs.readFileSync(path.join(dir, 'data/index.json'), 'utf8'));
const est = idx.cappers.filter(c => c.tier === 'established' && c.profile).slice(0, 2);
const els = {}; const mk = id => (els[id] = els[id] || { id, innerHTML: '', onchange: null, onclick: null, checked: false, appendChild() {} });
const box = mk('acct');
const document = { getElementById: id => (id === 'acct' ? box : (box.innerHTML.indexOf('id="' + id + '"') >= 0 ? mk(id) : null)), createElement: () => mk('x' + Math.random()), querySelector: () => null, querySelectorAll: () => [] };
const fetch = u => Promise.resolve({ ok: true, json: () => Promise.resolve(u.startsWith('data/index.json') ? idx : {}) });
const HWD = { api: 'x', ready: Promise.resolve({ api: true, signed_in: true, email: 'a@b.co', pro: true, follows: 3, digest: true, status: 'active' }),
  follows: () => Promise.resolve([est[0].id, est[1].id, 'nope000000']), returnTo: () => null, clearReturn() {}, digest() {}, logout() {}, billing() {} };
const ctx = { document, fetch, HWD, window: {}, location: { search: '', pathname: '/account.html' }, history: { replaceState() {} }, URLSearchParams, Date, Math, String, console, setTimeout };
ctx.window = ctx; ctx.window.HWD = HWD;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'account.js'), 'utf8'), ctx);
setTimeout(() => {
  const h = (els.fw || {}).innerHTML || '', n = (h.match(/border-radius:10px/g) || []).length;
  const ok = n === 2 && h.includes('Records you follow') && h.includes(est[0].u || est[0].id) && !/pending/i.test(h.replace('never a pick before its game', ''));
  console.log('cards', n, ok ? 'PASS' : 'FAIL'); process.exit(ok ? 0 : 1);
}, 500);
