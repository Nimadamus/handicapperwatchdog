// Local test server: the built site (_site) plus the real API handler, backed by an in-memory KV and a fake
// Stripe that plays the hosted checkout and billing portal, so the whole subscription flow can be clicked
// through in a browser without any Stripe account.
//
//   HWD_PRO_KEY=... node backend/dev.mjs [port]        then open http://localhost:<port>/pricing.html
//   HWD_DEV_DATA=https://handicapperwatchdog.com       reads /data/ from that site instead of _site (read only)
//
// Fake Stripe pages: /__stripe/checkout?s=<session>  (Pay / Cancel)
//                    /__stripe/portal?c=<customer>     (cancel at period end, payment fails, resume, end now)
// Each action sends a signed webhook to /api/webhook exactly as Stripe would.
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { join, extname, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { handle } from './core.mjs';

const PORT = +(process.argv[2] || 8150);
const ROOT = process.env.HWD_DEV_ROOT || join(fileURLToPath(new URL('.', import.meta.url)), '..', '_site');
const BIND = process.env.HWD_DEV_BIND || '127.0.0.1';
const SITE = 'http://' + (BIND === '127.0.0.1' ? 'localhost' : BIND) + ':' + PORT;
const kv = new Map();
const env = {
  KV: { get: async (k) => { const v = kv.get(k); return v && (!v.exp || v.exp > Date.now()) ? v.val : null; },
        put: async (k, val, o) => kv.set(k, { val, exp: o && o.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }), delete: async (k) => kv.delete(k),
        list: async ({ prefix }) => ({ list_complete: true, keys: [...kv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }) },
  SITE_URL: SITE, SESSION_SECRET: 'dev_session_secret', HWD_PRO_KEY: process.env.HWD_PRO_KEY || '',
  STRIPE_SECRET_KEY: 'sk_test_dev', STRIPE_WEBHOOK_SECRET: 'whsec_dev', STRIPE_PRICE_MONTHLY: 'price_month_4999', STRIPE_PRICE_ANNUAL: 'price_year_49900',
  DEV_MAIL_ECHO: '1', ALERTS_TOKEN: 'dev_alerts_token', PURCHASE_NOTIFY_EMAIL: 'owner@example.com',
};
if (process.env.HWD_DEV_LIFETIME === '1') env.STRIPE_PRICE_LIFETIME = 'price_life_49900'; // local only: opens the one time lifetime offer
if (process.env.HWD_DEV_MORNING) env.PRO_MORNING = process.env.HWD_DEV_MORNING; // the Pro morning email switch: off, default
env.MAIL_POSTAL = '1 Test Street, PO Box 0, Testville, CA 00000'; // made up; the real one is a secret on the API project
if (process.env.HWD_DEV_REPORTS === '1') Object.assign(env, { BUYER_REPORTS: 'on', REPORTS_KEY: 'dev_only_reports_key_not_a_secret_000000', MODERATOR_KEY: 'dev_only_moderator_key_000' }); // local only
if (process.env.HWD_DEV_EXPORT) env.HWD_EXPORT_TOKEN = 'dev_export_token'; // a made up export file: the live board feed
const DAY = 86400, T = () => Math.floor(Date.now() / 1000);
const S = { sessions: {}, subs: {}, customers: {} };
const ok = (d) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } });

async function fakeStripeFetch(url, init) {
  const sealed = url.match(/\/data\/x\/(pending|live)\.bin\?/);
  if (sealed && url.startsWith(SITE)) {   // the member board reads the sealed files the way the live API does
    if (process.env.HWD_DEV_DATA) return fetch(process.env.HWD_DEV_DATA + '/data/x/' + sealed[1] + '.bin?dev=' + Date.now(), { cache: 'no-store' });
    try { return new Response(await readFile(join(ROOT, 'data', 'x', sealed[1] + '.bin'))); } catch { return new Response('', { status: 404 }); }
  }
  if (url === 'https://wd.trustmyrecord.com/api/hwd/pending') {   // never the real export: a local file that stands in for it
    try { return new Response(await readFile(process.env.HWD_DEV_EXPORT)); } catch { return new Response('', { status: 503 }); }
  }
  if (url === SITE + '/data/services.json') { try { return new Response(await readFile(join(ROOT, 'data', 'services.json'))); } catch { return new Response('', { status: 404 }); } }
  const u = new URL(url), m = init.method || 'GET', p = new URLSearchParams(m === 'GET' ? u.search : init.body);
  let x;
  if (u.pathname === '/v1/checkout/sessions' && m === 'POST') {
    const id = 'cs_test_' + Math.random().toString(36).slice(2, 14);
    S.sessions[id] = { id, object: 'checkout.session', mode: p.get('mode') || 'subscription', status: 'open', metadata: { app: p.get('metadata[app]'), plan: p.get('metadata[plan]') || undefined }, price: p.get('line_items[0][price]'),
      customer: p.get('customer') || null, customer_email: p.get('customer_email'), success_url: p.get('success_url').replace('{CHECKOUT_SESSION_ID}', id), cancel_url: p.get('cancel_url'),
      url: SITE + '/__stripe/checkout?s=' + id };
    return ok(S.sessions[id]);
  }
  if ((x = u.pathname.match(/^\/v1\/checkout\/sessions\/(\w+)$/))) { const s = S.sessions[x[1]]; return s ? ok({ ...s, subscription: s.subscription ? S.subs[s.subscription] : null, line_items: { data: [{ price: { id: s.price }, quantity: 1 }] } }) : new Response('{"error":{"message":"no such session"}}', { status: 404 }); }
  if (u.pathname === '/v1/customers' && m === 'GET') {
    const email = (p.get('email') || '').toLowerCase();
    return ok({ data: Object.values(S.customers).filter((c) => (c.email || '').toLowerCase() === email) });
  }
  if (u.pathname === '/v1/subscriptions' && m === 'GET') {
    const customer = p.get('customer');
    return ok({ data: Object.values(S.subs).filter((s) => !customer || s.customer === customer) });
  }
  if ((x = u.pathname.match(/^\/v1\/subscriptions\/(\w+)$/)) && m === 'GET') return ok(S.subs[x[1]]);
  if ((x = u.pathname.match(/^\/v1\/subscriptions\/(\w+)$/)) && m === 'POST' && p.has('cancel_at_period_end')) {
    const sub = S.subs[x[1]];
    if (!sub) return new Response('{}', {status:404});
    sub.cancel_at_period_end = p.get('cancel_at_period_end') === 'true';
    await webhook('customer.subscription.updated', sub);
    return ok(sub);
  }
  if ((x = u.pathname.match(/^\/v1\/subscriptions\/(\w+)$/)) && m === 'DELETE') {
    if (S.subs[x[1]]) S.subs[x[1]].status = 'canceled';
    return ok(S.subs[x[1]] || { id: x[1], status: 'canceled' });
  }
  if ((x = u.pathname.match(/^\/v1\/checkout\/sessions\/(\w+)\/expire$/)) && m === 'POST') {
    if (S.sessions[x[1]]) S.sessions[x[1]].status = 'expired';
    return ok(S.sessions[x[1]] || { id: x[1], status: 'expired' });
  }
  if (u.pathname === '/v1/refunds' && m === 'POST') return ok({ id: 're_dev', status: 'succeeded' });
  if (u.pathname === '/v1/billing_portal/sessions') return ok({ url: SITE + '/__stripe/portal?c=' + p.get('customer') });
  return new Response('{"error":{"message":"unhandled"}}', { status: 400 });
}
const deps = { fetch: fakeStripeFetch };

async function webhook(type, object) {
  const body = JSON.stringify({ id: 'evt_' + Math.random().toString(36).slice(2, 12), type, data: { object } });
  const t = T();
  const k = await crypto.subtle.importKey('raw', new TextEncoder().encode(env.STRIPE_WEBHOOK_SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = [...new Uint8Array(await crypto.subtle.sign('HMAC', k, new TextEncoder().encode(t + '.' + body)))].map((b) => b.toString(16).padStart(2, '0')).join('');
  return handle(new Request(SITE + '/api/webhook', { method: 'POST', headers: { 'stripe-signature': `t=${t},v1=${sig}` }, body }), env, deps);
}

const PAGE = (title, inner) => `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title>
<body style="font:15px system-ui;background:#f6f9fc;color:#1a1f36;display:grid;place-items:center;min-height:100vh;margin:0"><div style="background:#fff;border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.08);padding:28px;max-width:420px;width:90%">
<div style="font-size:12px;color:#697386;letter-spacing:.08em;text-transform:uppercase">Stripe test mode (local fake)</div>${inner}</div>`;

const types = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.bin': 'text/plain', '.xml': 'application/xml', '.txt': 'text/plain', '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp' };

http.createServer(async (req, res) => {
  const u = new URL(req.url, SITE);
  try {
    if (u.pathname.startsWith('/api/')) {
      const chunks = []; for await (const c of req) chunks.push(c);
      const body = chunks.length ? Buffer.concat(chunks) : undefined;
      const r = await handle(new Request(SITE + req.url, { method: req.method, headers: req.headers, body: ['GET', 'HEAD'].includes(req.method) ? undefined : body }), env, deps);
      res.writeHead(r.status, Object.fromEntries(r.headers)); res.end(Buffer.from(await r.arrayBuffer())); return;
    }
    if (u.pathname === '/__stripe/checkout') {
      const s = S.sessions[u.searchParams.get('s')];
      if (u.searchParams.get('pay')) {
        const customer = s.customer || 'cus_' + Math.random().toString(36).slice(2, 10);
        const email = u.searchParams.get('email') || s.customer_email || 'tester@example.com';
        if (s.mode === 'payment') {
          S.customers[customer] = { id: customer, email };
          Object.assign(s, { status: 'complete', customer, customer_details: { email }, payment_status: 'paid', payment_intent: 'pi_dev_once_' + customer });
          await webhook('checkout.session.completed', { ...s });
          res.writeHead(303, { location: s.success_url }); res.end(); return;
        }
        const sub = { id: 'sub_' + Math.random().toString(36).slice(2, 10), object: 'subscription', customer, status: 'active', cancel_at_period_end: false,
          items: { data: [{ price: { id: s.price }, current_period_end: T() + (s.price === env.STRIPE_PRICE_ANNUAL ? 365 : 30) * DAY }] },
          latest_invoice: { id: 'in_dev', payment_intent: 'pi_dev_' + customer } };
        S.subs[sub.id] = sub;
        S.customers[customer] = { id: customer, email };
        Object.assign(s, { status: 'complete', customer, subscription: sub.id, customer_details: { email }, payment_status: 'paid' });
        await webhook('checkout.session.completed', { ...s });
        res.writeHead(303, { location: s.success_url }); res.end(); return;
      }
      const amt = s.mode === 'payment' ? '$499.00 one time' : s.price === env.STRIPE_PRICE_ANNUAL ? '$499.00 per year' : '$49.99 per month';
      res.writeHead(200, { 'content-type': 'text/html' });
      res.end(PAGE('Checkout', `<h2>Subscribe to Watchdog Pro</h2><p style="font-size:22px;margin:4px 0 18px"><b>${amt}</b></p>
        <form><input type="hidden" name="s" value="${s.id}"><input type="hidden" name="pay" value="1"><label>Email<br><input name="email" value="${s.customer_email || 'tester@example.com'}" style="width:100%;padding:9px;margin:4px 0 12px;border:1px solid #ccd"></label>
        <label>Card<br><input value="4242 4242 4242 4242" readonly style="width:100%;padding:9px;margin:4px 0 16px;border:1px solid #ccd"></label>
        <button style="width:100%;padding:12px;background:#635bff;color:#fff;border:0;border-radius:6px;font-weight:600">Subscribe</button></form>
        <p><a href="${s.cancel_url}">Back</a></p>`));
      return;
    }
    if (u.pathname === '/__stripe/portal') {
      const c = u.searchParams.get('c'), sub = Object.values(S.subs).find((x) => x.customer === c);
      const act = u.searchParams.get('act');
      if (act && sub) {
        if (act === 'cancel') sub.cancel_at_period_end = true;
        if (act === 'resume') { sub.cancel_at_period_end = false; sub.status = 'active'; }
        if (act === 'fail') { sub.status = 'past_due'; await webhook('invoice.payment_failed', { customer: c, subscription: sub.id }); }
        if (act === 'renew') { sub.status = 'active'; sub.items.data[0].current_period_end += 30 * DAY; await webhook('invoice.paid', { customer: c, subscription: sub.id, status_transitions: { paid_at: T() } }); }
        if (act === 'end') sub.status = 'canceled';
        await webhook(act === 'end' ? 'customer.subscription.deleted' : 'customer.subscription.updated', { ...sub });
        res.writeHead(303, { location: SITE + '/account.html' }); res.end(); return;
      }
      const b = (a, t) => `<p><a href="?c=${c}&act=${a}" style="display:block;padding:10px;border:1px solid #dde;border-radius:6px;text-decoration:none;color:#1a1f36">${t}</a></p>`;
      res.writeHead(200, { 'content-type': 'text/html' });
      res.end(PAGE('Billing', `<h2>Manage billing</h2><p>Status: <b>${sub ? sub.status + (sub.cancel_at_period_end ? ', cancels at period end' : '') : 'none'}</b></p>` +
        b('cancel', 'Cancel at period end') + b('resume', 'Resume') + b('fail', 'Simulate a failed renewal payment') + b('renew', 'Simulate a successful renewal') + b('end', 'End subscription now') +
        `<p><a href="${SITE}/account.html">Return to Handicapper Watchdog</a></p>`));
      return;
    }
    let f = normalize(decodeURIComponent(u.pathname)).replace(/^[\\/]+/, '') || 'index.html';
    if (/[\\/]$/.test(f)) f += 'index.html';
    if (f.includes('..')) { res.writeHead(400); res.end(); return; }
    let data;
    try {
      if (process.env.HWD_DEV_DATA && /^\/data\/(?!board-)/.test(u.pathname)) {
        const r = await fetch(process.env.HWD_DEV_DATA + u.pathname + u.search);
        if (!r.ok) throw new Error('data ' + r.status);
        data = Buffer.from(await r.arrayBuffer());
      } else data = await readFile(join(ROOT, f));
    }
    catch { res.writeHead(404, { 'content-type': types['.html'] }); res.end(await readFile(join(ROOT, '404.html'))); return; }   // same as GitHub Pages
    res.writeHead(200, { 'content-type': types[extname(f)] || 'application/octet-stream' }); res.end(data);
  } catch (e) {
    res.writeHead(404, { 'content-type': 'text/plain' }); res.end('not found');
  }
}).listen(PORT, BIND,() => console.log('dev server ' + SITE));
