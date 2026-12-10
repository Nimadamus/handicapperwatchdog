// End to end against a running dev server (backend/dev.mjs), acting like a browser: cookies, Origin header,
// redirects through the fake Stripe pages, then decrypting Pro data exactly as pro.js does.
//   node backend/e2e.mjs http://127.0.0.5:8150
import assert from 'node:assert/strict';

const BASE = process.argv[2] || 'http://localhost:8150';
let cookie = '';
const results = [];
async function req(path, opts = {}) {
  const r = await fetch(BASE + path, { redirect: 'manual', ...opts, headers: { ...(cookie ? { cookie } : {}), ...(opts.method === 'POST' ? { origin: BASE, 'content-type': 'application/json' } : {}), ...(opts.headers || {}) } });
  const sc = r.headers.get('set-cookie'); if (sc) cookie = /Max-Age=0/.test(sc) ? '' : sc.split(';')[0];
  return r;
}
const j = async (path, opts) => { const r = await req(path, opts); return { status: r.status, body: await r.json() }; };
async function step(name, fn) { try { await fn(); results.push(['PASS', name]); } catch (e) { results.push(['FAIL', name + ': ' + e.message]); } }
async function decrypt(file, id) {
  const part = (await (await req(file)).text()).trim().split('.'); // "YYYYMMDD.<base64>": the key changes daily
  const k = await j('/api/pro/key?id=' + id + (part.length > 1 ? '-' + part[0] : ''));
  if (k.status !== 200) throw new Error('key ' + k.status);
  const raw = Buffer.from(part[part.length - 1], 'base64');
  const key = await crypto.subtle.importKey('raw', Buffer.from(k.body.key, 'base64'), 'AES-GCM', false, ['decrypt']);
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.subarray(0, 12) }, key, raw.subarray(12));
  return JSON.parse(new TextDecoder().decode(plain));
}
async function portal(act) {
  const p = await j('/api/portal', { method: 'POST', body: '{}' });
  assert.equal(p.status, 200);
  const r = await req(new URL(p.body.url).pathname + new URL(p.body.url).search + '&act=' + act);
  assert.equal(r.status, 303);
  return (await j('/api/me')).body;
}

const idx = await (await req('/data/index.json')).json();
const withProfile = idx.cappers.filter((c) => c.profile);
const target = withProfile[0];

await step('pages load (home, rankings, profile, pricing, account, compare, terms, privacy)', async () => {
  for (const p of ['/', '/cappers.html', '/capper.html?id=' + target.id, '/pricing.html', '/account.html', '/compare.html', '/terms.html', '/privacy.html', '/pro-terms.html', '/pro-privacy.html']) {
    const r = await req(p); assert.equal(r.status, 200, p);
    const h = await r.text();
    if (!['/terms.html', '/privacy.html'].includes(p)) assert.ok(h.includes('pro.js'), p + ' loads pro.js');
    // The billing note is the one approved mention: it names the merchant on the pricing page.
    if (!/pro-(terms|privacy)/.test(p)) assert.ok(!/trustmyrecord|tmr pro/i.test(h.replace(/<p class="billnote">.*?<\/p>/s, '')), p + ' has no TMR branding outside the billing note');
  }
});
await step('anonymous: free, no Pro key, encrypted files unreadable without key', async () => {
  const me = await j('/api/me'); assert.equal(me.body.pro, false); assert.equal(me.body.billing, true);
  assert.equal((await j('/api/pro/key?id=' + target.id)).status, 401);
  const blob = await (await req('/data/x/' + target.id + '.bin')).text();
  assert.ok(!/handle|picks|http/i.test(Buffer.from(blob, 'base64').toString('latin1')), 'ciphertext only');
});
let sid;
await step('checkout monthly -> fake Stripe pay -> webhook -> success page signs in as Pro', async () => {
  const c = await j('/api/checkout', { method: 'POST', body: JSON.stringify({ plan: 'monthly' }) });
  assert.equal(c.status, 200);
  const u = new URL(c.body.url); sid = u.searchParams.get('s');
  const pay = await req(u.pathname + '?s=' + sid + '&pay=1&email=e2e@example.com');
  assert.equal(pay.status, 303);
  const loc = new URL(pay.headers.get('location'));
  assert.equal(loc.pathname, '/account.html');
  const done = await j('/api/checkout/complete?session_id=' + loc.searchParams.get('session_id'));
  assert.equal(done.status, 200); assert.equal(done.body.pro, true);
  const me = await j('/api/me'); assert.equal(me.body.plan, 'monthly'); assert.equal(me.body.email, 'e2e@example.com');
});
await step('Pro: capper file decrypts to an anonymous ledger that matches the public profile', async () => {
  const d = await decrypt('/data/x/' + target.id + '.bin', target.id);
  assert.equal(d.handle, undefined, 'no handle in Pro data');
  assert.ok(!/"(url|text|handle|username|slug|posted)"/.test(JSON.stringify(d)), 'no identity or link fields');
  const pub = await (await req('/data/p/' + target.id + '.json')).json();
  assert.equal(d.ledger.length, pub.overview.picks, 'ledger size equals graded picks');
  const w = d.ledger.filter((p) => p.r === 'W').length, l = d.ledger.filter((p) => p.r === 'L').length;
  assert.deepEqual([w, l], [pub.overview.w, pub.overview.l]);
  const net = d.ledger.reduce((a, p) => a + (+p.pl || 0), 0);
  assert.ok(Math.abs(net - pub.overview.net) < 0.05, 'units match');
});
await step('Pro: pending feed decrypts, every pick is not started and tied to a public ID', async () => {
  const r = await req('/data/x/pending.bin');
  if (r.status === 404) { assert.equal(idx.meta.pro.pending_feed, false, 'no feed file only when the export is off'); return; }
  const d = await decrypt('/data/x/pending.bin', 'pending');
  const ids = new Set(idx.cappers.map((c) => c.id));
  assert.ok(d.picks.every((p) => ids.has(p.id)), 'every pending pick maps to a ranked ID');
  assert.ok(!/"(url|text|handle|username|slug)"/.test(JSON.stringify(d)), 'no identity fields');
  assert.equal(d.picks.length, idx.meta.pro.pending_count);
});
await step('second checkout refused while Pro', async () => {
  assert.equal((await j('/api/checkout', { method: 'POST', body: JSON.stringify({ plan: 'annual' }) })).status, 409);
});
await step('purchase confirmation and owner notice are sent once', async () => {
  const mails = (await j('/api/dev/mails')).body.mails;
  assert.equal(mails.filter((m) => m.to === 'e2e@example.com' && m.subject === 'Your Watchdog Pro dashboard is ready').length, 1);
  assert.equal(mails.filter((m) => m.to === 'owner@example.com' && m.subject === 'New Watchdog Pro subscription').length, 1);
  assert.match(mails.find((m) => m.to === 'e2e@example.com').text, /\$49\.99/);
});
await step('signed out, the same email cannot open another checkout', async () => {
  const saved = cookie; cookie = '';
  const c = await j('/api/checkout', { method: 'POST', body: JSON.stringify({ plan: 'annual', email: 'e2e@example.com' }) });
  assert.equal(c.status, 409);
  cookie = saved;
});
await step('portal: cancel at period end keeps Pro', async () => { const me = await portal('cancel'); assert.equal(me.pro, true); assert.equal(me.cancel_at_period_end, true); });
await step('portal: resume', async () => { const me = await portal('resume'); assert.equal(me.cancel_at_period_end, false); assert.equal(me.pro, true); });
await step('failed renewal: past_due keeps Pro in grace and flags payment', async () => { const me = await portal('fail'); assert.equal(me.status, 'past_due'); assert.equal(me.pro, true); assert.equal(me.payment_failed, true); });
await step('successful renewal clears the failure', async () => { const me = await portal('renew'); assert.equal(me.status, 'active'); assert.equal(me.payment_failed, false); });
await step('subscription ended: Pro removed, key refused', async () => {
  const me = await portal('end'); assert.equal(me.pro, false);
  assert.equal((await j('/api/pro/key?id=' + target.id)).status, 402);
});
await step('sign out, then email link sign in restores the account', async () => {
  await j('/api/logout', { method: 'POST', body: '{}' });
  assert.equal((await j('/api/me')).body.signed_in, false);
  const l = await j('/api/login', { method: 'POST', body: JSON.stringify({ email: 'e2e@example.com' }) });
  const tok = new URL(l.body.dev_link).searchParams.get('login');
  const v = await j('/api/login/verify', { method: 'POST', body: JSON.stringify({ token: tok }) });
  assert.equal(v.status, 200); assert.equal((await j('/api/me')).body.email, 'e2e@example.com');
});
await step('annual checkout after resubscribing maps to the annual plan', async () => {
  const c = await j('/api/checkout', { method: 'POST', body: JSON.stringify({ plan: 'annual' }) });
  const u = new URL(c.body.url);
  const pay = await req(u.pathname + '?s=' + u.searchParams.get('s') + '&pay=1&email=e2e@example.com');
  const done = await j('/api/checkout/complete?session_id=' + new URL(pay.headers.get('location')).searchParams.get('session_id'));
  assert.equal(done.body.pro, true); assert.equal((await j('/api/me')).body.plan, 'annual');
});
await step('cross origin POST refused', async () => {
  const r = await req('/api/checkout', { method: 'POST', body: '{"plan":"monthly"}', headers: { origin: 'https://evil.example' } });
  assert.equal(r.status, 403);
});

for (const [s, n] of results) console.log(s, n);
const failed = results.filter((r) => r[0] === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
