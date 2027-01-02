// Watchdog Pro API: accounts, Stripe subscriptions, entitlements and Pro data keys.
//
// Runs as a Cloudflare Pages Function (functions/api/[[path]].js) next to the static site, so the session
// cookie is first party. Everything external is passed in: env (secrets, KV binding) and deps.fetch (Stripe,
// email), which is what lets backend/test.mjs drive every path with a fake Stripe.
//
// Billing safety: a live Stripe key is refused unless env.BILLING_LIVE === 'yes'. That switch is the owner's.
//
// Pro data never passes through here. The build publishes each capper's full graded pick ledger encrypted with its own
// key (HMAC(HWD_PRO_KEY, 'capper:' + id)) and the eligible pending picks under HMAC(HWD_PRO_KEY, 'pending'); this API
// only hands those keys to a signed in subscriber. No plan ever receives a handicapper name, handle or account link.

import { adminReports, publicReports } from './reports.mjs';
import { liveBoard, previewCounts } from './board-live.mjs';
import { handlePartnerRoutes, resolveCheckoutAttribution, onPartnerStripeEvent, partnersEnabled } from './partners.mjs';
import {
  recordCheckoutIntent,
  markCheckoutExpired,
  clearCheckoutIntent,
  unsubscribeConversionEmail,
  verifyUnsubToken,
  runConversionRecovery,
} from './conversion-emails.mjs';

const enc = new TextEncoder();
const DAY = 86400;
const GRACE_DAYS = 3;          // past_due keeps access this long past the period end while Stripe retries
const SESSION_DAYS = 30;
const LOGIN_TTL = 15 * 60, WELCOME_TTL = 7 * 86400;
const KEY_RATE = 400;          // capper keys per account per hour
const KEY_COUNTS = new Map();

// ---------- small helpers ----------
const now = () => Math.floor(Date.now() / 1000);
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), {
  status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...headers } });
const err = (status, message) => json({ error: message }, status);
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const hex = (buf) => [...new Uint8Array(buf)].map((x) => x.toString(16).padStart(2, '0')).join('');
const randomId = (n = 18) => b64u(crypto.getRandomValues(new Uint8Array(n)));

async function hmac(secret, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return crypto.subtle.sign('HMAC', k, enc.encode(msg));
}
function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
const validEmail = (e) => typeof e === 'string' && e.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e);

// ---------- KV records ----------
const kvGet = async (env, k) => { const v = await env.KV.get(k); return v ? JSON.parse(v) : null; };
const kvPut = (env, k, v, ttl) => env.KV.put(k, JSON.stringify(v), ttl ? { expirationTtl: ttl } : undefined);

const feedbackChoices = new Set(['seller_picks', 'testing', 'too_expensive', 'low_value', 'unused', 'one_time', 'renewal_control', 'picks', 'accuracy', 'too_complex', 'missing_features', 'technical', 'other']);
async function recordExit(env, sub, answer) {
  const details = sub.cancellation_details || {};
  const stripeAnswered = details.feedback || details.comment;
  const reason = stripeAnswered ? (details.feedback || 'other') : feedbackChoices.has(answer?.reason) ? answer.reason : 'skip';
  const note = stripeAnswered ? details.comment : reason !== 'skip' ? answer?.comment : '';
  const end = sub.items?.data?.[0]?.current_period_end || sub.current_period_end || sub.cancel_at;
  const key = 'exit:' + hex(await hmac(env.SESSION_SECRET, 'exit:' + sub.id + ':' + end));
  if (await env.KV.get(key)) return;
  const comment = typeof note === 'string' ? note.trim().slice(0, 500) : '';
  await env.KV.put(key, JSON.stringify({ comment }), {
    metadata: { reason, at: now(), note: !!comment, source: stripeAnswered ? 'portal' : 'account' },
    expirationTtl: 365 * DAY
  });
}

function background(deps, job) {
  const task = job.catch(() => console.warn('Optional exit feedback unavailable'));
  if (deps.waitUntil) deps.waitUntil(task);
  return task;
}

async function feedbackReport(env, days, includeNotes) {
  const counts = {}, rows = [];
  let cursor;
  do {
    const page = await env.KV.list({ prefix: 'exit:', cursor });
    for (const { name, metadata: m } of page.keys) {
      if (!m || m.at < now() - days * DAY) continue;
      counts[m.reason] = (counts[m.reason] || 0) + 1;
      if (includeNotes) rows.push({ key: name, ...m });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  const notes = [];
  for (const row of rows.filter(r => r.note).sort((a,b) => b.at - a.at).slice(0, 25)) {
    const data = await kvGet(env, row.key);
    if (data?.comment) notes.push({ comment: data.comment, reason: row.reason, at: row.at });
  }
  return { counts, notes, days };
}

// ---------- first party funnel counters (no personal data: event, traffic source host, landing path, offer slot) ----------
// Aggregate daily counts only, keyed by Pacific date, kept 120 days. Read back with GET /api/ev/summary (alerts token).
const EVENTS = new Set(['land', 'pricing', 'offer_click', 'checkout', 'cancel', 'engaged']);
const JOURNEY = new Set(['journey_visit', 'history_error', 'offer_impression', 'offer_visit', 'pricing_visit', 'preview_open', 'email_invalid', 'plan_monthly', 'plan_annual', 'plan_lifetime', 'checkout_created', 'checkout_error', 'activation_ok', 'activation_help', 'dashboard_ready', 'dashboard_error', 'welcome_seen', 'watch_saved', 'history_open', 'history_ready',
  'board_preview', 'board_demo_open', 'board_demo_use', 'board_demo_reveal', 'board_cta', 'board_ready', 'board_first_lt1m', 'board_first_1to5m', 'board_first_5mto24h',
  'profile_view', 'promo_click', 'search_executed', 'search_zero_results', 'compare_used', 'leaderboard_filter', 'review_engaged', 'sportsbook_engaged']);
const BOTS = /bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit|embedly|monitor/i;
const tag = (v, n) => String(v || '').toLowerCase().replace(/[^a-z0-9./|_-]/g, '').slice(0, n);
const ptDate = (t = Date.now()) => new Date(t).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });
export function attribution(a) {
  a = a && typeof a === 'object' ? a : {};
  const out = { src: tag(a.s, 40) || 'unknown', landing: tag(a.l, 60) || 'unknown', slot: tag(a.slot, 90) || 'none' };
  const um = tag(a.um, 40), uc = tag(a.uc, 60);
  if (um) out.utm_medium = um;
  if (uc) out.utm_campaign = uc;
  return out;
}
// ---------- visit classes (human / bot / ai-fetcher / internal) kept in a PARALLEL record 'evc:<date>' ----------
// The legacy 'ev:' record above is unchanged. 'evc:' keys are "<event> <class> <source group>" where class is one of
// human (engaged beacon: first interaction or >2 s visible), unengaged (JS ran, no interaction: bot-like or bounce),
// bot (crawler/headless user agent), ai-fetcher (GPTBot, ChatGPT-User ...), internal (owner flag ?hwd_internal=1 or listed IP).
const AI_FETCHERS = /chatgpt-user|gptbot|oai-searchbot|perplexity|claudebot|claude-web|anthropic-ai|google-extended|bytespider|ccbot|cohere|youbot|meta-externalagent|amazonbot|applebot-extended/i;
export function uaClass(ua) {
  ua = String(ua || '');
  if (AI_FETCHERS.test(ua)) return 'ai-fetcher';
  if (!ua || BOTS.test(ua) || /python-requests|curl\/|wget|go-http|okhttp|axios|node-fetch|scrapy|httpclient|phantomjs/i.test(ua)) return 'bot';
  return 'browser';
}
// The 404 page used relative links until Dec 2026, so a crawler that ran scripts walked an endless tree of pages that do
// not exist (/handicappers/reviews/learn/...) and each one was counted as a Google visit. No real page nests one section
// inside another, or a top level page inside a section. tools/hwd_metrics.py applies the same rule to older days.
const SECTION = '(?:handicappers|reviews|learn|research|sports|sportsbooks)';
const PHANTOM = new RegExp(`^(?!/research/sports$|/sportsbooks/reviews/how-we-rate(?:/index)?$)/${SECTION}/(?:${SECTION}(?:/|$)|(?:pricing|cappers|about|privacy|terms|account|the-board|top-picks|how-we-grade)$)`);
export function phantomPath(l) { return PHANTOM.test(tag(l, 60)); }
export function sourceGroup(src) { return /^(chatgpt\.com|chat\.openai\.com)$/.test(src || '') ? 'ai-referral' : (src || 'unknown'); }
export function visitClass(e, ua, internal) {
  if (internal) return 'internal';
  const u = uaClass(ua);
  if (u !== 'browser') return u;
  return e === 'engaged' ? 'human' : e === 'land' ? 'unengaged' : 'human';
}
async function countClass(env, body, ua, ip) {
  const internalIps = String(env.HWD_INTERNAL_IPS || '').split(',').map((x) => x.trim()).filter(Boolean);
  const internal = body.x === 1 || body.x === '1' || (ip && internalIps.includes(ip));
  const a = attribution(body), key = 'evc:' + ptDate();
  const day = (await kvGet(env, key)) || {};
  const k = [body.e, !internal && phantomPath(body.l) ? 'bot' : visitClass(body.e, ua, internal), sourceGroup(a.src)].join(' ');
  if (!(k in day) && Object.keys(day).length >= 400) return;
  day[k] = (day[k] || 0) + 1;
  await kvPut(env, key, day, 120 * 86400);
}
async function countEvent(env, body, ua, ip) {
  if (body && JOURNEY.has(body.e)) {
    // Individual writes avoid dropping simultaneous activation and welcome events.
    // Only aggregate dimensions are stored. The random key identifies a single write, never a visitor.
    const internal = String(env.HWD_INTERNAL_IPS || '').split(',').map(x => x.trim());
    if (uaClass(ua) !== 'browser' || body.x === 1 || body.x === '1' || (ip && internal.includes(ip)) || phantomPath(body.l)) return false;
    const a = attribution(body);
    if (a.src.includes('hwdqa') || a.src.includes('journey-audit')) return false;
    await env.KV.put('journey:' + ptDate() + ':' + crypto.randomUUID(), '1', {
      expirationTtl: 35 * 86400, metadata: { event: body.e, source: a.src, slot: a.slot }
    });
    return true;
  }
  if (!body || !EVENTS.has(body.e)) return false;
  try { await countClass(env, body, ua, ip); } catch { /* class counters never block the legacy counter */ }
  if (body.e === 'engaged' || uaClass(ua) !== 'browser' || phantomPath(body.l) || body.x === 1 || body.x === '1') return false;   // funnel record: real browsers on real pages only
  const a = attribution(body), key = 'ev:' + ptDate();
  // Offer clicks sit beside offer impressions, so both leave out our own addresses and QA runs.
  if (body.e === 'offer_click' && ((ip && String(env.HWD_INTERNAL_IPS || '').split(',').some((x) => x.trim() === ip)) || /hwdqa|journey-audit/.test(a.src))) return false;
  const day = (await kvGet(env, key)) || {};
  const k = [body.e, a.src, body.e === 'land' ? a.landing : body.e === 'offer_click' ? a.slot : '-'].join(' ');
  if (!(k in day) && Object.keys(day).length >= 600) return false;   // a flood of made up sources cannot grow the record without limit
  day[k] = (day[k] || 0) + 1;
  await kvPut(env, key, day, 120 * 86400);
  return true;
}

// ---------- Pro usage: which subscribers opened what, by Pacific day (random account id only, kept 120 days) ----------
// A subscriber's page asks for a decrypt key to open the pending picks, the board, a handicapper or the consensus, so that
// request is the premium view. A visit is any Pro request more than 30 minutes after the last counted one. Stored per account
// and day: {k: kinds opened, n: visits, s: sign ins, l: last seen}. Never an email, an address, a page or a pick.
// Writes happen only for a new kind, a sign in or a new visit (free tier: 1,000 KV writes a day).
const VISIT_GAP = 1800;
const useKind = (id) => id === 'pending' ? 'pending' : id === 'board' ? 'board' : id.startsWith('consensus') ? 'consensus' : 'profile';
const useRow = (v) => Array.isArray(v) ? { k: v, n: 1, s: 0, l: 0 } : { k: v?.k || [], n: v?.n || 0, s: v?.s || 0, l: v?.l || 0 };   // days before 26 Dec 2026 held a plain list
async function countUse(env, acctId, kind) {
  try {
    const key = 'use:' + ptDate(), day = (await kvGet(env, key)) || {}, u = useRow(day[acctId]), t = now();
    const opened = kind !== 'visit' && kind !== 'login' && !u.k.includes(kind), visit = t - u.l > VISIT_GAP;
    if (!opened && !visit && kind !== 'login') return;
    if (opened) u.k = [...u.k, kind];
    if (visit) u.n += 1;
    if (kind === 'login') u.s += 1;
    u.l = t;
    day[acctId] = u;
    await kvPut(env, key, day, 120 * 86400);
  } catch { /* usage counting never blocks the member */ }
}
export function useSummary(days) {   // days: {date: {accountId: row}} -> counts only, no ids
  const kinds = { board: new Set(), profile: new Set(), consensus: new Set(), pending: new Set() }, perAcct = {};
  for (const day of Object.values(days)) for (const [id, v] of Object.entries(day)) {
    perAcct[id] = (perAcct[id] || 0) + 1;
    for (const k of useRow(v).k) if (kinds[k]) kinds[k].add(id);
  }
  const counts = Object.values(perAcct);
  return { subscribers: counts.length, returned_2_days: counts.filter((n) => n >= 2).length, returned_5_days: counts.filter((n) => n >= 5).length,
    board: kinds.board.size, profile: kinds.profile.size, consensus: kinds.consensus.size, pending: kinds.pending.size };
}
const IDLE_DAYS = 7;
export function memberUse(accts, days, t = now()) {   // one row per paying member (never an internal QA account), by random account id, idle members and nearest renewals first
  const rows = accts.filter((a) => !a.internal && entitlement(a, t).pro).map((a) => {
    const r = { id: a.id, plan: a.lifetime?.pi && !a.lifetime.revoked ? 'lifetime' : a.plan || null, renews: null, cancels_at_period_end: !!a.cancel_at_period_end,
      days_active: 0, visits: 0, sign_ins: 0, last_seen: null, opened: [] };
    if (r.plan !== 'lifetime' && Number.isSafeInteger(a.period_end)) r.renews = ptDate(a.period_end * 1000);
    for (const [date, day] of Object.entries(days)) {
      if (!day[a.id]) continue;
      const u = useRow(day[a.id]);
      r.days_active += 1; r.visits += u.n; r.sign_ins += u.s;
      if (!r.last_seen || date > r.last_seen) r.last_seen = date;
      for (const k of u.k) if (!r.opened.includes(k)) r.opened.push(k);
    }
    r.opened.sort();
    r.idle = !r.last_seen || r.last_seen < ptDate((t - IDLE_DAYS * 86400) * 1000);
    r.never_opened_pending = !r.opened.includes('pending');
    return r;
  });
  return rows.sort((x, y) => y.idle - x.idle || (x.renews || '9999').localeCompare(y.renews || '9999') || x.id.localeCompare(y.id));
}

async function accountByEmail(env, email, create) {
  email = email.trim().toLowerCase();
  const id = await env.KV.get('email:' + email);
  if (id) return kvGet(env, 'acct:' + id);
  if (!create) return null;
  const a = { id: randomId(12), email, created: now(), status: 'none' };
  await kvPut(env, 'acct:' + a.id, a);
  await env.KV.put('email:' + email, a.id);
  return a;
}
async function saveAccount(env, a) {
  a.updated = now();
  await kvPut(env, 'acct:' + a.id, a);
  if (a.customer) await env.KV.put('cust:' + a.customer, a.id);
  return a;
}

// ---------- entitlement ----------
export function entitlement(a, t = now()) {
  // One time lifetime membership: paid once, stays on unless that payment is fully refunded or charged back.
  if (a && a.lifetime && a.lifetime.pi && !a.lifetime.revoked) return { pro: true, reason: 'lifetime' };
  if (!a || !a.status) return { pro: false, reason: 'no subscription' };
  if (a.cancel_at_period_end && (a.status === 'active' || a.status === 'trialing') &&
      Number.isSafeInteger(a.period_end) && a.period_end <= t) return { pro: false, reason: 'cancellation effective' };
  if (a.status === 'active' || a.status === 'trialing') return { pro: true, reason: a.cancel_at_period_end ? 'cancels at period end' : a.status };
  // Grace runs from the first failed charge. Stripe moves period_end a full cycle ahead when a renewal fails, so it cannot be used.
  const since = a.past_due_since || a.payment_failed_at;
  if (a.status === 'past_due' && since && t < since + GRACE_DAYS * DAY) return { pro: true, reason: 'payment retrying' };
  return { pro: false, reason: a.status };
}

// ---------- session cookie ----------
async function makeCookie(env, account) {
  const body = b64u(enc.encode(JSON.stringify({ a: account.id, v: account.sv || 0, e: now() + SESSION_DAYS * DAY })));
  const sig = b64u(await hmac(env.SESSION_SECRET, body));
  return `hwd_s=${body}.${sig}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_DAYS * DAY}`;
}
async function readSession(env, req) {
  const m = (req.headers.get('cookie') || '').match(/(?:^|;\s*)hwd_s=([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)/);
  if (!m) return null;
  const want = b64u(await hmac(env.SESSION_SECRET, m[1]));
  if (!safeEqual(want, m[2])) return null;
  let p;
  try { p = JSON.parse(atob(m[1].replace(/-/g, '+').replace(/_/g, '/'))); } catch { return null; }
  if (!p.a || !Number.isSafeInteger(p.e) || p.e <= now()) return null;
  const acct = await kvGet(env, 'acct:' + p.a);
  return acct && (acct.sv || 0) === (p.v || 0) ? { acct, exp: p.e } : null;
}

// ---------- Stripe ----------
function form(obj, prefix, out = []) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}[${k}]` : k;
    if (v === undefined || v === null) continue;
    if (typeof v === 'object') form(v, key, out); else out.push(encodeURIComponent(key) + '=' + encodeURIComponent(v));
  }
  return out.join('&');
}
async function stripe(env, deps, method, path, params) {
  const url = 'https://api.stripe.com/v1/' + path + (method === 'GET' && params ? '?' + form(params) : '');
  const r = await deps.fetch(url, {
    method,
    headers: { authorization: 'Bearer ' + env.STRIPE_SECRET_KEY, 'content-type': 'application/x-www-form-urlencoded', 'stripe-version': env.STRIPE_API_VERSION || '2025-03-31.basil' },
    body: method === 'GET' || method === 'DELETE' ? undefined : form(params || {}),
  });
  const d = await r.json();
  if (!r.ok) throw new Error('stripe ' + path + ': ' + ((d.error && d.error.message) || r.status));
  return d;
}
// The lifetime offer exists only when its own one time price is configured. Without it nothing here changes.
const lifetimeReady = (env) => !!(env.STRIPE_SECRET_KEY && env.STRIPE_PRICE_LIFETIME);
const billingReady = (env) => !!(env.STRIPE_SECRET_KEY && env.STRIPE_PRICE_MONTHLY && (env.STRIPE_PRICE_ANNUAL || lifetimeReady(env)));
const liveBlocked = (env) => /^(sk|rk)_live_/.test(env.STRIPE_SECRET_KEY || '') && env.BILLING_LIVE !== 'yes';
const planOf = (env, priceId) => priceId === env.STRIPE_PRICE_ANNUAL ? 'annual' : priceId === env.STRIPE_PRICE_MONTHLY ? 'monthly' : 'other';
const BILLABLE = new Set(['active', 'trialing', 'past_due']);
const priceIdOf = (sub) => {
  const item = sub && sub.items && sub.items.data && sub.items.data[0];
  const price = item && item.price;
  if (!price) return '';
  return typeof price === 'string' ? price : (price.id || '');
};
// Only Watchdog Pro prices. A shared Stripe account must never treat another product as ours.
const isOurPrice = (env, sub) => {
  const id = priceIdOf(sub);
  return !!id && (id === env.STRIPE_PRICE_MONTHLY || id === env.STRIPE_PRICE_ANNUAL);
};
// Basil moved Invoice.subscription under parent.subscription_details, and a line can carry it too.
function invoiceSubscriptionId(o) {
  if (!o) return '';
  if (typeof o.subscription === 'string') return o.subscription;
  const parent = o.parent && o.parent.subscription_details && o.parent.subscription_details.subscription;
  if (typeof parent === 'string') return parent;
  for (const line of (o.lines && o.lines.data) || []) {
    const id = line && line.parent && line.parent.subscription_item_details && line.parent.subscription_item_details.subscription;
    if (typeof id === 'string') return id;
  }
  return '';
}
const planLabel = (plan) => plan === 'lifetime' ? 'lifetime ($499 once)' : plan === 'annual' ? 'annual ($499 a year)' : plan === 'monthly' ? 'monthly ($49.99 a month)' : (plan || 'Watchdog Pro');
const pacificNow = () => new Date().toLocaleString('en-US', { timeZone: 'America/Los_Angeles', month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });

async function customersByEmail(env, deps, email) {
  const list = await stripe(env, deps, 'GET', 'customers', { email, limit: 10 });
  return (list.data || []).filter((c) => c && c.id && c.email && c.email.toLowerCase() === email);
}
async function ourBillableSub(env, deps, customerId) {
  if (!customerId) return null;
  const list = await stripe(env, deps, 'GET', 'subscriptions', { customer: customerId, status: 'all', limit: 20 });
  return (list.data || []).find((s) => BILLABLE.has(s.status) && isOurPrice(env, s)) || null;
}
function paymentIntentId(inv) {
  if (!inv || typeof inv !== 'object') return '';
  const legacy = typeof inv.payment_intent === 'string' ? inv.payment_intent : (inv.payment_intent && inv.payment_intent.id);
  if (legacy) return legacy;
  const rows = (inv.payments && inv.payments.data) || [];
  for (const row of rows) {
    const p = row && row.payment && row.payment.payment_intent;
    const id = typeof p === 'string' ? p : (p && p.id);
    if (id) return id;
  }
  return '';
}
// Basil (2025-03-31) removed Invoice.payment_intent. Older webhooks still send it.
async function refundInvoice(env, deps, inv) {
  if (!inv || typeof inv !== 'object') return false;
  let pi = paymentIntentId(inv);
  if (!pi && inv.id) {
    try {
      const list = await stripe(env, deps, 'GET', 'invoice_payments', { invoice: inv.id, limit: 5 });
      pi = paymentIntentId({ payments: list });
    } catch { /* no payment to refund */ }
  }
  if (!pi) return false;
  try { await stripe(env, deps, 'POST', 'refunds', { payment_intent: pi }); } catch { /* already refunded or not captured */ }
  return true;
}
async function cancelDuplicate(env, deps, sub) {
  const id = typeof sub === 'string' ? sub : sub.id;
  let full = typeof sub === 'object' ? sub : null;
  if (!full || !full.latest_invoice) {
    try { full = await stripe(env, deps, 'GET', 'subscriptions/' + id, { 'expand[0]': 'latest_invoice' }); } catch { full = full || { id }; }
  }
  const inv = full && full.latest_invoice;
  try { await stripe(env, deps, 'DELETE', 'subscriptions/' + id); }
  catch (e) { if (!/canceled|No such subscription/i.test(String(e && e.message))) throw e; }
  return refundInvoice(env, deps, inv);
}

// `at` is when Stripe reported the state (event time). It dates the start of a failed payment.
function applySubscription(env, a, sub, at) {
  const item = sub.items && sub.items.data && sub.items.data[0];
  if (a.subscription !== sub.id) delete a.past_due_since;
  if (sub.status === 'past_due') {
    const first = Math.max(at || 0, sub.current_period_start || (item && item.current_period_start) || 0) || now();
    a.past_due_since = a.past_due_since ? Math.min(a.past_due_since, first) : first;
  } else delete a.past_due_since;
  if (sub.status === 'active' || sub.status === 'trialing') a.payment_failed = false;
  a.subscription = sub.id;
  a.customer = sub.customer;
  a.status = sub.status;
  a.cancel_at_period_end = !!(sub.cancel_at_period_end || sub.cancel_at);
  a.feedback_recorded = !!(sub.cancellation_details?.feedback || sub.cancellation_details?.comment);
  a.period_end = sub.current_period_end || (item && item.current_period_end) || a.period_end || null;
  a.plan = planOf(env, item && item.price && item.price.id);
  return a;
}

// Webhooks arrive late, twice or out of order, so their snapshot is never trusted: this reads what Stripe holds now.
async function currentSub(env, deps, id) {
  if (!id) return null;
  try { return await stripe(env, deps, 'GET', 'subscriptions/' + id); }
  catch (e) { if (/No such subscription/i.test(String(e && e.message))) return null; throw e; }
}
// The account's own subscription, when Stripe says it is a different one that still gives access. The stored status
// alone is not enough to cancel and refund another subscription: a missed webhook would make it look alive.
async function otherLiveSub(env, deps, a, sub) {
  if (!a.subscription || a.subscription === sub.id) return null;
  const cur = await currentSub(env, deps, a.subscription);
  if (!cur || !isOurPrice(env, cur)) return null;
  const view = applySubscription(env, { ...a }, cur);
  return entitlement(view).pro ? view : null;
}
// Write one Stripe subscription (just read from Stripe) to its account.
async function syncSubscription(env, deps, sub, { at, cancel = true, provision = false } = {}) {
  if (!sub || !isOurPrice(env, sub)) return null; // another product on a shared Stripe account is not ours
  const id = await env.KV.get('cust:' + sub.customer);
  let a = id && await kvGet(env, 'acct:' + id), created = false;
  if (!a) {
    if (!provision || !BILLABLE.has(sub.status)) return null; // accounts are created by checkout, sign in recovery or the daily check
    const c = await stripe(env, deps, 'GET', 'customers/' + sub.customer);
    const email = c && String(c.email || '').toLowerCase();
    if (!validEmail(email)) return null;
    created = !(await env.KV.get('email:' + email));
    a = await accountByEmail(env, email, true);
  }
  if (a.subscription && a.subscription !== sub.id) {
    const kept = await otherLiveSub(env, deps, a, sub);
    if (kept) {
      if (cancel && BILLABLE.has(sub.status)) await cancelDuplicate(env, deps, sub);
      await saveAccount(env, kept);
      return { account: kept, applied: false, duplicate: BILLABLE.has(sub.status) };
    }
    if (!BILLABLE.has(sub.status)) {
      // An old ended subscription never replaces the account's own, but the account's own one is refreshed from Stripe.
      const own = await currentSub(env, deps, a.subscription);
      if (own && isOurPrice(env, own)) {
        const before = JSON.stringify(a);
        applySubscription(env, a, own);
        const changed = JSON.stringify(a) !== before;
        if (changed) await saveAccount(env, a);
        return { account: a, applied: false, changed };
      }
    }
  }
  const before = JSON.stringify(a), had = a.subscription;
  applySubscription(env, a, sub, at);
  const changed = JSON.stringify(a) !== before;
  if (changed) await saveAccount(env, a);
  if (a.cancel_at_period_end && a.feedback_recorded) background(deps, recordExit(env, sub, null));
  return { account: a, applied: true, changed, isNew: created || had !== sub.id };
}
// ---------- lifetime membership (one time payment) ----------
// A paid Checkout session in payment mode whose only line is the lifetime price. Read from Stripe, never trusted from the event.
async function lifetimeSession(env, deps, sid) {
  if (!lifetimeReady(env)) return null;
  const s = await stripe(env, deps, 'GET', 'checkout/sessions/' + sid, { 'expand[0]': 'line_items' });
  if (s.mode !== 'payment' || (s.metadata && s.metadata.app) !== 'hwd' || (s.metadata && s.metadata.plan) !== 'lifetime') return null;
  if (s.status !== 'complete' || s.payment_status !== 'paid') return null;
  const lines = (s.line_items && s.line_items.data) || [];
  if (lines.length !== 1 || !lines[0].price || lines[0].price.id !== env.STRIPE_PRICE_LIFETIME || lines[0].quantity !== 1) return null;
  const pi = typeof s.payment_intent === 'string' ? s.payment_intent : (s.payment_intent && s.payment_intent.id);
  return pi ? { s, pi } : null;
}
async function grantLifetime(env, deps, a, s, pi) {
  const fresh = (a.id && await kvGet(env, 'acct:' + a.id)) || a;
  if (await env.KV.get('ltrev:' + pi)) return fresh; // this payment was already refunded or charged back
  if (!(fresh.lifetime && fresh.lifetime.pi === pi)) {
    // A second lifetime payment on the same account never replaces the first: the owner is told so it can be refunded.
    const second = fresh.lifetime && fresh.lifetime.pi && !fresh.lifetime.revoked;
    if (!second) fresh.lifetime = { pi, session: s.id, at: now() };
    if (s.customer) fresh.customer = fresh.customer || s.customer;
    await saveAccount(env, fresh);
    await env.KV.put('ltpi:' + pi, fresh.id);
    const owner = (env.PURCHASE_NOTIFY_EMAIL || '').trim().toLowerCase();
    if (second && owner) await sendOnce(env, deps, 'mail:ltdup:' + pi, owner, 'Second lifetime payment on one account',
      `An account that already has a lifetime membership paid for another one. Nothing was refunded automatically.\n\nAccount: ${fresh.email}\nPayment: ${pi}\nTime: ${pacificNow()} PT`);
  }
  if (entitlement(fresh).pro) await sendLifetimeNotices(env, deps, fresh);
  return fresh;
}
async function revokeLifetime(env, deps, pi, why) {
  const id = await env.KV.get('ltpi:' + pi);
  await env.KV.put('ltrev:' + pi, '1');
  const a = id && await kvGet(env, 'acct:' + id);
  if (!a || !a.lifetime || a.lifetime.pi !== pi || a.lifetime.revoked) return !!id;
  a.lifetime.revoked = now(); a.lifetime.why = why;
  await saveAccount(env, a);
  const owner = (env.PURCHASE_NOTIFY_EMAIL || '').trim().toLowerCase();
  if (owner) await sendOnce(env, deps, 'mail:ltrev:' + pi, owner, 'Watchdog Pro lifetime membership removed',
    `A lifetime payment was ${why}, so lifetime access was removed.\n\nAccount: ${a.email}\nPayment: ${pi}\nTime: ${pacificNow()} PT`);
  return true;
}

// A full refund of the current invoice, or a chargeback, ends the subscription so it neither gives access nor bills again.
async function onMoneyBack(env, deps, evtType, o) {
  const pi = typeof o.payment_intent === 'string' ? o.payment_intent : (o.payment_intent && o.payment_intent.id);
  if (!pi || (evtType === 'charge.refunded' && !o.refunded)) return; // a partial refund changes nothing
  if (await env.KV.get('ltpi:' + pi)) { await revokeLifetime(env, deps, pi, evtType === 'charge.refunded' ? 'fully refunded' : 'disputed'); return; }
  const rows = await stripe(env, deps, 'GET', 'invoice_payments', { payment: { type: 'payment_intent', payment_intent: pi }, limit: 1 });
  const invId = rows.data && rows.data[0] && rows.data[0].invoice;
  if (!invId) return;
  const inv = await stripe(env, deps, 'GET', 'invoices/' + invId);
  let s = await currentSub(env, deps, invoiceSubscriptionId(inv));
  if (!s || !isOurPrice(env, s)) return;
  const latest = typeof s.latest_invoice === 'string' ? s.latest_invoice : (s.latest_invoice && s.latest_invoice.id);
  if (evtType === 'charge.refunded' && latest && latest !== inv.id) return; // refund of an older month: access stays
  if (s.status !== 'canceled') {
    try { await stripe(env, deps, 'DELETE', 'subscriptions/' + s.id); }
    catch (e) { if (!/canceled|No such subscription/i.test(String(e && e.message))) throw e; }
    s = await currentSub(env, deps, s.id);
  }
  const r = await syncSubscription(env, deps, s, { cancel: false });
  const owner = (env.PURCHASE_NOTIFY_EMAIL || '').trim();
  if (r && r.applied && owner) await sendOnce(env, deps, 'mail:moneyback:' + s.id, owner, 'Watchdog Pro access ended after ' + (evtType === 'charge.refunded' ? 'a refund' : 'a dispute'),
    `Subscription ${s.id} was canceled and Pro access removed.\n\nAccount: ${r.account.email}\nTime: ${pacificNow()} PT`);
}
// Daily safety net for missed webhooks: every Watchdog subscription in Stripe is compared with its account.
// It never cancels or refunds anything. The result is counts only, because the job log is public.
async function reconcile(env, deps) {
  const best = new Map(), out = { checked: 0, changed: 0, duplicates: 0, errors: 0 };
  const rank = (s) => (BILLABLE.has(s.status) ? 1e12 : 0) + (s.created || 0);
  for (const price of [env.STRIPE_PRICE_MONTHLY, env.STRIPE_PRICE_ANNUAL].filter(Boolean)) {
    let after;
    do {
      const list = await stripe(env, deps, 'GET', 'subscriptions', { price, status: 'all', limit: 100, starting_after: after });
      for (const s of list.data || []) {
        const prev = best.get(s.customer);
        if (prev && BILLABLE.has(prev.status) && BILLABLE.has(s.status)) out.duplicates++;
        if (!prev || rank(s) > rank(prev)) best.set(s.customer, s);
      }
      after = list.has_more && list.data.length ? list.data[list.data.length - 1].id : undefined;
    } while (after);
  }
  for (const s of best.values()) {
    out.checked++;
    try {
      const r = await syncSubscription(env, deps, s, { cancel: false, provision: true });
      if (!r) continue;
      if (r.changed) out.changed++;
      if (r.duplicate) out.duplicates++;
      if (r.isNew && entitlement(r.account).pro) await sendPurchaseNotices(env, deps, r.account);
    } catch { out.errors++; }
  }
  return out;
}

// Stripe-Signature: t=timestamp,v1=hex(hmac(secret, t + '.' + body)); 5 minute tolerance.
export async function verifyStripeSignature(secret, header, body, t0 = now()) {
  if (!header) return false;
  const parts = Object.fromEntries(header.split(',').map((p) => p.split('=')).filter((p) => p.length === 2).map(([k, v]) => [k, v]));
  const all = header.split(',').filter((p) => p.startsWith('v1=')).map((p) => p.slice(3));
  const t = +parts.t;
  if (!t || Math.abs(t0 - t) > 300 || !all.length) return false;
  const want = hex(await hmac(secret, t + '.' + body));
  return all.some((s) => safeEqual(s, want));
}

async function onWebhook(req, env, deps) {
  const body = await req.text();
  if (!(await verifyStripeSignature(env.STRIPE_WEBHOOK_SECRET, req.headers.get('stripe-signature'), body))) return err(400, 'bad signature');
  const evt = JSON.parse(body);
  if (await env.KV.get('evt:' + evt.id)) return json({ ok: true, duplicate: true });
  const o = evt.data && evt.data.object;
  const byCustomer = async (customer, email) => {
    let id = customer && await env.KV.get('cust:' + customer);
    if (id) return kvGet(env, 'acct:' + id);
    return email ? accountByEmail(env, email, true) : null;
  };
  switch (evt.type) {
    case 'checkout.session.async_payment_succeeded':
    case 'checkout.session.completed': {
      if (o.mode === 'payment' && (o.metadata && o.metadata.app) === 'hwd' && (o.metadata && o.metadata.plan) === 'lifetime') {
        const lt = await lifetimeSession(env, deps, o.id);
        if (!lt) break;
        const a = await byCustomer(lt.s.customer, lt.s.customer_details && lt.s.customer_details.email);
        if (!a) break;
        await grantLifetime(env, deps, a, lt.s, lt.pi);
        if (a.email) { await env.KV.delete('openchk:' + a.email); await clearCheckoutIntent(env, a.email); }
        break;
      }
      if (o.mode !== 'subscription' || (o.metadata && o.metadata.app) !== 'hwd') break;
      const a = await byCustomer(o.customer, o.customer_details && o.customer_details.email);
      if (!a) break;
      a.customer = o.customer;
      let sub = o.subscription;
      if (typeof sub === 'string') sub = await stripe(env, deps, 'GET', 'subscriptions/' + sub);
      if (sub) await adoptSubscription(env, deps, a, sub);
      else await saveAccount(env, a);
      if (a.email) { await env.KV.delete('openchk:' + a.email); await clearCheckoutIntent(env, a.email); }
      break;
    }
    case 'checkout.session.expired': {
      if ((o.metadata && o.metadata.app) !== 'hwd') break;
      const em = (o.customer_details && o.customer_details.email) || o.customer_email || '';
      if (em) {
        await markCheckoutExpired(env, { email: em, plan: (o.metadata && o.metadata.plan) || 'monthly', sessionId: o.id });
      }
      break;
    }
    case 'customer.subscription.created':
    case 'customer.subscription.updated':
    case 'customer.subscription.deleted': {
      const s = await currentSub(env, deps, o.id);
      const r = await syncSubscription(env, deps, s, { at: evt.created });
      if (r && r.applied && s.status === 'canceled' && evt.type === 'customer.subscription.deleted') {
        await sendOnce(env, deps, 'mail:ended:' + o.id, r.account.email, 'Your Watchdog Pro subscription has ended',
          `Your Watchdog Pro subscription has ended.\n\nThe rankings stay free. You can subscribe again at ${env.SITE_URL || 'https://handicapperwatchdog.com'}/pricing.html`);
      }
      break;
    }
    case 'invoice.paid':
    case 'invoice.payment_failed': {
      // An invoice with no Watchdog price must not flag this account or clear a real failure.
      const s = await currentSub(env, deps, invoiceSubscriptionId(o));
      const failed = evt.type === 'invoice.payment_failed';
      const r = await syncSubscription(env, deps, s, { at: failed ? evt.created : undefined });
      if (!r || !r.applied) break;
      const a = r.account;
      if (!failed) {
        a.last_paid = o.status_transitions && o.status_transitions.paid_at || now();
        if (s.status !== 'past_due') a.payment_failed = false;
        await saveAccount(env, a);
      } else if (s.status === 'past_due' || s.status === 'unpaid') { // a late failure notice for a since paid invoice is ignored
        a.payment_failed = true;
        a.payment_failed_at = a.payment_failed_at && a.past_due_since && a.payment_failed_at >= a.past_due_since ? a.payment_failed_at : (evt.created || now());
        await saveAccount(env, a);
        await sendOnce(env, deps, 'mail:fail:' + (o.id || evt.id), a.email, 'Watchdog Pro payment failed',
          `Your Watchdog Pro renewal payment did not go through.\n\nPro stays on for ${GRACE_DAYS} days from the first failed charge while Stripe retries. Update your card from ${env.SITE_URL || 'https://handicapperwatchdog.com'}/account.html so access does not end.`);
      }
      break;
    }
    case 'charge.refunded':
    case 'charge.dispute.created':
      await onMoneyBack(env, deps, evt.type, o);
      break;
    case 'charge.dispute.closed':
      break;
    default:
      break;
  }
  if (partnersEnabled(env)) {
    await onPartnerStripeEvent(env, deps, evt, { stripeGet: (p, q) => stripe(env, deps, 'GET', p, q) }).catch(() => null);
  }
  await env.KV.put('evt:' + evt.id, '1', { expirationTtl: 30 * DAY });
  return json({ ok: true });
}

// ---------- email ----------
async function sendMail(env, deps, to, subject, text, replyTo, headers, html) {
  if (!validEmail(to) || !subject || !text) return false;
  // QA accounts never send real mail (owner asked 2026-11-02: no test emails to his inbox).
  if (env.DEV_MAIL_ECHO !== '1' && /\+hwdqa|qa-hwd-probe/i.test(to + ' ' + text + ' ' + (replyTo || ''))) return true;
  if (env.DEV_MAIL_ECHO === '1') {
    const log = (await kvGet(env, 'dev:mails')) || [];
    log.push({ to, subject, text, replyTo, ...(html ? { html } : {}) });
    await kvPut(env, 'dev:mails', log);
  }
  if (env.BREVO_API_KEY && env.MAIL_FROM) {
    const r = await deps.fetch('https://api.brevo.com/v3/smtp/email', {
      method: 'POST', headers: { 'api-key': env.BREVO_API_KEY, 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({ sender: { email: env.MAIL_FROM, name: 'Handicapper Watchdog' }, to: [{ email: to }], subject, textContent: text, ...(html ? { htmlContent: html } : {}), ...(headers ? { headers } : {}), ...(replyTo && validEmail(replyTo) ? { replyTo: { email: replyTo } } : {}) }) });
    return r.ok;
  }
  if (env.RESEND_API_KEY && env.MAIL_FROM) {
    const r = await deps.fetch('https://api.resend.com/emails', {
      method: 'POST', headers: { authorization: 'Bearer ' + env.RESEND_API_KEY, 'content-type': 'application/json' },
      body: JSON.stringify({ from: env.MAIL_FROM, to: [to], subject, text, ...(html ? { html } : {}), ...(headers ? { headers } : {}), ...(replyTo && validEmail(replyTo) ? { reply_to: replyTo } : {}) }) });
    return r.ok;
  }
  return env.DEV_MAIL_ECHO === '1';
}
// The mailing address of the morning email is a secret on the API project (MAIL_POSTAL), never in this public repo or
// its logs. It goes right under our name in the footer, or last when a body has no such line.
export function withPostal(env, body, html) {
  const raw = String(env.MAIL_POSTAL || '').trim();
  if (!raw || !body) return body;
  const addr = html ? raw.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]) : raw;
  const mark = html ? '<br>Handicapper Watchdog<br>' : '\n\nHandicapper Watchdog\n\n', i = body.lastIndexOf(mark);
  if (i >= 0) return body.slice(0, i + mark.length - (html ? 0 : 1)) + addr + (html ? '<br>' : '\n\n') + body.slice(i + mark.length);
  return html ? body.replace(/(<\/body>|$)/, () => '<p>' + addr + '</p>' + (/<\/body>/.test(body) ? '</body>' : '')) : body + '\n\n' + addr;
}
async function sendOnce(env, deps, key, to, subject, text) {
  if (!to || await env.KV.get(key)) return;
  const ok = await sendMail(env, deps, to, subject, text);
  if (!ok) {
    // A configured provider that failed must not be marked sent. The webhook then
    // returns 502 so Stripe retries. No provider means local dev, and that stays quiet.
    if (env.BREVO_API_KEY || env.RESEND_API_KEY) throw new Error('mail not sent');
    return;
  }
  await env.KV.put(key, '1', { expirationTtl: 400 * DAY });
}
async function sendPurchaseNotices(env, deps, a) {
  if (!a || !a.email || !a.subscription) return;
  const plan = planLabel(a.plan);
  const site = env.SITE_URL || 'https://handicapperwatchdog.com';
  const sentKey = 'mail:purchase:' + a.subscription;
  let signIn = '';
  if (!(await env.KV.get(sentKey))) {
    const tok = randomId(24);
    await kvPut(env, 'login:' + tok, { a: a.id, v: a.sv || 0 }, WELCOME_TTL);
    signIn = `${site}/account.html?login=${tok}&next=dashboard`;
  }
  await sendOnce(env, deps, sentKey, a.email, 'Your Watchdog Pro dashboard is ready',
    `Your Watchdog Pro dashboard is ready. Open it and sign in with one tap:\n${signIn}\n\nThat link works once, for 7 days. After that, or on any other device, go to ${site}/account.html, enter this email address and we send you a new sign in link. No password needed.\n\nLive Betting Board: ${site}/betting-board.html\nDashboard: ${site}/dashboard.html\n\nThree things to do first:\n\n1. Open today's live betting board: ${site}/betting-board.html\n   Upcoming picks from tracked handicappers, sorted by game, beside each graded record.\n\n2. Follow a few handicappers: ${site}/cappers.html\n   Their new graded results collect on your dashboard.\n\n3. ${env.PRO_MORNING === 'default' ? 'Look for the daily summary each morning: how many picks are pending, and new results. Turn it off on your dashboard at any time.' : 'Turn on the daily summary from your dashboard to get those results by email.'}\n\nPlan: ${plan}. Billing and cancellation: ${site}/account.html (update your card, see invoices, switch plan or cancel in Manage billing). Stripe emails the receipt separately.`);
  const owner = (env.PURCHASE_NOTIFY_EMAIL || '').trim().toLowerCase();
  if (owner && owner !== a.email.toLowerCase()) {
    await sendOnce(env, deps, 'mail:owner:' + a.subscription, owner, 'New Watchdog Pro subscription',
      `New Watchdog Pro subscription.\n\nEmail: ${a.email}\nPlan: ${plan}\nStatus: ${a.status}\nSubscription: ${a.subscription}\nTime: ${pacificNow()} PT`);
  }
}
async function sendLifetimeNotices(env, deps, a) {
  if (!a || !a.email || !a.lifetime || !a.lifetime.pi) return;
  const site = env.SITE_URL || 'https://handicapperwatchdog.com';
  const sentKey = 'mail:purchase:' + a.lifetime.pi;
  let signIn = '';
  if (!(await env.KV.get(sentKey))) {
    const tok = randomId(24);
    await kvPut(env, 'login:' + tok, { a: a.id, v: a.sv || 0 }, WELCOME_TTL);
    signIn = `${site}/account.html?login=${tok}&next=dashboard`;
  }
  await sendOnce(env, deps, sentKey, a.email, 'Your Watchdog Pro lifetime membership is ready',
    `Your Watchdog Pro lifetime membership is ready. Open the dashboard and sign in with one tap:\n${signIn}\n\nThat link works once, for 7 days. After that, or on any other device, go to ${site}/account.html, enter this email address and we send you a new sign in link. No password needed.\n\nLive Betting Board: ${site}/betting-board.html\nDashboard: ${site}/dashboard.html\n\nYou paid once. There is no renewal and nothing to cancel.\n\nRecords are past results, not predictions or guarantees.`);
  const owner = (env.PURCHASE_NOTIFY_EMAIL || '').trim().toLowerCase();
  if (owner && owner !== a.email.toLowerCase()) {
    await sendOnce(env, deps, 'mail:owner:' + a.lifetime.pi, owner, 'New Watchdog Pro lifetime membership',
      `New Watchdog Pro lifetime membership.\n\nEmail: ${a.email}\nPlan: ${planLabel('lifetime')}\nPayment: ${a.lifetime.pi}\nTime: ${pacificNow()} PT`);
  }
}
async function sendLogin(env, deps, email, link) {
  const text = `Sign in to Handicapper Watchdog:\n\n${link}\n\nThe link works once and expires in 15 minutes. If you did not ask for it, ignore this email.`;
  return sendMail(env, deps, email, 'Your Handicapper Watchdog sign in link', text);
}

// Keep one billable Watchdog Pro subscription per account. A second one is canceled and refunded.
async function adoptSubscription(env, deps, a, sub) {
  if (!sub || !isOurPrice(env, sub)) return { account: a, duplicate: false };
  const fresh = (await kvGet(env, 'acct:' + a.id)) || a;
  if (await otherLiveSub(env, deps, fresh, sub)) {
    const refunded = await cancelDuplicate(env, deps, sub);
    await sendOnce(env, deps, 'mail:dup:' + sub.id, fresh.email || a.email, 'Duplicate Watchdog Pro checkout canceled',
      `You already have Watchdog Pro, so this extra checkout was canceled${refunded ? ' and the charge was refunded' : ''}.\n\nManage the subscription you already have: ${env.SITE_URL || 'https://handicapperwatchdog.com'}/account.html`);
    return { account: fresh, duplicate: true };
  }
  const base = { ...fresh, customer: sub.customer || fresh.customer || a.customer };
  applySubscription(env, base, sub);
  await saveAccount(env, base);
  if (entitlement(base).pro) await sendPurchaseNotices(env, deps, base);
  return { account: base, duplicate: false };
}


// ---------- pregame alerts ----------
// Opt-in email when a followed anonymous account posts an eligible pending pick. The scheduler (GitHub Actions, after
// each site build) calls POST /api/alerts/run with ALERTS_TOKEN; the API decrypts the same pending.bin the site serves.
const ALERT_MAX_PER_DAY = 8;
const pacificDay = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
async function unsubSig(env, id) { return hex(await hmac(env.SESSION_SECRET, 'unsub:' + id)).slice(0, 32); }
async function setAlerts(env, a, on) {
  a.alerts = !!on;
  const set = new Set((await kvGet(env, 'alertset')) || []);
  if (on) set.add(a.id); else set.delete(a.id);
  await kvPut(env, 'alertset', [...set]);
  await saveAccount(env, a);
}
// Free weekly email (owner OK 19 Nov 2026): graded results of followed accounts and new review pages. Never pending picks.
// Sign up confirms by email (double opt in). The weekly sender (GitHub Actions, tools/send_digest.py) reads the list with
// ALERTS_TOKEN and marks each address sent for the week, so a rerun never mails anyone twice.
const FREE_FOLLOWS = 25;
async function setDigest(env, a, on) {
  a.digest = !!on;
  const set = new Set((await kvGet(env, 'digestset')) || []);
  if (on) set.add(a.id); else set.delete(a.id);
  await kvPut(env, 'digestset', [...set]);
  await saveAccount(env, a);
}
// ---------- Pro preferences ----------
// Dashboard settings live in their own record, prefs:<account>, never on acct:<account>: saving a filter must not be
// able to write over billing fields that a Stripe webhook is updating at the same moment.
const PREF_SPORTS = ['NFL', 'NCAAF', 'NBA', 'NCAAB', 'NHL', 'MLB'];
const AWAY = 6 * 3600;   // a visit counts as new after this long, so a page reload does not clear "since your last visit"
const clampInt = (v, lo, hi, dflt) => { const n = Math.round(Number(v)); return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : dflt; };
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const words = (v, n) => String(v == null ? '' : v).replace(/[\u0000-\u001f<>]/g, '').trim().slice(0, n);
const SCREEN_KEYS = ['sp', 'mk', 'src', 'days', 'min', 'q', 'sort', 'dir', 'focus', 'minRoi', 'minUnits', 'minWin', 'maxDd', 'consist', 'active', 'up30', 'followed'];
export function cleanPrefs(p) {
  p = obj(p);
  const rules = {};
  for (const [id, r] of Object.entries(obj(p.rules)).slice(0, 100)) {
    if (!/^[0-9a-f]{10}$/.test(id)) continue;
    const streak = clampInt(obj(r).streak, 0, 10, 0);
    rules[id] = { results: obj(r).results !== false, streak: streak < 3 ? 0 : streak };
  }
  const views = (Array.isArray(p.views) ? p.views : []).slice(0, 12).map((v) => {
    v = obj(v);
    return { n: words(v.n, 40), sp: words(v.sp, 12), mk: words(v.mk, 24), res: /^[WLP]$/.test(v.res) ? v.res : '', days: clampInt(v.days, 0, 365, 0), q: words(v.q, 60), id: /^[0-9a-f]{10}$/.test(v.id) ? v.id : '' };
  }).filter((v) => v.n);
  // saved discovery screens: a name and a flat set of known filter values
  const screens = (Array.isArray(p.screens) ? p.screens : []).slice(0, 12).map((v) => {
    v = obj(v);
    const f = {};
    for (const k of SCREEN_KEYS) if (v[k] !== undefined && v[k] !== '') f[k] = words(v[k], k === 'q' ? 60 : 24);
    return { ...f, n: words(v.n, 40) };
  }).filter((v) => v.n);
  // daily_by: 'member' once the member chose on or off, '' while nobody has.
  return { screens, daily: p.daily === true, daily_by: p.daily === true || p.daily_by === 'member' ? 'member' : '', sports: PREF_SPORTS.filter((s) => Array.isArray(p.sports) && p.sports.includes(s)),
    min_agree: clampInt(p.min_agree, 3, 50, 5), rules, views, seen: clampInt(p.seen, 0, 4e9, 0), prev: clampInt(p.prev, 0, 4e9, 0) };
}
const loadPrefs = async (env, id) => {
  const p = await kvGet(env, 'prefs:' + id);
  // A record saved before daily_by existed cannot tell "never asked" from "turned off", so it counts as turned off.
  return cleanPrefs(p && !('daily_by' in obj(p)) ? { ...p, daily_by: 'member' } : p);
};
// The Pro morning email. PRO_MORNING=off stops it for everybody. PRO_MORNING=default sends it to every Pro member who has
// not said no: not on the dashboard, not with an email's stop link, and not by turning the weekly email off.
// Unset, only members who turned it on get it.
const dailyOn = (env, a, p) => env.PRO_MORNING !== 'off' && !!a && entitlement(a).pro &&
  (p.daily || (env.PRO_MORNING === 'default' && p.daily_by !== 'member' && a.digest !== false));
async function dailyIds(env) {
  if (env.PRO_MORNING === 'off') return [];
  const ids = new Set((await kvGet(env, 'dailyset')) || []);
  if (env.PRO_MORNING === 'default') {
    let cursor;
    do {
      const page = await env.KV.list({ prefix: 'acct:', cursor });
      for (const { name } of page.keys) ids.add(name.slice(5));
      cursor = page.list_complete ? null : page.cursor;
    } while (cursor);
  }
  return ids;
}
async function setDaily(env, id, on) {
  const cur = (await kvGet(env, 'dailyset')) || [], set = new Set(cur);
  if (on) set.add(id); else set.delete(id);
  if (set.size !== cur.length) await kvPut(env, 'dailyset', [...set]);
}
async function dailyOff(env, id) {
  const p = await loadPrefs(env, id);
  await kvPut(env, 'prefs:' + id, { ...p, daily: false, daily_by: 'member' });
  await setDaily(env, id, false);
}
// Opens one sealed file of the build. "YYYYMMDD.<base64>"; files built before daily keys have no day. Large ones are gzipped first.
async function openSealed(env, deps, name) {
  const site = env.SITE_URL || 'https://handicapperwatchdog.com';
  const r = await deps.fetch(site + '/data/x/' + name + '.bin?alerts=' + Date.now(), { cache: 'no-store' });
  if (!r.ok) throw new Error(name + '.bin ' + r.status);
  const part = (await r.text()).trim().split('.'), bin = atob(part[part.length - 1]), raw = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) raw[i] = bin.charCodeAt(i);
  const key = await crypto.subtle.importKey('raw', await hmac(env.HWD_PRO_KEY, part.length > 1 ? name + '-' + part[0] : name), 'AES-GCM', false, ['decrypt']);
  const plain = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.slice(0, 12) }, key, raw.slice(12)));
  if (plain[0] === 0x1f && plain[1] === 0x8b) return new Response(new Response(plain).body.pipeThrough(new DecompressionStream('gzip'))).json();
  return JSON.parse(new TextDecoder().decode(plain));
}
const loadPending = (env, deps) => openSealed(env, deps, 'pending');
// The betting board for members, opened here and not in the browser: no key and no sealed bytes leave the server.
const memberBoard = (env, deps) => liveBoard(env, deps, (name) => openSealed(env, deps, name));
async function runAlerts(env, deps, nowMs = Date.now()) {
  const d = await loadPending(env, deps);
  const picks = (d.picks || []).filter((p) => p.id && p.start && Date.parse(p.start) > nowMs);
  const site = env.SITE_URL || 'https://handicapperwatchdog.com';
  const out = { accounts: 0, emails: 0, picks: 0 };
  for (const id of (await kvGet(env, 'alertset')) || []) {
    const a = await kvGet(env, 'acct:' + id);
    if (!a || !a.alerts || !entitlement(a).pro || !(a.follows || []).length) continue;
    out.accounts++;
    const fresh = [];
    for (const p of picks.filter((x) => a.follows.includes(x.id))) {
      const k = 'al:' + a.id + ':' + hex(await crypto.subtle.digest('SHA-256', enc.encode([p.id, p.matchup, p.selection, p.start].join('|')))).slice(0, 24);
      if (await env.KV.get(k)) continue;
      fresh.push([k, p]);
    }
    if (!fresh.length) continue;
    const day = new Date(nowMs).toISOString().slice(0, 10), rk = 'alday:' + a.id + ':' + day, n = +(await env.KV.get(rk) || 0);
    if (n >= ALERT_MAX_PER_DAY) continue;
    const when = (iso) => new Date(iso).toLocaleString('en-US', { timeZone: 'America/Los_Angeles', weekday: 'short', hour: 'numeric', minute: '2-digit' }) + ' PT';
    const lines = fresh.slice(0, 20).map(([, p]) => `#${p.id.slice(0, 6).toUpperCase()} (${p.cw}-${p.cl}${p.cp ? '-' + p.cp : ''}, ${p.cu > 0 ? '+' : ''}${p.cu} units)
  ${p.league}: ${p.matchup}
  ${p.selection}${p.odds != null ? ' (' + (p.odds > 0 ? '+' : '') + p.odds + ')' : ''}, starts ${when(p.start)}`);
    const unsub = `${env.API_URL || 'https://api.handicapperwatchdog.com'}/api/alerts/off?a=${a.id}&s=${await unsubSig(env, a.id)}`;
    const ok = await sendMail(env, deps, a.email, fresh.length === 1 ? 'New pick from an account you follow' : fresh.length + ' new picks from accounts you follow',
      `Accounts you follow on Handicapper Watchdog posted ${fresh.length === 1 ? 'an eligible pick' : 'eligible picks'} before the start:

${lines.join('\n\n')}${fresh.length > 20 ? '\n\n...and ' + (fresh.length - 20) + ' more' : ''}

All of today's picks: ${site}/picks.html

Records are past results, not predictions or a guarantee. 21+. Gambling problem? Call 1 800 GAMBLER.

Stop these alerts: ${unsub}
Or turn them off from ${site}/account.html`);
    if (!ok) continue;
    for (const [k] of fresh) await env.KV.put(k, '1', { expirationTtl: 4 * DAY });
    await env.KV.put(rk, String(n + 1), { expirationTtl: 2 * DAY });
    out.emails++; out.picks += fresh.length;
  }
  return out;
}

// ---------- router ----------
// The site is static on GitHub Pages and the API answers on api.handicapperwatchdog.com, so the site's own origin gets
// credentialed CORS. Any other origin gets no CORS headers (and its POSTs are refused below).
export async function handle(req, env, deps = { fetch }) {
  const moderation = await adminReports(req, env, deps);   // before CORS: the site origin never gets to read it
  if (moderation) return moderation;
  const origin = req.headers.get('origin');
  const site = new URL(env.SITE_URL || req.url).origin;
  const cors = origin && origin === site && origin !== new URL(req.url).origin;
  if (req.method === 'OPTIONS') {
    if (!cors) return new Response(null, { status: 403 });
    return new Response(null, { status: 204, headers: { 'access-control-allow-origin': origin, 'access-control-allow-credentials': 'true',
      'access-control-allow-methods': 'GET, POST', 'access-control-allow-headers': 'content-type, authorization', 'access-control-max-age': '600', vary: 'Origin' } });
  }
  const res = await route(req, env, deps);
  if (!cors) return res;
  const out = new Response(res.body, res);
  out.headers.set('access-control-allow-origin', origin);
  out.headers.set('access-control-allow-credentials', 'true');
  out.headers.append('vary', 'Origin');
  return out;
}

async function route(req, env, deps) {
  const url = new URL(req.url);
  const path = url.pathname.replace(/\/+$/, '');
  const site = env.SITE_URL || url.origin;
  try {
    if (path === '/api/webhook' && req.method === 'POST') return await onWebhook(req, env, deps);
    const reports = await publicReports(req, env, { ...deps, mail: (e, ...m) => sendMail(e, deps, ...m) }, path);
    if (reports) return reports;
    if (path === '/api/alerts/run' && req.method === 'POST') {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      return json(await runAlerts(env, deps));
    }
    if (path === '/api/conv-emails/run' && req.method === 'POST') {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      const dryRun = url.searchParams.get('dry_run') === '1';
      return json(await runConversionRecovery(env, deps, {
        dryRun,
        accountByEmail,
        entitlement,
        hasBillableStripeSub: async (e, d, email, a) => {
          const ids = new Set(a && a.customer ? [a.customer] : []);
          if (email && billingReady(e)) {
            try { for (const c of await customersByEmail(e, d, email)) ids.add(c.id); } catch { /* ignore */ }
          }
          for (const cid of ids) {
            try { if (await ourBillableSub(e, d, cid)) return true; } catch { /* ignore */ }
          }
          return false;
        },
        sendMail,
        withPostal,
      }));
    }
    if (path === '/api/conv-emails/unsub' && (req.method === 'GET' || req.method === 'POST')) {
      const em = url.searchParams.get('e') || '', tok = url.searchParams.get('t') || '';
      const valid = await verifyUnsubToken(env, em, tok);
      if (valid) await unsubscribeConversionEmail(env, em);
      if (req.method === 'POST') return json({ ok: valid, unsubscribed: valid }, valid ? 200 : 400);
      return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Checkout reminders</title><body style="font:16px system-ui;background:#0b1220;color:#e6edf6;padding:40px"><h1 style="font-size:22px">${valid ? 'Checkout reminders are off' : 'That unsubscribe link is not valid'}</h1><p>${valid ? 'You will not receive any further Watchdog Pro checkout reminder emails.' : 'No changes were made.'}</p><p><a style="color:#e7c675" href="${site}/">Back to Handicapper Watchdog</a></p></body>`, { status: valid ? 200 : 400, headers: { 'content-type': 'text/html; charset=utf-8' } });
    }
    if (path === '/api/alerts/off' && req.method === 'GET') {
      const id = url.searchParams.get('a') || '', sig = url.searchParams.get('s') || '';
      const a = /^[A-Za-z0-9_-]{8,40}$/.test(id) && safeEqual(sig, await unsubSig(env, id)) ? await kvGet(env, 'acct:' + id) : null;
      const dailyOnly = url.searchParams.get('k') === 'daily';   // the daily email's own link leaves the weekly one alone
      if (a) { await dailyOff(env, a.id); if (!dailyOnly) { await setAlerts(env, a, false); await setDigest(env, a, false); } }
      return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Alerts</title><body style="font:16px system-ui;background:#0b1220;color:#e6edf6;padding:40px"><h1 style="font-size:22px">${a ? (dailyOnly ? 'Your daily summary is off' : 'Email alerts are off') : 'That link is not valid'}</h1><p>${a ? (dailyOnly ? 'You will not get more daily summary emails. Turn the summary back on any time from your dashboard.' : 'You will not get more alert emails from Handicapper Watchdog. Turn them back on any time from your account page.') : 'Turn alerts off from your account page instead.'}</p><p><a style="color:#e7c675" href="${env.SITE_URL || 'https://handicapperwatchdog.com'}/account.html">Your account</a></p></body>`, { status: a ? 200 : 400, headers: { 'content-type': 'text/html; charset=utf-8' } });
    }

    if (path === '/api/exit-report' && req.method === 'GET') {
      if (!env.EXIT_REPORT_TOKEN || !safeEqual(req.headers.get('x-exit-token') || '', env.EXIT_REPORT_TOKEN)) return err(401, 'no');
      return json(await feedbackReport(env, Math.max(1, Math.min(365, Number(url.searchParams.get('days')) || 30)), true));
    }
    if (path === '/api/ev/summary' && req.method === 'GET') {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      const n = Math.min(120, Math.max(1, parseInt(url.searchParams.get('days') || '30', 10) || 30)), out = {};
      if (url.searchParams.get('journey') === '1') {
        const days = {}, slots = {}, sources = {};
        let cursor;
        const since = ptDate(Date.now() - (Math.min(n, 35) - 1) * 86400000);
        do {
          const page = await env.KV.list({prefix: 'journey:', cursor});
          for (const {name, metadata: m} of page.keys) {
            const date = name.split(':')[1];
            if (!m || date < since || !JOURNEY.has(m.event)) continue;
            for (const [map, key] of [[days, date], [slots, 'slot:' + m.slot], [sources, 'src:' + m.source]]) {
              const bucket = map[key] ||= {};
              bucket[m.event] = (bucket[m.event] || 0) + 1;
            }
          }
          cursor = page.list_complete ? null : page.cursor;
        } while (cursor);
        return json({days, slots, sources});
      }
      for (let i = 0; i < n; i++) { const d = ptDate(Date.now() - i * 86400000); const v = await kvGet(env, 'ev:' + d); if (v) out[d] = v; }
      const cls = {};
      if (url.searchParams.get('classes') === '1') for (let i = 0; i < n; i++) { const d = ptDate(Date.now() - i * 86400000); const v = await kvGet(env, 'evc:' + d); if (v) cls[d] = v; }
      const used = {};
      if (url.searchParams.get('use') === '1' || url.searchParams.get('members') === '1') for (let i = 0; i < n; i++) { const d = ptDate(Date.now() - i * 86400000); const v = await kvGet(env, 'use:' + d); if (v) used[d] = v; }
      const extra = url.searchParams.get('use') === '1' ? { pro_use: useSummary(used) } : {};
      if (url.searchParams.get('members') === '1') {
        const accts = [];
        let cursor;
        do {
          const page = await env.KV.list({ prefix: 'acct:', cursor });
          for (const { name } of page.keys) { const a = await kvGet(env, name); if (a) accts.push(a); }
          cursor = page.list_complete ? null : page.cursor;
        } while (cursor);
        extra.members = memberUse(accts, used);
      }
      if (url.searchParams.get('feedback') === '1') extra.cancel_feedback = (await feedbackReport(env, n, false)).counts;
      return json(url.searchParams.get('classes') === '1' ? { days: out, classes: cls, ...extra } : { days: out, ...extra });
    }

    // Token routes for the mail scripts. They sit before the origin check because a script sends no Origin header:
    // behind it, /api/digest/sent answered 403 and the weekly run stopped after its first email (7 Dec 2026).
    if ((path === '/api/digest/list' && req.method === 'GET') || (path === '/api/digest/sent' && req.method === 'POST')) {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      if (req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        if (!/^\d{4}-W\d{2}$/.test(String(b.week || '')) || !/^[A-Za-z0-9_-]{8,40}$/.test(String(b.id || ''))) return err(400, 'bad');
        await env.KV.put('dg:' + b.week + ':' + b.id, '1', { expirationTtl: 21 * DAY });
        return json({ ok: true });
      }
      const week = url.searchParams.get('week') || '';
      if (!/^\d{4}-W\d{2}$/.test(week)) return err(400, 'week like 2026-W47');
      const out = [];
      for (const id of (await kvGet(env, 'digestset')) || []) {
        const a = await kvGet(env, 'acct:' + id);
        if (!a || !a.digest || !a.confirmed || await env.KV.get('dg:' + week + ':' + id)) continue;
        out.push({ id, email: a.email, follows: a.follows || [], reviews: !!a.digest_reviews,
          unsub: `${env.API_URL || 'https://api.handicapperwatchdog.com'}/api/alerts/off?a=${id}&s=${await unsubSig(env, id)}` });
      }
      return json({ week, accounts: out });
    }
    if ((path === '/api/daily/list' && req.method === 'GET') || (path === '/api/daily/send' && req.method === 'POST')) {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      const dayOk = (d) => /^\d{4}-\d{2}-\d{2}$/.test(String(d || ''));
      if (req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        const text = typeof b.text === 'string' ? b.text.trim() : '';
        if (b.day !== pacificDay() || !/^[A-Za-z0-9_-]{8,40}$/.test(String(b.id || '')) || !text || text.length > 60000) return err(400, 'bad');
        const html = typeof b.html === 'string' && b.html.length <= 200000 ? b.html : '';
        const a = await kvGet(env, 'acct:' + b.id), p = await loadPrefs(env, b.id), key = 'dy:' + b.day + ':' + b.id;
        if (!dailyOn(env, a, p)) return json({ ok: true, sent: false });   // switched off since the list was read
        if (await env.KV.get(key)) return json({ ok: true, sent: false });
        // Claim first. A clear refusal by the mail provider gives the claim back so the next run retries. If the
        // answer never arrived the claim stays: one missed email is better than the same email twice.
        await env.KV.put(key, '1', { expirationTtl: 4 * DAY });
        const unsub = `${env.API_URL || 'https://api.handicapperwatchdog.com'}/api/alerts/off?a=${b.id}&s=${await unsubSig(env, b.id)}&k=daily`;
        let ok = false;
        try { ok = await sendMail(env, deps, a.email, 'Your Watchdog Pro daily summary', withPostal(env, text), null, { 'List-Unsubscribe': `<${unsub}>` }, withPostal(env, html, true)); }
        catch { return err(502, 'no answer from the mail provider'); }
        if (!ok) { await env.KV.delete(key); return err(502, 'not sent'); }
        return json({ ok: true, sent: true });
      }
      const day = url.searchParams.get('day');
      if (!dayOk(day)) return err(400, 'day like 2026-12-07');
      const out = [];
      for (const id of await dailyIds(env)) {
        const a = await kvGet(env, 'acct:' + id), p = await loadPrefs(env, id);
        if (!dailyOn(env, a, p) || await env.KV.get('dy:' + day + ':' + id)) continue;
        out.push({ id, follows: a.follows || [], sports: p.sports, min_agree: p.min_agree, rules: p.rules,
          unsub: `${env.API_URL || 'https://api.handicapperwatchdog.com'}/api/alerts/off?a=${id}&s=${await unsubSig(env, id)}&k=daily` });
      }
      return json({ day, accounts: out });
    }

    if (path === '/api/reconcile' && req.method === 'POST') {
      const t = req.headers.get('x-alerts-token') || '';
      if (!env.ALERTS_TOKEN || !safeEqual(t, env.ALERTS_TOKEN)) return err(401, 'no');
      if (!billingReady(env) || liveBlocked(env)) return err(503, 'billing off');
      const out = await reconcile(env, deps);
      return json(out, out.errors ? 500 : 200);
    }

    if (path.startsWith('/api/admin/partners')) {
      const pr = await handlePartnerRoutes(req, env, deps, url, sendMail);
      if (pr) return pr;
    }

    // every other POST must come from our own pages
    if (req.method === 'POST') {
      const origin = req.headers.get('origin');
      if (origin !== new URL(site).origin) return err(403, 'cross origin request refused');
    }
    const session = await readSession(env, req);
    const acct = session && session.acct;

    if (path === '/api/health') return json({ ok: true, billing: billingReady(env) ? (liveBlocked(env) ? 'live key present, not approved' : /_live_/.test(env.STRIPE_SECRET_KEY) ? 'live' : 'test') : 'not configured' });

    if (path === '/api/dev/mails' && req.method === 'GET') {
      if (env.DEV_MAIL_ECHO !== '1') return err(404, 'Not found.');
      return json({ mails: (await kvGet(env, 'dev:mails')) || [] });
    }

    if (path === '/api/ev' && req.method === 'POST') {
      let body = null;
      try { body = JSON.parse((await req.text()).slice(0, 2000)); } catch { body = null; }
      return json({ ok: await countEvent(env, body, req.headers.get('user-agent'), req.headers.get('cf-connecting-ip')) });
    }

    if (path === '/api/me' && req.method === 'GET') {
      const e = entitlement(acct);
      if (e.pro) await countUse(env, acct.id, 'visit');
      // 30 days from the last visit: renew at most once a day.
      const renew = acct && session.exp < now() + (SESSION_DAYS - 1) * DAY ? { 'set-cookie': await makeCookie(env, acct) } : undefined;
      // Scope the private evidence lease to the real grace boundary and session.
      // This does not grant access or change the existing billing policy.
      const life = e.pro && e.reason === 'lifetime';
      const until = !e.pro ? 0 : life ? session.exp : acct.status === 'past_due'
        ? Number(acct.past_due_since || acct.payment_failed_at) + GRACE_DAYS * DAY
        : Number(acct.period_end);
      const grade_until = session && Number.isSafeInteger(until) && until > now()
        ? Math.min(until, session.exp) : null;
      return json({ grade_until, can_cancel: !!(acct?.customer && acct.subscription && BILLABLE.has(acct.status) && billingReady(env) && !liveBlocked(env)),
        feedback_recorded: !!acct?.feedback_recorded, signed_in: !!acct, email: acct && acct.email, pro: e.pro, reason: e.reason, plan: life ? 'lifetime' : (acct && acct.plan || null), lifetime: !!life, lifetime_offer: lifetimeReady(env) && billingReady(env) && !liveBlocked(env),
        status: acct && acct.status || null, period_end: acct && acct.period_end || null, cancel_at_period_end: !!(acct && acct.cancel_at_period_end), alerts: !!(acct && acct.alerts), digest: !!(acct && acct.digest), digest_reviews: !!(acct && acct.digest_reviews), follows: acct && acct.follows ? acct.follows.length : 0,
        payment_failed: !!(acct && acct.payment_failed), billing: billingReady(env) && !liveBlocked(env) }, 200, renew);
    }

    if (path === '/api/checkout' && req.method === 'POST') {
      if (!billingReady(env)) return err(503, 'Checkout is not open yet.');
      if (liveBlocked(env)) return err(503, 'Live billing has not been approved.');
      const body = await req.json().catch(() => ({}));
      const plan = body.plan;
      const lifetime = plan === 'lifetime';
      const price = lifetime ? (env.STRIPE_PRICE_LIFETIME || null) : plan === 'annual' ? env.STRIPE_PRICE_ANNUAL : plan === 'monthly' ? env.STRIPE_PRICE_MONTHLY : null;
      if (!price) return err(400, 'Unknown plan.');
      if (acct && entitlement(acct).pro) return err(409, 'You already have Watchdog Pro. Manage it from your account.');
      const email = acct && acct.email ? acct.email : (validEmail(body.email) ? body.email.trim().toLowerCase() : '');
      let customerId = acct && acct.customer || null;
      const customerIds = new Set(customerId ? [customerId] : []);
      if (email) for (const c of await customersByEmail(env, deps, email)) customerIds.add(c.id);
      for (const id of customerIds) {
        if (await ourBillableSub(env, deps, id)) return err(409, 'This email already has Watchdog Pro. Sign in and manage billing instead of starting another subscription.');
      }
      if (!customerId && customerIds.size) customerId = [...customerIds][0];
      if (email) {
        const prev = await kvGet(env, 'openchk:' + email);
        if (prev && prev.id) {
          let open = null;
          try { open = await stripe(env, deps, 'GET', 'checkout/sessions/' + prev.id); } catch { open = null; }
          if (open && open.status === 'open' && prev.plan === plan) return json({ url: open.url || prev.url });
          if (open && open.status === 'open') {
            try { await stripe(env, deps, 'POST', 'checkout/sessions/' + prev.id + '/expire'); } catch { /* session already closed */ }
          }
        }
      }
      const at = attribution(body.attr);
      const recordServerCheckout = async () => {
        try {
          await countEvent(env, { e: 'checkout_created', s: at.src, l: at.landing, slot: at.slot }, req.headers.get('user-agent'), req.headers.get('cf-connecting-ip'));
        } catch {}
      };
      if (lifetime) {
        const lifePayload = {
          'metadata[src]': at.src, 'metadata[landing]': at.landing, 'metadata[slot]': at.slot, 'metadata[app]': 'hwd', 'metadata[plan]': 'lifetime',
          'payment_intent_data[metadata][app]': 'hwd', 'payment_intent_data[metadata][plan]': 'lifetime',
          mode: 'payment', 'line_items[0][price]': price, 'line_items[0][quantity]': 1,
          success_url: site + '/account.html?session_id={CHECKOUT_SESSION_ID}', cancel_url: site + '/pricing.html?canceled=1',
          'branding_settings[display_name]': 'Handicapper Watchdog', 'branding_settings[background_color]': '#0b1220', 'branding_settings[button_color]': '#e7c675',
          customer: customerId || undefined, customer_email: !customerId && email ? email : undefined, customer_creation: customerId ? undefined : 'always',
          client_reference_id: acct ? 'hwd_' + acct.id : undefined };
        if (at.utm_medium) lifePayload['metadata[utm_medium]'] = at.utm_medium;
        if (at.utm_campaign) lifePayload['metadata[utm_campaign]'] = at.utm_campaign;
        const s = await stripe(env, deps, 'POST', 'checkout/sessions', lifePayload);
        await recordServerCheckout();
        if (email) {
          await kvPut(env, 'openchk:' + email, { id: s.id, url: s.url, plan }, 30 * 60);
          await recordCheckoutIntent(env, { email, plan, sessionId: s.id, src: at.src });
        }
        return json({ url: s.url });
      }
      const partnerAttr = await resolveCheckoutAttribution(req, env, deps, { plan, typedCode: body.creator_code || body.partner_code });
      const subPayload = {
        'metadata[src]': at.src, 'metadata[landing]': at.landing, 'metadata[slot]': at.slot, 'metadata[plan]': plan,
        'subscription_data[metadata][src]': at.src, 'subscription_data[metadata][landing]': at.landing, 'subscription_data[metadata][slot]': at.slot, 'subscription_data[metadata][plan]': plan,
        mode: 'subscription', 'line_items[0][price]': price, 'line_items[0][quantity]': 1,
        success_url: site + '/account.html?session_id={CHECKOUT_SESSION_ID}', cancel_url: site + '/pricing.html?canceled=1',
        // Strict full-price rule: zero discount / promotion code box on Watchdog Pro checkout.
        'metadata[app]': 'hwd',
        // Shared Stripe account: show the Watchdog name and colors on Checkout, not the account's business name.
        'branding_settings[display_name]': 'Handicapper Watchdog', 'branding_settings[background_color]': '#0b1220', 'branding_settings[button_color]': '#e7c675', 'subscription_data[metadata][app]': 'hwd',
        customer: customerId || undefined, customer_email: !customerId && email ? email : undefined,
        client_reference_id: acct ? 'hwd_' + acct.id : undefined };
      if (at.utm_medium) { subPayload['metadata[utm_medium]'] = at.utm_medium; subPayload['subscription_data[metadata][utm_medium]'] = at.utm_medium; }
      if (at.utm_campaign) { subPayload['metadata[utm_campaign]'] = at.utm_campaign; subPayload['subscription_data[metadata][utm_campaign]'] = at.utm_campaign; }
      if (partnerAttr) {
        subPayload['metadata[partner_id]'] = partnerAttr.partner_id;
        subPayload['metadata[partner_code]'] = partnerAttr.code;
        subPayload['metadata[partner_source]'] = partnerAttr.source;
        if (partnerAttr.click_id) subPayload['metadata[partner_click_id]'] = partnerAttr.click_id;
        subPayload['subscription_data[metadata][partner_id]'] = partnerAttr.partner_id;
        subPayload['subscription_data[metadata][partner_code]'] = partnerAttr.code;
        subPayload['subscription_data[metadata][partner_source]'] = partnerAttr.source;
        if (partnerAttr.click_id) subPayload['subscription_data[metadata][partner_click_id]'] = partnerAttr.click_id;
      }
      // Partner attribution runs via signed 60-day ?ref=CODE cookie (or explicit body.creator_code) without adding a distracting code box to Stripe Checkout.
      const s = await stripe(env, deps, 'POST', 'checkout/sessions', subPayload);
      await recordServerCheckout();
      if (email) {
        await kvPut(env, 'openchk:' + email, { id: s.id, url: s.url, plan }, 30 * 60);
        await recordCheckoutIntent(env, { email, plan, sessionId: s.id, src: at.src });
      }
      return json({ url: s.url });
    }

    if (path === '/api/checkout/complete' && req.method === 'GET') {
      const sid = url.searchParams.get('session_id') || '';
      if (!/^cs_(test|live)_[A-Za-z0-9]+$/.test(sid)) return err(400, 'Bad session.');
      const s = await stripe(env, deps, 'GET', 'checkout/sessions/' + sid, { 'expand[0]': 'subscription' });
      if (s.mode === 'payment') {
        const lt = await lifetimeSession(env, deps, sid);
        if (!lt) return err(400, 'That checkout is not complete.');
        if (await env.KV.get('cs:' + sid)) return err(409, 'This checkout was already used to sign in. Use the email sign in link instead.');
        let a = lt.s.customer && await env.KV.get('cust:' + lt.s.customer).then((id) => id && kvGet(env, 'acct:' + id));
        if (!a) a = await accountByEmail(env, (lt.s.customer_details && lt.s.customer_details.email) || lt.s.customer_email, true);
        a = await grantLifetime(env, deps, a, lt.s, lt.pi);
        if (a.email) { await env.KV.delete('openchk:' + a.email); await clearCheckoutIntent(env, a.email); }
        await env.KV.put('cs:' + sid, a.id, { expirationTtl: 90 * DAY });
        return json({ ok: true, pro: entitlement(a).pro, email: a.email, plan: 'lifetime', duplicate: false }, 200, { 'set-cookie': await makeCookie(env, a) });
      }
      if (s.mode !== 'subscription' || (s.metadata && s.metadata.app) !== 'hwd' || s.status !== 'complete') return err(400, 'That checkout is not complete.');
      if (s.payment_status && s.payment_status !== 'paid' && s.payment_status !== 'no_payment_required') return err(400, 'Payment is not confirmed.');
      // one browser signs in from a given checkout, once: the session id is in the URL and could be shared
      if (await env.KV.get('cs:' + sid)) return err(409, 'This checkout was already used to sign in. Use the email sign in link instead.');
      let a = s.customer && await env.KV.get('cust:' + s.customer).then((id) => id && kvGet(env, 'acct:' + id));
      if (!a) a = await accountByEmail(env, (s.customer_details && s.customer_details.email) || s.customer_email, true);
      a.customer = s.customer;
      let duplicate = false;
      if (s.subscription && typeof s.subscription === 'object') {
        const adopted = await adoptSubscription(env, deps, a, s.subscription);
        a = adopted.account; duplicate = adopted.duplicate;
      } else await saveAccount(env, a);
      if (a.email) { await env.KV.delete('openchk:' + a.email); await clearCheckoutIntent(env, a.email); }
      await env.KV.put('cs:' + sid, a.id, { expirationTtl: 90 * DAY });
      return json({ ok: true, pro: entitlement(a).pro, email: a.email, plan: a.plan || null, duplicate }, 200, { 'set-cookie': await makeCookie(env, a) });
    }

    if (path === '/api/cancel' && req.method === 'POST') {
      if (!acct) return err(401, 'Sign in first.');
      if (!billingReady(env) || liveBlocked(env)) return err(503, 'Billing unavailable.');
      if (!acct.customer || !acct.subscription) return err(409, 'No subscription.');
      const sub = await currentSub(env, deps, acct.subscription);
      if (!sub || !isOurPrice(env, sub) || sub.customer !== acct.customer || !BILLABLE.has(sub.status)) return err(409, 'Check Manage billing.');
      const scheduled = sub.cancel_at_period_end || sub.cancel_at;
      const updated = scheduled ? sub : await stripe(env, deps, 'POST', 'subscriptions/' + sub.id, { cancel_at_period_end: 'true' });
      if (!updated.cancel_at_period_end && !updated.cancel_at) return err(502, 'Check Manage billing.');
      if (!scheduled) {
        background(deps, req.json().catch(() => null).then(answer => recordExit(env, updated, answer)));
      }
      // The regular Stripe webhook remains the authority for persisted account state.
      return json({ ok: true, period_end: updated.cancel_at || updated.items?.data?.[0]?.current_period_end || updated.current_period_end });
    }

    if (path === '/api/portal' && req.method === 'POST') {
      if (!acct) return err(401, 'Sign in first.');
      if (!acct.customer) return err(400, 'No billing account yet.');
      if (liveBlocked(env)) return err(503, 'Live billing has not been approved.');
      const p = await stripe(env, deps, 'POST', 'billing_portal/sessions', { customer: acct.customer, return_url: site + '/account.html', configuration: env.STRIPE_PORTAL_CONFIG || undefined });
      return json({ url: p.url });
    }

    if (path === '/api/alerts' && req.method === 'POST') {
      if (!acct) return err(401, 'Sign in first.');
      const b = await req.json().catch(() => ({}));
      if (b.on && !entitlement(acct).pro) return err(402, 'Pick alerts are part of Watchdog Pro.');
      await setAlerts(env, acct, !!b.on);
      return json({ alerts: acct.alerts });
    }

    // Followed handicappers (anonymous Watchdog IDs), stored on the account. Free members follow up to FREE_FOLLOWS, Pro up to 100.
    if (path === '/api/follows') {
      if (!acct) return err(401, 'Sign in to follow handicappers.');
      if (req.method === 'GET') return json({ ids: acct.follows || [] });
      if (req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        const id = String(b.id || '').toLowerCase();
        if (!/^[0-9a-f]{6,16}$/.test(id)) return err(400, 'Unknown Watchdog ID.');
        const set = new Set(acct.follows || []);
        const cap = entitlement(acct).pro ? 100 : FREE_FOLLOWS;
        if (b.on === false) set.delete(id); else { if (!set.has(id) && set.size >= cap) return err(400, 'You can follow up to ' + cap + ' handicappers.'); set.add(id); }
        acct.follows = [...set];
        await saveAccount(env, acct);
        return json({ ids: acct.follows });
      }
    }

    // Free email alerts: sign up with an email, confirm by link, then the weekly results email starts.
    if (path === '/api/signup' && req.method === 'POST') {
      const b = await req.json().catch(() => ({}));
      if (b.website) return json({ ok: true }); // honeypot
      const email = String(b.email || '').trim().toLowerCase();
      if (!validEmail(email)) return err(400, 'Enter a valid email.');
      const follow = String(b.follow || '').toLowerCase();
      if (follow && !/^[0-9a-f]{6,16}$/.test(follow)) return err(400, 'Unknown Watchdog ID.');
      const ip = req.headers.get('cf-connecting-ip') || 'x';
      for (const [k, max] of [['rl:signup:ip:' + ip, 10], ['rl:signup:em:' + email, 3]]) {
        const n = +(await env.KV.get(k) || 0);
        if (n >= max) return err(429, 'Too many tries. Try again in an hour.');
        await env.KV.put(k, String(n + 1), { expirationTtl: 3600 });
      }
      const a = await accountByEmail(env, email, true);
      const tok = randomId(24);
      await kvPut(env, 'confirm:' + tok, { a: a.id, follow: follow || null, reviews: !!b.reviews }, 2 * DAY);
      const link = site + '/account.html?confirm=' + tok;
      const what = (follow ? 'the graded results of the account you chose to follow, ' : '') + 'the best and worst graded records of the week' + (b.reviews || !follow ? ', and new review pages on pick sellers' : '');
      await sendMail(env, deps, email, 'Confirm your Handicapper Watchdog alerts',
        `Tap to confirm your free weekly email from Handicapper Watchdog:

${link}

It covers ${what}. Graded results only, never picks before a game. You can follow more accounts or stop the email at any time.

If you did not ask for this, ignore this email and nothing will be sent.`);
      return json({ ok: true, message: 'Check your inbox for a confirmation link.', ...(env.DEV_MAIL_ECHO === '1' ? { dev_link: link } : {}) });
    }
    if (path === '/api/signup/confirm' && req.method === 'POST') {
      const { token } = await req.json().catch(() => ({}));
      if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{20,64}$/.test(token)) return err(400, 'Bad link.');
      const rec = await kvGet(env, 'confirm:' + token);
      if (!rec) return err(400, 'That link has expired or was already used.');
      await env.KV.delete('confirm:' + token);
      const a = await kvGet(env, 'acct:' + rec.a);
      if (!a) return err(400, 'Account not found.');
      if (rec.follow) {
        const set = new Set(a.follows || []);
        if (set.size < (entitlement(a).pro ? 100 : FREE_FOLLOWS)) set.add(rec.follow);
        a.follows = [...set];
      }
      if (rec.reviews || !rec.follow) a.digest_reviews = true;
      a.confirmed = a.confirmed || now();
      await setDigest(env, a, true);
      return json({ ok: true, email: a.email, follows: (a.follows || []).length, reviews: !!a.digest_reviews }, 200, { 'set-cookie': await makeCookie(env, a) });
    }
    if (path === '/api/digest' && req.method === 'POST') {
      if (!acct) return err(401, 'Sign in first.');
      const b = await req.json().catch(() => ({}));
      if ('reviews' in b) acct.digest_reviews = !!b.reviews;
      if (b.on && !acct.confirmed) acct.confirmed = now(); // signed in by an emailed link, so the address is proven
      await setDigest(env, acct, !!b.on);
      return json({ digest: acct.digest, digest_reviews: !!acct.digest_reviews });
    }
    // Support: the site has no inbox, so the form mails the owner with the customer as reply-to and keeps a copy in KV.
    if (path === '/api/contact' && req.method === 'POST') {
      const b = await req.json().catch(() => ({}));
      if (b.website) return json({ ok: true }); // honeypot
      const email = String(b.email || '').trim().toLowerCase(), topic = String(b.topic || 'Question').slice(0, 60);
      const message = String(b.message || '').trim();
      if (!validEmail(email)) return err(400, 'Enter a valid email so we can reply.');
      if (message.length < 10) return err(400, 'Add a few more words so we can help.');
      if (message.length > 4000) return err(400, 'Keep the message under 4,000 characters.');
      const ip = req.headers.get('cf-connecting-ip') || 'x';
      for (const k of ['rl:contact:ip:' + ip, 'rl:contact:em:' + email]) {
        const n = +(await env.KV.get(k) || 0);
        if (n >= 5) return err(429, 'Too many messages. Try again in an hour.');
        await env.KV.put(k, String(n + 1), { expirationTtl: 3600 });
      }
      const ent = acct ? entitlement(acct) : null;
      const id = Date.now().toString(36) + randomId(4);
      await kvPut(env, 'contact:' + id, { email, topic, message, pro: !!(ent && ent.pro), at: now() }, 180 * DAY);
      const owner = env.SUPPORT_EMAIL || env.PURCHASE_NOTIFY_EMAIL;
      const sent = owner && await sendMail(env, deps, owner, 'Watchdog support: ' + topic,
        `From: ${email}${acct ? (ent && ent.pro ? ' (Watchdog Pro member)' : ' (signed in, not Pro)') : ''}
Topic: ${topic}
Ref: ${id}

${message}

Reply to this email to answer the customer.`, email);
      await sendMail(env, deps, email, 'We received your message',
        `Thanks for writing to Handicapper Watchdog. Your message (ref ${id}) reached us and we reply by email, usually within one business day.

Billing: manage or cancel Watchdog Pro any time at ${site}/account.html

If you did not write to us, ignore this email.`);  // never echo the visitor's text to an unverified address: it would turn the form into a spam relay
      return sent ? json({ ok: true, ref: id }) : err(503, 'The message could not be sent right now. Please try again shortly.');
    }

    if (path === '/api/login' && req.method === 'POST') {
      const { email } = await req.json().catch(() => ({}));
      if (!validEmail(email)) return err(400, 'Enter a valid email.');
      const e = email.trim().toLowerCase();
      const rl = 'rl:login:' + e, n = +(await env.KV.get(rl) || 0);
      if (n >= 5) return err(429, 'Too many sign in links. Try again in an hour.');
      await env.KV.put(rl, String(n + 1), { expirationTtl: 3600 });
      // Links only go to addresses that already have an account; the reply is the same either way.
      let a = await accountByEmail(env, e, false);
      // A paying customer whose account is missing or behind is rebuilt from Stripe, so they can always get back in.
      if ((!a || !entitlement(a).pro) && billingReady(env) && !liveBlocked(env)) {
        const ipk = 'rl:login:ip:' + (req.headers.get('cf-connecting-ip') || 'x'), hits = +(await env.KV.get(ipk) || 0);
        if (hits < 20) {
          await env.KV.put(ipk, String(hits + 1), { expirationTtl: 3600 });
          for (const c of await customersByEmail(env, deps, e)) {
            const s = await ourBillableSub(env, deps, c.id);
            if (!s) continue;
            a = a || await accountByEmail(env, e, true);
            a = (await adoptSubscription(env, deps, a, s)).account;
            break;
          }
        }
      }
      let dev;
      if (a) {
        const tok = randomId(24);
        await kvPut(env, 'login:' + tok, { a: a.id, v: a.sv || 0 }, LOGIN_TTL);
        const link = site + '/account.html?login=' + tok;
        await sendLogin(env, deps, e, link);
        if (env.DEV_MAIL_ECHO === '1') dev = link; // local testing only; never set this in production
      }
      return json({ ok: true, message: 'If that email has a Handicapper Watchdog account, a sign in link is on its way.', ...(dev ? { dev_link: dev } : {}) });
    }

    if (path === '/api/login/verify' && req.method === 'POST') {
      const { token } = await req.json().catch(() => ({}));
      if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{20,64}$/.test(token)) return err(400, 'Bad link.');
      const rec = await kvGet(env, 'login:' + token);
      if (!rec) return err(400, 'That link has expired or was already used.');
      await env.KV.delete('login:' + token);
      const a = await kvGet(env, 'acct:' + rec.a);
      if (!a) return err(400, 'Account not found.');
      if ((rec.v || 0) !== (a.sv || 0)) return err(400, 'That link has expired or was already used.');
      if (entitlement(a).pro) await countUse(env, a.id, 'login');
      return json({ ok: true, pro: entitlement(a).pro, email: a.email }, 200, { 'set-cookie': await makeCookie(env, a) });
    }

    // Change the sign in email: the new address must open a link, the old one is told, other devices are signed out.
    if (path === '/api/email' && req.method === 'POST') {
      if (!acct) return err(401, 'Sign in first.');
      const b = await req.json().catch(() => ({}));
      const email = String(b.email || '').trim().toLowerCase();
      if (!validEmail(email)) return err(400, 'Enter a valid email.');
      if (email === acct.email) return err(400, 'That is already your email.');
      const rl = 'rl:email:' + acct.id, n = +(await env.KV.get(rl) || 0);
      if (n >= 3) return err(429, 'Too many tries. Try again in an hour.');
      await env.KV.put(rl, String(n + 1), { expirationTtl: 3600 });
      const tok = randomId(24);
      await kvPut(env, 'echange:' + tok, { a: acct.id, email, v: acct.sv || 0 }, 3600);
      const link = site + '/account.html?newemail=' + tok;
      await sendMail(env, deps, email, 'Confirm your new Handicapper Watchdog email',
        `Tap to use this address to sign in to Handicapper Watchdog:\n\n${link}\n\nThe link works once and expires in 1 hour. If you did not ask for it, ignore this email.`);
      await sendMail(env, deps, acct.email, 'Email change requested on your Handicapper Watchdog account',
        `A signed in device asked to move your account to a different email address. Nothing changes unless the new address confirms it.\n\nIf this was not you, write to us now: ${site}/contact.html`);
      return json({ ok: true, message: 'Check the new address for a confirmation link.', ...(env.DEV_MAIL_ECHO === '1' ? { dev_link: link } : {}) });
    }
    if (path === '/api/email/confirm' && req.method === 'POST') {
      const { token } = await req.json().catch(() => ({}));
      if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{20,64}$/.test(token)) return err(400, 'Bad link.');
      const rec = await kvGet(env, 'echange:' + token);
      const a = rec && await kvGet(env, 'acct:' + rec.a);
      if (!a || (rec.v || 0) !== (a.sv || 0)) return err(400, 'That link has expired or was already used.');
      const other = await accountByEmail(env, rec.email, false);
      if (other && other.id !== a.id && (other.customer || other.subscription)) return err(409, 'That email already has its own subscription record. Contact us to merge them.');
      if (a.customer && billingReady(env) && !liveBlocked(env)) await stripe(env, deps, 'POST', 'customers/' + a.customer, { email: rec.email });
      await env.KV.delete('echange:' + token);
      if (other && other.id !== a.id) { // a free email signup at the new address: keep its follows
        a.follows = [...new Set([...(a.follows || []), ...(other.follows || [])])].slice(0, 100);
        await setDigest(env, other, false);
      }
      const old = a.email;
      await env.KV.delete('email:' + old);
      await env.KV.put('email:' + rec.email, a.id);
      a.email = rec.email;
      a.sv = (a.sv || 0) + 1;
      await saveAccount(env, a);
      await sendMail(env, deps, old, 'Your Handicapper Watchdog email was changed',
        `Your account now signs in with a different email address, and other devices were signed out.\n\nIf this was not you, write to us now: ${site}/contact.html`);
      return json({ ok: true, email: a.email }, 200, { 'set-cookie': await makeCookie(env, a) });
    }

    if (path === '/api/logout' && req.method === 'POST') return json({ ok: true }, 200, { 'set-cookie': 'hwd_s=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0' });

    if (path === '/api/pro/key' && req.method === 'GET') {
      if (!acct) return err(401, 'Sign in to Watchdog Pro.');
      if (!entitlement(acct).pro) return err(402, 'Watchdog Pro is required.');
      const id = url.searchParams.get('id') || '';
      const m = id.match(/^([0-9a-f]{10}|pending|consensus|board)(?:-([0-9]{8}))?$/);
      if (!m) return err(400, 'Bad id.');
      // Every sealed file gets a new key each UTC day, so a key saved while subscribed stops working after cancelling.
      // TRANSITION: the fixed id 'consensus' still opens files built before the daily key. Remove it once the site serves dated files.
      // Never a future day. Up to a week back, so a stalled site build cannot lock out a paying member.
      const [, base, day] = m;
      const back = base === 'consensus' ? 1 : 7;
      if (day && !Array.from({ length: back + 1 }, (_, i) => new Date((now() - i * 86400) * 1000).toISOString().slice(0, 10).replace(/-/g, '')).includes(day)) return err(400, 'Bad id.');
      // Counted in memory per Worker instance, not in KV: KV's free tier allows 1,000 writes a day and every
      // profile a subscriber opens asks for a key. A best effort cap per instance is enough to stop bulk copying.
      const rk = acct.id + ':' + Math.floor(now() / 3600), n = (KEY_COUNTS.get(rk) || 0) + 1;
      if (KEY_COUNTS.size > 5000) KEY_COUNTS.clear();
      KEY_COUNTS.set(rk, n);
      if (n > KEY_RATE) return err(429, 'Too many requests. Try again later.');
      const label = (base === 'pending' || base === 'consensus' || base === 'board' ? base : 'capper:' + base) + (day ? '-' + day : '');
      const key = await hmac(env.HWD_PRO_KEY, label);
      await countUse(env, acct.id, useKind(base));
      return json({ key: b64(key) });
    }

    if (path === '/api/pro/board' && req.method === 'GET') {
      if (!acct) return err(401, 'Sign in to Watchdog Pro.');
      if (!entitlement(acct).pro) return err(402, 'Watchdog Pro is required.');
      const rk = 'board:' + acct.id + ':' + Math.floor(now() / 3600), n = (KEY_COUNTS.get(rk) || 0) + 1;
      if (KEY_COUNTS.size > 5000) KEY_COUNTS.clear();
      KEY_COUNTS.set(rk, n);
      if (n > KEY_RATE) return err(429, 'Too many requests. Try again later.');
      let board;
      try { board = await memberBoard(env, deps); } catch { return err(503, 'The betting board could not be loaded. Try again in a minute.'); }
      await countUse(env, acct.id, 'pending');
      return json(board, 200, { 'cache-control': 'private, no-store' });
    }

    // Counts for the public board page. Built from the member board, but no side, market, price, stake or handicapper is in it.
    if (path === '/api/public/board-preview' && req.method === 'GET') {
      let board;
      try { board = await memberBoard(env, deps); } catch { return err(503, 'Live counts are updating.'); }
      return json({ ...previewCounts(board.picks, board.baked_at), checked_at: board.checked_at }, 200, { 'cache-control': 'public, max-age=60' });
    }

    if (path === '/api/prefs' && (req.method === 'GET' || req.method === 'POST')) {
      if (!acct) return err(401, 'Sign in to Watchdog Pro.');
      if (!entitlement(acct).pro) return err(402, 'Watchdog Pro is required.');
      const cur = await loadPrefs(env, acct.id);
      const shown = (p) => ({ ...p, daily: dailyOn(env, acct, p) });   // what the member really gets, default included
      if (req.method === 'GET') return json(shown(cur));
      const text = await req.text();
      if (text.length > 20000) return err(413, 'Too much to save.');
      let b; try { b = obj(JSON.parse(text)); } catch { return err(400, 'Bad request.'); }
      const next = { ...cur };
      for (const k of ['daily', 'sports', 'min_agree', 'rules', 'views', 'screens']) if (k in b) next[k] = b[k];
      if ('daily' in b) next.daily_by = 'member';
      if (b.visit && now() - cur.seen > AWAY) { next.prev = cur.seen; next.seen = now(); }
      const clean = cleanPrefs(next);
      if (JSON.stringify(clean) !== JSON.stringify(cur)) await kvPut(env, 'prefs:' + acct.id, clean);
      if (clean.daily !== cur.daily) await setDaily(env, acct.id, clean.daily);
      return json(shown(clean));
    }

    if (path.startsWith('/api/partners') || path.startsWith('/api/admin/partners')) {
      const pr = await handlePartnerRoutes(req, env, deps, url, sendMail);
      if (pr) return pr;
    }

    return err(404, 'Not found.');
  } catch (e) {
    return err(502, 'Something went wrong. Please try again.');
  }
}
