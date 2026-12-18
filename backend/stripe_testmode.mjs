// Full customer lifecycle against the REAL Stripe API in TEST mode: real objects, real events, test clocks for
// renewals and failures. backend/core.mjs runs here in process with an in-memory KV; real event objects are signed
// with a local secret and delivered to /api/webhook. No mail provider is configured, so nothing is ever sent.
//   STRIPE_TEST_KEY=sk_test_... node backend/stripe_testmode.mjs
// Uses existing active test prices only. No catalog writes. Test customers and clocks are isolated.
import { handle, entitlement } from './core.mjs';

const KEY = process.env.STRIPE_TEST_KEY || '';
if (!/^(sk|rk)_test_/.test(KEY)) { console.error('STRIPE_TEST_KEY must be a test mode key'); process.exit(2); }
const DAY = 86400, T = () => Math.floor(Date.now() / 1000), SITE = 'http://localhost:8150', RUN = Date.now().toString(36);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const enc = (o, p, out = []) => { for (const [k, v] of Object.entries(o)) { if (v === undefined) continue; const n = p ? `${p}[${k}]` : k; if (v && typeof v === 'object') enc(v, n, out); else out.push([n, v]); } return out; };
async function api(method, path, params) {
  const q = params ? new URLSearchParams(enc(params)).toString() : '';
  const r = await fetch('https://api.stripe.com/v1/' + path + (method === 'GET' && q ? '?' + q : ''), { method,
    headers: { authorization: 'Bearer ' + KEY, 'content-type': 'application/x-www-form-urlencoded' }, body: method === 'POST' ? q : undefined });
  const d = await r.json();
  if (!r.ok || d.livemode === true) throw new Error('Sandbox operation refused: HTTP ' + r.status);
  return d;
}

const kv = new Map();
const env = { KV: { get: async (k) => { const v = kv.get(k); return v && (!v.exp || v.exp > Date.now()) ? v.val : null; },
  put: async (k, val, o) => { kv.set(k, { val, exp: o && o.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }); }, delete: async (k) => { kv.delete(k); } },
  SITE_URL: SITE, SESSION_SECRET: 'testmode_session', HWD_PRO_KEY: 'testmode_pro_key', STRIPE_SECRET_KEY: KEY, STRIPE_WEBHOOK_SECRET: 'whsec_testmode',
  DEV_MAIL_ECHO: '1', ALERTS_TOKEN: 'testmode_job' };
const deps = { fetch: (u, i) => { if (!u.startsWith('https://api.stripe.com/')) throw new Error('blocked outbound ' + new URL(u).host); return fetch(u, i); } };

const device = () => {
  let cookie = '';
  return async (method, path, body, headers = {}) => {
    const r = await handle(new Request(SITE + path, { method, headers: { origin: SITE, ...(cookie ? { cookie } : {}), ...(body ? { 'content-type': 'application/json' } : {}), ...headers }, body: body ? JSON.stringify(body) : undefined }), env, deps);
    const sc = r.headers.get('set-cookie'); if (sc) cookie = /Max-Age=0/.test(sc) ? '' : sc.split(';')[0];
    return { status: r.status, body: await r.json() };
  };
};
async function deliver(evt) {
  const body = JSON.stringify(evt), t = T();
  const k = await crypto.subtle.importKey('raw', new TextEncoder().encode(env.STRIPE_WEBHOOK_SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = [...new Uint8Array(await crypto.subtle.sign('HMAC', k, new TextEncoder().encode(t + '.' + body)))].map((x) => x.toString(16).padStart(2, '0')).join('');
  const r = await handle(new Request(SITE + '/api/webhook', { method: 'POST', headers: { 'stripe-signature': `t=${t},v1=${sig}` }, body }), env, deps);
  if (r.status !== 200) throw new Error('webhook ' + evt.type + ' ' + r.status);
}
// Real events Stripe recorded for these ids, oldest first. Waits until the wanted type shows up.
async function events(ids, want) {
  for (let i = 0; i < 40; i++) {
    const list = (await api('GET', 'events', { limit: 100 })).data.filter((e) => ids.some((id) => JSON.stringify(e.data.object).includes('"' + id + '"')));
    if (!want || list.some((e) => e.type === want)) return list.reverse();
    await sleep(3000);
  }
  throw new Error('no ' + want + ' event');
}
const sent = new Set();
async function pump(ids, want) {
  const types = [];
  for (const e of await events(ids, want)) if (!sent.has(e.id)) { sent.add(e.id); await deliver(e); types.push(e.type); }
  return types;
}
const mailsTo = async (email) => JSON.parse(await env.KV.get('dev:mails') || '[]').filter((m) => m.to === email);
const acct = async (email) => { const id = await env.KV.get('email:' + email); return id && JSON.parse(await env.KV.get('acct:' + id)); };
const linkToken = (m) => m.text.match(/(?:login|newemail)=([A-Za-z0-9_-]+)/)[1];

const results = [];
async function step(name, fn) { try { const note = await fn(); results.push(['PASS', name, note || '']); } catch (e) { results.push(['FAIL', name, e.message]); } console.log(results.at(-1).join(' | ')); }
function ok(cond, msg) { if (!cond) throw new Error(msg); }

const cleanup = { clocks: [], customers: [] };
// Fail closed before creating any test object. Never create, edit or archive prices.
ok((await api('GET', 'account')).id === 'acct_1TyinlB0GPe9kkfx', 'Wrong sandbox');
const balance = await api('GET', 'balance');
ok(balance.livemode === false, 'Expected a Stripe sandbox');
const catalog = await api('GET', 'prices', { active:true, limit:100, expand:['data.product'] });
function matchPrice(amount, interval) {
  const hits = catalog.data.filter(p => p.livemode === false && p.active && p.currency === 'usd' &&
    p.unit_amount === amount && (interval ? p.recurring?.interval === interval && p.recurring.interval_count === 1 : p.type === "one_time" && !p.recurring) &&
    p.product?.active && /watchdog/i.test(p.product.name));
  ok(hits.length === 1, 'Expected one matching Watchdog sandbox price for ' + interval);
  return hits[0];
}
const price = matchPrice(4999, 'month'), lifetime = matchPrice(49900, null);
ok(price.product.id === lifetime.product.id, 'Plans must use the same test product');
env.STRIPE_PRICE_MONTHLY = price.id; env.STRIPE_PRICE_LIFETIME = lifetime.id;

async function card(customer, pm) {
  const m = await api('POST', `payment_methods/${pm}/attach`, { customer });
  await api('POST', 'customers/' + customer, { invoice_settings: { default_payment_method: m.id } });
}
// A subscriber as Stripe would hold them after checkout. onClock also seeds the account checkout would have created.
async function subscriber(tag, { pm = 'pm_card_visa', onClock = false } = {}) {
  const email = `hwd-${tag}-${RUN}@example.com`;
  const clock = onClock ? await api('POST', 'test_helpers/test_clocks', { frozen_time: T(), name: 'hwd ' + tag }) : null;
  const c = await api('POST', 'customers', { email, test_clock: clock ? clock.id : undefined });
  (clock ? cleanup.clocks : cleanup.customers).push(clock ? clock.id : c.id);
  await card(c.id, pm);
  const sub = await api('POST', 'subscriptions', { customer: c.id, items: { 0: { price: price.id } }, metadata: { app: 'hwd' } });
  if (clock) {
    const id = 'test_' + tag;
    await env.KV.put('email:' + email, id); await env.KV.put('cust:' + c.id, id);
    await env.KV.put('acct:' + id, JSON.stringify({ id, email, customer: c.id, status: 'none' }));
  }
  return { email, clock: clock && clock.id, customer: c.id, sub: sub.id };
}
async function advance(s, to) {
  await api('POST', `test_helpers/test_clocks/${s.clock}/advance`, { frozen_time: to });
  for (let i = 0; i < 60; i++) { await sleep(3000); if ((await api('GET', 'test_helpers/test_clocks/' + s.clock)).status === 'ready') return; }
  throw new Error('clock did not finish');
}
const periodEnd = async (s) => { const x = await api('GET', 'subscriptions/' + s.sub); return x.items.data[0].current_period_end || x.current_period_end; };
const invoicePI = async (s) => {
  const x = await api('GET', 'subscriptions/' + s.sub);
  const rows = await api('GET', 'invoice_payments', { invoice: typeof x.latest_invoice === 'string' ? x.latest_invoice : x.latest_invoice.id });
  return rows.data[0].payment.payment_intent;
};

try {
  await step('checkout session accepted by Stripe (monthly and lifetime)', async () => {
    for (const plan of ['monthly', 'lifetime']) {
      const r = await device()('POST', '/api/checkout', { plan, email: `hwd-buyer-${plan}-${RUN}@example.com` });
      ok(r.status === 200 && /^https:\/\/checkout\.stripe\.com\//.test(r.body.url), 'status ' + r.status + ' ' + r.body.error);
    }
  });

  const phone = device(), laptop = device();
  let s;
  await step('existing payer with no account recovers by email; same link flow signs in two devices', async () => {
    s = await subscriber('recover');
    const r = await phone('POST', '/api/login', { email: s.email });
    ok(r.status === 200, 'login ' + r.status);
    const mails = await mailsTo(s.email);
    ok(mails.length === 2, 'expected welcome and sign in mail, got ' + mails.length);
    ok((await phone('POST', '/api/login/verify', { token: linkToken(mails.at(-1)) })).body.pro, 'phone not pro');
    ok((await laptop('POST', '/api/login/verify', { token: linkToken(mails[0]) })).body.pro, 'laptop (welcome link) not pro');
    ok((await laptop('GET', '/api/pro/key?id=0123456789')).status === 200, 'no key');
  });
  await step('billing portal opens for the subscriber', async () => {
    const r = await phone('POST', '/api/portal');
    ok(r.status === 200 && /^https:\/\/billing\.stripe\.com\//.test(r.body.url), r.status + ' ' + r.body.error);
  });
  await step('daily check changes nothing when already in step', async () => {
    const r = await phone('POST', '/api/reconcile', undefined, { 'x-alerts-token': 'testmode_job' });
    ok(r.status === 200 && r.body.errors === 0, JSON.stringify(r.body));
    return JSON.stringify(r.body);
  });
  await step('second subscription for a Pro member is canceled and refunded', async () => {
    const dup = await api('POST', 'subscriptions', { customer: s.customer, items: { 0: { price: price.id } }, metadata: { app: 'hwd' } });
    await pump([dup.id], 'customer.subscription.created');
    ok((await api('GET', 'subscriptions/' + dup.id)).status === 'canceled', 'duplicate still active');
    ok((await api('GET', 'subscriptions/' + s.sub)).status === 'active', 'original canceled');
    ok((await phone('GET', '/api/me')).body.pro, 'lost pro');
  });
  await step('email change updates Stripe and signs the other device out', async () => {
    const next = 'hwd-newmail-' + RUN + '@example.com';
    ok((await phone('POST', '/api/email', { email: next })).status === 200, 'request refused');
    ok((await phone('POST', '/api/email/confirm', { token: linkToken((await mailsTo(next))[0]) })).status === 200, 'confirm refused');
    ok((await api('GET', 'customers/' + s.customer)).email === next, 'Stripe email unchanged');
    ok((await phone('GET', '/api/me')).body.pro, 'this device lost pro');
    ok(!(await laptop('GET', '/api/me')).body.signed_in, 'other device still signed in');
  });
  await step('missed cancellation webhook is repaired by the daily check', async () => {
    await api('DELETE', 'subscriptions/' + s.sub);
    const r = await phone('POST', '/api/reconcile', undefined, { 'x-alerts-token': 'testmode_job' });
    ok(r.body.errors === 0 && r.body.changed >= 1, JSON.stringify(r.body));
    ok(!(await phone('GET', '/api/me')).body.pro, 'still pro');
    ok((await phone('GET', '/api/pro/key?id=0123456789')).status === 402, 'key still issued');
    return JSON.stringify(r.body);
  });

  await step('renewal: clock moves a month, invoice.paid extends access', async () => {
    const r = await subscriber('renew', { onClock: true });
    await pump([r.sub], 'invoice.paid');
    const first = await periodEnd(r);
    await advance(r, first + DAY);
    const types = await pump([r.sub], 'invoice.paid');
    const a = await acct(r.email);
    ok(a.period_end > first && entitlement(a).pro, 'not extended');
    return `${types.length} events, period_end +${Math.round((a.period_end - first) / DAY)}d`;
  });

  await step('failed renewal: 3 days grace from first failure, retries do not extend, new card recovers', async () => {
    const r = await subscriber('fail', { onClock: true });
    await pump([r.sub]);
    await card(r.customer, 'pm_card_chargeCustomerFail');
    const end = await periodEnd(r);
    await advance(r, end + 2 * 3600);
    await pump([r.sub], 'invoice.payment_failed');
    let a = await acct(r.email);
    const since = a.past_due_since;
    ok(a.status === 'past_due' && a.payment_failed && since, 'not past_due: ' + a.status);
    ok(entitlement(a, since + 2 * DAY).pro && !entitlement(a, since + 3 * DAY + 60).pro, 'grace window wrong');
    await advance(r, end + 5 * DAY);
    await pump([r.sub]);
    a = await acct(r.email);
    ok(a.past_due_since === since, 'grace restarted by a retry');
    ok((await mailsTo(r.email)).some((m) => /payment failed/.test(m.subject)), 'no failure mail');
    await card(r.customer, 'pm_card_visa');
    const sub = await api('GET', 'subscriptions/' + r.sub);
    await api('POST', `invoices/${typeof sub.latest_invoice === 'string' ? sub.latest_invoice : sub.latest_invoice.id}/pay`);
    await sleep(4000);
    await pump([r.sub], 'invoice.paid');
    a = await acct(r.email);
    ok(a.status === 'active' && !a.payment_failed && !a.past_due_since, 'not recovered: ' + a.status);
  });

  await step('cancel at period end keeps access, then ends it; a late old webhook changes nothing', async () => {
    const r = await subscriber('cancel', { onClock: true });
    await pump([r.sub], 'invoice.paid');
    await api('POST', 'subscriptions/' + r.sub, { cancel_at_period_end: true });
    await pump([r.sub], 'customer.subscription.updated');
    let a = await acct(r.email);
    ok(a.cancel_at_period_end && entitlement(a).pro, 'lost access early');
    const stale = (await events([r.sub])).filter((e) => e.type === 'customer.subscription.updated').at(-1);
    await advance(r, (await periodEnd(r)) + DAY);
    await pump([r.sub], 'customer.subscription.deleted');
    ok(!entitlement(await acct(r.email)).pro, 'still pro after end');
    await deliver({ ...stale, id: 'evt_late_' + RUN });
    ok(!entitlement(await acct(r.email)).pro, 'late webhook restored access');
    ok((await mailsTo(r.email)).some((m) => /has ended/.test(m.subject)), 'no ended mail');
  });

  await step('partial refund keeps access; full refund cancels and removes it', async () => {
    const r = await subscriber('refund');
    ok((await device()('POST', '/api/login', { email: r.email })).status === 200, 'login');
    const pi = await invoicePI(r);
    await api('POST', 'refunds', { payment_intent: pi, amount: 100 });
    await pump([pi], 'charge.refunded');
    ok((await api('GET', 'subscriptions/' + r.sub)).status === 'active', 'partial refund canceled it');
    await api('POST', 'refunds', { payment_intent: pi });
    await sleep(4000);
    await pump([pi], 'charge.refunded');
    ok((await api('GET', 'subscriptions/' + r.sub)).status === 'canceled', 'subscription still billing');
    ok(!entitlement(await acct(r.email)).pro, 'still pro');
  });

  await step('chargeback cancels and removes access', async () => {
    const r = await subscriber('dispute', { pm: 'pm_card_createDispute' });
    await device()('POST', '/api/login', { email: r.email });
    ok(entitlement(await acct(r.email)).pro, 'not pro before dispute');
    const pi = await invoicePI(r);
    await pump([pi], 'charge.dispute.created');
    ok((await api('GET', 'subscriptions/' + r.sub)).status === 'canceled', 'subscription still billing');
    ok(!entitlement(await acct(r.email)).pro, 'still pro');
  });
} finally {
  for (const id of cleanup.clocks) await api('DELETE', 'test_helpers/test_clocks/' + id).catch((e) => console.log('cleanup', e.message));
  for (const id of cleanup.customers) await api('DELETE', 'customers/' + id).catch((e) => console.log('cleanup', e.message));
}
const failed = results.filter((r) => r[0] === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed (Stripe test mode)`);
process.exit(failed ? 1 : 0);
