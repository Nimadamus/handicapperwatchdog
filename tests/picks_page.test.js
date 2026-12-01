// Runs picks.js against a local snapshot of public data (data/index.json + data/p/*.json) in a fake DOM.
// Usage: node tests/picks_page.test.js <site_dir_with_data>. Asserts the page renders graded rows, no pending rows.
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[2];
const els = {};
const mk = id => (els[id] = els[id] || { id, innerHTML: '', className: '' });
const document = { getElementById: id => (id === 'picksRoot' || els[id] ? mk(id) : (id === 'pkBody' ? mk(id) : null)) };
const fetch = u => {
  const p = path.join(dir, u.split('?')[0]);
  return Promise.resolve(fs.existsSync(p) ? { ok: true, json: () => Promise.resolve(JSON.parse(fs.readFileSync(p, 'utf8'))) } : { ok: false, json: () => Promise.reject(0) });
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'picks.js'), 'utf8'), { document, fetch, Date, Math, String, console });
setTimeout(() => {
  const h = (els.pkBody || {}).innerHTML || '';
  const rows = (h.match(/<tr>/g) || []).length - 1;
  const summary = (h.match(/<p class="muted small">(.*?)<\/p>/) || [])[1] || '';
  const ok = rows > 0 && !/pending/i.test(h) && /established records/.test(summary);
  console.log('rows', rows, '|', summary.replace(/<[^>]+>/g, ''));
  console.log(ok ? 'PASS' : 'FAIL'); process.exit(ok ? 0 : 1);
}, 1500);
