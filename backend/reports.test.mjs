// node --test backend/reports.test.mjs
// Buyer Reports, Request a Review and the moderation queue, driven through the same handle() production uses.
import test from 'node:test';
import assert from 'node:assert/strict';
import { deflateSync } from 'node:zlib';
import { handle } from './core.mjs';
import { RETENTION, LIMITS, REASONS, plain, hasCard, privateBits, onlyRedacts, cleanImage, publicView, forgetServices } from './reports.mjs';
import { ADMIN_HTML } from './reports-admin.mjs';

const SITE = 'https://handicapperwatchdog.com', API = 'https://api.handicapperwatchdog.com', DAY = 86400;
const KEYS = { BUYER_REPORTS: 'on', REPORTS_KEY: 'reports_key_for_tests_only_0123456789', MODERATOR_KEY: 'moderator_key_for_tests_only' };
const PUBLIC_FIELDS = ['connection', 'corrections', 'disputed', 'id', 'label', 'month', 'name', 'notes', 'plan', 'price', 'published', 'purchase', 'ratings', 'reply', 'service', 'story'];

function memKV() {
  const m = new Map();
  const live = (k) => { const v = m.get(k); if (v && v.exp && v.exp <= Date.now()) { m.delete(k); return null; } return v || null; };
  return { m, get: async (k) => live(k)?.val ?? null, delete: async (k) => { m.delete(k); },
    put: async (k, val, o) => { m.set(k, { val, ttl: o?.expirationTtl || 0, exp: o?.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }); },
    // three keys to a page, so every list has to follow the cursor
    list: async ({ prefix, cursor }) => { const all = [...m.keys()].filter((k) => k.startsWith(prefix) && live(k)).sort(), i = +(cursor || 0); return { keys: all.slice(i, i + 3).map((name) => ({ name })), list_complete: i + 3 >= all.length, cursor: String(i + 3) }; } };
}
function setup(over = {}) {
  forgetServices();
  const env = { KV: memKV(), SITE_URL: SITE, SESSION_SECRET: 's', HWD_PRO_KEY: 'k', STRIPE_SECRET_KEY: 'sk_test_1', STRIPE_WEBHOOK_SECRET: 'w', ...KEYS, ...over };
  const seen = [];
  const deps = { fetch: async (url) => { seen.push(String(url)); return String(url) === SITE + '/data/services.json' ? Response.json({ services: [['alpha-picks', 'Alpha Picks'], ['leans-ai', 'Leans.ai']] }) : new Response('{}', { status: 400 }); } };
  let ip = 0, cookie = '';
  const raw = (method, path, body, headers = {}) => handle(new Request(API + path, { method, headers: { origin: SITE, 'cf-connecting-ip': '10.0.0.' + (++ip), 'content-type': 'application/json', ...headers }, body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body) }), env, deps);
  const post = async (path, body, headers) => { const r = await raw('POST', path, body, headers); return { status: r.status, headers: r.headers, body: await r.json() }; };
  const get = async (path, headers) => { const r = await raw('GET', path, undefined, headers); return { status: r.status, headers: r.headers, body: await r.json() }; };
  const mod = async (method, sub, body, headers = {}) => { const r = await raw(method, '/api/admin/reports' + sub, body, { origin: API, cookie, ...headers }); return { status: r.status, headers: r.headers, body: await r.json() }; };
  const login = async () => { const r = await mod('POST', '/login', { key: KEYS.MODERATOR_KEY }); cookie = r.headers.get('set-cookie').split(';')[0]; return r; };
  const act = async (id, action, more = {}) => { const it = await mod('GET', '/item?id=' + id); return mod('POST', '/act', { id, rev: it.body.rev, action, ...more }); };
  const feed = async () => (await get('/api/reports/public')).body.reports;
  return { env, deps, seen, raw, post, get, mod, login, act, feed, cookie: () => cookie, setCookie: (c) => { cookie = c; } };
}
let count = 0;
const good = (over = {}) => ({ service: 'alpha-picks', purchase: 'canceled', price: '$99 a month', plan: 'VIP', month: '2026-11', connection: 'none', name: 'Sam from Ohio', truth: true, rules: true,
  ratings: { record: 'poor', pricing: 'mixed', cancel: 'good', support: 'na', overall: 'mixed' }, notes: { cancel: 'Canceled in two clicks.' },
  story: `I paid for one month and got four picks a day. Report number ${++count} written for this test.`, ...over });

const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const chunk = (type, data) => { const b = Buffer.concat([Buffer.from(type), Buffer.from(data)]); let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); const out = Buffer.alloc(b.length + 8); out.writeUInt32BE(data.length, 0); b.copy(out, 4); out.writeUInt32BE((c ^ 0xffffffff) >>> 0, b.length + 4); return out; };
const SIG = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
function png(w = 40, h = 30, extra = [], tail = '') { const head = Buffer.alloc(13); head.writeUInt32BE(w, 0); head.writeUInt32BE(h, 4); head.set([8, 2, 0, 0, 0], 8); return Buffer.concat([SIG, chunk('IHDR', head), ...extra, chunk('IDAT', deflateSync(Buffer.alloc((40 * 3 + 1) * 30))), chunk('IEND', ''), Buffer.from(tail)]); }
const seg = (m, data) => { const h = Buffer.from([0xff, m, 0, 0]); h.writeUInt16BE(data.length + 2, 2); return Buffer.concat([h, Buffer.from(data)]); };
const jpeg = (w = 40, h = 30) => Buffer.concat([Buffer.from([0xff, 0xd8]), seg(0xe1, 'Exif\0\0GPS_SECRET_LOCATION and more'), seg(0xfe, 'COMMENT_SECRET'), seg(0xdb, Buffer.alloc(65, 1)), seg(0xc0, Buffer.from([8, h >> 8, h & 255, w >> 8, w & 255, 1, 1, 0x11, 0])),
  seg(0xda, Buffer.from([1, 1, 0, 0, 63, 0])), Buffer.from([1, 2, 0xff, 0, 3, 0xff, 0xd0, 4, 5]), Buffer.from([0xff, 0xd9]), Buffer.from('<script>TRAILER_SECRET</script>')]);
const withProof = (buf = png(), over = {}) => good({ proof: buf.toString('base64'), proof_redacted: true, ...over });

test('off by default: every route is 404 without the switch and both long secrets', async () => {
  for (const over of [{ BUYER_REPORTS: undefined }, { BUYER_REPORTS: 'true' }, { REPORTS_KEY: 'short' }, { MODERATOR_KEY: undefined }]) {
    const t = setup(over);
    for (const p of ['/api/reports', '/api/review-requests', '/api/reports/status', '/api/reports/withdraw']) assert.equal((await t.post(p, good())).status, 404, p);
    assert.equal((await t.get('/api/reports/public')).status, 404);
    for (const p of ['', '/list', '/item?id=x', '/proof?id=x']) assert.equal((await t.mod('GET', p)).status, 404, p);
    assert.equal((await t.mod('POST', '/login', { key: KEYS.MODERATOR_KEY })).status, 404);
    assert.equal(t.env.KV.m.size, 0);
  }
});

test('a good report is stored encrypted, pending, and is nowhere in public', async () => {
  const t = setup(), r = await t.post('/api/reports', withProof(png(), { contact: 'Canary.Contact@Example.com', story: 'CANARYSTORY I paid for a month and the picks arrived late every single day.' }));
  assert.equal(r.status, 200); assert.match(r.body.ref, /^BR-[A-Z2-9]{12}$/); assert.ok(r.body.key.length >= 20);
  const disk = JSON.stringify([...t.env.KV.m]);
  for (const s of ['CANARYSTORY', 'canary.contact', 'Sam from Ohio', '10.0.0.', r.body.key]) assert.ok(!disk.toLowerCase().includes(s.toLowerCase()), s + ' is readable in storage');
  assert.deepEqual(await t.feed(), []);
  assert.equal((await t.post('/api/reports/status', r.body)).body.state, 'pending');
  assert.ok(t.seen.every((u) => u === SITE + '/data/services.json'), 'nothing is sent to any other service');
});

test('records are bound to their own key: a swapped record does not open', async () => {
  const t = setup(), a = (await t.post('/api/reports', good())).body, b = (await t.post('/api/reports', good())).body, m = t.env.KV.m;
  m.set('br:' + a.ref, m.get('br:' + b.ref));
  const quiet = console.error; console.error = () => {};
  try { assert.equal((await t.post('/api/reports/status', { ref: a.ref, key: b.key })).status, 503); } finally { console.error = quiet; }
});

test('the hidden field stores nothing and gives nothing away', async () => {
  const t = setup();
  for (const p of ['/api/reports', '/api/review-requests']) { const r = await t.post(p, { ...good(), website: 'http://spam.example' }); assert.deepEqual([r.status, r.body], [200, { ok: true }]); }
  assert.equal(t.env.KV.m.size, 0);
});

test('bad input is refused with a plain reason and nothing is stored', async () => {
  const t = setup(), R = good().ratings;
  const cases = { service: ['nope', '__proto__', 5, '../x'], purchase: ['x', 'constructor', null], connection: ['', 'toString'], month: ['2099-01', '2026-13', 'Nov', '2001-01'], story: ['too short', 'x'.repeat(2001), { a: 1 }, 'z'.repeat(99999)],
    price: ['x'.repeat(41)], name: ['x'.repeat(25), 'Handicapper Watchdog', 'Official Admin', 'Alpha Picks'], truth: [false, 'true', undefined], rules: [false, 1], contact: ['nope', 'a@b'], ratings: [null, 'x', { ...R, overall: 'na' }, { ...R, record: 5 }, { ...R, pricing: '__proto__' }], notes: [{ record: 'x'.repeat(301) }, { record: ['a'] }],
    proof: ['%%%', Buffer.from('<svg onload=alert(1)>').toString('base64'), 5] };
  for (const [k, list] of Object.entries(cases)) for (const v of list) { const r = await t.post('/api/reports', good({ proof_redacted: true, [k]: v })); assert.equal(r.status, 400, k + ' ' + JSON.stringify(v)?.slice(0, 50)); assert.ok(r.body.error.length < 160 && !/undefined|Error/.test(r.body.error), r.body.error); }
  for (const b of ['[]', 'null', '{', '"x"']) assert.equal((await t.post('/api/reports', b)).status, 400);
  assert.equal((await t.post('/api/reports', good(), { 'content-type': 'text/plain' })).status, 415);
  assert.equal((await t.post('/api/reports', 'x'.repeat(LIMITS.body + 1))).status, 413);
  assert.equal(t.env.KV.m.size, 0);
});

test('only the site itself can send a form', async () => {
  const t = setup();
  for (const origin of ['https://evil.example', 'null', API, SITE + '.evil.example']) assert.equal((await t.post('/api/reports', good(), { origin })).status, 403, origin);
  const none = await handle(new Request(API + '/api/reports', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(good()) }), t.env, t.deps);
  assert.equal(none.status, 403); assert.equal(t.env.KV.m.size, 0);
  assert.equal((await t.post('/api/reports', good())).headers.get('access-control-allow-origin'), SITE);
});

test('rate limits: 3 an hour and 6 a day per connection, one site wide daily cap', async () => {
  let t = setup(); const me = { 'cf-connecting-ip': '1.2.3.4' };
  for (let i = 0; i < LIMITS.hour; i++) assert.equal((await t.post('/api/reports', good(), me)).status, 200);
  assert.equal((await t.post('/api/reports', good(), me)).status, 429);
  assert.equal((await t.post('/api/review-requests', { name: 'New Service', why: 'Please look at them.', connection: 'none' }, me)).status, 429);
  assert.equal((await t.post('/api/reports', good())).status, 200, 'another visitor is not blocked');
  for (const k of [...t.env.KV.m.keys()].filter((k) => k.startsWith('rl:br:h:'))) t.env.KV.m.delete(k);
  for (let i = LIMITS.hour; i < LIMITS.day; i++) assert.equal((await t.post('/api/reports', good(), me)).status, 200);
  for (const k of [...t.env.KV.m.keys()].filter((k) => k.startsWith('rl:br:h:'))) t.env.KV.m.delete(k);
  assert.equal((await t.post('/api/reports', good(), me)).status, 429);
  t = setup();
  for (let i = 0; i < LIMITS.all; i++) assert.equal((await t.post('/api/reports', good())).status, 200);
  assert.equal((await t.post('/api/reports', good())).status, 429);
});

test('the same words cannot be filed twice, even with new spacing and case', async () => {
  const t = setup(), b = good(); assert.equal((await t.post('/api/reports', b)).status, 200);
  assert.equal((await t.post('/api/reports', { ...b, story: '  ' + b.story.toUpperCase().replace(/ /g, '   ') + '!!' })).status, 409);
});

test('markup is removed on the way in, comparisons survive', () => {
  for (const [a, b] of [['<script>alert(1)</script>hi', 'alert(1)hi'], ['<scr<script>ipt>x', 'script>x'], ['<img src=x onerror=alert(1)', 'img src=x onerror=alert(1)'], ['<<b>b onclick=1>x', 'b onclick=1>x'], ['5 < 6 and 7 > 3', '5 < 6 and 7 > 3'], ['a\u202eb\u200b\u0000c', 'abc'], ['a\r\n\r\n\r\n\r\nb', 'a\n\nb'], ['<!--x-->y', 'y']]) assert.equal(plain(a, true), b, a);
  for (const s of ['<<script>script>x', '<a<b<c<i>', '<sv<g/>g onload=x>', '<\u200bscript>x']) assert.ok(!/<[a-z/!?]/i.test(plain(s)), plain(s));
});

test('card numbers are refused outright, other private details are flagged', async () => {
  assert.ok(hasCard('4242 4242 4242 4242') && hasCard('378282246310005') && !hasCard('1234 5678 9012 3456') && !hasCard('2026-11-12 paid 100 200 300'));
  assert.deepEqual(privateBits('mail joe@x.com or 415-555-0123, see joe.com, @joe_bets, 12 Main Street'), ['email address', 'phone number', 'link', 'account handle', 'street address']);
  assert.deepEqual(privateBits('Paid $49.99 on 11/02/2026, won 3-2, got 10 picks at -110. Then 2,500 more.'), []);
  assert.deepEqual([privateBits('I used Leans.ai', 'leans-ai'), privateBits('I used Leans.ai and other.ai', 'leans-ai')], [[], ['link']]);
  const t = setup();
  for (const over of [{ plan: '4242424242424242' }, { notes: { record: 'card 4242-4242-4242-4242' } }]) assert.equal((await t.post('/api/reports', good(over))).status, 400);
});

test('pictures: rebuilt without location data, comments or a hidden payload', () => {
  const p = cleanImage(new Uint8Array(png(40, 30, [chunk('tEXt', 'Comment\0TEXT_SECRET'), chunk('eXIf', 'GPS_SECRET')], '<script>TRAILER_SECRET</script>')));
  const j = cleanImage(new Uint8Array(jpeg()));
  assert.deepEqual([p.type, j.type], ['image/png', 'image/jpeg']);
  for (const x of [p, j]) { const s = Buffer.from(x.bytes).toString('latin1'); assert.ok(!/SECRET|script|Exif/.test(s)); assert.deepEqual(Buffer.from(cleanImage(x.bytes).bytes), Buffer.from(x.bytes)); }
  const bad = [Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'.repeat(2)), Buffer.from('%PDF-1.7 '.repeat(20)), Buffer.from('GIF89a'.repeat(20)), png(7000, 10), png(0, 10), png(6000, 6000), jpeg(7000, 10), png().subarray(0, 70), jpeg().subarray(0, 130), Buffer.concat([SIG, Buffer.from('<html>'.repeat(20))]), Buffer.concat([Buffer.from([0xff, 0xd8, 0xff]), Buffer.from('<html>'.repeat(20))])];
  bad.forEach((b, i) => assert.throws(() => cleanImage(new Uint8Array(b)), /picture/, 'case ' + i));
  // every cut off or damaged version either fails cleanly or gives a readable picture; none crashes or loops
  for (const src of [png(), jpeg()]) for (let i = 0; i < src.length; i++) { const b = Buffer.from(src); b[i] ^= 0xff; for (const v of [b, src.subarray(0, i)]) try { cleanImage(new Uint8Array(v)); } catch (e) { assert.match(e.message, /picture/); } }
});

test('a picture needs the redaction tick and stays under the size cap', async () => {
  const t = setup();
  assert.equal((await t.post('/api/reports', withProof(png(), { proof_redacted: false }))).status, 400);
  assert.equal((await t.post('/api/reports', withProof(Buffer.concat([png(), Buffer.alloc(LIMITS.proof)])))).status, 400);
  assert.equal(t.env.KV.m.size, 0);
});

test('moderator sign in: wrong key, lockout, tampered, expired and foreign sessions', async () => {
  const t = setup();
  for (const p of ['/list', '/item?id=x', '/proof?id=x']) assert.equal((await t.mod('GET', p)).status, 401);
  assert.equal((await t.mod('POST', '/act', { id: 'x' })).status, 401);
  const ok = await t.login(), set = ok.headers.get('set-cookie');
  for (const part of ['HttpOnly', 'Secure', 'SameSite=Strict', 'Path=/api/admin/reports']) assert.ok(set.includes(part));
  assert.ok(!set.includes(KEYS.MODERATOR_KEY)); assert.equal((await t.mod('GET', '/list')).status, 200);
  const c = t.cookie(), [exp, sig] = c.split('=')[1].split('.');
  for (const x of [`hwd_mod=${+exp + 1}.${sig}`, `hwd_mod=${exp}.${'A'.repeat(43)}`, `hwd_mod=1000000000.${sig}`, 'hwd_mod=', c.slice(0, -1)]) assert.equal((await t.mod('GET', '/list', undefined, { cookie: x })).status, 401, x);
  assert.equal((await t.mod('POST', '/act', { id: 'x' }, { origin: SITE })).status, 403, 'not even our own site may act');
  assert.equal((await t.mod('GET', '/list', undefined, { origin: SITE })).headers.get('access-control-allow-origin'), null);
  const other = setup({ MODERATOR_KEY: 'a_different_moderator_key_123' }); other.setCookie(c);
  assert.equal((await other.mod('GET', '/list')).status, 401, 'changing the key signs everyone out');
  const me = { 'cf-connecting-ip': '9.9.9.9' };
  for (let i = 0; i < 8; i++) assert.equal((await t.mod('POST', '/login', { key: 'wrong' }, me)).status, 401);
  assert.equal((await t.mod('POST', '/login', { key: KEYS.MODERATOR_KEY }, me)).status, 429);
});

test('the queue page holds no data, blocks foreign scripts and never writes HTML', async () => {
  const t = setup(); await t.post('/api/reports', good({ story: 'CANARYPAGE this text must not be inside the page shell at all.' }));
  const a = await t.raw('GET', '/api/admin/reports'), b = await t.raw('GET', '/api/admin/reports'), html = await a.text();
  assert.ok(!html.includes('CANARY') && !html.includes('{{NONCE}}'));
  const csp = a.headers.get('content-security-policy');
  assert.match(csp, /default-src 'none'/); assert.match(csp, /frame-ancestors 'none'/); assert.ok(!csp.includes('unsafe')); assert.notEqual(csp, b.headers.get('content-security-policy'));
  assert.match(a.headers.get('x-robots-tag'), /noindex/); assert.equal(a.headers.get('cache-control'), 'no-store');
  assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|localStorage| style="/.test(ADMIN_HTML));
  new Function(ADMIN_HTML.match(/<script[^>]*>([\s\S]*)<\/script>/)[1]);   // parses
});

test('full life: proof, approval with label, public copy, reply, correction, dispute, take down', async () => {
  const t = setup(); await t.login();
  const r = (await t.post('/api/reports', withProof(jpeg(), { contact: 'canary.contact@example.com' }))).body;
  assert.equal((await t.act(r.ref, 'approve', { label: 'evidence', confirm: true })).status, 409, 'no evidence label before a proof review');
  assert.equal((await t.act(r.ref, 'proof_match')).status, 409, 'cannot match a proof nobody opened');
  const img = await t.raw('GET', '/api/admin/reports/proof?id=' + r.ref, undefined, { origin: API, cookie: t.cookie() });
  assert.equal(img.headers.get('content-type'), 'image/jpeg'); assert.match(img.headers.get('content-security-policy'), /sandbox/); assert.equal(img.headers.get('cache-control'), 'no-store');
  assert.ok(!/SECRET/.test(Buffer.from(await img.arrayBuffer()).toString('latin1')));
  assert.equal((await t.act(r.ref, 'proof_match')).status, 200);
  assert.ok(!t.env.KV.m.has('brp:' + r.ref), 'the picture is gone as soon as it is judged');
  for (const bad of [{ label: 'evidence' }, { label: 'verified', confirm: true }, { confirm: true }, { label: 'toString', confirm: true }]) assert.equal((await t.act(r.ref, 'approve', bad)).status, 400);
  assert.deepEqual(await t.feed(), []);
  assert.equal((await t.act(r.ref, 'approve', { label: 'evidence', confirm: true })).body.state, 'approved');
  let [p] = await t.feed();
  assert.deepEqual(Object.keys(p).sort(), PUBLIC_FIELDS); assert.equal(p.label, 'evidence'); assert.ok(!JSON.stringify(p).includes(r.ref), 'the private reference stays private');
  assert.equal((await t.act(r.ref, 'seller_reply', { text: 'We refunded this buyer.' })).status, 400);
  assert.equal((await t.act(r.ref, 'seller_reply', { text: 'Call me at 415-555-0123', confirm: true })).status, 400);
  assert.equal((await t.act(r.ref, 'seller_reply', { text: 'We refunded <b>this</b> buyer.', confirm: true })).status, 200);
  assert.equal((await t.act(r.ref, 'dispute_open')).status, 200);
  assert.equal((await t.act(r.ref, 'correct', { text: 'The buyer asked us to change the label.', label: 'firsthand' })).status, 200);
  [p] = await t.feed();
  assert.deepEqual([p.reply.text, p.disputed, p.label, p.corrections.length], ['We refunded this buyer.', true, 'firsthand', 1]);
  assert.equal((await t.act(r.ref, 'dispute_close')).status, 200); assert.equal((await t.feed())[0].disputed, false);
  assert.equal((await t.act(r.ref, 'unpublish')).body.state, 'pending'); assert.deepEqual(await t.feed(), []);
  assert.equal((await t.act(r.ref, 'approve', { label: 'evidence', confirm: true })).status, 200); assert.equal((await t.feed())[0].id, p.id, 'the public id is stable');
  const log = (await t.mod('GET', '/item?id=' + r.ref)).body.log;
  assert.deepEqual(log.map((x) => x.action), ['submitted', 'proof viewed', 'proof_match', 'approve', 'seller_reply', 'dispute_open', 'correct', 'dispute_close', 'unpublish', 'approve']);
  assert.ok(!JSON.stringify(log).includes('canary'));
});

test('the moderator can only take words out, and private details must go before approval', async () => {
  const o = 'I paid Joe at joe@x.com and lost.';
  for (const e of [o, 'I paid Joe at [removed] and lost.', '[removed]', 'I paid [removed] at [removed] and lost.']) assert.ok(onlyRedacts(o, e), e);
  for (const e of ['I paid Joe and lost.', 'I paid Joe at [removed] and won.', 'Great! [removed]', '[removed] lost. Good service.', 'lost[removed]Joe', o + ' ok', '']) assert.ok(!onlyRedacts(o, e), e);
  const t = setup(); await t.login();
  const story = 'The owner told me to write to joe@example.com for a refund and nobody answered me.', r = (await t.post('/api/reports', good({ story }))).body;
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true })).status, 409);
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true, edits: { story: 'Everything was great.' } })).status, 400);
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true, edits: { state: 'approved' } })).status, 400);
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true, edits: { story: story.replace('joe@example.com', '[removed]') } })).status, 200);
  assert.ok(!JSON.stringify(await t.feed()).includes('joe@'));
});

test('questions go back and forth in private; a new picture must be opened again', async () => {
  const t = setup(); await t.login(); const r = (await t.post('/api/reports', withProof())).body;
  await t.raw('GET', '/api/admin/reports/proof?id=' + r.ref, undefined, { origin: API, cookie: t.cookie() });
  assert.equal((await t.post('/api/reports/reply', { ...r, text: 'Nobody asked.' })).status, 409);
  assert.equal((await t.act(r.ref, 'request_info', { text: 'Which month did you cancel?' })).body.state, 'needs_info');
  assert.equal((await t.post('/api/reports/status', r)).body.thread[0].text, 'Which month did you cancel?');
  const a = await t.post('/api/reports/reply', { ...r, text: 'CANARYANSWER in November.', proof: jpeg().toString('base64'), proof_redacted: true });
  assert.equal(a.body.state, 'pending');
  assert.equal((await t.act(r.ref, 'proof_match')).status, 409, 'the new picture has not been opened');
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true })).status, 200);
  assert.ok(!JSON.stringify(await t.feed()).includes('CANARY')); assert.ok(!t.env.KV.m.has('brp:' + r.ref));
});

test('rejecting needs a reason, the buyer sees it, and staff reports cannot be approved', async () => {
  const t = setup(); await t.login(); const r = (await t.post('/api/reports', withProof(png(), { connection: 'staff' }))).body;
  assert.equal((await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true })).status, 409);
  assert.equal((await t.act(r.ref, 'reject')).status, 400);
  assert.equal((await t.act(r.ref, 'reject', { reason: 'commercial' })).status, 200);
  assert.ok(!t.env.KV.m.has('brp:' + r.ref));
  assert.equal((await t.post('/api/reports/status', r)).body.reason, REASONS.commercial);
  for (const a of ['approve', 'seller_reply', 'correct', 'unpublish', 'request_info', 'dispute_open']) assert.equal((await t.act(r.ref, a, { label: 'firsthand', confirm: true, text: 'Some text here' })).status, 409, a);
  assert.equal((await t.act(r.ref, 'constructor')).status, 400);
  assert.equal((await t.act(r.ref, 'reopen')).body.state, 'pending');
});

test('two moderators: the second, older screen is refused', async () => {
  const t = setup(); await t.login(); const r = (await t.post('/api/reports', good())).body, rev = (await t.mod('GET', '/item?id=' + r.ref)).body.rev;
  assert.equal((await t.mod('POST', '/act', { id: r.ref, rev, action: 'request_info', text: 'A question' })).status, 200);
  assert.equal((await t.mod('POST', '/act', { id: r.ref, rev, action: 'approve', label: 'firsthand', confirm: true })).status, 409);
  assert.deepEqual(await t.feed(), []);
});

test('the buyer can withdraw at any stage; a wrong key does nothing', async () => {
  const t = setup(); await t.login(); const b = withProof(png(), { contact: 'canary@example.com' }), r = (await t.post('/api/reports', b)).body, o = (await t.post('/api/reports', good())).body;
  await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true }); await t.act(o.ref, 'approve', { label: 'firsthand', confirm: true });
  for (const x of [{ ref: r.ref, key: 'nope' }, { ref: r.ref, key: o.key }, { ref: r.ref }, { ref: 'br:' + r.ref, key: r.key }, {}]) for (const p of ['status', 'withdraw', 'reply']) assert.equal((await t.post('/api/reports/' + p, x)).status, 404);
  assert.equal((await t.feed()).length, 2);
  assert.equal((await t.post('/api/reports/withdraw', r)).body.state, 'deleted');
  const left = await t.feed(); assert.equal(left.length, 1);
  for (const p of ['br:', 'brc:', 'brp:']) assert.ok(!t.env.KV.m.has(p + r.ref), p);
  assert.equal(t.env.KV.m.get('brpub:' + r.ref).val, '{"gone":true}');
  assert.equal((await t.post('/api/reports/status', r)).status, 404);
  assert.equal((await t.post('/api/reports', b)).status, 200, 'they may file it again');
});

test('retention: every private record has an end date', async () => {
  const t = setup(); await t.login(); const r = (await t.post('/api/reports', withProof(png(), { contact: 'a@example.com' }))).body, m = t.env.KV.m;
  const days = (k) => Math.round(m.get(k).ttl / DAY);
  assert.deepEqual([days('br:' + r.ref), days('brp:' + r.ref), days('brc:' + r.ref)], [RETENTION.undecided, RETENTION.proof, RETENTION.undecided + RETENTION.contactAfterDecision]);
  for (const [k, v] of m) assert.ok(v.ttl > 0, k + ' never expires');
  await t.act(r.ref, 'reject', { reason: 'unclear' });
  assert.deepEqual([days('br:' + r.ref), days('brc:' + r.ref)], [RETENTION.rejected, RETENTION.contactAfterDecision]);
  await t.act(r.ref, 'reopen'); assert.equal(days('br:' + r.ref), RETENTION.undecided);
  await t.act(r.ref, 'approve', { label: 'firsthand', confirm: true }); assert.equal(m.get('br:' + r.ref).ttl, 0);
  assert.ok([...m.keys()].filter((k) => k.startsWith('brlog:')).every((k) => days(k) === RETENTION.audit));
  const q = (await t.post('/api/review-requests', { name: 'Zed Picks', why: 'Please look at them.', connection: 'none' })).body; assert.equal(days('rq:' + q.ref), RETENTION.request);
});

test('Request a Review: private, points to an existing review, never makes a page', async () => {
  const t = setup(); await t.login();
  const b = { name: 'Zed Picks', link: 'https://zed.example/me', sells: 'NFL picks', why: 'CANARYWHY they post records I cannot check.', connection: 'none', contact: 'canary@example.com' };
  assert.deepEqual((await t.post('/api/review-requests', { ...b, name: 'ALPHA  picks' })).body, { error: 'We already review Alpha Picks.', existing: 'alpha-picks' });
  for (const over of [{ name: '' }, { why: 'x' }, { link: 'javascript:alert(1)' }, { link: 'zed' }, { connection: 'x' }, { contact: 'x' }]) assert.equal((await t.post('/api/review-requests', { ...b, ...over })).status, 400, JSON.stringify(over));
  const r = await t.post('/api/review-requests', b); assert.match(r.body.ref, /^RQ-/); await t.post('/api/review-requests', b);
  assert.ok(!JSON.stringify([...t.env.KV.m]).includes('CANARY')); assert.deepEqual(await t.feed(), []);
  const list = (await t.mod('GET', '/list')).body.requests; assert.deepEqual(list.map((x) => x.asked_before).sort(), [0, 1]);
  assert.equal((await t.mod('POST', '/act', { id: r.body.ref, action: 'delete' })).status, 200); assert.equal((await t.mod('GET', '/list')).body.requests.length, 1);
});

test('LEAK TEST: with reports in every state, no public answer holds one private word', async () => {
  const t = setup(); await t.login(); const refs = {}, words = [];
  for (const s of ['pending', 'needs_info', 'approved', 'rejected', 'unpublished', 'withdrawn', 'deleted']) {
    const w = 'CANARY' + s.toUpperCase().replace('_', ''); if (s !== 'approved') words.push(w);
    const r = (await t.post('/api/reports', withProof(png(), { story: `${w} I paid for one month and it did not go as it was sold to me.`, name: w.slice(0, 20), contact: w + 'mail@example.com', notes: { record: w + ' note' } }))).body; refs[s] = r; words.push(r.ref, r.key, w.toLowerCase() + 'mail');
  }
  await t.act(refs.needs_info.ref, 'request_info', { text: 'CANARYQUESTION for the buyer' }); await t.act(refs.rejected.ref, 'reject', { reason: 'unclear' });
  await t.act(refs.approved.ref, 'request_info', { text: 'CANARYQUESTION again' }); await t.post('/api/reports/reply', { ...refs.approved, text: 'CANARYANSWER' });
  for (const s of ['approved', 'unpublished', 'withdrawn', 'deleted']) assert.equal((await t.act(refs[s].ref, 'approve', { label: 'firsthand', confirm: true })).status, 200);
  assert.equal((await t.feed()).length, 4);
  await t.act(refs.unpublished.ref, 'unpublish'); await t.post('/api/reports/withdraw', refs.withdrawn); await t.act(refs.deleted.ref, 'delete');
  await t.post('/api/review-requests', { name: 'CANARYREQUEST', why: 'CANARYREQUEST please look at this', connection: 'none', contact: 'canaryrequest@example.com' });
  words.push('CANARYQUESTION', 'CANARYANSWER', 'CANARYREQUEST', '10.0.0.', KEYS.REPORTS_KEY, KEYS.MODERATOR_KEY, '"rev"', '"proof"', '"lock"');
  const pub = (await t.feed()); assert.equal(pub.length, 1); assert.deepEqual(Object.keys(pub[0]).sort(), PUBLIC_FIELDS); assert.match(pub[0].story, /^CANARYAPPROVED/);
  const src = (await import('node:fs')).readFileSync(new URL('./core.mjs', import.meta.url), 'utf8') + (await import('node:fs')).readFileSync(new URL('./reports.mjs', import.meta.url), 'utf8');
  const paths = new Set([...src.matchAll(/'(\/api\/[a-z0-9/_-]+)'/gi)].map((m) => m[1]).concat('/api/reports', '/api/reports/', '/api/reports/' + refs.pending.ref, '/api/reports/public/', '/api/reports/pending', '/api/reports/public?state=pending', '/api/admin/reports', '/api/admin/reports/list', '/api/admin/reports/item?id=' + refs.pending.ref, '/api/admin/reports/proof?id=' + refs.pending.ref, '/API/admin/reports/list', '/api//admin/reports/list', '/api/admin/reports%2Flist'));
  assert.ok(paths.size > 25, 'found ' + paths.size);
  const quiet = console.error; console.error = () => {};
  try { for (const p of paths) for (const method of ['GET', 'POST', 'HEAD', 'OPTIONS', 'PUT']) {
    const res = await t.raw(method, p, ['POST', 'PUT'].includes(method) ? { ref: refs.pending.ref, id: refs.pending.ref } : undefined), text = await res.text() + JSON.stringify([...res.headers]);
    for (const w of words) assert.ok(!text.toLowerCase().includes(w.toLowerCase()), `${method} ${p} shows ${w}`);
  } } finally { console.error = quiet; }
  // the unencrypted keys hold only published words
  for (const [k, v] of t.env.KV.m) if (!/^(br|brc|brp|rq):/.test(k)) for (const w of words.filter((w) => w.startsWith('CANARY') || w.includes('mail'))) assert.ok(!String(v.val).toLowerCase().includes(w.toLowerCase()), k + ' holds ' + w);
});

test('publicView refuses every record that is not approved and ignores unknown fields', () => {
  const rec = { state: 'approved', pub: 'x', label: 'firsthand', service: 'a', name: 'n', month: 'm', purchase: 'active', ratings: { record: 'good', secret: 'x', overall: 'evil' }, notes: { secret: 'x' }, story: 's', connection: 'none', published_at: 1, contact: 'c', lock: 'l' };
  assert.deepEqual(Object.keys(publicView(rec)).sort(), PUBLIC_FIELDS); assert.deepEqual([publicView(rec).ratings, publicView(rec).notes], [{ record: 'good' }, {}]);
  for (const state of ['pending', 'needs_info', 'rejected', undefined]) assert.equal(publicView({ ...rec, state }), null);
  assert.equal(publicView({ ...rec, label: 'toString' }), null); assert.equal(publicView({ ...rec, pub: '' }), null); assert.equal(publicView(null), null);
});

test('moderator alert: reference, service and queue link only, and a mail failure never loses a report', async () => {
  const t = setup({ BREVO_API_KEY: 'b', MAIL_FROM: 'other@example.com' }), site = t.deps.fetch, mails = [];
  let fail = false;
  t.deps.fetch = async (url, o) => { if (!String(url).includes('brevo')) return site(url, o); mails.push(JSON.parse(o.body)); if (fail) throw new Error('down'); return new Response('{}', { status: 201 }); };
  const a = await t.post('/api/reports', withProof(png(), { contact: 'buyer.private@example.com' }));
  const q = await t.post('/api/review-requests', { name: 'Omega Locks', link: 'https://omega.example/x', why: 'They hide the losing days of March.', connection: 'none', contact: 'asker@example.com' });
  const p = await t.post('/api/review-requests', { name: 'call bob@example.com', why: 'They hide the losing days of April.', connection: 'none' });
  assert.deepEqual([a.status, q.status, p.status], [200, 200, 200]);
  const text = (kind, ref, service) => ({ sender: { email: 'contact@handicapperwatchdog.com', name: 'Handicapper Watchdog' }, to: [{ email: 'contact@handicapperwatchdog.com' }], subject: `New ${kind}: ${ref}`, textContent: `Reference: ${ref}\nService: ${service}\nQueue: ${API}/api/admin/reports\n` });
  assert.deepEqual(mails, [text('Buyer Report', a.body.ref, 'Alpha Picks'), text('review request', q.body.ref, 'Omega Locks'), text('review request', p.body.ref, 'see the queue')]);
  assert.equal((await t.post('/api/reports', good({ website: 'bot' }))).status, 200);
  assert.equal((await t.post('/api/reports', good({ truth: false }))).status, 400);
  assert.equal(mails.length, 3);   // a bot or a refused form sends nothing
  fail = true;
  const b = await t.post('/api/reports', good());
  assert.equal(b.status, 200);
  assert.equal(mails.length, 4);
  await t.login();
  assert.equal((await t.mod('GET', '/item?id=' + b.body.ref)).status, 200);
});

test('service list down: the form pauses, stores nothing', async () => {
  const t = setup(); t.deps.fetch = async () => { throw new Error('down'); };
  assert.equal((await t.post('/api/reports', good())).status, 503); assert.equal(t.env.KV.m.size, 0);
});
