// node tests/email_typo.test.js : loads pro.js in a minimal fake browser and checks HWD.emailTypo / HWD.checkEmail.
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const noop = () => {};
const el = () => ({ attrs: {}, value: '', innerHTML: '', textContent: '', children: [], style: {},
  setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] == null ? null : this.attrs[k]; },
  appendChild(c) { this.children.push(c); }, focus: noop, addEventListener: noop, querySelector: () => null, querySelectorAll: () => [] });
const doc = { addEventListener: noop, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], createElement: el,
  createTextNode: t => ({ text: t }), cookie: '', readyState: 'complete', body: el(), head: el(), documentElement: el() };
const win = { document: doc, location: { pathname: '/', search: '', hostname: 'localhost', href: 'http://localhost/' }, addEventListener: noop,
  localStorage: { getItem: () => null, setItem: noop, removeItem: noop }, sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
  fetch: () => new Promise(noop), navigator: { userAgent: 'node' }, history: { replaceState: noop }, AbortController, setTimeout, clearTimeout, URL, URLSearchParams, Promise, JSON, Date, Math };
win.window = win; win.self = win;
vm.createContext(win);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'pro.js'), 'utf8'), win);
const t = win.HWD.emailTypo;
const cases = [
  ['Joe@gmail.con', 'joe@gmail.com'], ['joe@gmial.com', 'joe@gmail.com'], ['joe@gmail.co', 'joe@gmail.com'], ['joe@gmal.com', 'joe@gmail.com'],
  ['joe@yaho.com', 'joe@yahoo.com'], ['joe@hotmal.com', 'joe@hotmail.com'], ['joe@outlok.com', 'joe@outlook.com'], ['joe@icloud.co', 'joe@icloud.com'],
  ['joe@gmail.cmo', 'joe@gmail.com'], ['joe@gmail.net', 'joe@gmail.com'], ['joe@comcast.nte', 'joe@comcast.net'],
  ['joe@gamil.com', 'joe@gmail.com'], ['joe@hotmial.com', 'joe@hotmail.com'], ['joe@yahoo.con', 'joe@yahoo.com'],
  ['joe@gmail.com', null], ['joe@yahoo.com', null], ['joe@me.com', null], ['joe@work.com', null], ['joe@acme.co', null],
  ['joe@company.org', null], ['joe@university.edu', null], ['', null], ['nope', null], ['@gmail.con', null], ['joe@', null],
  ['joe@yahoo.ca', null], ['joe@hotmail.ca', null], ['joe@mail.com', null], ['joe@gmx.com', null], ['joe@hotmail.co.uk', null],
];
let bad = 0;
for (const [a, want] of cases) { const got = t(a); if (got !== want) { bad++; console.log('FAIL', JSON.stringify(a), 'got', got, 'want', want); } }
// checkEmail: first submit of a typo stops and suggests, second submit of the same text goes through, clean address passes at once
const inp = el(), note = el(); inp.value = 'joe@gmail.con';
assert.strictEqual(win.HWD.checkEmail(inp, note), false, 'first typo submit must stop');
assert.ok(note.children.some(c => c.textContent === 'joe@gmail.com'), 'suggestion link shown');
assert.strictEqual(win.HWD.checkEmail(inp, note), true, 'second submit keeps what was typed');
const ok = el(); ok.value = 'joe@gmail.com'; assert.strictEqual(win.HWD.checkEmail(ok, el()), true, 'clean address passes');
console.log(bad ? bad + ' of ' + cases.length + ' cases FAILED' : 'email_typo: ' + cases.length + ' cases + 4 checkEmail asserts PASS');
process.exit(bad ? 1 : 0);
