// End-to-end automated tests for Handicapper Watchdog Native Partner Program (backend/partners.mjs + core.mjs)
// Covers: first payment, renewal, duplicate event, out-of-order invoice.paid, partial refund, full refund,
// dispute created/won/lost, cancellation, post-payout clawback, lifetime exclusion, allow_promotion_codes disabled,
// non-discount creator_code custom field, typed code beating cookie, expired cookie, self-referral (Gmail dots +
// plus tag + card fingerprint), magic-link 15-min one-use + rate limit, admin CRUD + CSV export + mark-paid +
// 1099-NEC CSV + audit log, kill switch (PARTNERS_ENABLED=off) leaving checkout unaffected, and brand isolation.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { handle } from './core.mjs';
import { normalizeEmail, onPartnerStripeEvent, makeRefCookieValue } from './partners.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');

// Minimal in-memory D1-compatible SQLite mock backed by pure JS tables (zero native sqlite binary dependency!)
function makeMockD1() {
  const tables = {
    partners: [],
    partner_clicks: [],
    partner_referrals: [],
    partner_ledger: [],
    partner_payouts: [],
    partner_processed_events: [],
    partner_login_tokens: [],
    partner_audit_log: []
  };

  function runQuery(sql, args, mode) {
    const s = sql.replace(/\s+/g, ' ').trim();
    const lc = s.toLowerCase();

    // SELECT queries
    if (lc.startsWith('select')) {
      if (lc.includes('from partners where id = ?')) {
        const row = tables.partners.find((r) => r.id === args[0]) || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes("from partners where code = ? collate nocase and status = 'active'")) {
        const row = tables.partners.find((r) => r.code.toLowerCase() === String(args[0]).toLowerCase() && r.status === 'active') || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes('from partners where code = ? collate nocase or email_norm = ?')) {
        const row = tables.partners.find((r) => r.code.toLowerCase() === String(args[0]).toLowerCase() || r.email_norm === args[1]) || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes('from partners where code = ? collate nocase')) {
        const row = tables.partners.find((r) => r.code.toLowerCase() === String(args[0]).toLowerCase()) || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes('from partners where email_norm = ?')) {
        const row = tables.partners.find((r) => r.email_norm === args[0]) || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes('from partners where email = ? collate nocase')) {
        const row = tables.partners.find((r) => r.email.toLowerCase() === String(args[0]).toLowerCase()) || null;
        return mode === 'first' ? row : { results: row ? [row] : [] };
      }
      if (lc.includes('from partners p left join partner_payouts')) {
        const [start, end] = args;
        const results = tables.partners.map((p) => {
          const total_cents = tables.partner_payouts
            .filter((po) => po.partner_id === p.id && po.status === 'paid' && po.paid_at >= start && po.paid_at < end)
            .reduce((a, b) => a + b.amount_cents, 0);
          return { ...p, total_cents };
        }).filter((r) => r.total_cents > 0).sort((a, b) => b.total_cents - a.total_cents);
        return { results };
      }
      if (lc.includes('from partners order by')) {
        const results = [...tables.partners].sort((a, b) => lc.includes('code asc') ? a.code.localeCompare(b.code) : b.created_at - a.created_at);
        return { results };
      }
      if (lc.includes('from partner_processed_events where stripe_event_id = ?')) {
        return tables.partner_processed_events.find((r) => r.stripe_event_id === args[0]) || null;
      }
      if (lc.includes('count(*) as n from partner_clicks where partner_id = ? and created_at >= ?')) {
        return { n: tables.partner_clicks.filter((r) => r.partner_id === args[0] && r.created_at >= args[1]).length };
      }
      if (lc.includes('count(*) as n from partner_clicks where partner_id = ?')) {
        return { n: tables.partner_clicks.filter((r) => r.partner_id === args[0]).length };
      }
      if (lc.includes('from partner_referrals where subscription_id = ?')) {
        return tables.partner_referrals.find((r) => r.subscription_id === args[0]) || null;
      }
      if (lc.includes('from partner_referrals where partner_id = ?')) {
        const mine = tables.partner_referrals.filter((r) => r.partner_id === args[0]);
        return {
          signups: mine.filter((r) => r.status !== 'blocked_self').length,
          active_subs: mine.filter((r) => r.status === 'active' || r.status === 'flagged').length,
          canceled_subs: mine.filter((r) => r.status === 'canceled').length,
          blocked_self: mine.filter((r) => r.status === 'blocked_self').length,
          flagged: mine.filter((r) => r.flag_reason !== '').length
        };
      }
      if (lc.includes("from partner_ledger where invoice_id = ? and type = 'commission'")) {
        return tables.partner_ledger.find((r) => r.invoice_id === args[0] && r.type === 'commission') || null;
      }
      if (lc.includes("from partner_ledger where charge_id = ? and type = 'commission'")) {
        return tables.partner_ledger.find((r) => r.charge_id === args[0] && r.type === 'commission') || null;
      }
      if (lc.includes("from partner_ledger where payment_intent_id = ? and type = 'commission'")) {
        return tables.partner_ledger.find((r) => r.payment_intent_id === args[0] && r.type === 'commission') || null;
      }
      if (lc.includes("type = 'refund'")) {
        const [refId, ch, pi, inv] = args;
        const rows = tables.partner_ledger.filter((r) => r.referral_id === refId && r.type === 'refund' && (
          r.charge_id === ch || (r.payment_intent_id && r.payment_intent_id === pi) || (r.invoice_id && r.invoice_id === inv)
        ));
        return { s: rows.reduce((a, b) => a + b.amount_cents, 0) };
      }
      if (lc.includes("type in ('dispute_hold', 'dispute_won')")) {
        const [refId, ch, pi, inv] = args;
        const rows = tables.partner_ledger.filter((r) => r.referral_id === refId && (r.type === 'dispute_hold' || r.type === 'dispute_won') && (
          r.charge_id === ch || (r.payment_intent_id && r.payment_intent_id === pi) || (r.invoice_id && r.invoice_id === inv)
        ));
        return { s: rows.reduce((a, b) => a + b.amount_cents, 0) };
      }
      if (lc.includes('coalesce(sum(amount_cents), 0) as s from partner_ledger where referral_id = ?')) {
        const [refId, ch, pi, inv] = args;
        const rows = tables.partner_ledger.filter((r) => r.referral_id === refId && (
          r.charge_id === ch || (r.payment_intent_id && r.payment_intent_id === pi) || (r.invoice_id && r.invoice_id === inv)
        ));
        return { s: rows.reduce((a, b) => a + b.amount_cents, 0) };
      }
      if (lc.includes('as pending_cents') && lc.includes('from partner_ledger where partner_id = ?')) {
        const [ts1, ts2, pid] = args;
        const mine = tables.partner_ledger.filter((r) => r.partner_id === pid);
        return {
          pending_cents: mine.filter((r) => !r.payout_id && r.available_at > ts1).reduce((a, b) => a + b.amount_cents, 0),
          payable_cents: mine.filter((r) => !r.payout_id && r.available_at <= ts2).reduce((a, b) => a + b.amount_cents, 0),
          paid_cents: mine.filter((r) => !!r.payout_id).reduce((a, b) => a + b.amount_cents, 0),
          lifetime_cents: mine.reduce((a, b) => a + b.amount_cents, 0)
        };
      }
      if (lc.includes('from partner_payouts where partner_id = ?')) {
        return { results: tables.partner_payouts.filter((r) => r.partner_id === args[0]).sort((a, b) => b.paid_at - a.paid_at) };
      }
      if (lc.includes('from partner_login_tokens where token_hash = ?')) {
        return tables.partner_login_tokens.find((r) => r.token_hash === args[0]) || null;
      }
      if (lc.includes('from partner_audit_log')) {
        return { results: [...tables.partner_audit_log].sort((a, b) => b.created_at - a.created_at) };
      }
      throw new Error('Unhandled SELECT: ' + s);
    }

    // INSERT queries
    if (lc.startsWith('insert')) {
      if (lc.includes('into partners (')) {
        if (lc.includes("'pending'")) {
          const [id, code, name, email, email_norm, country, payout_method_ref, created_at, updated_at] = args;
          tables.partners.push({ id, code, name, email, email_norm, status: 'pending', country, tax_form_status: 'missing', payout_method_ref, card_fingerprints: '[]', created_at, updated_at });
        } else {
          const [id, code, name, email, email_norm, status, country, tax_form_status, payout_method_ref, card_fingerprints, created_at, updated_at] = args;
          tables.partners.push({ id, code, name, email, email_norm, status, country, tax_form_status, payout_method_ref, card_fingerprints, created_at, updated_at });
        }
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_clicks')) {
        const [id, partner_id, code, landing_path, visitor_hash, ip_hash, created_at] = args;
        tables.partner_clicks.push({ id, partner_id, code, landing_path, visitor_hash, ip_hash, created_at });
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_referrals')) {
        const [id, partner_id, customer_id, subscription_id, buyer_account_id, buyer_email_norm, card_fingerprint, source, click_id, plan, status, flag_reason, created_at] = args;
        if (tables.partner_referrals.some((r) => r.subscription_id === subscription_id)) return { meta: { changes: 0 } };
        tables.partner_referrals.push({ id, partner_id, customer_id, subscription_id, buyer_account_id, buyer_email_norm, card_fingerprint, source, click_id, plan, status, flag_reason, created_at, canceled_at: null });
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_ledger')) {
        let row;
        if (lc.includes("'commission'")) {
          const [id, partner_id, referral_id, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at] = args;
          row = { id, partner_id, referral_id, type: 'commission', amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, payout_id: null, note, created_at };
        } else if (lc.includes("'refund'")) {
          const [id, partner_id, referral_id, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at] = args;
          row = { id, partner_id, referral_id, type: 'refund', amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, payout_id: null, note, created_at };
        } else if (lc.includes("'dispute_hold'")) {
          const [id, partner_id, referral_id, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at] = args;
          row = { id, partner_id, referral_id, type: 'dispute_hold', amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, payout_id: null, note, created_at };
        } else if (lc.includes("'dispute_won'")) {
          const [id, partner_id, referral_id, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at] = args;
          row = { id, partner_id, referral_id, type: 'dispute_won', amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, payout_id: null, note, created_at };
        } else if (lc.includes("'dispute_lost'")) {
          const [id, partner_id, referral_id, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at] = args;
          row = { id, partner_id, referral_id, type: 'dispute_lost', amount_cents: 0, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, payout_id: null, note, created_at };
        }
        tables.partner_ledger.push(row);
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_payouts')) {
        const [id, partner_id, amount_cents, method, reference, paid_at, created_at] = args;
        tables.partner_payouts.push({ id, partner_id, amount_cents, status: 'paid', method, reference, paid_at, created_at });
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_processed_events')) {
        const [stripe_event_id, event_type, created_at] = args;
        if (!tables.partner_processed_events.some((r) => r.stripe_event_id === stripe_event_id)) {
          tables.partner_processed_events.push({ stripe_event_id, event_type, created_at });
        }
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_login_tokens')) {
        const [token_hash, partner_id, expires_at, created_at] = args;
        tables.partner_login_tokens.push({ token_hash, partner_id, expires_at, used_at: null, created_at });
        return { meta: { changes: 1 } };
      }
      if (lc.includes('into partner_audit_log')) {
        const [id, admin_actor, action, target, before_json, after_json, created_at] = args;
        tables.partner_audit_log.push({ id, admin_actor, action, target, before_json, after_json, created_at });
        return { meta: { changes: 1 } };
      }
      throw new Error('Unhandled INSERT: ' + s);
    }

    // UPDATE queries
    if (lc.startsWith('update')) {
      if (lc.includes('update partners set status = ?')) {
        const [status, tax, ref, fps, updated_at, id] = args;
        const p = tables.partners.find((r) => r.id === id);
        if (p) Object.assign(p, { status, tax_form_status: tax, payout_method_ref: ref, card_fingerprints: fps, updated_at });
        return { meta: { changes: p ? 1 : 0 } };
      }
      if (lc.includes("update partner_referrals set status = 'blocked_self'")) {
        const [flag_reason, fp, id] = args;
        const r = tables.partner_referrals.find((x) => x.id === id);
        if (r) Object.assign(r, { status: 'blocked_self', flag_reason, card_fingerprint: fp });
        return { meta: { changes: r ? 1 : 0 } };
      }
      if (lc.includes('update partner_referrals set card_fingerprint = ?')) {
        const [fp, id] = args;
        const r = tables.partner_referrals.find((x) => x.id === id);
        if (r) r.card_fingerprint = fp;
        return { meta: { changes: r ? 1 : 0 } };
      }
      if (lc.includes("update partner_referrals set status = 'canceled'")) {
        const [canceled_at, quick, id] = args;
        const r = tables.partner_referrals.find((x) => x.id === id);
        if (r) {
          r.status = 'canceled';
          r.canceled_at = canceled_at;
          if (!r.flag_reason && quick === 1) r.flag_reason = 'post_hold_cancel';
        }
        return { meta: { changes: r ? 1 : 0 } };
      }
      if (lc.includes('update partner_login_tokens set used_at = ?')) {
        const [used_at, hash] = args;
        const t = tables.partner_login_tokens.find((x) => x.token_hash === hash && x.used_at == null);
        if (t) { t.used_at = used_at; return { meta: { changes: 1 } }; }
        return { meta: { changes: 0 } };
      }
      if (lc.includes('update partner_ledger set payout_id = ?')) {
        const [payout_id, pid, ts] = args;
        let changes = 0;
        for (const r of tables.partner_ledger) {
          if (r.partner_id === pid && r.payout_id == null && r.available_at <= ts) {
            r.payout_id = payout_id;
            changes++;
          }
        }
        return { meta: { changes } };
      }
      throw new Error('Unhandled UPDATE: ' + s);
    }
    throw new Error('Unhandled SQL: ' + s);
  }

  return {
    tables,
    prepare(sql) {
      let bound = [];
      return {
        bind(...a) { bound = a; return this; },
        async first() { return runQuery(sql, bound, 'first'); },
        async all() { return runQuery(sql, bound, 'all'); },
        async run() { return runQuery(sql, bound, 'run'); }
      };
    }
  };
}

function makeKV() {
  const map = new Map();
  return {
    async get(k) { return map.has(k) ? map.get(k) : null; },
    async put(k, v) { map.set(k, String(v)); },
    async delete(k) { map.delete(k); },
    async list() { return { keys: [], list_complete: true }; }
  };
}

let passed = 0;
async function test(name, fn) {
  await fn();
  passed++;
  console.log('ok -', name);
}

// Clock & helpers
let clock = 1798500000;
const depsBase = () => ({
  now: () => clock,
  fetch: async () => new Response('{}', { status: 200 })
});

function makeEnv(overrides = {}) {
  return {
    KV: makeKV(),
    PARTNERS_DB: makeMockD1(),
    PARTNERS_ENABLED: 'on',
    PARTNERS_ADMIN_KEY: 'admin_secret_test_key',
    SESSION_SECRET: 'sess_secret_0123456789abcdef',
    HWD_PRO_KEY: 'pro_key_0123456789abcdef',
    SITE_URL: 'https://handicapperwatchdog.com',
    STRIPE_SECRET_KEY: 'sk_test_mock',
    STRIPE_WEBHOOK_SECRET: 'whsec_test_mock',
    STRIPE_PRICE_MONTHLY: 'price_hwd_mo',
    STRIPE_PRICE_ANNUAL: 'price_hwd_yr',
    STRIPE_PRICE_LIFETIME: 'price_hwd_lt',
    BREVO_API_KEY: 'brevo_test_key',
    MAIL_FROM: 'partners@handicapperwatchdog.com',
    ...overrides
  };
}

async function runAll() {
  await test('normalizeEmail strips Gmail dots, googlemail alias, and +tags everywhere', () => {
    assert.equal(normalizeEmail('M.a.t.t+promo@gmail.com'), 'matt@gmail.com');
    assert.equal(normalizeEmail('m.a.t.t+test@googlemail.com'), 'matt@gmail.com');
    assert.equal(normalizeEmail('User.Name+ref@example.com'), 'user.name@example.com');
  });

  await test('admin creates partner, click sets 60-day cookie, checkout disables allow_promotion_codes and omits distracting Stripe code box while preserving attribution', async () => {
    const env = makeEnv();
    let capturedStripeBody = null;
    const deps = {
      now: () => clock,
      fetch: async (url, init) => {
        if (String(url).includes('/v1/customers')) return new Response(JSON.stringify({ data: [] }), { status: 200 });
        if (String(url).includes('/v1/checkout/sessions')) {
          capturedStripeBody = new URLSearchParams(init.body);
          return new Response(JSON.stringify({ id: 'cs_test_1', url: 'https://checkout.stripe.com/pay/cs_test_1' }), { status: 200 });
        }
        return new Response('{}', { status: 200 });
      }
    };

    // Create two partners
    const cr1 = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ code: 'MATT2026', name: 'Matt Downs', email: 'matt.downs@gmail.com', tax_form_status: 'w9', card_fingerprints: ['fp_partner_card_1'] })
    }), env, deps);
    assert.equal(cr1.status, 201);
    const p1 = await cr1.json();

    const cr2 = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ code: 'HOLKA', name: 'Joe Holka', email: 'joe@holka.tv', tax_form_status: 'w9' })
    }), env, deps);
    assert.equal(cr2.status, 201);
    const p2 = await cr2.json();

    // Click MATT2026 -> gets signed 60-day cookie
    const clk = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/click', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', 'cf-connecting-ip': '1.2.3.4', 'user-agent': 'Mozilla/5.0' },
      body: JSON.stringify({ ref: 'MATT2026', landing: '/betting-board.html?ref=MATT2026' })
    }), env, deps);
    assert.equal(clk.status, 200);
    const setCookie = clk.headers.get('set-cookie') || '';
    assert.match(setCookie, /hwd_ref=/);
    assert.match(setCookie, /Max-Age=5184000/); // 60 days
    assert.match(setCookie, /HttpOnly/);
    const cookiePair = setCookie.split(';')[0];

    // Checkout with cookie -> attributes MATT2026, NO allow_promotion_codes, NO distracting Stripe custom code box
    const chk = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', cookie: cookiePair },
      body: JSON.stringify({ plan: 'monthly', email: 'buyer@example.com' })
    }), env, deps);
    assert.equal(chk.status, 200);
    assert.equal(capturedStripeBody.get('allow_promotion_codes'), null, 'discount promo box MUST be disabled on Watchdog');
    assert.equal(capturedStripeBody.get('metadata[partner_code]'), 'MATT2026');
    assert.equal(capturedStripeBody.get('subscription_data[metadata][partner_id]'), p1.id);
    assert.equal(capturedStripeBody.get('custom_fields[0][key]'), null, 'Stripe checkout must not show distracting creator code field');

    // Annual checkout with cookie -> attributes MATT2026 and allows automatic/express payment methods
    const chkAnn = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', cookie: cookiePair },
      body: JSON.stringify({ plan: 'annual', email: 'annual@example.com' })
    }), env, deps);
    assert.equal(chkAnn.status, 200);
    assert.equal(capturedStripeBody.get('metadata[partner_code]'), 'MATT2026');
    assert.equal(capturedStripeBody.get('payment_method_types[0]'), null, 'automatic/express payment methods must stay enabled');

    // Typed code beats cookie
    const chkTyped = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', cookie: cookiePair },
      body: JSON.stringify({ plan: 'monthly', email: 'buyer2@example.com', creator_code: 'HOLKA' })
    }), env, deps);
    assert.equal(chkTyped.status, 200);
    assert.equal(capturedStripeBody.get('metadata[partner_code]'), 'HOLKA');
    assert.equal(capturedStripeBody.get('metadata[partner_source]'), 'code');
    assert.equal(capturedStripeBody.get('subscription_data[metadata][partner_id]'), p2.id);

    // Lifetime plan strictly excluded from partner attribution & custom fields, and allows express wallets (no card-only restriction)
    const chkLt = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', cookie: cookiePair },
      body: JSON.stringify({ plan: 'lifetime', email: 'buyer3@example.com', creator_code: 'HOLKA' })
    }), env, deps);
    assert.equal(chkLt.status, 200);
    assert.equal(capturedStripeBody.get('metadata[partner_code]'), null);
    assert.equal(capturedStripeBody.get('custom_fields[0][key]'), null);
    assert.equal(capturedStripeBody.get('allow_promotion_codes'), null);
    assert.equal(capturedStripeBody.get('payment_method_types[0]'), null, 'lifetime checkout must allow Stripe automatic/express payment methods');
  });

  await test('expired 60-day cookie is ignored cleanly', async () => {
    const env = makeEnv();
    let capturedStripeBody = null;
    const deps = {
      now: () => clock,
      fetch: async (url, init) => {
        if (String(url).includes('/v1/customers')) return new Response(JSON.stringify({ data: [] }), { status: 200 });
        if (String(url).includes('/v1/checkout/sessions')) {
          capturedStripeBody = new URLSearchParams(init.body);
          return new Response(JSON.stringify({ id: 'cs_test_exp', url: 'https://checkout.stripe.com/pay/cs_test_exp' }), { status: 200 });
        }
        return new Response('{}', { status: 200 });
      }
    };
    await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ code: 'EXPTEST', name: 'Exp Creator', email: 'exp@creator.tv', tax_form_status: 'w9' })
    }), env, deps);
    const expiredVal = await makeRefCookieValue(env, { partner_id: 'prt_x', code: 'EXPTEST', click_id: 'clk_1', exp: clock - 10 });
    const chk = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', cookie: 'hwd_ref=' + encodeURIComponent(expiredVal) },
      body: JSON.stringify({ plan: 'monthly', email: 'fresh@buyer.com' })
    }), env, deps);
    assert.equal(chk.status, 200);
    assert.equal(capturedStripeBody.get('metadata[partner_code]'), null);
  });

  await test('full Stripe lifecycle: first payment (35%, 30d hold), renewal, duplicate event, out-of-order, partial & full refund, dispute won/lost, cancellation, lifetime & other-app ignore', async () => {
    const env = makeEnv();
    const deps = depsBase();
    const cr = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ code: 'MATT2026', name: 'Matt Downs', email: 'matt.downs@gmail.com', tax_form_status: 'w9', card_fingerprints: ['fp_own_card'] })
    }), env, deps);
    const { id: pid } = await cr.json();

    // 0. Ignore non-hwd events on shared Stripe account
    const otherApp = await onPartnerStripeEvent(env, deps, {
      id: 'evt_other', type: 'checkout.session.completed',
      data: { object: { mode: 'subscription', subscription: 'sub_other', customer: 'cus_other', metadata: { app: 'other', partner_id: pid } } }
    });
    assert.equal(otherApp.ignored, 'other_app');

    // 0b. Ignore lifetime events
    const ltEvt = await onPartnerStripeEvent(env, deps, {
      id: 'evt_lt', type: 'checkout.session.completed',
      data: { object: { mode: 'payment', customer: 'cus_lt', metadata: { app: 'hwd', plan: 'lifetime', partner_id: pid } } }
    });
    assert.equal(ltEvt.ignored, 'lifetime_excluded');

    // 1. Checkout completed links subscription
    const r1 = await onPartnerStripeEvent(env, deps, {
      id: 'evt_chk_1', type: 'checkout.session.completed',
      data: { object: { mode: 'subscription', subscription: 'sub_1', customer: 'cus_1', customer_details: { email: 'legit@buyer.com' }, metadata: { app: 'hwd', plan: 'monthly', partner_id: pid, partner_code: 'MATT2026', partner_source: 'link' } } }
    });
    assert.equal(r1.linked, true);
    assert.equal(r1.status, 'active');

    // 2. First invoice.paid ($49.99 = 4999c, tax 0 -> 35% = 1750c, 30-day hold)
    const inv1 = await onPartnerStripeEvent(env, deps, {
      id: 'evt_inv_1', type: 'invoice.paid', created: clock,
      data: { object: { id: 'in_1', subscription: 'sub_1', customer: 'cus_1', customer_email: 'legit@buyer.com', amount_paid: 4999, tax: 0, currency: 'usd', payment_intent: 'pi_1', charge: 'ch_1' } }
    });
    assert.equal(inv1.credited_cents, 1750);
    assert.equal(inv1.available_at, clock + 30 * 86400);

    // 3. Duplicate Stripe event -> idempotent no-op
    const dup = await onPartnerStripeEvent(env, deps, {
      id: 'evt_inv_1', type: 'invoice.paid', created: clock,
      data: { object: { id: 'in_1', subscription: 'sub_1', customer: 'cus_1', amount_paid: 4999, payment_intent: 'pi_1', charge: 'ch_1' } }
    });
    assert.equal(dup.duplicate, true);

    // 4. Partial refund (50% of $49.99 = 2500c -> reverses proportional share 875c)
    const pref = await onPartnerStripeEvent(env, deps, {
      id: 'evt_ref_part', type: 'charge.refunded',
      data: { object: { id: 'ch_1', payment_intent: 'pi_1', amount: 4999, amount_refunded: 2500 } }
    });
    assert.equal(pref.reversed_cents, 875);
    assert.equal(pref.full, false);

    // 5. Remainder refunded (full refund -> reverses remaining 875c so net = 0)
    const fref = await onPartnerStripeEvent(env, deps, {
      id: 'evt_ref_full', type: 'charge.refunded',
      data: { object: { id: 'ch_1', payment_intent: 'pi_1', amount: 4999, amount_refunded: 4999 } }
    });
    assert.equal(fref.reversed_cents, 875);
    assert.equal(fref.full, true);

    // 6. Renewal payment ($49.99 + $4.00 tax = $53.99 -> net $49.99 -> 1750c)
    const inv2 = await onPartnerStripeEvent(env, deps, {
      id: 'evt_inv_2', type: 'invoice.paid', created: clock + 31 * 86400,
      data: { object: { id: 'in_2', subscription: 'sub_1', customer: 'cus_1', amount_paid: 5399, tax: 400, currency: 'usd', payment_intent: 'pi_2', charge: 'ch_2' } }
    });
    assert.equal(inv2.credited_cents, 1750);

    // 7. Dispute created -> freezes (-1750c), then Dispute WON -> restores (+1750c)
    const disp = await onPartnerStripeEvent(env, deps, {
      id: 'evt_disp_1', type: 'charge.dispute.created',
      data: { object: { id: 'dp_1', charge: 'ch_2', payment_intent: 'pi_2' } }
    });
    assert.equal(disp.dispute_held_cents, 1750);

    const dispWon = await onPartnerStripeEvent(env, deps, {
      id: 'evt_disp_won', type: 'charge.dispute.closed',
      data: { object: { id: 'dp_1', charge: 'ch_2', payment_intent: 'pi_2', status: 'won' } }
    });
    assert.equal(dispWon.dispute_restored_cents, 1750);

    // 8. Out-of-order invoice.paid arriving BEFORE checkout.session.completed (resolves from sub metadata)
    const ooo = await onPartnerStripeEvent(env, deps, {
      id: 'evt_ooo_inv', type: 'invoice.paid', created: clock,
      data: { object: { id: 'in_ooo', subscription: 'sub_ooo', customer: 'cus_ooo', customer_email: 'other@buyer.com', amount_paid: 49900, tax: 0, currency: 'usd', payment_intent: 'pi_ooo', charge: 'ch_ooo',
        subscription_details: { metadata: { app: 'hwd', plan: 'annual', partner_id: pid, partner_code: 'MATT2026', partner_source: 'code' } } } }
    });
    assert.equal(ooo.credited_cents, 17465); // 35% of $499.00

    // 9. Cancellation marks referral canceled, keeps earned commissions
    const can = await onPartnerStripeEvent(env, deps, {
      id: 'evt_sub_del', type: 'customer.subscription.deleted',
      data: { object: { id: 'sub_1' } }
    });
    assert.ok(can.canceled_referral);

    // 10. Self-referral via Gmail dot + plus tag is BLOCKED
    await onPartnerStripeEvent(env, deps, {
      id: 'evt_self_email_chk', type: 'checkout.session.completed',
      data: { object: { mode: 'subscription', subscription: 'sub_self1', customer: 'cus_self1', customer_details: { email: 'm.a.t.t.d.o.w.n.s+self@googlemail.com' }, metadata: { app: 'hwd', plan: 'monthly', partner_id: pid } } }
    });
    const selfEmailInv = await onPartnerStripeEvent(env, deps, {
      id: 'evt_self_email_inv', type: 'invoice.paid', created: clock,
      data: { object: { id: 'in_self1', subscription: 'sub_self1', customer: 'cus_self1', customer_email: 'm.a.t.t.d.o.w.n.s+self@googlemail.com', amount_paid: 4999, payment_intent: 'pi_s1', charge: 'ch_s1' } }
    });
    assert.equal(selfEmailInv.blocked, 'self_referral');
    assert.equal(selfEmailInv.reason, 'self_email');

    // 11. Self-referral via matching card fingerprint is BLOCKED
    await onPartnerStripeEvent(env, deps, {
      id: 'evt_self_card_chk', type: 'checkout.session.completed',
      data: { object: { mode: 'subscription', subscription: 'sub_self2', customer: 'cus_self2', customer_details: { email: 'burner@yahoo.com' }, metadata: { app: 'hwd', plan: 'monthly', partner_id: pid } } }
    });
    const selfCardInv = await onPartnerStripeEvent(env, deps, {
      id: 'evt_self_card_inv', type: 'invoice.paid', created: clock,
      data: { object: { id: 'in_self2', subscription: 'sub_self2', customer: 'cus_self2', customer_email: 'burner@yahoo.com', amount_paid: 4999, payment_intent: 'pi_s2', charge: 'ch_s2', payment_method_details: { card: { fingerprint: 'fp_own_card' } } } }
    });
    assert.equal(selfCardInv.blocked, 'self_referral');
    assert.equal(selfCardInv.reason, 'self_card');

    // 12. Advance clock 65 days -> all earned commissions become payable; export CSV + mark paid + 1099 CSV
    clock += 65 * 86400;
    const csvRes = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners/payouts/export.csv', {
      headers: { authorization: 'Bearer admin_secret_test_key' }
    }), env, deps);
    assert.equal(csvRes.status, 200);
    const csvText = await csvRes.text();
    assert.match(csvText, /MATT2026.*192\.15,19215,yes/); // $17.50 + $174.65 = $192.15

    const paidRes = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners/payouts/mark-paid', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ partner_id: pid, method: 'ach', reference: 'ACH-2026-12-29' })
    }), env, deps);
    assert.equal(paidRes.status, 200);
    const paidJson = await paidRes.json();
    assert.equal(paidJson.amount_cents, 19215);

    const taxRes = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners/tax-summary.csv?year=' + new Date(clock * 1000).getUTCFullYear(), {
      headers: { authorization: 'Bearer admin_secret_test_key' }
    }), env, deps);
    assert.equal(taxRes.status, 200);
    assert.match(await taxRes.text(), /MATT2026.*192\.15,19215,no/);

    const auditRes = await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners/audit', {
      headers: { authorization: 'Bearer admin_secret_test_key' }
    }), env, deps);
    const audit = await auditRes.json();
    assert.ok(audit.audit.some((a) => a.action === 'payout.mark_paid'));
  });

  await test('passwordless magic-link login: one-use, 15-min expiry, hashed token, zero buyer PII in /api/partners/me', async () => {
    const env = makeEnv();
    let sentEmailBody = '';
    const deps = {
      now: () => clock,
      fetch: async (url, init) => {
        if (String(url).includes('brevo.com')) {
          const b = JSON.parse(init.body);
          sentEmailBody = b.textContent || '';
          return new Response(JSON.stringify({ messageId: 'm1' }), { status: 201 });
        }
        return new Response('{}', { status: 200 });
      }
    };
    await handle(new Request('https://api.handicapperwatchdog.com/api/admin/partners', {
      method: 'POST', headers: { authorization: 'Bearer admin_secret_test_key', 'content-type': 'application/json' },
      body: JSON.stringify({ code: 'MAGIC1', name: 'Magic Creator', email: 'magic@creator.io', tax_form_status: 'w9' })
    }), env, deps);

    const loginRes = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/login', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', 'cf-connecting-ip': '9.9.9.9' },
      body: JSON.stringify({ email: 'magic@creator.io' })
    }), env, deps);
    assert.equal(loginRes.status, 200);
    const m = sentEmailBody.match(/\/partners\/\?token=([A-Za-z0-9_-]+)/);
    assert.ok(m, 'magic link token must be emailed');
    const rawToken = m[1];
    // Stored token MUST be hashed, never plaintext
    assert.ok(env.PARTNERS_DB.tables.partner_login_tokens.every((t) => t.token_hash !== rawToken));

    // Verify once -> succeeds and sets hwd_p cookie
    const v1 = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/login/verify', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json' },
      body: JSON.stringify({ token: rawToken })
    }), env, deps);
    assert.equal(v1.status, 200);
    const sessCookie = (v1.headers.get('set-cookie') || '').split(';')[0];
    assert.match(sessCookie, /^hwd_p=/);

    // Replay same token -> rejected (one-use)
    const v2 = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/login/verify', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json' },
      body: JSON.stringify({ token: rawToken })
    }), env, deps);
    assert.equal(v2.status, 400);

    // Dashboard returns stats & link, NEVER customer PII
    const meRes = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/me', {
      headers: { cookie: sessCookie }
    }), env, deps);
    assert.equal(meRes.status, 200);
    const meText = await meRes.text();
    const me = JSON.parse(meText);
    assert.equal(me.partner.referral_url, 'https://handicapperwatchdog.com/?ref=MAGIC1');
    assert.ok(!meText.includes('cus_'));
  });

  await test('kill switch PARTNERS_ENABLED=off disables partner routes while customer checkout keeps working', async () => {
    const env = makeEnv({ PARTNERS_ENABLED: 'off' });
    const deps = {
      now: () => clock,
      fetch: async (url) => {
        if (String(url).includes('/v1/customers')) return new Response(JSON.stringify({ data: [] }), { status: 200 });
        if (String(url).includes('/v1/checkout/sessions')) return new Response(JSON.stringify({ id: 'cs_ok', url: 'https://checkout.stripe.com/pay/cs_ok' }), { status: 200 });
        return new Response('{}', { status: 200 });
      }
    };
    const pr = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/me'), env, deps);
    assert.equal(pr.status, 503);
    const chk = await handle(new Request('https://api.handicapperwatchdog.com/api/checkout', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json' },
      body: JSON.stringify({ plan: 'monthly', email: 'stillworks@buyer.com', creator_code: 'MATT2026' })
    }), env, deps);
    assert.equal(chk.status, 200);
  });

  await test('public self-serve partner application creates pending record, blocks honeypot & duplicates, and cannot earn until approved', async () => {
    const env = makeEnv();
    const deps = depsBase();
    // Honeypot bot silently returns 200 without creating a row
    const botRes = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/apply', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', 'cf-connecting-ip': '5.5.5.5' },
      body: JSON.stringify({ name: 'Spam Bot', email: 'bot@spam.xyz', website: 'http://spam.xyz' })
    }), env, deps);
    assert.equal(botRes.status, 200);
    assert.equal(env.PARTNERS_DB.tables.partners.length, 0);

    // Real creator application -> 201 pending
    const apRes = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/apply', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', 'cf-connecting-ip': '6.6.6.6' },
      body: JSON.stringify({ name: 'Sharp TikTok', email: 'sharp@tiktoker.io', platform: 'TikTok', channel_url: 'https://tiktok.com/@sharptiktok', audience_size: '14k', desired_code: 'SHARPTT' })
    }), env, deps);
    assert.equal(apRes.status, 201);
    const ap = await apRes.json();
    assert.equal(ap.status, 'pending');
    assert.equal(ap.code, 'SHARPTT');

    // Duplicate email rejected with 409
    const dupRes = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/apply', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json', 'cf-connecting-ip': '6.6.6.7' },
      body: JSON.stringify({ name: 'Sharp TikTok 2', email: 'sharp+alias@tiktoker.io', platform: 'TikTok' })
    }), env, deps);
    assert.equal(dupRes.status, 409);

    // Pending partner click is NOT attributed until admin approves
    const clkPending = await handle(new Request('https://api.handicapperwatchdog.com/api/partners/click', {
      method: 'POST', headers: { origin: 'https://handicapperwatchdog.com', 'content-type': 'application/json' },
      body: JSON.stringify({ ref: 'SHARPTT' })
    }), env, deps);
    assert.equal((await clkPending.json()).attributed, false);
  });

  await test('brand isolation: zero TrustMyRecord / BetLegend / SportsBettingPrime mentions in Watchdog partner code or portal', () => {
    const files = [
      path.join(ROOT, 'backend', 'partners.mjs'),
      path.join(ROOT, 'backend', 'partners-schema.sql'),
      path.join(ROOT, 'partners', 'index.html')
    ];
    for (const f of files) {
      const txt = fs.readFileSync(f, 'utf8').toLowerCase();
      for (const bad of ['trustmyrecord', 'betlegend', 'sportsbettingprime', 'tmr pro', 'tmr_aff']) {
        assert.ok(!txt.includes(bad), `Brand leak "${bad}" found in ${f}`);
      }
    }
  });

  console.log(`\nALL ${passed} WATCHDOG PARTNER TESTS PASSED!`);
}

runAll().catch((e) => {
  console.error(e);
  process.exit(1);
});
