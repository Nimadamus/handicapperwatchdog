// node --test backend/test.mjs
// Drives backend/core.mjs end to end against an in-memory KV and a fake Stripe that behaves like the real API
// for the calls we make. Covers checkout, sign in, webhooks (signature, replay, ordering), renewals, failed
// payments with grace, cancellation, deletion, the live billing guard, CSRF, cookie tampering and Pro keys.
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { liveBoard, normalizeExport, resetBoard } from './board-live.mjs';
import { handle, entitlement, verifyStripeSignature, phantomPath, cleanPrefs, useSummary, memberUse, withPostal } from './core.mjs';

const SITE = 'https://handicapperwatchdog.com';
const enc = new TextEncoder();
const DAY = 86400, T = () => Math.floor(Date.now() / 1000);

function memKV() {
  const m = new Map();
  return { m, get: async (k) => { const v = m.get(k); if (!v) return null; if (v.exp && v.exp < Date.now()) { m.delete(k); return null; } return v.val; },
    list: async ({ prefix }) => ({ list_complete: true, keys: [...m].filter(([k]) => k.startsWith(prefix)).map(([name, v]) => ({ name, metadata: v.metadata })) }),
    put: async (k, val, o) => { m.set(k, { val, metadata: o?.metadata, exp: o && o.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }); }, delete: async (k) => { m.delete(k); } };
}

function fakeStripe(env) {
  const S = { customers: {}, subs: {}, sessions: {}, portal: 0, calls: [], refunds: [], invoicePayments: {}, invoices: {} };
  const priceObj = (id) => ({ id });
  S.makeSub = (customer, price, status = 'active', extra = {}) => {
    const id = 'sub_' + Math.random().toString(36).slice(2, 10);
    S.subs[id] = { id, object: 'subscription', customer, status, cancel_at_period_end: false,
      items: { data: [{ price: priceObj(price), current_period_end: T() + 30 * DAY }] }, metadata: { app: 'hwd' }, ...extra };
    return S.subs[id];
  };
  S.fetch = async (url, init) => {
    const u = new URL(url), method = init.method || 'GET';
    S.calls.push(method + ' ' + u.pathname);
    if (u.hostname === 'api.stripe.com') assert.equal(init.headers.authorization, 'Bearer ' + env.STRIPE_SECRET_KEY);
    const p = new URLSearchParams(method === 'GET' ? u.search : init.body);
    const ok = (d) => new Response(JSON.stringify(d), { status: 200 });
    let m;
    if (u.pathname === '/v1/checkout/sessions' && method === 'POST') {
      const id = 'cs_test_' + Math.random().toString(36).slice(2, 12);
      S.sessions[id] = { id, mode: p.get('mode'), promo: p.get('allow_promotion_codes'), quantity: Number(p.get('line_items[0][quantity]')), metadata: { app: p.get('metadata[app]'), plan: p.get('metadata[plan]') || undefined, src: p.get('metadata[src]'), landing: p.get('metadata[landing]'), slot: p.get('metadata[slot]'), sub_src: p.get('subscription_data[metadata][src]') }, status: 'open', price: p.get('line_items[0][price]'),
        customer: p.get('customer'), customer_email: p.get('customer_email'), success_url: p.get('success_url'), url: 'https://checkout.stripe.com/c/pay/' + id };
      return ok(S.sessions[id]);
    }
    if ((m = u.pathname.match(/^\/v1\/checkout\/sessions\/(cs_test_\w+)$/))) {
      const s = S.sessions[m[1]]; if (!s) return new Response('{"error":{"message":"No such session"}}', { status: 404 });
      return ok({ ...s, subscription: s.subscription ? S.subs[s.subscription] : null,
        line_items: p.get('expand[0]') === 'line_items' ? { data: s.lines || [{ price: { id: s.price }, quantity: s.quantity }] } : undefined });
    }
    if (u.pathname === '/v1/customers' && method === 'GET') {
      const email = (p.get('email') || '').toLowerCase();
      return ok({ data: Object.values(S.customers).filter((c) => (c.email || '').toLowerCase() === email) });
    }
    if (u.pathname === '/v1/subscriptions' && method === 'GET') {
      const customer = p.get('customer');
      const price = p.get('price');
      return ok({ data: Object.values(S.subs).filter((s) => (!customer || s.customer === customer) && (!price || s.items.data[0].price.id === price)), has_more: false });
    }
    if ((m = u.pathname.match(/^\/v1\/subscriptions\/(sub_\w+)$/)) && method === 'POST') {
      assert.equal(p.get('cancel_at_period_end'), 'true');
      S.subs[m[1]].cancel_at_period_end = true;
      return ok(S.subs[m[1]]);
    }
    if ((m = u.pathname.match(/^\/v1\/subscriptions\/(sub_\w+)$/)) && method === 'GET') return ok(S.subs[m[1]] || null);
    if ((m = u.pathname.match(/^\/v1\/subscriptions\/(sub_\w+)$/)) && method === 'DELETE') {
      if (S.subs[m[1]]) S.subs[m[1]].status = 'canceled';
      return ok(S.subs[m[1]] || { id: m[1], status: 'canceled' });
    }
    if ((m = u.pathname.match(/^\/v1\/checkout\/sessions\/(cs_test_\w+)\/expire$/)) && method === 'POST') {
      if (S.sessions[m[1]]) S.sessions[m[1]].status = 'expired';
      return ok(S.sessions[m[1]] || { id: m[1], status: 'expired' });
    }
    if (u.pathname === '/v1/refunds' && method === 'POST') { S.refunds.push(p.get('payment_intent')); return ok({ id: 're_test', status: 'succeeded' }); }
    if (u.pathname === '/v1/invoice_payments' && method === 'GET') {
      const pi = p.get('payment[payment_intent]');
      if (!pi) return ok({ data: S.invoicePayments[p.get('invoice')] || [] });
      return ok({ data: Object.entries(S.invoices).filter(([, v]) => v.pi === pi).map(([id]) => ({ invoice: id })) });
    }
    if ((m = u.pathname.match(/^\/v1\/invoices\/(in_\w+)$/))) return ok({ id: m[1], subscription: S.invoices[m[1]].sub });
    if ((m = u.pathname.match(/^\/v1\/customers\/(cus_\w+)$/))) {
      if (method === 'POST') S.customers[m[1]].email = p.get('email');
      return ok(S.customers[m[1]]);
    }
    if (u.pathname === '/v1/billing_portal/sessions') { S.portal++; return ok({ url: 'https://billing.stripe.com/p/session/test_' + p.get('customer') }); }
    if (u.hostname === 'api.resend.com' || u.hostname === 'api.brevo.com') {
      if ((S.mailStatus || 200) >= 400) return new Response('{}', { status: S.mailStatus });
      S.mails = (S.mails || []).concat([{ host: u.hostname, body: JSON.parse(init.body) }]);
      return ok({ id: 'mail' });
    }
    return new Response('{"error":{"message":"unexpected ' + u.pathname + '"}}', { status: 400 });
  };
  // what Stripe does when the customer pays on the hosted page
  S.pay = (sessionId, email) => {
    const s = S.sessions[sessionId];
    const customer = s.customer || 'cus_' + Math.random().toString(36).slice(2, 10);
    const sub = S.makeSub(customer, s.price);
    sub.latest_invoice = { id: 'in_' + sub.id, payment_intent: 'pi_' + sub.id };
    S.customers[customer] = { id: customer, email };
    S.invoices['in_' + sub.id] = { sub: sub.id, pi: 'pi_' + sub.id };
    Object.assign(s, { status: 'complete', customer, subscription: sub.id, customer_details: { email }, payment_status: 'paid' });
    return { s, sub };
  };
  // a one time payment on the hosted page (lifetime membership)
  S.payOnce = (sessionId, email, over = {}) => {
    const s = S.sessions[sessionId];
    const customer = s.customer || 'cus_' + Math.random().toString(36).slice(2, 10);
    S.customers[customer] = { id: customer, email };
    Object.assign(s, { status: 'complete', customer, customer_details: { email }, payment_status: 'paid', payment_intent: 'pi_once_' + sessionId.slice(-6), ...over });
    return s;
  };
  return S;
}

function setup(over = {}) {
  const env = { KV: memKV(), SITE_URL: SITE, SESSION_SECRET: 'sess_secret_for_tests_only', HWD_PRO_KEY: 'pro_key_for_tests_only',
    STRIPE_SECRET_KEY: 'sk_test_123', STRIPE_WEBHOOK_SECRET: 'whsec_test', STRIPE_PRICE_MONTHLY: 'price_m', STRIPE_PRICE_ANNUAL: 'price_a',
    DEV_MAIL_ECHO: '1', ...over };
  const S = fakeStripe(env);
  let cookie = '';
  const jobs = [];
  const call = async (method, path, body, headers = {}) => {
    const h = { origin: SITE, ...(cookie ? { cookie } : {}), ...headers };
    if (body !== undefined && typeof body !== 'string') { h['content-type'] = 'application/json'; body = JSON.stringify(body); }
    const r = await handle(new Request(SITE + path, { method, headers: h, body }), env, { fetch: S.fetch, waitUntil: task => jobs.push(task) });
    const sc = r.headers.get('set-cookie');
    if (sc) cookie = sc.split(';')[0].endsWith('=') ? '' : sc.split(';')[0];
    return { status: r.status, body: await r.json() };
  };
  const hook = async (evt, secret = env.STRIPE_WEBHOOK_SECRET, t = T()) => {
    const body = JSON.stringify(evt);
    const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    const sig = [...new Uint8Array(await crypto.subtle.sign('HMAC', k, enc.encode(t + '.' + body)))].map((x) => x.toString(16).padStart(2, '0')).join('');
    const r = await handle(new Request(SITE + '/api/webhook', { method: 'POST', headers: { 'stripe-signature': `t=${t},v1=${sig}` }, body }), env, { fetch: S.fetch });
    return { status: r.status, body: await r.json() };
  };
  return { jobs, env, S, call, hook, setCookie: (c) => { cookie = c; }, getCookie: () => cookie };
}

async function subscribe(t, plan = 'monthly', email = 'fan@example.com') {
  const c = await t.call('POST', '/api/checkout', { plan });
  assert.equal(c.status, 200);
  const sid = c.body.url.split('/').pop();
  const { sub } = t.S.pay(sid, email);
  const done = await t.call('GET', '/api/checkout/complete?session_id=' + sid);
  return { sid, sub, done };
}

test('anonymous visitor is free and gets no Pro key', async () => {
  const t = setup();
  const me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, false); assert.equal(me.body.signed_in, false);
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 401);
  assert.equal((await t.call('GET', '/api/pro/key?id=pending')).status, 401);
  assert.equal((await t.call('GET', '/api/pro/key?id=board')).status, 401, 'board key is not public');
});

test('monthly checkout creates the session with our price and metadata, then signs in as Pro', async () => {
  const t = setup();
  const { sid, done } = await subscribe(t, 'monthly');
  assert.equal(t.S.sessions[sid].price, 'price_m');
  assert.equal(t.S.sessions[sid].metadata.app, 'hwd');
  assert.ok(t.S.sessions[sid].success_url.startsWith(SITE + '/account.html?session_id='));
  assert.equal(done.status, 200); assert.equal(done.body.pro, true);
  const me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, true); assert.equal(me.body.plan, 'monthly'); assert.equal(me.body.email, 'fan@example.com');
});

test('annual plan maps to the annual price; unknown plans are refused', async () => {
  const t = setup();
  const { sid } = await subscribe(t, 'annual', 'yearly@example.com');
  assert.equal(t.S.sessions[sid].price, 'price_a');
  assert.equal((await t.call('GET', '/api/me')).body.plan, 'annual');
  const t2 = setup();
  assert.equal((await t2.call('POST', '/api/checkout', { plan: 'lifetime' })).status, 400);
});

test('an unpaid or foreign checkout session never grants access, and a session signs in only once', async () => {
  const t = setup();
  const c = await t.call('POST', '/api/checkout', { plan: 'monthly' });
  const sid = c.body.url.split('/').pop();
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=' + sid)).status, 400); // still open
  t.S.pay(sid, 'a@example.com');
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=' + sid)).status, 200);
  t.setCookie('');
  const again = await t.call('GET', '/api/checkout/complete?session_id=' + sid);
  assert.equal(again.status, 409);
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
  t.S.sessions.cs_test_other = { id: 'cs_test_other', mode: 'subscription', metadata: { app: 'someone_else' }, status: 'complete', customer: 'cus_x' };
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=cs_test_other')).status, 400);
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=bad')).status, 400);
});

test('webhook signature: valid accepted, wrong secret, stale timestamp and missing header refused', async () => {
  const t = setup();
  const evt = { id: 'evt_1', type: 'ping', data: { object: {} } };
  assert.equal((await t.hook(evt)).status, 200);
  assert.equal((await t.hook({ ...evt, id: 'evt_2' }, 'whsec_wrong')).status, 400);
  assert.equal((await t.hook({ ...evt, id: 'evt_3' }, t.env.STRIPE_WEBHOOK_SECRET, T() - 600)).status, 400);
  const r = await handle(new Request(SITE + '/api/webhook', { method: 'POST', body: '{}' }), t.env, { fetch: t.S.fetch });
  assert.equal(r.status, 400);
  assert.equal(await verifyStripeSignature('s', 't=1,v1=00', '{}', 1), false);
});

test('webhook replay is ignored (idempotent)', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  const upd = { id: 'evt_dup', type: 'customer.subscription.updated', data: { object: { ...sub, status: 'canceled' } } };
  t.S.subs[sub.id].status = 'canceled';
  assert.equal((await t.hook(upd)).body.ok, true);
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
  t.S.subs[sub.id].status = 'active';
  const active = { id: 'evt_new', type: 'customer.subscription.updated', data: { object: { ...sub, status: 'active' } } };
  await t.hook(active);
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  const rep = await t.hook(upd); // replay of the old cancel must not undo the newer state
  assert.equal(rep.body.duplicate, true);
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
});

test('webhook checkout.session.completed alone provisions the account (customer closed the tab)', async () => {
  const t = setup();
  const c = await t.call('POST', '/api/checkout', { plan: 'annual' });
  const sid = c.body.url.split('/').pop();
  const { s } = t.S.pay(sid, 'tabcloser@example.com');
  await t.hook({ id: 'evt_cs', type: 'checkout.session.completed', data: { object: { ...s, subscription: s.subscription } } });
  // they come back later and sign in by email
  t.setCookie('');
  const l = await t.call('POST', '/api/login', { email: 'TabCloser@example.com' });
  assert.ok(l.body.dev_link);
  const tok = new URL(l.body.dev_link).searchParams.get('login');
  const v = await t.call('POST', '/api/login/verify', { token: tok });
  assert.equal(v.status, 200); assert.equal(v.body.pro, true);
  assert.equal((await t.call('POST', '/api/login/verify', { token: tok })).status, 400); // single use
});

test('renewal keeps access and moves the period end', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  const next = T() + 60 * DAY;
  t.S.subs[sub.id].items.data[0].current_period_end = next;
  await t.hook({ id: 'evt_paid', type: 'invoice.paid', data: { object: { customer: sub.customer, subscription: sub.id, status_transitions: { paid_at: T() } } } });
  const a = JSON.parse(t.env.KV.m.get('acct:' + t.env.KV.m.get('cust:' + sub.customer).val).val);
  assert.equal(a.period_end, next); assert.equal(entitlement(a).pro, true); assert.equal(a.payment_failed, false);
});

test('failed payment: past_due keeps access through a 3 day grace, then loses it; unpaid or canceled loses it', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].status = 'past_due';
  await t.hook({ id: 'evt_fail', type: 'invoice.payment_failed', data: { object: { customer: sub.customer, subscription: sub.id } } });
  const me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, true); assert.equal(me.body.payment_failed, true);
  const pe = T();
  assert.equal(entitlement({ status: 'past_due', past_due_since: pe }, pe + 2 * DAY).pro, true);
  assert.equal(entitlement({ status: 'past_due', past_due_since: pe, period_end: pe + 30 * DAY }, pe + 4 * DAY).pro, false);
  assert.equal(entitlement({ status: 'unpaid', period_end: pe + DAY }).pro, false);
  assert.equal(entitlement({ status: 'incomplete' }).pro, false);
});

test('cancel at period end keeps access until Stripe ends the subscription', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].cancel_at_period_end = true;
  await t.hook({ id: 'evt_c1', type: 'customer.subscription.updated', data: { object: { ...t.S.subs[sub.id], cancel_at_period_end: true } } });
  let me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, true); assert.equal(me.body.cancel_at_period_end, true);
  t.S.subs[sub.id].status = 'canceled';
  await t.hook({ id: 'evt_c2', type: 'customer.subscription.deleted', data: { object: { ...t.S.subs[sub.id], status: 'canceled' } } });
  me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, false);
  assert.equal((await t.call('GET', '/api/pro/key?id=pending')).status, 402);
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 402);
});

test('subscription events for customers we never sold to are ignored', async () => {
  const t = setup();
  const r = await t.hook({ id: 'evt_x', type: 'customer.subscription.updated', data: { object: { id: 'sub_x', customer: 'cus_unknown', status: 'active', items: { data: [] } } } });
  assert.equal(r.status, 200);
  assert.equal([...t.env.KV.m.keys()].filter((k) => k.startsWith('acct:')).length, 0);
});

test('customer portal needs a signed in billing customer', async () => {
  const t = setup();
  assert.equal((await t.call('POST', '/api/portal')).status, 401);
  await subscribe(t);
  const p = await t.call('POST', '/api/portal');
  assert.equal(p.status, 200); assert.ok(p.body.url.startsWith('https://billing.stripe.com/'));
});

test('live keys are refused until BILLING_LIVE=yes; missing config closes checkout', async () => {
  const t = setup({ STRIPE_SECRET_KEY: 'sk_live_abc' });
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'monthly' })).status, 503);
  assert.match((await t.call('GET', '/api/health')).body.billing, /not approved/);
  const t2 = setup({ STRIPE_SECRET_KEY: '' });
  assert.equal((await t2.call('POST', '/api/checkout', { plan: 'monthly' })).status, 503);
  assert.equal((await t2.call('GET', '/api/me')).body.billing, false);
});

test('cross origin POSTs are refused (CSRF), webhook exempt', async () => {
  const t = setup();
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'monthly' }, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await t.call('POST', '/api/logout', undefined, { origin: 'https://evil.example' })).status, 403);
});

test('tampered or expired cookies are anonymous', async () => {
  const t = setup();
  await subscribe(t);
  const good = t.getCookie();
  const [name, rest] = good.split('=');
  const [body, sig] = rest.split('.');
  t.setCookie(name + '=' + body + '.' + sig.slice(0, -2) + 'AA');
  assert.equal((await t.call('GET', '/api/me')).body.signed_in, false);
  const forged = Buffer.from(JSON.stringify({ a: 'someone', e: T() + 999 })).toString('base64url');
  t.setCookie(name + '=' + forged + '.' + sig);
  assert.equal((await t.call('GET', '/api/me')).body.signed_in, false);
});

test('login does not reveal whether an email has an account, and is rate limited', async () => {
  const t = setup();
  const r = await t.call('POST', '/api/login', { email: 'nobody@example.com' });
  assert.equal(r.status, 200); assert.equal(r.body.dev_link, undefined);
  assert.equal((await t.call('POST', '/api/login', { email: 'not-an-email' })).status, 400);
  for (let i = 0; i < 4; i++) await t.call('POST', '/api/login', { email: 'nobody@example.com' });
  assert.equal((await t.call('POST', '/api/login', { email: 'nobody@example.com' })).status, 429);
});

test('contest picks: dated key, Pro only, old days and the fixed key rejected', async () => {
  const t = setup();
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'hwd-'));
  const day = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10).replace(/-/g, '');
  const py = `import os,sys;os.environ['HWD_PRO_KEY']='pro_key_for_tests_only';sys.path.insert(0,${JSON.stringify(join(here, '..'))});import build;open(${JSON.stringify(join(dir, 'c.bin'))},'w').write(build.seal('consensus-${day(0)}',{'ok':1}))`;
  execFileSync('python', ['-c', py]);
  const raw = Buffer.from(readFileSync(join(dir, 'c.bin'), 'utf8'), 'base64');
  const get = (id) => t.call('GET', '/api/pro/key?id=' + id);
  assert.equal((await get('consensus-' + day(0))).status, 401);
  await subscribe(t);
  const k = await get('consensus-' + day(0));
  assert.equal(k.status, 200);
  const key = await crypto.subtle.importKey('raw', Buffer.from(k.body.key, 'base64'), 'AES-GCM', false, ['decrypt']);
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.subarray(0, 12) }, key, raw.subarray(12));
  assert.equal(JSON.parse(new TextDecoder().decode(plain)).ok, 1);
  assert.equal((await get('consensus-' + day(1))).status, 200);
  assert.equal((await get('consensus-' + day(2))).status, 400);
  assert.equal((await get('consensus-' + day(-1))).status, 400);
  assert.equal((await get('consensus')).status, 200);   // transition only
});

test('contest picks: the shipped pro.js opens new and old files for Pro; a cancelled subscriber gets nothing', async () => {
  const t = setup();
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'hwd-'));
  const day = new Date().toISOString().slice(0, 10).replace(/-/g, '');
  const py = `import os,sys;os.environ['HWD_PRO_KEY']='pro_key_for_tests_only';sys.path.insert(0,${JSON.stringify(join(here, '..'))});import build;d=${JSON.stringify(dir)};open(os.path.join(d,'new'),'w').write('${day}.'+build.seal('consensus-${day}',{'v':'new'}));open(os.path.join(d,'old'),'w').write(build.seal('consensus',{'v':'old'}))`;
  execFileSync('python', ['-c', py]);
  const src = readFileSync(join(here, '..', 'pro.js'), 'utf8');
  // Model a browser which still thinks it has access. The server must decide.
  const cut = 'const state={pro:true,signed_in:true}, document={addEventListener(){}}, window=document, setTimeout=()=>0;' +
    src.slice(src.indexOf('function b64bytes'), src.indexOf('// Content pages load this file only'));
  const client = () => new Function('fetch', 'API', 'ROOT', cut + 'return openDaily;')(async (url) => {
    if (url.startsWith('/api/')) { const r = await t.call('GET', url); return { ok: r.status === 200, status: r.status, json: async () => r.body }; }
    return { ok: true, status: 200, text: async () => readFileSync(join(dir, url), 'utf8') };
  }, '', '');
  await assert.rejects(client()('new', 'consensus'), /key 401/);
  const { sub } = await subscribe(t);
  assert.equal((await client()('new', 'consensus')).v, 'new');
  assert.equal((await client()('old', 'consensus')).v, 'old');
  t.S.subs[sub.id].status = 'canceled';
  await t.hook({ id: 'evt_gate', type: 'customer.subscription.deleted', data: { object: { ...t.S.subs[sub.id], status: 'canceled' } } });
  await assert.rejects(client()('new', 'consensus'), /key 402/);
  await assert.rejects(client()('old', 'consensus'), /key 402/);
});

test('Pro key decrypts a file sealed by build.py, and only for a Pro account', async () => {
  const t = setup();
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'hwd-'));
  const py = `import os,sys,json;os.environ['HWD_PRO_KEY']='pro_key_for_tests_only';sys.path.insert(0,${JSON.stringify(join(here, '..'))});import build;open(${JSON.stringify(join(dir, 'x.bin'))},'w').write(build.seal('capper:0123456789',{'handle':'TestCapper','picks':[{'pick':'Over 55'}]}))`;
  execFileSync('python', ['-c', py]);
  const blob = readFileSync(join(dir, 'x.bin'), 'utf8');
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 401);
  await subscribe(t);
  const k = await t.call('GET', '/api/pro/key?id=0123456789');
  assert.equal(k.status, 200);
  const raw = Buffer.from(blob, 'base64');
  const key = await crypto.subtle.importKey('raw', Buffer.from(k.body.key, 'base64'), 'AES-GCM', false, ['decrypt']);
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.subarray(0, 12) }, key, raw.subarray(12));
  const txt = new TextDecoder().decode(plain);
  assert.equal(JSON.parse(txt).handle, 'TestCapper');
  // another capper's key does not open this file
  const k2 = await t.call('GET', '/api/pro/key?id=abcdefabcd');
  const key2 = await crypto.subtle.importKey('raw', Buffer.from(k2.body.key, 'base64'), 'AES-GCM', false, ['decrypt']);
  await assert.rejects(crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.subarray(0, 12) }, key2, raw.subarray(12)));
  assert.equal((await t.call('GET', '/api/pro/key?id=names')).status, 400, 'no names key exists');
  assert.equal((await t.call('GET', '/api/pro/key?id=pending')).status, 200, 'Pro gets the pending feed key');
  assert.equal((await t.call('GET', '/api/pro/key?id=board')).status, 200, 'Pro gets the board file key');
  assert.equal((await t.call('GET', '/api/pro/key?id=../../etc')).status, 400);
});

test('a Pro member cannot start a second subscription', async () => {
  const t = setup();
  await subscribe(t);
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'annual' })).status, 409);
});

test('sign in email goes through Brevo when configured, with the one time link and no echo', async () => {
  const t = setup({ BREVO_API_KEY: 'xkeysib-test', MAIL_FROM: 'login@handicapperwatchdog.com', DEV_MAIL_ECHO: '' });
  await subscribe(t, 'monthly', 'mailme@example.com');
  t.setCookie('');
  const r = await t.call('POST', '/api/login', { email: 'mailme@example.com' });
  assert.equal(r.status, 200); assert.equal(r.body.dev_link, undefined);
  const m = t.S.mails.pop();
  assert.equal(m.host, 'api.brevo.com'); assert.equal(m.body.to[0].email, 'mailme@example.com');
  const tok = m.body.textContent.match(/login=([A-Za-z0-9_-]+)/)[1];
  assert.equal((await t.call('POST', '/api/login/verify', { token: tok })).body.pro, true);
});

test('Pro key requests do not write to KV (free tier allows 1,000 writes a day) and are capped per hour', async () => {
  const t = setup();
  await subscribe(t);
  let puts = 0; const put = t.env.KV.put; t.env.KV.put = (...x) => { puts++; return put(...x); };
  for (let i = 0; i < 5; i++) assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 200);
  assert.equal(puts, 1, 'one usage mark for the day, nothing per request');
  let last;
  for (let i = 0; i < 400; i++) last = await t.call('GET', '/api/pro/key?id=0123456789');
  assert.equal(last.status, 429);
});

test('purchase confirmation goes to the customer once and the owner is notified once', async () => {
  const t = setup({ PURCHASE_NOTIFY_EMAIL: 'owner@example.com' });
  const { sub } = await subscribe(t, 'monthly', 'fan@example.com');
  await t.hook({ id: 'evt_cs_mail', type: 'checkout.session.completed', data: { object: { mode: 'subscription', metadata: { app: 'hwd' }, customer: sub.customer, customer_details: { email: 'fan@example.com' }, subscription: sub.id } } });
  const mails = (await t.call('GET', '/api/dev/mails')).body.mails;
  assert.equal(mails.filter((m) => m.to === 'fan@example.com' && m.subject === 'Your Watchdog Pro dashboard is ready').length, 1);
  assert.equal(mails.filter((m) => m.to === 'owner@example.com' && m.subject === 'New Watchdog Pro subscription').length, 1);
  assert.match(mails.find((m) => m.to === 'fan@example.com').text, /\$49\.99/);
  assert.match(mails.find((m) => m.to === 'owner@example.com').text, /fan@example.com/);
});

test('a renewal does not send another purchase notice', async () => {
  const t = setup({ PURCHASE_NOTIFY_EMAIL: 'owner@example.com' });
  const { sub } = await subscribe(t);
  const before = (await t.call('GET', '/api/dev/mails')).body.mails.length;
  await t.hook({ id: 'evt_renew_mail', type: 'invoice.paid', data: { object: { id: 'in_renew', customer: sub.customer, subscription: sub.id, billing_reason: 'subscription_cycle', status_transitions: { paid_at: T() } } } });
  assert.equal((await t.call('GET', '/api/dev/mails')).body.mails.length, before);
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
});

test('the same email cannot start a second subscription after signing out', async () => {
  const t = setup();
  await subscribe(t, 'monthly', 'fan@example.com');
  t.setCookie('');
  const sessions = Object.keys(t.S.sessions).length;
  const again = await t.call('POST', '/api/checkout', { plan: 'annual', email: 'Fan@Example.com' });
  assert.equal(again.status, 409);
  assert.equal(Object.keys(t.S.sessions).length, sessions);
});

test('two clicks for the same plan reuse one checkout, and switching plan expires the first', async () => {
  const t = setup();
  const a = await t.call('POST', '/api/checkout', { plan: 'monthly', email: 'new@example.com' });
  const b = await t.call('POST', '/api/checkout', { plan: 'monthly', email: 'new@example.com' });
  assert.equal(a.status, 200); assert.equal(b.body.url, a.body.url); assert.equal(Object.keys(t.S.sessions).length, 1);
  const c = await t.call('POST', '/api/checkout', { plan: 'annual', email: 'new@example.com' });
  assert.equal(c.status, 200); assert.notEqual(c.body.url, a.body.url);
  assert.equal(t.S.sessions[a.body.url.split('/').pop()].status, 'expired');
});

test('a second paid subscription for the same customer is canceled and refunded', async () => {
  const t = setup();
  const { sub } = await subscribe(t, 'monthly', 'fan@example.com');
  const extra = t.S.makeSub(sub.customer, 'price_m');
  extra.latest_invoice = { id: 'in_' + extra.id, payment_intent: 'pi_' + extra.id };
  const r = await t.hook({ id: 'evt_dup_sub', type: 'checkout.session.completed', data: { object: { mode: 'subscription', metadata: { app: 'hwd' }, customer: sub.customer, customer_details: { email: 'fan@example.com' }, subscription: extra.id } } });
  assert.equal(r.status, 200);
  assert.equal(t.S.subs[extra.id].status, 'canceled');
  assert.ok(t.S.refunds.includes('pi_' + extra.id));
  assert.equal((await t.call('GET', '/api/me')).body.plan, 'monthly');
  assert.ok((await t.call('GET', '/api/dev/mails')).body.mails.some((m) => m.subject === 'Duplicate Watchdog Pro checkout canceled'));
});

test('another product on the same Stripe customer does not block or get canceled', async () => {
  const t = setup();
  t.S.customers.cus_other = { id: 'cus_other', email: 'fan@example.com' };
  const foreign = t.S.makeSub('cus_other', 'price_other_product');
  const c = await t.call('POST', '/api/checkout', { plan: 'monthly', email: 'fan@example.com' });
  assert.equal(c.status, 200);
  assert.equal(t.S.subs[foreign.id].status, 'active');
});

test('failed payment and expiration each email the customer once', async () => {
  const t = setup();
  const { sub } = await subscribe(t, 'annual', 'fan@example.com');
  t.S.subs[sub.id].status = 'past_due';
  await t.hook({ id: 'evt_fail_mail', type: 'invoice.payment_failed', data: { object: { id: 'in_fail', customer: sub.customer, subscription: sub.id } } });
  await t.hook({ id: 'evt_fail_mail_2', type: 'invoice.payment_failed', data: { object: { id: 'in_fail', customer: sub.customer, subscription: sub.id } } });
  t.S.subs[sub.id].status = 'canceled';
  await t.hook({ id: 'evt_end_mail', type: 'customer.subscription.deleted', data: { object: { ...t.S.subs[sub.id], status: 'canceled' } } });
  const mails = (await t.call('GET', '/api/dev/mails')).body.mails.filter((m) => m.to === 'fan@example.com');
  assert.equal(mails.filter((m) => m.subject === 'Watchdog Pro payment failed').length, 1);
  assert.match(mails.find((m) => m.subject === 'Watchdog Pro payment failed').text, /3 days/);
  assert.equal(mails.filter((m) => m.subject === 'Your Watchdog Pro subscription has ended').length, 1);
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
});

test('an ended subscriber can start a new subscription', async () => {
  const t = setup();
  const { sub } = await subscribe(t, 'monthly', 'fan@example.com');
  t.S.subs[sub.id].status = 'canceled';
  await t.hook({ id: 'evt_end_resub', type: 'customer.subscription.deleted', data: { object: { ...t.S.subs[sub.id], status: 'canceled' } } });
  const c = await t.call('POST', '/api/checkout', { plan: 'annual' });
  assert.equal(c.status, 200);
  assert.equal(t.S.sessions[c.body.url.split('/').pop()].price, 'price_a');
});

test('an unpaid checkout does not grant Pro', async () => {
  const t = setup();
  const c = await t.call('POST', '/api/checkout', { plan: 'monthly' });
  const sid = c.body.url.split('/').pop();
  t.S.pay(sid, 'fan@example.com');
  t.S.sessions[sid].payment_status = 'unpaid';
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=' + sid)).status, 400);
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
});

test('dev mail log is hidden unless DEV_MAIL_ECHO is on', async () => {
  const t = setup({ DEV_MAIL_ECHO: '' });
  assert.equal((await t.call('GET', '/api/dev/mails')).status, 404);
});

test('an invoice that is not Watchdog Pro does not change the account', async () => {
  const t = setup();
  const { sub } = await subscribe(t, 'monthly', 'fan@example.com');
  const foreign = t.S.makeSub(sub.customer, 'price_other_product');
  await t.hook({ id: 'evt_foreign_fail', type: 'invoice.payment_failed', data: { object: { id: 'in_foreign', customer: sub.customer, subscription: foreign.id } } });
  await t.hook({ id: 'evt_nosub_fail', type: 'invoice.payment_failed', data: { object: { id: 'in_nosub', customer: sub.customer } } });
  const me = await t.call('GET', '/api/me');
  assert.equal(me.body.payment_failed, false);
  assert.equal(me.body.status, 'active');
  assert.equal(me.body.pro, true);
  assert.equal(t.S.subs[foreign.id].status, 'active');
});

test('a basil invoice still marks a failed Watchdog renewal', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].status = 'past_due';
  await t.hook({ id: 'evt_basil_parent', type: 'invoice.payment_failed', data: { object: { id: 'in_parent', customer: sub.customer, parent: { subscription_details: { subscription: sub.id } } } } });
  assert.equal((await t.call('GET', '/api/me')).body.payment_failed, true);
  const t2 = setup();
  const again = await subscribe(t2);
  t2.S.subs[again.sub.id].status = 'past_due';
  await t2.hook({ id: 'evt_basil_line', type: 'invoice.payment_failed', data: { object: { id: 'in_line', customer: again.sub.customer, lines: { data: [{ parent: { subscription_item_details: { subscription: again.sub.id } } }] } } } });
  assert.equal((await t2.call('GET', '/api/me')).body.pro, true);
  assert.equal((await t2.call('GET', '/api/me')).body.payment_failed, true);
});

test('a duplicate basil invoice refunds through invoice payments', async () => {
  const t = setup();
  const { sub } = await subscribe(t, 'monthly', 'fan@example.com');
  const extra = t.S.makeSub(sub.customer, 'price_m');
  extra.latest_invoice = { id: 'in_basil_' + extra.id, payments: { data: [{ payment: { type: 'payment_intent', payment_intent: 'pi_basil_' + extra.id } }] } };
  await t.hook({ id: 'evt_dup_basil', type: 'checkout.session.completed', data: { object: { mode: 'subscription', metadata: { app: 'hwd' }, customer: sub.customer, customer_details: { email: 'fan@example.com' }, subscription: extra.id } } });
  assert.equal(t.S.subs[extra.id].status, 'canceled');
  assert.ok(t.S.refunds.includes('pi_basil_' + extra.id));
  const fetched = t.S.makeSub(sub.customer, 'price_m');
  fetched.latest_invoice = { id: 'in_fetch_' + fetched.id };
  t.S.invoicePayments[fetched.latest_invoice.id] = [{ payment: { payment_intent: 'pi_fetch_' + fetched.id } }];
  await t.hook({ id: 'evt_dup_fetch', type: 'checkout.session.completed', data: { object: { mode: 'subscription', metadata: { app: 'hwd' }, customer: sub.customer, customer_details: { email: 'fan@example.com' }, subscription: fetched.id } } });
  assert.ok(t.S.refunds.includes('pi_fetch_' + fetched.id));
  const mail = (await t.call('GET', '/api/dev/mails')).body.mails.find((m) => m.subject === 'Duplicate Watchdog Pro checkout canceled');
  assert.match(mail.text, /charge was refunded/);
});

test('a failed payment email is retried and then sent once', async () => {
  const t = setup({ BREVO_API_KEY: 'xkeysib-test', MAIL_FROM: 'login@handicapperwatchdog.com', DEV_MAIL_ECHO: '' });
  const { sub } = await subscribe(t, 'annual', 'fan@example.com');
  t.S.subs[sub.id].status = 'past_due';
  t.S.mailStatus = 500;
  const evt = { id: 'evt_fail_retry', type: 'invoice.payment_failed', data: { object: { id: 'in_retry', customer: sub.customer, subscription: sub.id } } };
  assert.equal((await t.hook(evt)).status, 502);
  assert.equal((await t.call('GET', '/api/me')).body.payment_failed, true);
  t.S.mailStatus = 200;
  assert.equal((await t.hook(evt)).status, 200);
  assert.equal((await t.hook(evt)).body.duplicate, true);
  const fails = t.S.mails.filter((m) => m.body.subject === 'Watchdog Pro payment failed');
  assert.equal(fails.length, 1);
  assert.equal(fails[0].body.to[0].email, 'fan@example.com');
});

test('contact form mails the owner with the customer as reply-to, acknowledges, and rate limits', async () => {
  const t = setup();
  const mails = [];
  const f = t.S.fetch;
  const fetchSpy = async (url, init) => { if (String(url).includes('api.brevo.com')) { mails.push(JSON.parse(init.body)); return new Response('{}', { status: 201 }); } return f(url, init); };
  Object.assign(t.env, { BREVO_API_KEY: 'k', MAIL_FROM: 'pro@handicapperwatchdog.com', PURCHASE_NOTIFY_EMAIL: 'owner@example.com' });
  const post = (body, ip = '1.1.1.1') => handle(new Request(SITE + '/api/contact', { method: 'POST', headers: { origin: SITE, 'content-type': 'application/json', 'cf-connecting-ip': ip }, body: JSON.stringify(body) }), t.env, { fetch: fetchSpy });
  assert.equal((await post({ email: 'bad', message: 'hello there friend' })).status, 400);
  assert.equal((await post({ email: 'fan@example.com', message: 'short' })).status, 400);
  const ok = await post({ email: 'fan@example.com', topic: 'Billing', message: 'How do I switch to annual?' });
  assert.equal(ok.status, 200);
  assert.equal(mails.length, 2);
  assert.equal(mails[0].to[0].email, 'owner@example.com'); assert.equal(mails[0].replyTo.email, 'fan@example.com');
  assert.match(mails[0].textContent, /switch to annual/);
  assert.equal(mails[1].to[0].email, 'fan@example.com'); assert.equal(mails[1].replyTo, undefined);
  assert.equal((await post({ email: 'x@example.com', message: 'bot text here', website: 'spam.example' })).status, 200);
  assert.equal(mails.length, 2); // honeypot sends nothing
  for (let i = 0; i < 4; i++) await post({ email: 'fan@example.com', message: 'another message here' }, '2.2.2.' + i);
  assert.equal((await post({ email: 'fan@example.com', message: 'another message here' }, '3.3.3.3')).status, 429);
  const cross = await handle(new Request(SITE + '/api/contact', { method: 'POST', headers: { origin: 'https://evil.example', 'content-type': 'application/json' }, body: '{}' }), t.env, { fetch: fetchSpy });
  assert.equal(cross.status, 403);
});

test('follows: signed out refused, free member refused to add, Pro member adds and removes, list survives', async () => {
  const t = setup();
  assert.equal((await t.call('GET', '/api/follows')).status, 401);
  await subscribe(t);
  assert.equal((await t.call('POST', '/api/follows', { id: 'zz' })).status, 400);
  assert.deepEqual((await t.call('POST', '/api/follows', { id: 'A1B2C3', on: true })).body.ids, ['a1b2c3']);
  assert.deepEqual((await t.call('POST', '/api/follows', { id: 'd4e5f6' })).body.ids, ['a1b2c3', 'd4e5f6']);
  assert.deepEqual((await t.call('POST', '/api/follows', { id: 'a1b2c3', on: false })).body.ids, ['d4e5f6']);
  assert.deepEqual((await t.call('GET', '/api/follows')).body.ids, ['d4e5f6']);
  const cross = await t.call('POST', '/api/follows', { id: 'a1b2c3' }, { origin: 'https://evil.example' });
  assert.equal(cross.status, 403);
});

test('pregame alerts: opt-in, followed accounts only, one mail per new pick, no repeats, signed unsubscribe', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok123', SESSION_SECRET: 'sess-secret-for-tests', HWD_PRO_KEY: t0key() });
  function t0key() { return 'pro-key-for-alert-tests'; }
  const mails = [];
  const start = new Date(Date.now() + 3 * 3600e3).toISOString(), past = new Date(Date.now() - 3600e3).toISOString();
  const feed = { picks: [
    { id: 'a1b2c3d4e5', league: 'NFL', matchup: 'Jets at Bills', selection: 'Bills -3.5', odds: -110, start, cw: 120, cl: 100, cp: 3, cu: 12.5 },
    { id: 'a1b2c3d4e5', league: 'NFL', matchup: 'Old game', selection: 'Over 44', odds: -110, start: past, cw: 120, cl: 100, cp: 3, cu: 12.5 },
    { id: 'ffffffffff', league: 'NBA', matchup: 'Not followed', selection: 'Lakers +2', odds: -105, start, cw: 1, cl: 1, cp: 0, cu: 0 }] };
  const key = await crypto.subtle.importKey('raw', await crypto.subtle.sign('HMAC', await crypto.subtle.importKey('raw', enc.encode(t.env.HWD_PRO_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']), enc.encode('pending')), 'AES-GCM', false, ['encrypt']);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, enc.encode(JSON.stringify(feed))));
  const blob = Buffer.from(new Uint8Array([...iv, ...ct])).toString('base64');
  const f = t.S.fetch;
  t.S.fetch = async (url, init) => {
    if (String(url).includes('/data/x/pending.bin')) return new Response(blob);
    if (String(url).includes('api.brevo.com')) { mails.push(JSON.parse(init.body)); return new Response('{}', { status: 201 }); }
    return f(url, init);
  };
  Object.assign(t.env, { BREVO_API_KEY: 'k', MAIL_FROM: 'pro@handicapperwatchdog.com', DEV_MAIL_ECHO: '' });
  const run = async (tok = 'tok123') => (await handle(new Request(SITE + '/api/alerts/run', { method: 'POST', headers: { 'x-alerts-token': tok } }), t.env, { fetch: t.S.fetch }));
  assert.equal((await run('wrong')).status, 401);
  await subscribe(t);
  mails.length = 0;
  await t.call('POST', '/api/follows', { id: 'a1b2c3d4e5' });
  assert.equal((await (await run()).json()).emails, 0); // not opted in
  assert.equal((await t.call('POST', '/api/alerts', { on: true })).body.alerts, true);
  assert.equal((await t.call('GET', '/api/me')).body.alerts, true);
  const r1 = await (await run()).json();
  assert.equal(r1.emails, 1); assert.equal(r1.picks, 1);
  assert.equal(mails.length, 1); assert.match(mails[0].textContent, /Bills -3\.5/); assert.doesNotMatch(mails[0].textContent, /Lakers|Over 44/);
  assert.equal((await (await run()).json()).emails, 0); // no repeat
  const link = mails[0].textContent.match(/alerts\/off\?a=([^&\s]+)&s=(\S+)/);
  const bad = await handle(new Request(SITE + '/api/alerts/off?a=' + link[1] + '&s=0000'), t.env, { fetch: t.S.fetch });
  assert.equal(bad.status, 400);
  const off = await handle(new Request(SITE + '/api/alerts/off?a=' + link[1] + '&s=' + link[2]), t.env, { fetch: t.S.fetch });
  assert.equal(off.status, 200);
  assert.equal((await t.call('GET', '/api/me')).body.alerts, false);
});

test('funnel counters: allowed events counted by source, bots and unknown events ignored, other origins refused, summary needs the token', async () => {
  const t = setup({ ALERTS_TOKEN: 'alerts_token_for_tests' });
  const ev = (b, h = {}) => t.call('POST', '/api/ev', JSON.stringify(b), { 'content-type': 'text/plain', 'user-agent': 'Mozilla/5.0', ...h });
  assert.equal((await ev({ e: 'land', s: 'chatgpt.com', l: '/research/odds-and-profit' })).body.ok, true);
  assert.equal((await ev({ e: 'land', s: 'chatgpt.com', l: '/research/odds-and-profit' })).body.ok, true);
  assert.equal((await ev({ e: 'offer_click', s: 'chatgpt.com', slot: '/index|hero' })).body.ok, true);
  assert.equal((await ev({ e: 'purchase', s: 'x' })).body.ok, false);
  assert.equal((await ev({ e: 'pricing', s: 'google.com' }, { 'user-agent': 'Googlebot/2.1' })).body.ok, false);
  assert.equal((await ev({ e: 'pricing', s: '<script>' })).body.ok, true);
  assert.equal((await ev({ e: 'pricing' }, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await t.call('GET', '/api/ev/summary')).status, 401);
  const sum = await t.call('GET', '/api/ev/summary?days=2', undefined, { 'x-alerts-token': 'alerts_token_for_tests' });
  const day = Object.values(sum.body.days)[0];
  assert.equal(day['land chatgpt.com /research/odds-and-profit'], 2);
  assert.equal(day['offer_click chatgpt.com /index|hero'], 1);
  assert.equal(day['pricing script -'], 1);
  assert.equal(Object.keys(day).length, 3);
});

test('checkout carries first party attribution (source, landing page, offer slot) into Stripe metadata, sanitized', async () => {
  const t = setup();
  const c = await t.call('POST', '/api/checkout', { plan: 'monthly', attr: { s: 'Forums.TwoPlusTwo.com', l: '/research/odds-and-profit', slot: '/capper|unl"><x' } });
  const s = t.S.sessions[c.body.url.split('/').pop()];
  assert.equal(s.metadata.src, 'forums.twoplustwo.com'); assert.equal(s.metadata.landing, '/research/odds-and-profit');
  assert.equal(s.metadata.slot, '/capper|unlx'); assert.equal(s.metadata.sub_src, 'forums.twoplustwo.com'); assert.equal(s.metadata.app, 'hwd');
  const d = await t.call('POST', '/api/checkout', { plan: 'annual', email: 'other@example.com' });
  assert.equal(t.S.sessions[d.body.url.split('/').pop()].metadata.src, 'unknown');
});

test('free alerts: sign up, confirm by link, follow without Pro, weekly list once per week, signed unsubscribe stops it', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok_digest' });
  assert.equal((await t.call('POST', '/api/signup', { email: 'bad' })).status, 400);
  assert.equal((await t.call('POST', '/api/signup', { email: 'a@b.co', follow: 'zz' })).status, 400);
  assert.equal((await t.call('POST', '/api/signup', { email: 'bot@b.co', website: 'x' })).body.ok, true);
  const s = await t.call('POST', '/api/signup', { email: 'Fan@Example.com', follow: 'A1B2C3D4E5' });
  assert.equal(s.body.ok, true); assert.match(s.body.dev_link, /account\.html\?confirm=/);
  const list = async (week = '2026-W47') => (await t.call('GET', '/api/digest/list?week=' + week, undefined, { 'x-alerts-token': 'tok_digest' })).body;
  assert.equal((await list()).accounts.length, 0); // not confirmed yet
  assert.equal((await t.call('GET', '/api/digest/list?week=2026-W47')).status, 401);
  const tok = s.body.dev_link.split('confirm=')[1];
  const c = await t.call('POST', '/api/signup/confirm', { token: tok });
  assert.equal(c.status, 200); assert.equal(c.body.follows, 1);
  assert.equal((await t.call('POST', '/api/signup/confirm', { token: tok })).status, 400); // one use
  const me = (await t.call('GET', '/api/me')).body;
  assert.equal(me.signed_in, true); assert.equal(me.pro, false); assert.equal(me.digest, true);
  assert.deepEqual((await t.call('POST', '/api/follows', { id: 'ffffff0001' })).body.ids, ['a1b2c3d4e5', 'ffffff0001']);
  const l1 = await list();
  assert.equal(l1.accounts.length, 1); assert.equal(l1.accounts[0].email, 'fan@example.com');
  assert.deepEqual(l1.accounts[0].follows, ['a1b2c3d4e5', 'ffffff0001']);
  assert.equal((await t.call('POST', '/api/digest/sent', { week: '2026-W47', id: l1.accounts[0].id }, { 'x-alerts-token': 'tok_digest' })).body.ok, true);
  assert.equal((await list()).accounts.length, 0); // sent this week
  assert.equal((await list('2026-W48')).accounts.length, 1);
  const u = new URL(l1.accounts[0].unsub);
  const off = await handle(new Request(SITE + u.pathname + u.search), t.env, { fetch: t.S.fetch });
  assert.equal(off.status, 200);
  assert.equal((await list('2026-W48')).accounts.length, 0);
  assert.equal((await t.call('POST', '/api/digest', { on: true, reviews: true })).body.digest, true);
  assert.equal((await list('2026-W48')).accounts[0].reviews, true);
  for (let i = 0; i < 23; i++) await t.call('POST', '/api/follows', { id: 'abcdef' + String(i).padStart(4, '0') });
  assert.equal((await t.call('POST', '/api/follows', { id: 'abcdef9999' })).status, 400); // free cap 25
});

// tools/send_digest.py and tools/send_daily.py are scripts: they send the token and no Origin header.
const script = (t, method, path, body, token = 'tok') => handle(new Request(SITE + path, { method, headers: { 'content-type': 'application/json', 'x-alerts-token': token },
  body: body ? JSON.stringify(body) : undefined }), t.env, { fetch: t.S.fetch });
test('the weekly sender can mark an address sent without a browser origin; a wrong token cannot', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok' });
  assert.equal((await script(t, 'POST', '/api/digest/sent', { week: '2026-W50', id: 'abcdefgh1234' })).status, 200);
  assert.equal(await t.env.KV.get('dg:2026-W50:abcdefgh1234'), '1');
  assert.equal((await script(t, 'POST', '/api/digest/sent', { week: '2026-W50', id: 'abcdefgh1234' }, 'nope')).status, 401);
});

test('Pro preferences: 401 signed out, 402 without Pro, partial saves merge, bad input is dropped, billing record untouched', async () => {
  const t = setup();
  assert.equal((await t.call('GET', '/api/prefs')).status, 401);
  const su = await t.call('POST', '/api/signup', { email: 'free@example.com' });
  await t.call('POST', '/api/signup/confirm', { token: su.body.dev_link.split('confirm=')[1] });
  assert.equal((await t.call('GET', '/api/prefs')).status, 402);
  const p = setup(); await subscribe(p);
  const acct = () => [...p.env.KV.m].filter(([k]) => k.startsWith('acct:')).map(([, v]) => v.val).join();
  const before = acct();
  const d = (await p.call('GET', '/api/prefs')).body;
  assert.equal(d.daily, false); assert.equal(d.min_agree, 5); assert.deepEqual(d.views, []);
  const s1 = (await p.call('POST', '/api/prefs', { sports: ['NFL', 'CURLING'], min_agree: 999, rules: { a1b2c3d4e5: { streak: 4 }, 'bad id': { streak: 4 } } })).body;
  assert.deepEqual(s1.sports, ['NFL']); assert.equal(s1.min_agree, 50); assert.deepEqual(s1.rules, { a1b2c3d4e5: { results: true, streak: 4 } });
  const s2 = (await p.call('POST', '/api/prefs', { views: [{ n: 'NFL <b>losses', sp: 'NFL', res: 'L', days: 30 }, { sp: 'no name' }], seen: 5, status: 'active' })).body;
  assert.deepEqual(s2.sports, ['NFL']); assert.equal(s2.views.length, 1); assert.equal(s2.views[0].n, 'NFL blosses'); assert.equal(s2.seen, 0); assert.equal('status' in s2, false);
  assert.equal(acct(), before);
  assert.equal((await p.call('POST', '/api/prefs', { views: [{ n: 'x'.repeat(30000) }] })).status, 413);
  assert.deepEqual(cleanPrefs([1]), cleanPrefs(null));
  // DISCOVERY_20261210: saved screens keep known keys only, capped at 12, nameless ones dropped
  const sc = (await p.call('POST', '/api/prefs', { screens: [{ n: 'NFL <i>', sp: 'NFL', min: 100, dir: -1, up30: true, junk: 'x', q: '' }, { sp: 'NBA' }].concat(Array.from({ length: 20 }, (_, i) => ({ n: 's' + i }))) })).body;
  assert.deepEqual(sc.screens[0], { sp: 'NFL', min: '100', dir: '-1', up30: 'true', n: 'NFL i' });
  assert.equal(sc.screens.length, 11);
});

test('since your last visit: a reload keeps the marker, a return after 6 hours moves it', async () => {
  const t = setup(); await subscribe(t);
  const v1 = (await t.call('POST', '/api/prefs', { visit: 1 })).body;
  assert.equal(v1.prev, 0); assert.ok(v1.seen > 0);
  assert.deepEqual((await t.call('POST', '/api/prefs', { visit: 1 })).body, v1);
  const k = [...t.env.KV.m.keys()].find((x) => x.startsWith('prefs:')), old = T() - 8 * 3600;
  await t.env.KV.put(k, JSON.stringify({ ...v1, seen: old }));
  const v2 = (await t.call('POST', '/api/prefs', { visit: 1 })).body;
  assert.equal(v2.prev, old); assert.ok(v2.seen > old);
});

test('daily summary: opt in, listed once a day, only while Pro, its own link leaves the weekly email on', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok' }); await subscribe(t);
  const list = async (day = '2026-12-08') => (await (await script(t, 'GET', '/api/daily/list?day=' + day)).json()).accounts;
  assert.equal((await script(t, 'GET', '/api/daily/list?day=2026-12-08', null, 'nope')).status, 401);
  assert.equal((await script(t, 'GET', '/api/daily/list?day=today')).status, 400);
  assert.equal((await list()).length, 0);                                   // off until the customer turns it on
  await t.call('POST', '/api/follows', { id: 'a1b2c3d4e5' });
  await t.call('POST', '/api/digest', { on: true });
  await t.call('POST', '/api/prefs', { daily: true, sports: ['NBA'] });
  const [a] = await list();
  assert.deepEqual(a.follows, ['a1b2c3d4e5']); assert.deepEqual(a.sports, ['NBA']);
  assert.equal('email' in a, false);                                        // addresses stay inside the API
  const rec = JSON.parse(await t.env.KV.get('acct:' + a.id));
  await t.env.KV.put('acct:' + a.id, JSON.stringify({ ...rec, status: 'canceled' }));
  assert.equal((await list('2026-12-09')).length, 0);                       // no Pro, no daily email
  await t.env.KV.put('acct:' + a.id, JSON.stringify(rec));
  const u = new URL(a.unsub), off = (q) => handle(new Request(SITE + u.pathname + q), t.env, { fetch: t.S.fetch });
  assert.equal((await off(u.search.replace(/s=[^&]+/, 's=bad'))).status, 400); assert.equal((await list('2026-12-09')).length, 1);
  assert.match(await (await off(u.search)).text(), /daily summary is off/);
  assert.equal((await list('2026-12-09')).length, 0); assert.equal((await t.call('GET', '/api/me')).body.digest, true);
  await t.call('POST', '/api/prefs', { daily: true });
  await off(u.search.replace('&k=daily', ''));                              // the general link stops everything
  assert.equal((await list('2026-12-09')).length, 0); assert.equal((await t.call('GET', '/api/me')).body.digest, false);
});

test('daily summary is mailed by the API: once a day, never empty, never after opt out, retried only after a clear refusal', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok', DEV_MAIL_ECHO: '1' }); await subscribe(t);
  Object.assign(t.env, { DEV_MAIL_ECHO: '', BREVO_API_KEY: 'k', MAIL_FROM: 'contact@example.com' });
  await t.call('POST', '/api/prefs', { daily: true, sports: ['NFL'] });
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const list = async () => (await (await script(t, 'GET', '/api/daily/list?day=' + day)).json()).accounts;
  const [a] = await list(), mails = () => (t.S.mails || []).filter((m) => /daily summary/.test(m.body.subject));
  const send = async (b = {}, tok) => { const r = await script(t, 'POST', '/api/daily/send', { day, id: a.id, text: 'Your results', ...b }, tok); return [r.status, (await r.json()).sent]; };
  assert.equal((await send({}, 'nope'))[0], 401);
  assert.equal((await send({ text: '  ' }))[0], 400); assert.equal((await send({ day: '2026-01-01' }))[0], 400);
  assert.deepEqual(await send({ id: 'nobody00000' }), [200, false]);
  t.S.mailStatus = 500; assert.equal((await send())[0], 502); assert.equal((await list()).length, 1);   // refused: due again
  t.S.mailStatus = 200; assert.deepEqual(await send(), [200, true]);
  assert.deepEqual(await send(), [200, false]); assert.equal(mails().length, 1); assert.equal((await list()).length, 0);
  assert.match(mails()[0].body.headers['List-Unsubscribe'], /^<https:.*&k=daily>$/);
  const key = 'dy:' + day + ':' + a.id, f = t.S.fetch; await t.env.KV.delete(key);
  t.S.fetch = async (u, i) => { if (String(u).includes('brevo')) throw new Error('timeout'); return f(u, i); };
  assert.equal((await send())[0], 502); assert.equal((await list()).length, 0);                          // no answer: never risk a second copy
  t.S.fetch = f; await t.env.KV.delete(key);
  await t.call('POST', '/api/prefs', { daily: false });
  assert.deepEqual(await send(), [200, false]); assert.equal(mails().length, 1);
});

test('Pro morning email switch: off stops everybody, default reaches members who never said no, unset stays opt in', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok' }); await subscribe(t);
  const list = async () => (await (await script(t, 'GET', '/api/daily/list?day=2026-12-08')).json()).accounts;
  const daily = async () => (await t.call('GET', '/api/prefs')).body.daily;
  assert.equal((await list()).length, 0); assert.equal(await daily(), false);        // unset: opt in, as before
  t.env.PRO_MORNING = 'default';
  const [a] = await list(); assert.ok(a); assert.equal(await daily(), true);          // never chose: on, and the dashboard says so
  assert.equal('email' in a, false);
  await t.call('POST', '/api/prefs', { visit: 1 }); assert.equal((await list()).length, 1);   // another setting is not a choice
  const key = 'acct:' + a.id, rec = JSON.parse(await t.env.KV.get(key));
  for (const over of [{ status: 'canceled' }, { digest: false }]) {                   // not Pro any more, or stopped all our email
    await t.env.KV.put(key, JSON.stringify({ ...rec, ...over })); assert.equal((await list()).length, 0, JSON.stringify(over));
  }
  await t.env.KV.put(key, JSON.stringify(rec)); assert.equal((await list()).length, 1);
  const u = new URL(a.unsub), hit = () => handle(new Request(SITE + u.pathname + u.search), t.env, { fetch: t.S.fetch });
  await t.env.KV.delete('prefs:' + a.id); await hit();                                // the email's own link, with no settings saved yet
  assert.equal((await list()).length, 0); assert.equal(await daily(), false);
  await t.call('POST', '/api/prefs', { daily: true }); assert.equal((await list()).length, 1);
  t.env.PRO_MORNING = 'off'; assert.equal((await list()).length, 0); assert.equal(await daily(), false);
  t.env.PRO_MORNING = 'default'; await t.call('POST', '/api/prefs', { daily: false });
  assert.equal((await list()).length, 0);                                            // turned off on the dashboard: stays off
  await t.call('POST', '/api/prefs', { sports: ['NBA'] }); assert.equal((await list()).length, 0);
  await t.env.KV.put('prefs:' + a.id, JSON.stringify({ daily: false, sports: ['NBA'] }));   // saved before this switch existed
  assert.equal((await list()).length, 0);
});

test('Pro morning email: html goes beside the text, once a day, and the switch also stops the sender', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok', PRO_MORNING: 'default' }); await subscribe(t);
  Object.assign(t.env, { DEV_MAIL_ECHO: '', BREVO_API_KEY: 'k', MAIL_FROM: 'contact@example.com' });
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const [a] = (await (await script(t, 'GET', '/api/daily/list?day=' + day)).json()).accounts;
  const mails = () => (t.S.mails || []).filter((m) => /daily summary/.test(m.body.subject));
  const send = async () => (await (await script(t, 'POST', '/api/daily/send', { day, id: a.id, text: 'Words', html: '<p>Words</p>' })).json()).sent;
  t.env.PRO_MORNING = 'off'; assert.equal(await send(), false); assert.equal(mails().length, 0);
  t.env.PRO_MORNING = 'default';
  assert.equal(await send(), true); assert.equal(await send(), false); assert.equal(mails().length, 1);
  assert.equal(mails()[0].body.textContent, 'Words'); assert.equal(mails()[0].body.htmlContent, '<p>Words</p>');
});

test('Pro morning email footer: the mailing address comes from the environment, under our name, in text and html', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok', PRO_MORNING: 'default', MAIL_POSTAL: '1 Test St, PO Box 0 & Co, Town, CA 00000' }); await subscribe(t);
  Object.assign(t.env, { DEV_MAIL_ECHO: '', BREVO_API_KEY: 'k', MAIL_FROM: 'contact@example.com' });
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const [a] = (await (await script(t, 'GET', '/api/daily/list?day=' + day)).json()).accounts;
  const r = await script(t, 'POST', '/api/daily/send', { day, id: a.id, text: 'Words\n\nHandicapper Watchdog\n\nStop it: x', html: '<body><p>Words<br>Handicapper Watchdog<br>Stop</p></body>' });
  assert.equal((await r.json()).sent, true);
  const m = t.S.mails.filter((x) => /daily summary/.test(x.body.subject))[0].body;
  assert.equal(m.textContent, 'Words\n\nHandicapper Watchdog\n1 Test St, PO Box 0 & Co, Town, CA 00000\n\nStop it: x');
  assert.equal(m.htmlContent, '<body><p>Words<br>Handicapper Watchdog<br>1 Test St, PO Box 0 &amp; Co, Town, CA 00000<br>Stop</p></body>');
  assert.equal(withPostal({ MAIL_POSTAL: 'A' }, 'x'), 'x\n\nA'); assert.equal(withPostal({ MAIL_POSTAL: 'A' }, '<body>x</body>', true), '<body>x<p>A</p></body>');
  assert.equal(withPostal({}, 'x'), 'x'); assert.equal(withPostal({ MAIL_POSTAL: 'A' }, '', true), '');
});

test('crawler visits to pages that do not exist never reach the funnel and are counted as bots', async () => {
  for (const l of ['/handicappers/reviews/learn/sportsbooks/research/sportsbooks', '/handicappers/handicappers/pricing', '/handicappers/research/sports/mlb', '/learn/cappers']) assert.equal(phantomPath(l), true, l);
  for (const l of ['/index', '/cappers', '/pricing', '/sports/nfl', '/reviews/stu-feiner', '/reviews/index', '/handicappers/fb5fa6ab1f', '/sportsbooks/draftkings-review/index', '/learn/units-and-roi', '/research/sports', '/sportsbooks/reviews/how-we-rate', undefined]) assert.equal(phantomPath(l), false, String(l));
  const t = setup({ ALERTS_TOKEN: 'tok' });
  const ev = (b, ua) => t.call('POST', '/api/ev', JSON.stringify(b), { 'content-type': 'text/plain', 'user-agent': ua || 'Mozilla/5.0' });
  assert.equal((await ev({ e: 'land', s: 'google.com', l: '/handicappers/reviews/learn/index' })).body.ok, false);
  assert.equal((await ev({ e: 'land', s: 'google.com', l: '/index' }, 'python-requests/2.31')).body.ok, false);
  assert.equal((await ev({ e: 'land', s: 'google.com', l: '/reviews/stu-feiner' })).body.ok, true);
  const s = await (await script(t, 'GET', '/api/ev/summary?days=1&classes=1')).json();
  assert.deepEqual(Object.values(s.days)[0], { 'land google.com /reviews/stu-feiner': 1 });
  assert.deepEqual(Object.values(s.classes)[0], { 'land bot google.com': 2, 'land unengaged google.com': 1 });
});

test('the purchase email opens with the product and leaves billing to the end', async () => {
  const t = setup({ DEV_MAIL_ECHO: '1' }); await subscribe(t);
  const m = JSON.parse(await t.env.KV.get('dev:mails')).find((x) => /dashboard is ready/.test(x.subject));
  assert.ok(m.text.indexOf('/betting-board.html') < m.text.indexOf('Billing and cancellation')); assert.match(m.text, /betting-board\.html/);
});

test('Pro usage is counted once per account, kind and day, and reported as counts only', async () => {
  const t = setup();
  await t.call('GET', '/api/pro/key?id=pending');   // signed out: nothing counted
  assert.equal([...t.env.KV.m.keys()].filter((k) => k.startsWith('use:')).length, 0);
  await subscribe(t);
  for (const id of ['pending', 'pending', '0123456789', 'abcdefabcd', 'consensus-' + new Date().toISOString().slice(0, 10).replace(/-/g, '')]) await t.call('GET', '/api/pro/key?id=' + id);
  const keys = [...t.env.KV.m.keys()].filter((k) => k.startsWith('use:'));
  assert.equal(keys.length, 1);
  const row = Object.values(JSON.parse(t.env.KV.m.get(keys[0]).val))[0];
  assert.deepEqual(row.k.sort(), ['consensus', 'pending', 'profile']); assert.equal(row.n, 1);
  assert.deepEqual(useSummary({ a: { x: ['board'], y: ['profile'] }, b: { x: ['board'] } }),
    { subscribers: 2, returned_2_days: 1, returned_5_days: 0, board: 1, profile: 1, consensus: 0, pending: 0 });
});

test('member usage report: token only, no personal details, idle paying members first', async () => {
  const t = setup({ ALERTS_TOKEN: 'tok' }); await subscribe(t);
  await t.call('GET', '/api/me'); await t.call('GET', '/api/me'); await t.call('GET', '/api/pro/key?id=pending');
  assert.equal((await t.call('GET', '/api/ev/summary?members=1')).status, 401);
  const r = await t.call('GET', '/api/ev/summary?members=1&days=30', undefined, { 'x-alerts-token': 'tok' });
  const text = typeof r.text === 'string' ? r.text : JSON.stringify(r.body ?? r.json ?? r.data);
  assert.doesNotMatch(text, /@|cus_|sub_|"email"/);
  const m = JSON.parse(text).members;
  assert.equal(m.length, 1); assert.equal(m[0].visits, 1); assert.equal(m[0].idle, false); assert.equal(m[0].never_opened_pending, false);
  const T = 1782000000, pay = (id, x) => ({ id, email: id + '@x.test', status: 'active', plan: 'monthly', period_end: T + 5 * 86400, ...x });
  const rows = memberUse([pay('busy', {}), pay('gone', {}), pay('free', { status: 'none' })], { '2026-06-20': { busy: { k: ['pending'], n: 3, s: 1, l: T } }, '2026-06-01': { gone: ['board'] } }, T);
  assert.deepEqual(rows.map((x) => [x.id, x.idle, x.visits]), [['gone', true, 1], ['busy', false, 3]]);
  assert.doesNotMatch(JSON.stringify(rows), /@/);
});

// ---------- customer lifecycle ----------
const fail = (id, sub, created) => ({ id, type: 'invoice.payment_failed', created, data: { object: { id: 'in_' + id, customer: sub.customer, subscription: sub.id } } });
const upd = (id, sub, type = 'updated') => ({ id, type: 'customer.subscription.' + type, created: T(), data: { object: { ...sub } } });
const acctOf = async (t, email = 'fan@example.com') => JSON.parse(await t.env.KV.get('acct:' + await t.env.KV.get('email:' + email)));
const put = async (t, a) => t.env.KV.put('acct:' + a.id, JSON.stringify(a));
const mails = (t, to) => (t.S.mails || []).filter((m) => JSON.stringify(m.body.to).includes(to));
const MAIL = { BREVO_API_KEY: 'brevo_test', MAIL_FROM: 'pro@handicapperwatchdog.com', DEV_MAIL_ECHO: '', ALERTS_TOKEN: 'job_token', PURCHASE_NOTIFY_EMAIL: 'owner@example.com' };
const tokenIn = (m) => JSON.stringify(m.body).match(/account\.html\?(login|newemail)=([A-Za-z0-9_-]+)/)[2];
const job = (t, token = 'job_token') => handle(new Request('https://api.example/api/reconcile', { method: 'POST', headers: { 'x-alerts-token': token } }), t.env, { fetch: t.S.fetch });

test('welcome email signs a second device straight in, once', async () => {
  const t = setup(MAIL);
  await subscribe(t);
  const welcome = mails(t, 'fan@example.com')[0];
  assert.match(JSON.stringify(welcome.body), /next=dashboard/);
  const tok = tokenIn(welcome);
  t.setCookie('');
  assert.equal((await t.call('GET', '/api/me')).body.signed_in, false);
  assert.equal((await t.call('POST', '/api/login/verify', { token: tok })).body.pro, true);
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  t.setCookie('');
  assert.equal((await t.call('POST', '/api/login/verify', { token: tok })).status, 400);
});

test('stale or out of order webhooks never override what Stripe holds now', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  const oldActive = upd('evt_old', t.S.subs[sub.id]);
  t.S.subs[sub.id].status = 'canceled';
  await t.hook(upd('evt_del', t.S.subs[sub.id], 'deleted'));
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
  await t.hook(oldActive); // delivered hours late
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
});

test('grace is 3 days from the first failed charge, retries do not extend it, recovery clears it', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  const s = t.S.subs[sub.id], first = T() - 2 * DAY;
  s.status = 'past_due';
  s.items.data[0].current_period_start = first - 3600;
  s.items.data[0].current_period_end = T() + 28 * DAY; // Stripe already shows the next period
  await t.hook(fail('f1', s, first));
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  await t.hook(fail('f2', s, T()));
  let a = await acctOf(t);
  assert.equal(a.past_due_since, first);
  assert.equal(entitlement(a, first + 3 * DAY + 60).pro, false);
  s.status = 'active';
  await t.hook({ id: 'evt_paid', type: 'invoice.paid', created: T(), data: { object: { customer: s.customer, subscription: s.id } } });
  a = await acctOf(t);
  assert.equal(a.past_due_since, undefined); assert.equal(a.payment_failed, false);
  await t.hook(fail('f_late', s, first)); // a failure notice arriving after the money did
  assert.equal((await acctOf(t)).payment_failed, false);
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
});

test('renewal moves the period forward and access continues', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  const end = T() + 60 * DAY;
  t.S.subs[sub.id].items.data[0].current_period_end = end;
  await t.hook({ id: 'evt_renew', type: 'invoice.paid', created: T(), data: { object: { customer: sub.customer, subscription: sub.id } } });
  const me = await t.call('GET', '/api/me');
  assert.equal(me.body.pro, true); assert.equal(me.body.period_end, end);
});

test('full refund of the current charge or a dispute ends access; partial, old month and other products do not', async () => {
  const charge = (id, sub, refunded, type = 'charge.refunded') => ({ id, type, created: T(), data: { object: { payment_intent: 'pi_' + sub.id, refunded } } });
  const t = setup();
  const { sub } = await subscribe(t);
  await t.hook(charge('r_part', sub, false));
  assert.equal(t.S.subs[sub.id].status, 'active');
  t.S.subs[sub.id].latest_invoice = 'in_newer';
  await t.hook(charge('r_old', sub, true));
  assert.equal(t.S.subs[sub.id].status, 'active');
  await t.hook({ id: 'r_tmr', type: 'charge.refunded', data: { object: { payment_intent: 'pi_other_product', refunded: true } } });
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  t.S.subs[sub.id].latest_invoice = 'in_' + sub.id;
  await t.hook(charge('r_full', sub, true));
  assert.equal(t.S.subs[sub.id].status, 'canceled');
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 402);

  const d = setup();
  const x = await subscribe(d);
  await d.hook(charge('dp', x.sub, undefined, 'charge.dispute.created'));
  assert.equal(d.S.subs[x.sub.id].status, 'canceled');
  assert.equal((await d.call('GET', '/api/me')).body.pro, false);
});

test('daily check repairs missed webhooks, creates a missing account, never cancels, needs the job token', async () => {
  const t = setup(MAIL);
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].status = 'canceled'; // webhook never arrived
  t.S.customers.cus_lost = { id: 'cus_lost', email: 'Lost@Example.com' };
  const lost = t.S.makeSub('cus_lost', 'price_a');
  t.S.customers.cus_tmr = { id: 'cus_tmr', email: 'tmr@example.com' };
  t.S.makeSub('cus_tmr', 'price_other_product');
  assert.equal((await job(t, 'wrong')).status, 401);
  const r = await (await job(t)).json();
  assert.deepEqual(r, { checked: 2, changed: 2, duplicates: 0, errors: 0 });
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
  assert.equal(entitlement(await acctOf(t, 'lost@example.com')).pro, true);
  assert.equal(await t.env.KV.get('email:tmr@example.com'), null);
  assert.equal(mails(t, 'lost@example.com').length, 1);
  assert.deepEqual(await (await job(t)).json(), { checked: 2, changed: 0, duplicates: 0, errors: 0 });
  assert.equal(mails(t, 'lost@example.com').length, 1);
  assert.equal(t.S.subs[lost.id].status, 'active');
  assert.ok(!t.S.calls.some((c) => c.startsWith('DELETE') || c.includes('refunds')));
});

test('a resubscriber is not canceled because the account still shows the dead subscription', async () => {
  const t = setup();
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].status = 'canceled'; // deletion webhook missed, account still says active
  const next = t.S.makeSub(sub.customer, 'price_m');
  await t.hook(upd('evt_new', next, 'created'));
  assert.equal(t.S.subs[next.id].status, 'active');
  assert.equal(t.S.refunds.length, 0);
  assert.equal((await acctOf(t)).subscription, next.id);
});

test('a paying subscriber with no account recovers access by email; strangers get the same reply and no mail', async () => {
  const t = setup(MAIL);
  t.S.customers.cus_old = { id: 'cus_old', email: 'early@example.com' };
  t.S.makeSub('cus_old', 'price_m');
  const none = await t.call('POST', '/api/login', { email: 'nobody@example.com' });
  assert.equal(mails(t, 'nobody@example.com').length, 0);
  const r = await t.call('POST', '/api/login', { email: 'Early@Example.com' });
  assert.deepEqual(r.body, none.body);
  const got = mails(t, 'early@example.com');
  const link = got.map((m) => JSON.stringify(m.body)).filter((b) => b.includes('login=')).pop();
  assert.equal((await t.call('POST', '/api/login/verify', { token: link.match(/login=([A-Za-z0-9_-]+)/)[1] })).body.pro, true);
});

test('email change needs the new inbox, tells the old one, moves Stripe and signs other devices out', async () => {
  const t = setup(MAIL);
  const { sub } = await subscribe(t);
  const otherDevice = t.getCookie();
  assert.equal((await t.call('POST', '/api/email', { email: 'new@example.com' })).status, 200);
  assert.equal((await acctOf(t)).email, 'fan@example.com'); // nothing changes before the new inbox confirms
  assert.match(JSON.stringify(mails(t, 'fan@example.com').pop().body), /Email change requested/);
  const tok = tokenIn(mails(t, 'new@example.com')[0]);
  assert.equal((await t.call('POST', '/api/email/confirm', { token: tok })).body.email, 'new@example.com');
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  assert.equal(t.S.customers[sub.customer].email, 'new@example.com');
  assert.equal(await t.env.KV.get('email:fan@example.com'), null);
  assert.equal((await t.call('POST', '/api/email/confirm', { token: tok })).status, 400);
  t.setCookie(otherDevice);
  assert.equal((await t.call('GET', '/api/me')).body.signed_in, false);
  t.setCookie('');
  assert.equal((await t.call('POST', '/api/email', { email: 'x@example.com' })).status, 401);
});

test('email change cannot take over another subscriber', async () => {
  const t = setup(MAIL);
  await subscribe(t, 'monthly', 'victim@example.com');
  t.setCookie('');
  await subscribe(t, 'monthly', 'fan@example.com');
  await t.call('POST', '/api/email', { email: 'victim@example.com' });
  const tok = tokenIn(mails(t, 'victim@example.com').pop());
  assert.equal((await t.call('POST', '/api/email/confirm', { token: tok })).status, 409);
  assert.equal((await acctOf(t, 'victim@example.com')).email, 'victim@example.com');
});

test('sign in lasts 30 days from the last visit', async () => {
  const t = setup();
  await subscribe(t);
  const real = Date.now;
  try {
    const old = t.getCookie();
    Date.now = () => real() + 20 * DAY * 1000;
    await t.call('GET', '/api/me');
    assert.notEqual(t.getCookie(), old);
    Date.now = () => real() + 45 * DAY * 1000; // past the first cookie, inside the renewed one
    assert.equal((await t.call('GET', '/api/me')).body.signed_in, true);
    t.setCookie(old);
    assert.equal((await t.call('GET', '/api/me')).body.signed_in, false);
  } finally { Date.now = real; }
});

test('premium keys change daily: build.py seals, shipped pro.js opens, cancelled gets no new key', async () => {
  const t = setup();
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'hwd-'));
  const day = new Date().toISOString().slice(0, 10).replace(/-/g, '');
  const py = `import os,sys;os.environ['HWD_PRO_KEY']='pro_key_for_tests_only';sys.path.insert(0,${JSON.stringify(join(here, '..'))});import build;d=${JSON.stringify(dir)};open(os.path.join(d,'c'),'w').write(build.seal_daily('capper:0123456789',{'v':'c'}));open(os.path.join(d,'p'),'w').write(build.seal_daily('pending',{'v':'p'}))`;
  execFileSync('python', ['-c', py]);
  const src = readFileSync(join(here, '..', 'pro.js'), 'utf8');
  // Model a browser which still thinks it has access. The server must decide.
  const cut = 'const state={pro:true,signed_in:true}, document={addEventListener(){}}, window=document, setTimeout=()=>0;' +
    src.slice(src.indexOf('function b64bytes'), src.indexOf('// Content pages load this file only'));
  const keys = [];
  const open = new Function('fetch', 'API', 'ROOT', cut + 'return openDaily;')(async (url) => {
    if (url.startsWith('/api/')) { const r = await t.call('GET', url); if (r.body.key) keys.push(r.body.key); return { ok: r.status === 200, status: r.status, json: async () => r.body }; }
    return { ok: true, status: 200, text: async () => readFileSync(join(dir, url), 'utf8') };
  }, '', '');
  const { sub } = await subscribe(t);
  assert.equal((await open('c', '0123456789')).v, 'c');
  assert.equal((await open('p', 'pending')).v, 'p');
  assert.ok(readFileSync(join(dir, 'c'), 'utf8').startsWith(day + '.'));
  const undated = (await t.call('GET', '/api/pro/key?id=0123456789')).body.key;
  assert.notEqual(keys[0], undated);
  const future = new Date(Date.now() + 2 * DAY * 1000).toISOString().slice(0, 10).replace(/-/g, '');
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789-' + future)).status, 400);
  assert.equal((await t.call('GET', '/api/pro/key?id=pending-20200101')).status, 400);
  t.S.subs[sub.id].status = 'canceled';
  await t.hook(upd('evt_end', t.S.subs[sub.id], 'deleted'));
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789-' + day)).status, 402);
});

test('daily check ends an account whose cancellation was missed, even when a newer ended duplicate exists', async () => {
  const t = setup(MAIL);
  const { sub } = await subscribe(t);
  t.S.subs[sub.id].status = 'canceled';
  t.S.makeSub(sub.customer, 'price_m', 'canceled', { created: T() + 10 });
  assert.deepEqual(await (await job(t)).json(), { checked: 1, changed: 1, duplicates: 0, errors: 0 });
  assert.equal((await t.call('GET', '/api/me')).body.pro, false);
});

test('optional exit: no response, invalid, other and all choices cancel exactly once', async () => {
  for (const reason of ['', 'bad', 'seller_picks', 'testing', 'too_expensive', 'low_value', 'unused', 'one_time', 'renewal_control', 'picks', 'accuracy', 'too_complex', 'missing_features', 'technical', 'other']) {
    const t = setup({ EXIT_REPORT_TOKEN: 'private' });
    const {sub} = await subscribe(t);
    assert.equal((await t.call('GET','/api/me')).body.can_cancel,true);
    const send = () => t.call('POST','/api/cancel',{reason,comment:'my note'});
    assert.equal((await send()).status,200);
    assert.equal((await send()).status,200);
    assert.ok(t.S.subs[sub.id].cancel_at_period_end);
    assert.equal(t.S.calls.filter(x=>x==='POST /v1/subscriptions/'+sub.id).length,1);
    await Promise.all(t.jobs);
    assert.equal((await t.call('GET','/api/exit-report')).status,401);
    const result = (await t.call('GET','/api/exit-report',undefined,{'x-exit-token':'private'})).body;
    assert.deepEqual(result.counts,{[!reason || reason==='bad'?'skip':reason]:1});
    assert.equal(result.notes[0]?.comment,!reason || reason==='bad'?undefined:'my note');
  }
});
test('optional exit: rejects other customers, other products and unsigned requests', async () => {
  const t = setup();
  const send = () => t.call('POST','/api/cancel',{});
  assert.equal((await send()).status,401);
  const {sub} = await subscribe(t);
  const s = t.S.subs[sub.id], customer=s.customer;
  s.customer='cus_other';
  assert.equal((await send()).status,409);
  s.customer=customer; s.items.data[0].price.id='price_elsewhere';
  assert.equal((await send()).status,409);
  assert.equal(s.cancel_at_period_end,false);
});
test('optional exit: feedback failure cannot prevent cancellation', async () => {
  const t=setup(); const {sub}=await subscribe(t,'annual');
  const put=t.env.KV.put;
  t.env.KV.put=(key,...args)=>key.startsWith('exit:')?Promise.reject(Error('offline')):put(key,...args);
  assert.equal((await t.call('POST','/api/cancel',{reason:'other'})).status,200);
  await Promise.all(t.jobs);
  assert.ok(t.S.subs[sub.id].cancel_at_period_end);
});
test('optional exit: portal answer suppresses prompt and survives repeated webhook', async () => {
  const t=setup({EXIT_REPORT_TOKEN:'private'}); const {sub}=await subscribe(t);
  const s=t.S.subs[sub.id]; s.cancel_at=T()+86400; s.cancellation_details={feedback:'unused'};
  for (const id of ['evt_p1','evt_p2']) await t.hook({id,type:'customer.subscription.updated',data:{object:s}});
  await new Promise(r=>setTimeout(r,20));
  const me=(await t.call('GET','/api/me')).body;
  assert.ok(me.feedback_recorded && me.cancel_at_period_end);
  const r=await t.call('GET','/api/exit-report',undefined,{'x-exit-token':'private'});
  assert.deepEqual(r.body.counts,{unused:1});
});

test('private grade deadline follows subscriber state', async () => {
 const t=setup();
 const me=async()=> (await t.call('GET','/api/me')).body;
 assert.equal((await me()).grade_until,null);
 const {sub}=await subscribe(t);
 const current=await me();
 assert(current.grade_until>T() && current.grade_until<=current.period_end);
 t.S.subs[sub.id].status='past_due';
 await t.hook({id:'evt_grade_fail',type:'invoice.payment_failed',data:{object:{customer:sub.customer,subscription:sub.id}}});
 const grace=await me();
 assert(grace.grade_until>T()+2*DAY && grace.grade_until<=T()+3*DAY && grace.grade_until<grace.period_end);
 t.S.subs[sub.id].status='canceled';
 await t.hook({id:'evt_grade_stop',type:'customer.subscription.deleted',data:{object:{...t.S.subs[sub.id],status:'canceled'}}});
 assert.equal((await me()).grade_until,null);
});
test('isolated release preserves paid key access, limits retry proof, restores paid access on recovery', async () => {
  const t=setup();
  const { sub }=await subscribe(t);
  const s=t.S.subs[sub.id];
  const me=async()=> (await t.call('GET','/api/me')).body;
  const key=async()=> (await t.call('GET','/api/pro/key?id=0123456789')).status;
  assert.equal(await key(),200);
  const first=T()-2*DAY;
  s.status='past_due';
  s.items.data[0].current_period_end=T()+28*DAY;
  await t.hook(fail('isolated1',s,first));
  await t.hook(fail('isolated2',s,T()));
  assert.equal((await me()).grade_until,first+3*DAY);
  assert.equal(await key(),200);
  s.status='active';
  await t.hook({id:'isolated_recovered',type:'invoice.paid',created:T(),data:{object:{customer:s.customer,subscription:s.id}}});
  assert.equal(await key(),200);
  assert((await me()).grade_until>first+3*DAY);
  assert.equal((await me()).pro,true);
});

test('scheduled cancellation stops access at the paid boundary even before the deletion notification', async () => {
  const t = setup();
  const {sub} = await subscribe(t);
  const active = await t.call('GET','/api/me');
  assert.equal(active.body.pro,true);
  assert.ok(active.body.grade_until > T());
  const update = t.S.subs[sub.id];
  update.cancel_at_period_end = true;
  update.items.data[0].current_period_end = T();
  await t.hook({id:'evt_boundary',type:'customer.subscription.updated',data:{object:update}});
  assert.equal((await t.call('GET','/api/me')).body.pro,false);
  for (const path of ['/api/pro/key?id=board','/api/pro/key?id=pending','/api/pro/key?id=0123456789','/api/prefs']) {
    assert.equal((await t.call('GET',path)).status,402);
  }
  assert.equal(entitlement({status:'active',period_end:T()-1,cancel_at_period_end:false}).pro,true);
});


// ---------- lifetime membership: one payment, no renewal ----------
const LT = { STRIPE_PRICE_LIFETIME: 'price_life', PURCHASE_NOTIFY_EMAIL: 'owner@example.com' };
async function buyLifetime(t, email = 'life@example.com', over = {}) {
  const c = await t.call('POST', '/api/checkout', { plan: 'lifetime' });
  assert.equal(c.status, 200);
  const sid = c.body.url.split('/').pop();
  const s = t.S.payOnce(sid, email, over);
  return { sid, s };
}
const sessEvt = (id, s, type = 'checkout.session.completed') => ({ id, type, created: T(), data: { object: { id: s.id, mode: s.mode, metadata: s.metadata, customer: s.customer, customer_details: s.customer_details } } });

test('lifetime: without its price configured the plan does not exist and nothing is offered', async () => {
  const t = setup();
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'lifetime' })).status, 400);
  assert.equal((await t.call('GET', '/api/me')).body.lifetime_offer, false);
  assert.equal(t.S.calls.filter((c) => c === 'POST /v1/checkout/sessions').length, 0);
});

test('lifetime: checkout is a one time payment for the lifetime price, never a subscription', async () => {
  const t = setup(LT);
  assert.equal((await t.call('GET', '/api/me')).body.lifetime_offer, true);
  const { sid } = await buyLifetime(t);
  const s = t.S.sessions[sid];
  assert.equal(s.mode, 'payment'); assert.equal(s.price, 'price_life'); assert.equal(s.quantity, 1);
  assert.equal(s.metadata.app, 'hwd'); assert.equal(s.metadata.plan, 'lifetime'); assert.equal(s.promo, null);
  assert.equal(Object.keys(t.S.subs).length, 0);
});

test('lifetime: a paid session signs the buyer in as Pro, once, with no renewal date and one mail each', async () => {
  const t = setup(LT);
  const { sid, s } = await buyLifetime(t);
  const done = await t.call('GET', '/api/checkout/complete?session_id=' + sid);
  assert.equal(done.status, 200); assert.equal(done.body.pro, true); assert.equal(done.body.plan, 'lifetime');
  const me = (await t.call('GET', '/api/me')).body;
  assert.equal(me.pro, true); assert.equal(me.reason, 'lifetime'); assert.equal(me.plan, 'lifetime'); assert.equal(me.lifetime, true);
  assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 200);
  assert.equal((await t.call('GET', '/api/checkout/complete?session_id=' + sid)).status, 409);
  await t.hook(sessEvt('evt_lt_1', s));
  const mails = (await t.call('GET', '/api/dev/mails')).body.mails;
  assert.equal(mails.filter((m) => m.to === 'life@example.com' && m.subject === 'Your Watchdog Pro lifetime membership is ready').length, 1);
  assert.equal(mails.filter((m) => m.to === 'owner@example.com' && m.subject === 'New Watchdog Pro lifetime membership').length, 1);
  assert.match(mails.find((m) => m.to === 'life@example.com').text, /paid once/i);
  assert.match(mails.find((m) => m.to === 'life@example.com').text, /no renewal/i);
  assert.equal(Object.keys(t.S.subs).length, 0);
});

test('lifetime: the webhook alone provisions the account (tab closed), including a delayed payment method', async () => {
  for (const type of ['checkout.session.completed', 'checkout.session.async_payment_succeeded']) {
    const t = setup(LT);
    const { s } = await buyLifetime(t, 'closed@example.com');
    assert.equal((await t.hook(sessEvt('evt_lt_' + type, s, type))).status, 200);
    const id = await t.env.KV.get('cust:' + s.customer);
    const a = JSON.parse(await t.env.KV.get('acct:' + id));
    assert.equal(a.email, 'closed@example.com'); assert.equal(entitlement(a).pro, true); assert.equal(entitlement(a).reason, 'lifetime');
  }
});

test('lifetime: unpaid, wrong price, wrong quantity, extra line or foreign session never grants access', async () => {
  const bad = [{ payment_status: 'unpaid' }, { status: 'open' }, { price: 'price_m' }, { quantity: 2 }, { payment_intent: null },
    { lines: [{ price: { id: 'price_life' }, quantity: 1 }, { price: { id: 'price_x' }, quantity: 1 }] }, { metadata: { app: 'tmr', plan: 'lifetime' } }, { metadata: { app: 'hwd' } }];
  for (const over of bad) {
    const t = setup(LT);
    const { sid, s } = await buyLifetime(t, 'bad@example.com', over);
    assert.equal((await t.call('GET', '/api/checkout/complete?session_id=' + sid)).status, 400, JSON.stringify(over));
    await t.hook(sessEvt('evt_bad', { ...s, metadata: { app: 'hwd', plan: 'lifetime' } }));
    assert.equal((await t.call('GET', '/api/me')).body.pro, false, JSON.stringify(over));
    assert.equal([...t.env.KV.m.keys()].filter((k) => k.startsWith('ltpi:')).length, 0);
  }
});

test('lifetime: a full refund or a dispute removes access for good; a partial refund does not', async () => {
  for (const type of ['charge.refunded', 'charge.dispute.created']) {
    const t = setup(LT);
    const { sid, s } = await buyLifetime(t);
    await t.call('GET', '/api/checkout/complete?session_id=' + sid);
    await t.hook({ id: 'lt_part', type: 'charge.refunded', created: T(), data: { object: { payment_intent: s.payment_intent, refunded: false } } });
    assert.equal((await t.call('GET', '/api/me')).body.pro, true);
    await t.hook({ id: 'lt_other', type: 'charge.refunded', created: T(), data: { object: { payment_intent: 'pi_someone_else', refunded: true } } });
    assert.equal((await t.call('GET', '/api/me')).body.pro, true);
    await t.hook({ id: 'lt_back', type, created: T(), data: { object: { payment_intent: s.payment_intent, refunded: true } } });
    const me = (await t.call('GET', '/api/me')).body;
    assert.equal(me.pro, false, type); assert.equal(me.lifetime, false);
    assert.equal((await t.call('GET', '/api/pro/key?id=0123456789')).status, 402);
    // a late or replayed session event cannot bring the refunded membership back
    await t.hook(sessEvt('lt_late', s));
    assert.equal((await t.call('GET', '/api/me')).body.pro, false);
    assert.equal((await t.call('GET', '/api/dev/mails')).body.mails.filter((m) => m.subject === 'Watchdog Pro lifetime membership removed').length, 1);
  }
});

test('lifetime: a refund that lands before the session event still blocks the grant', async () => {
  const t = setup(LT);
  const { s } = await buyLifetime(t);
  await t.env.KV.put('ltrev:' + s.payment_intent, '1');
  await t.hook(sessEvt('lt_after_refund', s));
  const id = await t.env.KV.get('cust:' + s.customer);
  const a = id && JSON.parse(await t.env.KV.get('acct:' + id));
  assert.equal(entitlement(a).pro, false);
});

test('lifetime: subscription events never remove it, and a lifetime member cannot be sold anything else', async () => {
  const t = setup(LT);
  const { sid, s } = await buyLifetime(t);
  await t.call('GET', '/api/checkout/complete?session_id=' + sid);
  assert.equal((await t.call('GET', '/api/pro/key?id=pending')).status, 200);
  const old = t.S.makeSub(s.customer, 'price_m', 'canceled');
  await t.hook({ id: 'lt_subdel', type: 'customer.subscription.deleted', created: T(), data: { object: old } });
  await t.hook({ id: 'lt_fail', type: 'invoice.payment_failed', created: T(), data: { object: { customer: s.customer, subscription: old.id } } });
  assert.equal((await t.call('GET', '/api/me')).body.pro, true);
  for (const plan of ['monthly', 'annual', 'lifetime']) assert.equal((await t.call('POST', '/api/checkout', { plan })).status, 409);
});

test('lifetime: existing subscribers are untouched and are not sold a second product', async () => {
  const t = setup(LT);
  const { sub } = await subscribe(t, 'annual');
  const before = JSON.stringify(t.S.subs[sub.id]);
  const me = (await t.call('GET', '/api/me')).body;
  assert.equal(me.pro, true); assert.equal(me.plan, 'annual'); assert.equal(me.lifetime, false);
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'lifetime' })).status, 409);
  assert.equal(JSON.stringify(t.S.subs[sub.id]), before);
  assert.equal(t.S.calls.filter((c) => /^(POST|DELETE) \/v1\/subscriptions\//.test(c)).length, 0);
});

test('lifetime: the live billing guard applies to it too', async () => {
  const t = setup({ ...LT, STRIPE_SECRET_KEY: 'sk_live_x' });
  assert.equal((await t.call('POST', '/api/checkout', { plan: 'lifetime' })).status, 503);
  assert.equal((await t.call('GET', '/api/me')).body.lifetime_offer, false);
});

// ---------- the betting board ----------
async function sealFeed(env, feed, label = 'pending') {
  const k = await crypto.subtle.sign('HMAC', await crypto.subtle.importKey('raw', enc.encode(env.HWD_PRO_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']), enc.encode(label));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await crypto.subtle.importKey('raw', k, 'AES-GCM', false, ['encrypt']), enc.encode(JSON.stringify(feed))));
  return Buffer.from(new Uint8Array([...iv, ...ct])).toString('base64');
}
async function boardSetup(minutesOld, broken) {
  resetBoard();
  const t = setup(), at = (h) => new Date(Date.now() + h * 3600e3).toISOString(), base = t.S.fetch;
  const pick = (id, selection, h) => ({ id, name: '@secretname', league: 'NFL', matchup: 'Jets @ Bills', selection, bet_type: 'Spread', odds: -110, start: at(h) });
  const blob = await sealFeed(t.env, { baked_at: at(-minutesOld / 60), built_at: at(0), picks: [pick('a1b2c3d4e5', 'Bills -3.5', 3), pick('ffffffffff', 'Jets +3.5', -1)] });
  t.S.fetch = async (url, init) => String(url).includes('/data/x/pending.bin') ? new Response(broken ? 'nope' : blob, { status: broken ? 500 : 200 }) : base(url, init);
  return t;
}

test('betting board: no picks without a membership, and a member gets upcoming games only', async () => {
  const t = await boardSetup(10);
  const out = await t.call('GET', '/api/pro/board');
  assert.equal(out.status, 401);
  assert.ok(!/Bills|secretname|a1b2c3d4e5/.test(JSON.stringify(out.body)));
  await subscribe(t);
  const r = await t.call('GET', '/api/pro/board');
  assert.equal(r.status, 200); assert.equal(r.body.stale, false);
  assert.deepEqual(r.body.picks.map((p) => p.selection), ['Bills -3.5']);
  for (const k of [...t.env.KV.m.keys()].filter((x) => x.startsWith('acct:'))) {   // the plan ends: the same signed in browser is refused
    const v = t.env.KV.m.get(k), a = JSON.parse(v.val);
    t.env.KV.m.set(k, { ...v, val: JSON.stringify({ ...a, status: 'canceled', period_end: T() - 40 * DAY, grace_until: 0 }) });
  }
  const ended = await t.call('GET', '/api/pro/board');
  assert.equal(ended.status, 402); assert.ok(!/Bills|secretname/.test(JSON.stringify(ended.body)));
});

test('betting board: the answer is never stored by a browser or a cache', async () => {
  const t = await boardSetup(10);
  const anon = await handle(new Request(SITE + '/api/pro/board'), t.env, { fetch: t.S.fetch });
  assert.match(anon.headers.get('cache-control') || '', /no-store/);
  await subscribe(t);
  const res = await handle(new Request(SITE + '/api/pro/board', { headers: { cookie: t.getCookie() } }), t.env, { fetch: t.S.fetch });
  assert.equal(res.status, 200);
  assert.match(res.headers.get('cache-control'), /private, no-store/);
});

test('betting board: an old feed sends no picks and says when it is from; a broken feed is an error', async () => {
  const old = await boardSetup(91); await subscribe(old);
  const r = await old.call('GET', '/api/pro/board');
  assert.equal(r.status, 200); assert.equal(r.body.stale, true); assert.deepEqual(r.body.picks, []); assert.ok(r.body.baked_at);
  const bad = await boardSetup(10, true); await subscribe(bad);
  assert.equal((await bad.call('GET', '/api/pro/board')).status, 503);
});

// ---- the live board feed: hwd-api reads the Watchdog export itself, at most once a minute ----
const EXPORT_URL = 'https://wd.trustmyrecord.com/api/hwd/pending', EXPORT_SECRET = 'export-token-fixture';
async function liveSetup(o = {}) {
  resetBoard();
  const t = setup(), base = t.S.fetch, iso = (m) => new Date(Date.now() + m * 60e3).toISOString();
  const row = (slug, selection, startMin, x = {}) => ({ slug, league: 'NFL', matchup: 'Jets @ Bills', bet_type: 'Spread', selection, odds: -110, line: -3.5, units: 1, start: iso(startMin), lead_min: 300, ...x });
  const L = t.L = { hits: 0, sealedHits: 0, seen: [], status: 200, bakedMin: -3, iso, row, picks: [row('th-0001', 'Bills -3.5', 180), row('th-0002', 'Jets +3.5', 180), row('th-0003', 'Over 44.5', 200)] };
  if (!o.noToken) t.env.HWD_EXPORT_TOKEN = EXPORT_SECRET;
  const capper = (name, units) => ({ name, w: 60, l: 40, p: 2, picks: 102, units, roi: 5, tier: 'A', bs: { NFL: [1, 2] }, src: 'X' });
  const live = await sealFeed(t.env, { built_at: iso(-20), rows: [['th-0001', 'a1b2c3d4e5', capper('@alpha', 5)], ['th-0002', 'b1b2c3d4e5', capper('@bravo', 9)], ['th-0003', 'c1b2c3d4e5', capper('@charlie', null)]].map(([s, id, c]) => s + ' ' + id + ' ' + JSON.stringify(c)).join('\n') }, 'live');
  const built = await sealFeed(t.env, { baked_at: iso(-(o.builtMin ?? 25)), built_at: iso(-20), picks: [{ id: 'a1b2c3d4e5', name: '@alpha', league: 'NFL', matchup: 'Jets @ Bills', selection: 'BUILT ROW', bet_type: 'Spread', odds: -110, start: iso(180) }] });
  t.S.fetch = async (url, init) => {
    url = String(url);
    if (url.startsWith(EXPORT_URL)) {
      L.hits++; L.seen.push({ url, init });
      if (L.throws) throw L.throws;
      return new Response(L.body ?? JSON.stringify({ picks: L.picks, skipped: 0, board_baked_at: iso(L.bakedMin), generated_at: iso(0) }), { status: L.status, headers: L.status === 302 ? { location: 'https://evil.example/' } : {} });
    }
    if (url.includes('/data/x/live.bin')) { L.sealedHits++; return new Response(L.noCtx ? 'x' : live, { status: L.noCtx ? 404 : 200 }); }
    if (url.includes('/data/x/pending.bin')) return new Response(L.noBuilt ? 'x' : built, { status: L.noBuilt ? 500 : 200 });
    return base(url, init);
  };
  return t;
}
const names = (r) => r.body.picks.map((p) => p.selection);
const later = async (ms, fn) => { const real = Date.now; Date.now = () => real() + ms; try { return await fn(); } finally { Date.now = real; } };

test('live board: members get the export with masked ids, records and sources, and never the internal slug', async () => {
  const t = await liveSetup();
  assert.equal((await t.call('GET', '/api/pro/board')).status, 401); assert.equal(t.L.hits, 0, 'a signed out request never reaches the export');
  await subscribe(t);
  const r = await t.call('GET', '/api/pro/board');
  assert.equal(r.status, 200); assert.equal(r.body.source, 'live'); assert.equal(r.body.stale, false); assert.ok(r.body.checked_at > r.body.baked_at);
  assert.deepEqual(names(r), ['Jets +3.5', 'Bills -3.5', 'Over 44.5'], 'start time, then units');
  const p = r.body.picks[1];
  assert.equal(p.id, 'a1b2c3d4e5'); assert.equal(p.name, '@alpha'); assert.equal(p.src, 'X'); assert.deepEqual([p.cw, p.cl, p.cp, p.cu], [60, 40, 2, 5]); assert.deepEqual(p.sport, [1, 2]);
  assert.ok(!/th-\d{4}|slug|lead_min|trustmyrecord|export-token/.test(JSON.stringify(r.body)));
  const { url, init } = t.L.seen[0];
  assert.equal(url, EXPORT_URL); assert.equal(init.headers['x-watchdog-token'], EXPORT_SECRET); assert.equal(init.redirect, 'manual'); assert.ok(init.signal);
});

test('live board: one export read a minute even though every request brings its own fetch', async () => {
  const t = await liveSetup(); await subscribe(t);
  for (let i = 0; i < 4; i++) await handle(new Request(SITE + '/api/pro/board', { headers: { cookie: t.getCookie() } }), t.env, { fetch: (...a) => t.S.fetch(...a) });
  await t.call('GET', '/api/public/board-preview');
  assert.equal(t.L.hits, 1); assert.equal(t.L.sealedHits, 1);
  await later(61e3, () => t.call('GET', '/api/pro/board'));
  assert.equal(t.L.hits, 2); assert.equal(t.L.sealedHits, 1, 'records are kept for fifteen minutes');
});

test('live board: a held or postponed pick is gone at the next minute, a started one at once', async () => {
  const t = await liveSetup(); await subscribe(t);
  t.L.picks.push(t.L.row('th-0001', 'Starts soon', 0.5));
  assert.ok(names(await t.call('GET', '/api/pro/board')).includes('Starts soon'));
  assert.ok(!names(await later(40e3, () => t.call('GET', '/api/pro/board'))).includes('Starts soon')); assert.equal(t.L.hits, 1);
  t.L.picks = t.L.picks.filter((p) => p.selection !== 'Bills -3.5');
  assert.ok(!names(await later(61e3, () => t.call('GET', '/api/pro/board'))).includes('Bills -3.5'));
});

test('live board: every export failure falls back to the sealed build', async () => {
  const cases = { 'no token': [{ noToken: true }], refused: [{}, { status: 401 }], unavailable: [{}, { status: 503 }], redirect: [{}, { status: 302 }], timeout: [{}, { throws: new DOMException('t', 'TimeoutError') }],
    'not json': [{}, { body: '<html>' }], 'old export': [{}, { bakedMin: -91 }], 'future export': [{}, { bakedMin: 5 }], 'no records file': [{}, { noCtx: true }], 'renamed field': [{}, { body: null }] };
  for (const [name, [o, x]] of Object.entries(cases)) {
    const t = await liveSetup(o); await subscribe(t); Object.assign(t.L, x);
    if (name === 'renamed field') { delete t.L.body; t.L.picks = t.L.picks.map(({ selection, ...p }) => ({ ...p, side: selection })); }
    const r = await t.call('GET', '/api/pro/board');
    assert.equal(r.status, 200, name); assert.equal(r.body.source, 'build', name); assert.deepEqual(names(r), ['BUILT ROW'], name);
    if (o.noToken) assert.equal(t.L.hits, 0);
  }
  const t = await liveSetup(); await subscribe(t); Object.assign(t.L, { status: 503, noBuilt: true });
  const hits = t.L.hits; assert.equal((await t.call('GET', '/api/pro/board')).status, 503);
  await t.call('GET', '/api/public/board-preview'); assert.equal(t.L.hits, hits + 1, 'a full outage is not hammered');
});

test('live board: an outage never brings a removed pick back from an older build, and 90 minutes is the end', async () => {
  const t = await liveSetup(); await subscribe(t);
  await t.call('GET', '/api/pro/board'); t.L.status = 503;
  const r = await later(5 * 60e3, () => t.call('GET', '/api/pro/board'));
  assert.equal(r.body.source, 'live'); assert.ok(!names(r).includes('BUILT ROW'));
  const end = await later(88 * 60e3, () => t.call('GET', '/api/pro/board'));
  assert.equal(end.body.stale, true); assert.deepEqual(end.body.picks, []); assert.ok(end.body.baked_at);
  const n = await liveSetup({ builtMin: -10 }); await subscribe(n);   // a build newer than the last live answer wins
  await n.call('GET', '/api/pro/board'); n.L.status = 503;
  assert.deepEqual(names(await later(12 * 60e3, () => n.call('GET', '/api/pro/board'))), ['BUILT ROW']);
});

test('live board: rows that break the rules are dropped', async () => {
  const t = await liveSetup(), r = t.L.row, good = t.L.picks, bad = [r('th-1', 'a', 60), r('th-0001', 'see http://x.co', 60), r('th-0001', '@handle', 60), r('th-0001', '<b>', 60),
    r('th-0001', 'x', 60, { odds: 50 }), r('th-0001', 'x', 60, { units: 0 }), r('th-0001', 'x', 60, { odds: '-110' }), r('th-0001', 'x', 60, { post_text: 'secret' }), r('th-0001', 'x', 60, { start: '2027-01-05T10:00:00' }), r('th-0001', ' ', 60)];
  const pad = Array.from({ length: 10 }, (_, i) => r('th-0002', 'ok ' + i, 60));
  const out = normalizeExport({ picks: [...good, ...pad, ...bad, good[0], r('th-0001', 'started', -1)], board_baked_at: t.L.iso(-1) }, Date.now());
  assert.equal(out.picks.length, 13);
});

test('live board: while one request refreshes, others get the last answer and do not wait', async () => {
  const t = await liveSetup(), open = async (n) => { throw new Error(n); }; let release, calls = 0;
  const ctx = { rows: 'th-0001 a1b2c3d4e5 {"w":1,"l":1,"p":0,"picks":2,"units":1,"roi":1}' }, body = () => new Response(JSON.stringify({ picks: [t.L.picks[0]], board_baked_at: t.L.iso(-1) }));
  const env = { SITE_URL: 's', HWD_EXPORT_TOKEN: 'x' }, sealed = async (n) => n === 'live' ? ctx : open(n), t0 = Date.now();
  await liveBoard(env, { fetch: async () => { calls++; return body(); } }, sealed, t0);
  const slow = liveBoard(env, { fetch: () => { calls++; return new Promise((ok) => { release = () => ok(body()); }); } }, sealed, t0 + 61e3);
  const quick = await liveBoard(env, { fetch: async () => { calls++; return body(); } }, sealed, t0 + 62e3);
  assert.equal(quick.picks.length, 1); assert.equal(calls, 2);
  release(); await slow;
});

test('public counts: live totals with no side, market, price, stake or handicapper', async () => {
  const t = await liveSetup(); for (let i = 0; i < 4; i++) t.L.picks.push(t.L.row('th-0001', 'Alt ' + i, 180));
  const res = await handle(new Request(SITE + '/api/public/board-preview', { headers: { origin: SITE } }), t.env, { fetch: t.S.fetch });
  assert.equal(res.status, 200); assert.equal(res.headers.get('cache-control'), 'public, max-age=60');
  const d = await res.json();
  assert.deepEqual(Object.keys(d).sort(), ['baked_at', 'checked_at', 'games', 'leagues', 'totals']);
  assert.equal(d.totals.picks, 7); assert.equal(d.totals.accounts, 3); assert.deepEqual(d.leagues, [['NFL', d.totals.games]]);
  for (const g of d.games) {
    assert.deepEqual(Object.keys(g).sort(), ['accounts', 'bucket', 'established', 'league', 'matchup', 'picks', 'start']);
    assert.equal(typeof g.accounts, 'number');
    assert.equal(typeof g.established, 'number');
    assert.equal(typeof g.picks, 'number');
  }
  // ISO seconds and milliseconds can contain a mock betting line such as 3.5.
  // Validate timestamp fields strictly before checking the remaining data for leaks.
  const preview = JSON.stringify(d, (key, value) => {
    if (!['baked_at', 'checked_at', 'start'].includes(key)) return value;
    assert.equal(new Date(value).toISOString(), value);
    return 'timestamp';
  });
  assert.ok(!/3\.5|44\.5|Alt|Spread|alpha|bravo|charlie|[abc]1b2c3d4e5|-110|th-0|built_at|source/.test(preview));
});

test('live board: the key of the records file is never handed to a member', async () => {
  const t = await liveSetup(); await subscribe(t);
  for (const q of ['live', 'live-20261229', 'LIVE']) { const r = await t.call('GET', '/api/pro/key?id=' + q); assert.notEqual(r.status, 200, q); assert.ok(!r.body?.key && !r.body?.k, q); }
  assert.equal((await t.call('GET', '/api/pro/key?id=pending')).status, 200);
});

test('member use report leaves out an internal QA account', () => {
  const a = { id: 'x', email: 'a@b.co', plan: 'monthly', status: 'active', period_end: T() + DAY };
  assert.equal(memberUse([a], {}).length, 1); assert.equal(memberUse([a, { ...a, id: 'y', internal: true }], {}).length, 1);
});
