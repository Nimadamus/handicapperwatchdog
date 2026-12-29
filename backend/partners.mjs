// Handicapper Watchdog Native Partner Program (Cloudflare Worker + D1)
//
// Isolated to Handicapper Watchdog only:
// - Portal at /partners/ with ?ref=CODE attribution
// - 60-day signed first-party cookie (hwd_ref) + optional non-discount "Creator code" at checkout
// - Strict full-price policy ($49.99/mo): zero discount codes
// - Lifetime plans strictly excluded from commissions
// - 35% recurring commission on monthly/annual renewals after a 30-day holdback
// - Append-only D1 ledger: full/partial refunds, disputes (created/won/lost), cancellations
// - Self-referral blocking: normalized email (Gmail dots + plus tags), account ID, and card fingerprint
// - Passwordless magic-link login (15-min TTL, one-use, SHA-256 hashed, rate-limited)
// - Admin partner approval/pause, fraud flags, payout CSV export, mark-paid, and 1099-NEC year-end CSV
// - Kill switch: env.PARTNERS_ENABLED === 'off' turns off partner routes & attribution cleanly

const enc = new TextEncoder();
const DAY = 86400;
const COOKIE_DAYS = 60;
const HOLDBACK_DAYS = 30;
const COMMISSION_RATE = 0.35;
const LOGIN_TTL = 15 * 60;
const SESSION_DAYS = 30;
const IRS_1099_THRESHOLD_CENTS = 200000; // $2,000 threshold for 2026 1099-NEC
const CODE_RE = /^[A-Za-z0-9_-]{3,32}$/;
const VALID_EMAIL = (e) => typeof e === 'string' && e.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e);

const nowSec = (deps) => (deps && typeof deps.now === 'function' ? deps.now() : Math.floor(Date.now() / 1000));
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), {
  status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...headers }
});
const err = (status, message) => json({ error: message }, status);
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const hex = (buf) => [...new Uint8Array(buf)].map((x) => x.toString(16).padStart(2, '0')).join('');
const randomId = (n = 16) => b64u(crypto.getRandomValues(new Uint8Array(n)));

async function sha256Hex(str) {
  return hex(await crypto.subtle.digest('SHA-256', enc.encode(String(str || ''))));
}
async function hmacSign(secret, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(String(secret || '')), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return b64u(await crypto.subtle.sign('HMAC', k, enc.encode(String(msg || ''))));
}
function safeEqual(a, b) {
  a = String(a || ''); b = String(b || '');
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

/** Normalize email for self-referral checks: strip +tag everywhere, strip dots on gmail/googlemail. */
export function normalizeEmail(raw) {
  const s = String(raw || '').trim().toLowerCase();
  const at = s.lastIndexOf('@');
  if (at < 1) return '';
  let local = s.slice(0, at);
  let domain = s.slice(at + 1);
  if (domain === 'googlemail.com') domain = 'gmail.com';
  const plus = local.indexOf('+');
  if (plus >= 0) local = local.slice(0, plus);
  if (domain === 'gmail.com') local = local.replace(/\./g, '');
  return local && domain ? `${local}@${domain}` : '';
}

export function partnersEnabled(env) {
  return !!env && !!env.PARTNERS_DB && env.PARTNERS_ENABLED !== 'off';
}

function getCookie(req, name) {
  const h = req.headers.get('cookie') || '';
  for (const p of h.split(';')) {
    const i = p.indexOf('=');
    if (i > 0 && p.slice(0, i).trim() === name) return decodeURIComponent(p.slice(i + 1).trim());
  }
  return '';
}

function cookieDomainAttr(env) {
  try {
    const host = new URL(env.SITE_URL || 'https://handicapperwatchdog.com').hostname;
    if (/^(www\.)?handicapperwatchdog\.com$/i.test(host)) return '; Domain=.handicapperwatchdog.com';
  } catch { /* localhost/test */ }
  return '';
}

// ---------- signed cookies (60-day attribution & 30-day partner session) ----------
export async function makeRefCookieValue(env, payload) {
  const raw = b64u(enc.encode(JSON.stringify(payload)));
  const sig = await hmacSign(env.SESSION_SECRET, 'hwd-ref:' + raw);
  return `${raw}.${sig}`;
}

export async function readRefCookie(req, env, deps) {
  const val = getCookie(req, 'hwd_ref');
  const dot = val.indexOf('.');
  if (dot < 1) return null;
  const raw = val.slice(0, dot), sig = val.slice(dot + 1);
  const want = await hmacSign(env.SESSION_SECRET, 'hwd-ref:' + raw);
  if (!safeEqual(sig, want)) return null;
  try {
    const b = raw.replace(/-/g, '+').replace(/_/g, '/');
    const pad = b + '='.repeat((4 - (b.length % 4)) % 4);
    const parsed = JSON.parse(atob(pad));
    if (!parsed || !parsed.code || !parsed.exp || parsed.exp < nowSec(deps)) return null;
    return parsed;
  } catch { return null; }
}

async function makePartnerSessionCookie(env, partnerId, deps) {
  const exp = nowSec(deps) + SESSION_DAYS * DAY;
  const body = `${partnerId}.${exp}`;
  const sig = await hmacSign(env.SESSION_SECRET, 'hwd-partner-sess:' + body);
  return `hwd_p=${body}.${sig}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_DAYS * DAY}${cookieDomainAttr(env)}`;
}

async function readPartnerSession(req, env, deps) {
  const val = getCookie(req, 'hwd_p');
  const parts = val.split('.');
  if (parts.length !== 3) return null;
  const [partnerId, expStr, sig] = parts;
  const exp = Number(expStr);
  if (!partnerId || !exp || exp < nowSec(deps)) return null;
  const want = await hmacSign(env.SESSION_SECRET, `hwd-partner-sess:${partnerId}.${expStr}`);
  if (!safeEqual(sig, want)) return null;
  return env.PARTNERS_DB.prepare('SELECT * FROM partners WHERE id = ?').bind(partnerId).first();
}

function checkAdminAuth(req, env) {
  const secret = (env.PARTNERS_ADMIN_KEY || env.MODERATOR_KEY || '').trim();
  if (!secret) return false;
  const auth = req.headers.get('authorization') || '';
  const got = auth.startsWith('Bearer ') ? auth.slice(7).trim() : (req.headers.get('x-admin-key') || '').trim();
  return !!got && safeEqual(got, secret);
}

// Per-instance rate limit for partner magic links & applications
const LOGIN_RATE = new Map();
const APPLY_RATE = new Map();
function allowLoginAttempt(key, ts) {
  const bucket = Math.floor(ts / 900); // 15-minute window
  const k = `${key}:${bucket}`;
  const n = (LOGIN_RATE.get(k) || 0) + 1;
  if (LOGIN_RATE.size > 4000) LOGIN_RATE.clear();
  LOGIN_RATE.set(k, n);
  return n <= 5;
}
function allowApplyAttempt(key, ts) {
  const bucket = Math.floor(ts / 3600); // 1-hour window
  const k = `${key}:${bucket}`;
  const n = (APPLY_RATE.get(k) || 0) + 1;
  if (APPLY_RATE.size > 4000) APPLY_RATE.clear();
  APPLY_RATE.set(k, n);
  return n <= 3;
}
function deriveCode(name, desired) {
  const d = String(desired || '').trim().toUpperCase().replace(/[^A-Z0-9_-]/g, '');
  if (CODE_RE.test(d)) return d;
  const base = String(name || 'PARTNER').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12) || 'PARTNER';
  const suffix = String(Math.floor(100 + Math.random() * 900));
  return (base + suffix).slice(0, 24);
}

function parseFingerprints(raw) {
  try {
    const arr = JSON.parse(raw || '[]');
    return Array.isArray(arr) ? arr.map((x) => String(x || '').trim()).filter(Boolean) : [];
  } catch { return []; }
}

function csvEscape(v) {
  const s = String(v == null ? '' : v);
  const safe = /^[=+\-@\t\r]/.test(s) ? "'" + s : s;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

async function writeAudit(env, actor, action, target, beforeObj, afterObj, ts) {
  await env.PARTNERS_DB.prepare(
    'INSERT INTO partner_audit_log (id, admin_actor, action, target, before_json, after_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)'
  ).bind(
    'aud_' + randomId(12),
    String(actor || 'admin'),
    String(action),
    String(target),
    beforeObj ? JSON.stringify(beforeObj) : '',
    afterObj ? JSON.stringify(afterObj) : '',
    ts
  ).run();
}

// ---------- checkout attribution helper (never throws; never blocks checkout) ----------
/**
 * Resolve partner attribution for a Watchdog subscription checkout.
 * Typed code beats signed 60-day cookie. Lifetime plans always return null.
 */
export async function resolveCheckoutAttribution(req, env, deps, { plan, typedCode }) {
  try {
    if (!partnersEnabled(env)) return null;
    if (plan === 'lifetime') return null; // strict rule: exclude lifetime plans
    const db = env.PARTNERS_DB;
    const cleanTyped = typeof typedCode === 'string' ? typedCode.trim() : '';
    if (cleanTyped && CODE_RE.test(cleanTyped)) {
      const p = await db.prepare("SELECT id, code FROM partners WHERE code = ? COLLATE NOCASE AND status = 'active'").bind(cleanTyped).first();
      if (p) return { partner_id: p.id, code: p.code, click_id: '', source: 'code' };
    }
    const ck = await readRefCookie(req, env, deps);
    if (ck && ck.code && CODE_RE.test(ck.code)) {
      const p = await db.prepare("SELECT id, code FROM partners WHERE code = ? COLLATE NOCASE AND status = 'active'").bind(ck.code).first();
      if (p) return { partner_id: p.id, code: p.code, click_id: String(ck.click_id || ''), source: 'link' };
    }
    return null;
  } catch {
    return null;
  }
}

// ---------- Stripe webhook processor ----------
function extractCardFingerprint(obj) {
  if (!obj || typeof obj !== 'object') return '';
  if (obj.payment_method_details && obj.payment_method_details.card && obj.payment_method_details.card.fingerprint) {
    return String(obj.payment_method_details.card.fingerprint);
  }
  if (obj.charges && Array.isArray(obj.charges.data) && obj.charges.data[0]) {
    const f = extractCardFingerprint(obj.charges.data[0]);
    if (f) return f;
  }
  if (obj.latest_charge && typeof obj.latest_charge === 'object') {
    const f = extractCardFingerprint(obj.latest_charge);
    if (f) return f;
  }
  if (obj.card_fingerprint) return String(obj.card_fingerprint);
  return '';
}

function extractCustomCreatorCode(session) {
  const fields = session && Array.isArray(session.custom_fields) ? session.custom_fields : [];
  for (const f of fields) {
    if (f && f.key === 'creator_code' && f.text && typeof f.text.value === 'string' && f.text.value.trim()) {
      return f.text.value.trim();
    }
  }
  return '';
}

async function resolvePartnerByIdOrCode(db, partnerId, code) {
  if (partnerId) {
    const p = await db.prepare('SELECT * FROM partners WHERE id = ?').bind(partnerId).first();
    if (p) return p;
  }
  if (code && CODE_RE.test(String(code).trim())) {
    const p = await db.prepare('SELECT * FROM partners WHERE code = ? COLLATE NOCASE').bind(String(code).trim()).first();
    if (p) return p;
  }
  return null;
}

function checkSelfReferral(partner, buyerEmail, cardFingerprint) {
  const norm = normalizeEmail(buyerEmail);
  if (norm && partner.email_norm && norm === partner.email_norm) return 'self_email';
  const fps = parseFingerprints(partner.card_fingerprints);
  if (cardFingerprint && fps.includes(cardFingerprint)) return 'self_card';
  return '';
}

async function detectBurstFlags(db, partnerId, ts) {
  const row = await db.prepare(
    'SELECT COUNT(*) AS n FROM partner_clicks WHERE partner_id = ? AND created_at >= ?'
  ).bind(partnerId, ts - 300).first();
  if (row && Number(row.n) >= 50) return 'click_burst';
  return '';
}

/**
 * Process Stripe webhook events for Handicapper Watchdog partner commissions.
 * Never throws into billing: errors are isolated.
 * Shared Stripe account guard: ignores any event not belonging to app === 'hwd' or lifetime plans.
 */
export async function onPartnerStripeEvent(env, deps, evt, ctx = {}) {
  if (!partnersEnabled(env)) return { skipped: 'disabled' };
  const db = env.PARTNERS_DB;
  const ts = nowSec(deps);
  if (!evt || !evt.id || !evt.type || !evt.data || !evt.data.object) return { skipped: 'malformed' };

  const already = await db.prepare('SELECT stripe_event_id FROM partner_processed_events WHERE stripe_event_id = ?').bind(evt.id).first();
  if (already) return { duplicate: true };

  const o = evt.data.object;
  const stripeGet = ctx.stripeGet || null;
  let result = { ignored: evt.type };

  try {
    if (evt.type === 'checkout.session.completed' || evt.type === 'checkout.session.async_payment_succeeded') {
      const md = o.metadata || {};
      if (md.app !== 'hwd') {
        result = { ignored: 'other_app' };
      } else if (o.mode !== 'subscription' || md.plan === 'lifetime') {
        result = { ignored: 'lifetime_excluded' };
      } else {
        const subId = typeof o.subscription === 'string' ? o.subscription : (o.subscription && o.subscription.id) || '';
        const customerId = typeof o.customer === 'string' ? o.customer : (o.customer && o.customer.id) || '';
        const buyerEmail = (o.customer_details && o.customer_details.email) || o.customer_email || '';
        const customCode = extractCustomCreatorCode(o);
        let partner = null, source = md.partner_source === 'code' ? 'code' : 'link', clickId = md.partner_click_id || '';
        // Typed Stripe custom_field creator_code overrides cookie attribution
        if (customCode && CODE_RE.test(customCode)) {
          const typedPartner = await db.prepare("SELECT * FROM partners WHERE code = ? COLLATE NOCASE AND status = 'active'").bind(customCode).first();
          if (typedPartner) {
            partner = typedPartner;
            source = 'code';
            clickId = '';
          }
        }
        if (!partner) {
          partner = await resolvePartnerByIdOrCode(db, md.partner_id, md.partner_code);
        }
        if (!partner || partner.status !== 'active' || !subId) {
          result = { skipped: 'no_active_partner' };
        } else {
          const fp = extractCardFingerprint(o) || String(ctx.cardFingerprint || '');
          const selfWhy = checkSelfReferral(partner, buyerEmail, fp);
          const flag = selfWhy ? selfWhy : await detectBurstFlags(db, partner.id, ts);
          const status = selfWhy ? 'blocked_self' : (flag ? 'flagged' : 'active');
          const existing = await db.prepare('SELECT id FROM partner_referrals WHERE subscription_id = ?').bind(subId).first();
          if (!existing) {
            await db.prepare(
              `INSERT INTO partner_referrals
                (id, partner_id, customer_id, subscription_id, buyer_account_id, buyer_email_norm, card_fingerprint, source, click_id, plan, status, flag_reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
            ).bind(
              'ref_' + randomId(12), partner.id, customerId, subId,
              String(o.client_reference_id || ''), normalizeEmail(buyerEmail), fp,
              source, clickId, md.plan || 'monthly', status, flag, ts
            ).run();
          }
          result = { linked: true, partner_id: partner.id, subscription_id: subId, status, source };
        }
      }
    } else if (evt.type === 'invoice.paid') {
      const subId = typeof o.subscription === 'string'
        ? o.subscription
        : (o.subscription && o.subscription.id)
          || (o.parent && o.parent.subscription_details && o.parent.subscription_details.subscription)
          || '';
      const subObj = ctx.subscription || (subId && stripeGet ? await stripeGet('subscriptions/' + subId).catch(() => null) : null);
      const subMd = (subObj && subObj.metadata) || (o.subscription_details && o.subscription_details.metadata) || (o.parent && o.parent.subscription_details && o.parent.subscription_details.metadata) || o.metadata || {};
      if (subMd.app && subMd.app !== 'hwd') {
        result = { ignored: 'other_app' };
      } else if (subMd.plan === 'lifetime' || !subId) {
        result = { ignored: 'not_recurring_sub' };
      } else {
        let referral = await db.prepare('SELECT * FROM partner_referrals WHERE subscription_id = ?').bind(subId).first();
        // Handle out-of-order invoice.paid arriving before checkout.session.completed
        if (!referral && (subMd.partner_id || subMd.partner_code)) {
          const p = await resolvePartnerByIdOrCode(db, subMd.partner_id, subMd.partner_code);
          if (p && p.status === 'active') {
            const buyerEmail = o.customer_email || (subObj && subObj.customer_email) || '';
            const fp = extractCardFingerprint(o) || String(ctx.cardFingerprint || '');
            const selfWhy = checkSelfReferral(p, buyerEmail, fp);
            const refId = 'ref_' + randomId(12);
            await db.prepare(
              `INSERT OR IGNORE INTO partner_referrals
                (id, partner_id, customer_id, subscription_id, buyer_account_id, buyer_email_norm, card_fingerprint, source, click_id, plan, status, flag_reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
            ).bind(
              refId, p.id, String(o.customer || ''), subId, '',
              normalizeEmail(buyerEmail), fp,
              subMd.partner_source === 'code' ? 'code' : 'link',
              subMd.partner_click_id || '', subMd.plan || 'monthly',
              selfWhy ? 'blocked_self' : 'active', selfWhy, ts
            ).run();
            referral = await db.prepare('SELECT * FROM partner_referrals WHERE subscription_id = ?').bind(subId).first();
          }
        }
        if (!referral) {
          result = { skipped: 'unattributed' };
        } else {
          const partner = await db.prepare('SELECT * FROM partners WHERE id = ?').bind(referral.partner_id).first();
          // Also inspect charge/payment_intent card fingerprint if newly available
          let fp = extractCardFingerprint(o) || String(ctx.cardFingerprint || '') || referral.card_fingerprint || '';
          const piId = typeof o.payment_intent === 'string' ? o.payment_intent : (o.payment_intent && o.payment_intent.id) || '';
          let chargeId = typeof o.charge === 'string' ? o.charge : (o.charge && o.charge.id) || '';
          if (!fp && piId && stripeGet) {
            const pi = await stripeGet('payment_intents/' + piId, { 'expand[0]': 'latest_charge' }).catch(() => null);
            if (pi) {
              fp = extractCardFingerprint(pi) || fp;
              if (!chargeId) chargeId = typeof pi.latest_charge === 'string' ? pi.latest_charge : (pi.latest_charge && pi.latest_charge.id) || '';
            }
          }
          const buyerEmail = o.customer_email || referral.buyer_email_norm || '';
          const selfWhy = partner ? checkSelfReferral(partner, buyerEmail, fp) : '';
          if (selfWhy && referral.status !== 'blocked_self') {
            await db.prepare("UPDATE partner_referrals SET status = 'blocked_self', flag_reason = ?, card_fingerprint = ? WHERE id = ?")
              .bind(selfWhy, fp, referral.id).run();
            referral.status = 'blocked_self';
          } else if (fp && !referral.card_fingerprint) {
            await db.prepare('UPDATE partner_referrals SET card_fingerprint = ? WHERE id = ?').bind(fp, referral.id).run();
          }

          const paidCents = Number(o.amount_paid || 0);
          const taxCents = Number(o.tax || 0);
          const netCents = Math.max(0, paidCents - taxCents);
          if (!partner || partner.status !== 'active') {
            result = { skipped: 'partner_inactive' };
          } else if (referral.status === 'blocked_self') {
            result = { blocked: 'self_referral', reason: selfWhy || referral.flag_reason };
          } else if (netCents <= 0) {
            result = { skipped: 'zero_amount' };
          } else {
            const dupInv = o.id ? await db.prepare("SELECT id FROM partner_ledger WHERE invoice_id = ? AND type = 'commission'").bind(o.id).first() : null;
            if (dupInv) {
              result = { duplicate: 'invoice_already_credited' };
            } else {
              const commissionCents = Math.round(netCents * COMMISSION_RATE);
              const paidAt = Number((o.status_transitions && o.status_transitions.paid_at) || evt.created || ts);
              const availableAt = paidAt + HOLDBACK_DAYS * DAY;
              await db.prepare(
                `INSERT INTO partner_ledger
                  (id, partner_id, referral_id, type, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at)
                 VALUES (?, ?, ?, 'commission', ?, ?, ?, ?, ?, ?, ?, ?, ?)`
              ).bind(
                'led_' + randomId(12), partner.id, referral.id, commissionCents,
                String(o.currency || 'usd').toLowerCase(), String(o.id || ''), piId, chargeId,
                evt.id, availableAt, `35% of ${netCents}c`, ts
              ).run();
              result = { credited_cents: commissionCents, available_at: availableAt, partner_id: partner.id };
            }
          }
        }
      }
    } else if (evt.type === 'charge.refunded') {
      const piId = typeof o.payment_intent === 'string' ? o.payment_intent : (o.payment_intent && o.payment_intent.id) || '';
      const chargeId = String(o.id || '');
      const orig = await findOriginalCommission(db, { chargeId, piId, invoiceId: typeof o.invoice === 'string' ? o.invoice : '' });
      if (!orig) {
        result = { skipped: 'no_commission_for_charge' };
      } else {
        const chargeAmount = Number(o.amount || 0);
        const totalRefunded = Number(o.amount_refunded || 0);
        if (chargeAmount <= 0 || totalRefunded <= 0) {
          result = { skipped: 'zero_refund' };
        } else {
          const targetReversal = totalRefunded >= chargeAmount
            ? orig.amount_cents
            : Math.min(orig.amount_cents, Math.round(orig.amount_cents * (totalRefunded / chargeAmount)));
          const prevRow = await db.prepare(
            "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM partner_ledger WHERE referral_id = ? AND type = 'refund' AND (charge_id = ? OR (payment_intent_id <> '' AND payment_intent_id = ?) OR (invoice_id <> '' AND invoice_id = ?))"
          ).bind(orig.referral_id, orig.charge_id || chargeId, orig.payment_intent_id || piId, orig.invoice_id || '').first();
          const alreadyReversed = Math.abs(Number(prevRow && prevRow.s || 0));
          const delta = Math.max(0, targetReversal - alreadyReversed);
          if (delta <= 0) {
            result = { skipped: 'already_reversed' };
          } else {
            await db.prepare(
              `INSERT INTO partner_ledger
                (id, partner_id, referral_id, type, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at)
               VALUES (?, ?, ?, 'refund', ?, ?, ?, ?, ?, ?, ?, ?, ?)`
            ).bind(
              'led_' + randomId(12), orig.partner_id, orig.referral_id, -delta, orig.currency,
              orig.invoice_id, orig.payment_intent_id || piId, orig.charge_id || chargeId,
              evt.id, ts, totalRefunded >= chargeAmount ? 'Full refund reversal' : `Partial refund (${totalRefunded}/${chargeAmount})`, ts
            ).run();
            result = { reversed_cents: delta, full: totalRefunded >= chargeAmount };
          }
        }
      }
    } else if (evt.type === 'charge.dispute.created') {
      const piId = typeof o.payment_intent === 'string' ? o.payment_intent : (o.payment_intent && o.payment_intent.id) || '';
      const chargeId = typeof o.charge === 'string' ? o.charge : (o.charge && o.charge.id) || '';
      const orig = await findOriginalCommission(db, { chargeId, piId, invoiceId: '' });
      if (!orig) {
        result = { skipped: 'no_commission_for_dispute' };
      } else {
        const netRow = await db.prepare(
          "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM partner_ledger WHERE referral_id = ? AND (charge_id = ? OR (payment_intent_id <> '' AND payment_intent_id = ?) OR (invoice_id <> '' AND invoice_id = ?))"
        ).bind(orig.referral_id, orig.charge_id || chargeId, orig.payment_intent_id || piId, orig.invoice_id || '').first();
        const remaining = Math.max(0, Number(netRow && netRow.s || 0));
        if (remaining > 0) {
          await db.prepare(
            `INSERT INTO partner_ledger
              (id, partner_id, referral_id, type, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at)
             VALUES (?, ?, ?, 'dispute_hold', ?, ?, ?, ?, ?, ?, ?, ?, ?)`
          ).bind(
            'led_' + randomId(12), orig.partner_id, orig.referral_id, -remaining, orig.currency,
            orig.invoice_id, orig.payment_intent_id || piId, orig.charge_id || chargeId,
            evt.id, ts, `Dispute ${o.id || ''} opened`, ts
          ).run();
          result = { dispute_held_cents: remaining };
        } else {
          result = { skipped: 'nothing_left_to_hold' };
        }
      }
    } else if (evt.type === 'charge.dispute.closed') {
      const piId = typeof o.payment_intent === 'string' ? o.payment_intent : (o.payment_intent && o.payment_intent.id) || '';
      const chargeId = typeof o.charge === 'string' ? o.charge : (o.charge && o.charge.id) || '';
      const orig = await findOriginalCommission(db, { chargeId, piId, invoiceId: '' });
      if (!orig) {
        result = { skipped: 'no_commission_for_dispute' };
      } else if (o.status === 'won') {
        const holdRow = await db.prepare(
          "SELECT COALESCE(SUM(amount_cents), 0) AS s FROM partner_ledger WHERE referral_id = ? AND type IN ('dispute_hold', 'dispute_won') AND (charge_id = ? OR (payment_intent_id <> '' AND payment_intent_id = ?) OR (invoice_id <> '' AND invoice_id = ?))"
        ).bind(orig.referral_id, orig.charge_id || chargeId, orig.payment_intent_id || piId, orig.invoice_id || '').first();
        const heldNet = Number(holdRow && holdRow.s || 0); // negative if currently held
        if (heldNet < 0) {
          const restore = Math.abs(heldNet);
          await db.prepare(
            `INSERT INTO partner_ledger
              (id, partner_id, referral_id, type, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at)
             VALUES (?, ?, ?, 'dispute_won', ?, ?, ?, ?, ?, ?, ?, ?, ?)`
          ).bind(
            'led_' + randomId(12), orig.partner_id, orig.referral_id, restore, orig.currency,
            orig.invoice_id, orig.payment_intent_id || piId, orig.charge_id || chargeId,
            evt.id, orig.available_at, `Dispute ${o.id || ''} won — restored`, ts
          ).run();
          result = { dispute_restored_cents: restore };
        } else {
          result = { skipped: 'no_active_hold' };
        }
      } else {
        await db.prepare(
          `INSERT INTO partner_ledger
            (id, partner_id, referral_id, type, amount_cents, currency, invoice_id, payment_intent_id, charge_id, stripe_event_id, available_at, note, created_at)
           VALUES (?, ?, ?, 'dispute_lost', 0, ?, ?, ?, ?, ?, ?, ?, ?)`
        ).bind(
          'led_' + randomId(12), orig.partner_id, orig.referral_id, orig.currency,
          orig.invoice_id, orig.payment_intent_id || piId, orig.charge_id || chargeId,
          evt.id, ts, `Dispute ${o.id || ''} closed (${o.status || 'lost'})`, ts
        ).run();
        result = { dispute_lost: true };
      }
    } else if (evt.type === 'customer.subscription.deleted') {
      const subId = String(o.id || '');
      if (subId) {
        const ref = await db.prepare('SELECT id, status, created_at FROM partner_referrals WHERE subscription_id = ?').bind(subId).first();
        if (ref && ref.status !== 'blocked_self') {
          const quickCancel = ts - Number(ref.created_at || ts) <= 35 * DAY && ts - Number(ref.created_at || ts) >= 25 * DAY;
          await db.prepare(
            "UPDATE partner_referrals SET status = 'canceled', canceled_at = ?, flag_reason = CASE WHEN flag_reason = '' AND ? = 1 THEN 'post_hold_cancel' ELSE flag_reason END WHERE id = ?"
          ).bind(ts, quickCancel ? 1 : 0, ref.id).run();
          result = { canceled_referral: ref.id };
        } else {
          result = { skipped: 'no_referral' };
        }
      }
    }

    await db.prepare(
      'INSERT OR IGNORE INTO partner_processed_events (stripe_event_id, event_type, created_at) VALUES (?, ?, ?)'
    ).bind(evt.id, evt.type, ts).run();
    return result;
  } catch (e) {
    console.warn('partner webhook error:', e && e.message);
    return { error: 'partner_webhook_failed' };
  }
}

async function findOriginalCommission(db, { chargeId, piId, invoiceId }) {
  if (chargeId) {
    const r = await db.prepare("SELECT * FROM partner_ledger WHERE charge_id = ? AND type = 'commission' LIMIT 1").bind(chargeId).first();
    if (r) return r;
  }
  if (piId) {
    const r = await db.prepare("SELECT * FROM partner_ledger WHERE payment_intent_id = ? AND type = 'commission' LIMIT 1").bind(piId).first();
    if (r) return r;
  }
  if (invoiceId) {
    const r = await db.prepare("SELECT * FROM partner_ledger WHERE invoice_id = ? AND type = 'commission' LIMIT 1").bind(invoiceId).first();
    if (r) return r;
  }
  return null;
}

// ---------- partner summary computation (strictly aggregate; zero buyer PII) ----------
async function partnerMetrics(db, partnerId, ts) {
  const clicksAll = await db.prepare('SELECT COUNT(*) AS n FROM partner_clicks WHERE partner_id = ?').bind(partnerId).first();
  const clicks30 = await db.prepare('SELECT COUNT(*) AS n FROM partner_clicks WHERE partner_id = ? AND created_at >= ?').bind(partnerId, ts - 30 * DAY).first();
  const refs = await db.prepare(
    `SELECT
       COUNT(*) FILTER (WHERE status <> 'blocked_self') AS signups,
       COUNT(*) FILTER (WHERE status IN ('active', 'flagged')) AS active_subs,
       COUNT(*) FILTER (WHERE status = 'canceled') AS canceled_subs,
       COUNT(*) FILTER (WHERE status = 'blocked_self') AS blocked_self,
       COUNT(*) FILTER (WHERE flag_reason <> '') AS flagged
     FROM partner_referrals WHERE partner_id = ?`
  ).bind(partnerId).first();
  const ledger = await db.prepare(
    `SELECT
       COALESCE(SUM(CASE WHEN payout_id IS NULL AND available_at > ? THEN amount_cents ELSE 0 END), 0) AS pending_cents,
       COALESCE(SUM(CASE WHEN payout_id IS NULL AND available_at <= ? THEN amount_cents ELSE 0 END), 0) AS payable_cents,
       COALESCE(SUM(CASE WHEN payout_id IS NOT NULL THEN amount_cents ELSE 0 END), 0) AS paid_cents,
       COALESCE(SUM(amount_cents), 0) AS lifetime_cents
     FROM partner_ledger WHERE partner_id = ?`
  ).bind(ts, ts, partnerId).first();
  const payouts = await db.prepare(
    'SELECT id, amount_cents, status, method, reference, paid_at FROM partner_payouts WHERE partner_id = ? ORDER BY paid_at DESC LIMIT 50'
  ).bind(partnerId).all();

  const payableRaw = Number(ledger && ledger.payable_cents || 0);
  return {
    clicks_total: Number(clicksAll && clicksAll.n || 0),
    clicks_30d: Number(clicks30 && clicks30.n || 0),
    signups: Number(refs && refs.signups || 0),
    active_subscribers: Number(refs && refs.active_subs || 0),
    canceled_subscribers: Number(refs && refs.canceled_subs || 0),
    pending_cents: Math.max(0, Number(ledger && ledger.pending_cents || 0)),
    payable_cents: Math.max(0, payableRaw),
    raw_payable_cents: payableRaw, // may be negative if a post-payout clawback occurred
    paid_cents: Number(ledger && ledger.paid_cents || 0),
    lifetime_cents: Number(ledger && ledger.lifetime_cents || 0),
    payouts: (payouts && payouts.results) || [],
    _flags: { blocked_self: Number(refs && refs.blocked_self || 0), flagged: Number(refs && refs.flagged || 0) }
  };
}

// ---------- HTTP route handler for /api/partners/* and /api/admin/partners/* ----------
export async function handlePartnerRoutes(req, env, deps, url, sendMail) {
  const path = url.pathname;
  if (!path.startsWith('/api/partners') && !path.startsWith('/api/admin/partners')) return null;
  if (!partnersEnabled(env)) return err(503, 'Partner program is currently disabled.');

  const db = env.PARTNERS_DB;
  const ts = nowSec(deps);
  const site = (env.SITE_URL || 'https://handicapperwatchdog.com').replace(/\/$/, '');

  // 1. Public click attribution -> sets 60-day signed first-party cookie
  if ((path === '/api/partners/click' && req.method === 'POST') || (path === '/api/partners/click' && req.method === 'GET')) {
    let code = url.searchParams.get('ref') || '';
    let landing = url.searchParams.get('landing') || '/';
    if (req.method === 'POST') {
      let body = {};
      try { body = await req.json(); } catch { body = {}; }
      code = String(body.ref || body.code || code || '').trim();
      landing = String(body.landing || landing || '/').slice(0, 200);
    }
    code = String(code || '').trim();
    if (!CODE_RE.test(code)) return json({ ok: false, attributed: false });
    const partner = await db.prepare("SELECT id, code FROM partners WHERE code = ? COLLATE NOCASE AND status = 'active'").bind(code).first();
    if (!partner) return json({ ok: false, attributed: false });
    const ip = req.headers.get('cf-connecting-ip') || req.headers.get('x-forwarded-for') || '';
    const ua = req.headers.get('user-agent') || '';
    const ipHash = ip ? (await sha256Hex('hwd-ip:' + ip)).slice(0, 24) : '';
    const visHash = (await sha256Hex('hwd-vis:' + ip + '|' + ua)).slice(0, 24);
    const clickId = 'clk_' + randomId(12);
    await db.prepare(
      'INSERT INTO partner_clicks (id, partner_id, code, landing_path, visitor_hash, ip_hash, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)'
    ).bind(clickId, partner.id, partner.code, landing, visHash, ipHash, ts).run();

    const cookieVal = await makeRefCookieValue(env, {
      partner_id: partner.id, code: partner.code, click_id: clickId, exp: ts + COOKIE_DAYS * DAY
    });
    const setCookie = `hwd_ref=${encodeURIComponent(cookieVal)}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${COOKIE_DAYS * DAY}${cookieDomainAttr(env)}`;
    return json({ ok: true, attributed: true, code: partner.code }, 200, { 'set-cookie': setCookie });
  }

  // 2. Public code validation (non-discount creator code box on pricing page)
  if (path === '/api/partners/validate' && req.method === 'GET') {
    const code = String(url.searchParams.get('code') || '').trim();
    if (!CODE_RE.test(code)) return json({ valid: false });
    const partner = await db.prepare("SELECT code, name FROM partners WHERE code = ? COLLATE NOCASE AND status = 'active'").bind(code).first();
    return json(partner ? { valid: true, code: partner.code } : { valid: false });
  }

  // 2b. Public self-serve partner application -> creates status='pending' for owner review
  if (path === '/api/partners/apply' && req.method === 'POST') {
    let body = {};
    try { body = await req.json(); } catch { return err(400, 'Bad request.'); }
    // Silent honeypot trap for bots
    if (body.website && String(body.website).trim()) {
      return json({ ok: true, message: 'Application received. We will email you once reviewed.' });
    }
    const ip = req.headers.get('cf-connecting-ip') || 'local';
    if (!allowApplyAttempt('ip:' + ip, ts)) return err(429, 'Too many applications from this connection. Please try again later.');
    const name = String(body.name || '').trim().slice(0, 80);
    const email = String(body.email || '').trim().toLowerCase();
    const platform = String(body.platform || 'Other').trim().slice(0, 40);
    const channelUrl = String(body.channel_url || '').trim().slice(0, 200);
    const audience = String(body.audience_size || '').trim().slice(0, 40);
    const country = String(body.country || 'US').trim().toUpperCase().slice(0, 8) || 'US';
    if (name.length < 2 || !VALID_EMAIL(email)) return err(400, 'Enter your name and a valid email address.');
    if (channelUrl && !/^https?:\/\/[^\s<>"']{4,200}$/i.test(channelUrl)) return err(400, 'Channel URL must start with https://');
    const norm = normalizeEmail(email);
    const dupEmail = await db.prepare('SELECT id, status FROM partners WHERE email_norm = ?').bind(norm).first();
    if (dupEmail) return err(409, 'An application or partner account with that email already exists. Use Sign In if already approved.');
    let code = deriveCode(name, body.desired_code);
    const dupCode = await db.prepare('SELECT id FROM partners WHERE code = ? COLLATE NOCASE').bind(code).first();
    if (dupCode) code = deriveCode(name + Math.floor(10 + Math.random() * 89), '');
    const id = 'prt_' + randomId(12);
    const summary = `${platform}${audience ? ' (' + audience + ')' : ''}${channelUrl ? ' · ' + channelUrl : ''}`.slice(0, 120);
    await db.prepare(
      `INSERT INTO partners (id, code, name, email, email_norm, status, country, tax_form_status, payout_method_ref, card_fingerprints, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, 'pending', ?, 'missing', ?, '[]', ?, ?)`
    ).bind(id, code, name, email, norm, country, summary, ts, ts).run();
    await writeAudit(env, 'public_apply', 'partner.apply', id, null, { code, name, email, platform, channel_url: channelUrl, audience, country }, ts);
    const owner = (env.PURCHASE_NOTIFY_EMAIL || 'contact@handicapperwatchdog.com').trim();
    await sendMail(env, deps, owner,
      `New Watchdog Partner Application: ${name} (${code})`,
      `Name: ${name}\nEmail: ${email}\nPlatform: ${platform}\nAudience: ${audience || 'not listed'}\nChannel: ${channelUrl || 'not listed'}\nCountry: ${country}\nRequested Code: ${code}\n\nReview and approve here: ${site}/partners/#admin`
    ).catch(() => null);
    return json({ ok: true, id, code, status: 'pending', message: 'Application received! We review creators within 24 hours and will email your sign-in link once approved.' }, 201);
  }

  // 3. Passwordless magic-link partner login (15-min TTL, one-use, SHA-256 hashed, rate-limited)
  if (path === '/api/partners/login' && req.method === 'POST') {
    let body = {};
    try { body = await req.json(); } catch { return err(400, 'Bad request.'); }
    const email = String(body.email || '').trim().toLowerCase();
    if (!VALID_EMAIL(email)) return err(400, 'Enter a valid email address.');
    const ip = req.headers.get('cf-connecting-ip') || 'local';
    if (!allowLoginAttempt('email:' + email, ts) || !allowLoginAttempt('ip:' + ip, ts)) {
      return err(429, 'Too many sign-in requests. Try again in 15 minutes.');
    }
    const partner = await db.prepare("SELECT id, email, name, status FROM partners WHERE email = ? COLLATE NOCASE").bind(email).first();
    // Do not leak whether an email is registered
    if (!partner || partner.status === 'paused') {
      return json({ ok: true, message: 'If that email has an active partner account, a sign-in link has been sent.' });
    }
    const rawToken = randomId(32);
    const tokenHash = await sha256Hex(rawToken);
    await db.prepare(
      'INSERT INTO partner_login_tokens (token_hash, partner_id, expires_at, used_at, created_at) VALUES (?, ?, ?, NULL, ?)'
    ).bind(tokenHash, partner.id, ts + LOGIN_TTL, ts).run();
    const link = `${site}/partners/?token=${encodeURIComponent(rawToken)}`;
    await sendMail(env, deps, partner.email,
      'Your Handicapper Watchdog Partner sign-in link',
      `Use this one-time link to open your Handicapper Watchdog Partner dashboard:\n\n${link}\n\nThis link expires in 15 minutes and can only be used once. If you did not request it, ignore this email.`
    );
    return json({ ok: true, message: 'If that email has an active partner account, a sign-in link has been sent.' });
  }

  if (path === '/api/partners/login/verify' && req.method === 'POST') {
    let body = {};
    try { body = await req.json(); } catch { return err(400, 'Bad request.'); }
    const rawToken = String(body.token || '').trim();
    if (!rawToken || rawToken.length < 20) return err(400, 'Invalid or expired sign-in link.');
    const tokenHash = await sha256Hex(rawToken);
    const row = await db.prepare('SELECT token_hash, partner_id, expires_at, used_at FROM partner_login_tokens WHERE token_hash = ?').bind(tokenHash).first();
    if (!row || row.used_at != null || Number(row.expires_at) < ts) {
      return err(400, 'That sign-in link has expired or was already used.');
    }
    const upd = await db.prepare('UPDATE partner_login_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL').bind(ts, tokenHash).run();
    if (upd && upd.meta && Number(upd.meta.changes) === 0) {
      return err(400, 'That sign-in link was already used.');
    }
    const partner = await db.prepare('SELECT * FROM partners WHERE id = ?').bind(row.partner_id).first();
    if (!partner || partner.status === 'paused') return err(403, 'Partner account is not active.');
    return json({ ok: true, partner: { id: partner.id, code: partner.code, name: partner.name, status: partner.status } }, 200, {
      'set-cookie': await makePartnerSessionCookie(env, partner.id, deps)
    });
  }

  if (path === '/api/partners/logout' && req.method === 'POST') {
    return json({ ok: true }, 200, {
      'set-cookie': `hwd_p=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0${cookieDomainAttr(env)}`
    });
  }

  // 4. Authenticated Creator Partner Dashboard (strictly zero customer PII)
  if (path === '/api/partners/me' && req.method === 'GET') {
    const partner = await readPartnerSession(req, env, deps);
    if (!partner) return err(401, 'Sign in to Handicapper Watchdog Partners.');
    const m = await partnerMetrics(db, partner.id, ts);
    return json({
      partner: {
        id: partner.id,
        code: partner.code,
        name: partner.name,
        email: partner.email,
        status: partner.status,
        country: partner.country,
        tax_form_status: partner.tax_form_status,
        referral_url: `${site}/?ref=${encodeURIComponent(partner.code)}`,
        commission_rate: COMMISSION_RATE,
        holdback_days: HOLDBACK_DAYS
      },
      stats: {
        clicks_total: m.clicks_total,
        clicks_30d: m.clicks_30d,
        signups: m.signups,
        active_subscribers: m.active_subscribers,
        canceled_subscribers: m.canceled_subscribers,
        pending_cents: m.pending_cents,
        payable_cents: m.payable_cents,
        paid_cents: m.paid_cents,
        lifetime_cents: m.lifetime_cents
      },
      payouts: m.payouts
    }, 200, { 'cache-control': 'private, no-store' });
  }

  // 5. Admin Partner & Payout Management (/api/admin/partners/*)
  if (path.startsWith('/api/admin/partners')) {
    if (!checkAdminAuth(req, env)) return err(401, 'Admin authorization required.');
    const actor = req.headers.get('x-admin-actor') || 'owner';

    if (path === '/api/admin/partners' && req.method === 'GET') {
      const list = await db.prepare('SELECT * FROM partners ORDER BY created_at DESC').all();
      const out = [];
      for (const p of (list && list.results) || []) {
        const m = await partnerMetrics(db, p.id, ts);
        out.push({
          id: p.id, code: p.code, name: p.name, email: p.email, status: p.status,
          country: p.country, tax_form_status: p.tax_form_status, payout_method_ref: p.payout_method_ref,
          clicks_total: m.clicks_total, signups: m.signups, active_subscribers: m.active_subscribers,
          pending_cents: m.pending_cents, payable_cents: m.payable_cents, raw_payable_cents: m.raw_payable_cents,
          paid_cents: m.paid_cents, blocked_self: m._flags.blocked_self, flagged: m._flags.flagged,
          created_at: p.created_at
        });
      }
      return json({ partners: out });
    }

    if (path === '/api/admin/partners' && req.method === 'POST') {
      let body = {};
      try { body = await req.json(); } catch { return err(400, 'Bad JSON.'); }
      const code = String(body.code || '').trim();
      const name = String(body.name || '').trim().slice(0, 80);
      const email = String(body.email || '').trim().toLowerCase();
      const status = ['pending', 'active', 'paused'].includes(body.status) ? body.status : 'active';
      const country = String(body.country || 'US').trim().toUpperCase().slice(0, 8);
      const taxStatus = ['missing', 'w9', 'w8ben'].includes(body.tax_form_status) ? body.tax_form_status : 'missing';
      const payoutRef = String(body.payout_method_ref || '').trim().slice(0, 120);
      const fps = Array.isArray(body.card_fingerprints) ? body.card_fingerprints.map((x) => String(x || '').trim()).filter(Boolean) : [];
      if (!CODE_RE.test(code)) return err(400, 'Code must be 3-32 alphanumeric/dash/underscore characters.');
      if (!name || !VALID_EMAIL(email)) return err(400, 'Valid name and email are required.');
      const norm = normalizeEmail(email);
      const dup = await db.prepare('SELECT id FROM partners WHERE code = ? COLLATE NOCASE OR email_norm = ?').bind(code, norm).first();
      if (dup) return err(409, 'A partner with that code or email already exists.');
      const id = 'prt_' + randomId(12);
      await db.prepare(
        `INSERT INTO partners (id, code, name, email, email_norm, status, country, tax_form_status, payout_method_ref, card_fingerprints, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      ).bind(id, code, name, email, norm, status, country, taxStatus, payoutRef, JSON.stringify(fps), ts, ts).run();
      await writeAudit(env, actor, 'partner.create', id, null, { code, name, email, status, country, tax_form_status: taxStatus }, ts);
      return json({ ok: true, id, code, status, referral_url: `${site}/?ref=${encodeURIComponent(code)}` }, 201);
    }

    const statusMatch = /^\/api\/admin\/partners\/([A-Za-z0-9_-]+)\/status$/.exec(path);
    if (statusMatch && req.method === 'POST') {
      const pid = statusMatch[1];
      let body = {};
      try { body = await req.json(); } catch { return err(400, 'Bad JSON.'); }
      const before = await db.prepare('SELECT * FROM partners WHERE id = ?').bind(pid).first();
      if (!before) return err(404, 'Partner not found.');
      const nextStatus = ['pending', 'active', 'paused'].includes(body.status) ? body.status : before.status;
      const nextTax = ['missing', 'w9', 'w8ben'].includes(body.tax_form_status) ? body.tax_form_status : before.tax_form_status;
      const nextPayoutRef = typeof body.payout_method_ref === 'string' ? body.payout_method_ref.trim().slice(0, 120) : before.payout_method_ref;
      const nextFps = Array.isArray(body.card_fingerprints)
        ? JSON.stringify(body.card_fingerprints.map((x) => String(x || '').trim()).filter(Boolean))
        : before.card_fingerprints;
      await db.prepare(
        'UPDATE partners SET status = ?, tax_form_status = ?, payout_method_ref = ?, card_fingerprints = ?, updated_at = ? WHERE id = ?'
      ).bind(nextStatus, nextTax, nextPayoutRef, nextFps, ts, pid).run();
      await writeAudit(env, actor, 'partner.update', pid,
        { status: before.status, tax_form_status: before.tax_form_status, payout_method_ref: before.payout_method_ref },
        { status: nextStatus, tax_form_status: nextTax, payout_method_ref: nextPayoutRef }, ts);
      return json({ ok: true, id: pid, status: nextStatus, tax_form_status: nextTax });
    }

    if (path === '/api/admin/partners/payouts/export.csv' && req.method === 'GET') {
      const list = await db.prepare('SELECT * FROM partners ORDER BY code ASC').all();
      const lines = ['partner_id,code,name,email,country,tax_form_status,payout_method_ref,payable_usd,payable_cents,ready_to_pay'];
      for (const p of (list && list.results) || []) {
        const m = await partnerMetrics(db, p.id, ts);
        if (m.payable_cents <= 0) continue;
        const ready = p.status === 'active' && p.tax_form_status !== 'missing' ? 'yes' : 'hold_tax_or_status';
        lines.push([
          p.id, p.code, p.name, p.email, p.country, p.tax_form_status, p.payout_method_ref || '',
          (m.payable_cents / 100).toFixed(2), m.payable_cents, ready
        ].map(csvEscape).join(','));
      }
      await writeAudit(env, actor, 'payouts.export_csv', 'all', null, { rows: lines.length - 1 }, ts);
      return new Response(lines.join('\n') + '\n', {
        status: 200,
        headers: {
          'content-type': 'text/csv; charset=utf-8',
          'content-disposition': 'attachment; filename="watchdog-partner-payouts.csv"',
          'cache-control': 'no-store'
        }
      });
    }

    if (path === '/api/admin/partners/payouts/mark-paid' && req.method === 'POST') {
      let body = {};
      try { body = await req.json(); } catch { return err(400, 'Bad JSON.'); }
      const pid = String(body.partner_id || '').trim();
      const method = String(body.method || 'manual').trim().slice(0, 40);
      const reference = String(body.reference || '').trim().slice(0, 120);
      if (!pid || !reference) return err(400, 'partner_id and payout reference are required.');
      const partner = await db.prepare('SELECT * FROM partners WHERE id = ?').bind(pid).first();
      if (!partner) return err(404, 'Partner not found.');
      if (partner.tax_form_status === 'missing') return err(409, 'Collect W-9 or W-8BEN before marking a payout paid.');
      const m = await partnerMetrics(db, pid, ts);
      if (m.raw_payable_cents <= 0) return err(409, 'No positive payable balance is ready for this partner.');
      const payoutId = 'pay_' + randomId(12);
      await db.prepare(
        "INSERT INTO partner_payouts (id, partner_id, amount_cents, status, method, reference, paid_at, created_at) VALUES (?, ?, ?, 'paid', ?, ?, ?, ?)"
      ).bind(payoutId, pid, m.raw_payable_cents, method, reference, ts, ts).run();
      await db.prepare(
        'UPDATE partner_ledger SET payout_id = ? WHERE partner_id = ? AND payout_id IS NULL AND available_at <= ?'
      ).bind(payoutId, pid, ts).run();
      await writeAudit(env, actor, 'payout.mark_paid', payoutId, { payable_cents: m.raw_payable_cents }, { partner_id: pid, method, reference }, ts);
      return json({ ok: true, payout_id: payoutId, partner_id: pid, amount_cents: m.raw_payable_cents, reference });
    }

    if (path === '/api/admin/partners/tax-summary.csv' && req.method === 'GET') {
      const year = Number(url.searchParams.get('year')) || new Date(ts * 1000).getUTCFullYear();
      const start = Math.floor(Date.UTC(year, 0, 1) / 1000);
      const end = Math.floor(Date.UTC(year + 1, 0, 1) / 1000);
      const rows = await db.prepare(
        `SELECT p.id, p.code, p.name, p.email, p.country, p.tax_form_status, COALESCE(SUM(po.amount_cents), 0) AS total_cents
         FROM partners p
         LEFT JOIN partner_payouts po ON po.partner_id = p.id AND po.status = 'paid' AND po.paid_at >= ? AND po.paid_at < ?
         GROUP BY p.id HAVING total_cents > 0 ORDER BY total_cents DESC`
      ).bind(start, end).all();
      const lines = ['year,partner_id,code,name,email,country,tax_form_status,paid_usd,paid_cents,requires_1099_nec'];
      for (const r of (rows && rows.results) || []) {
        const needs1099 = r.country === 'US' && Number(r.total_cents) >= IRS_1099_THRESHOLD_CENTS ? 'yes' : 'no';
        lines.push([
          year, r.id, r.code, r.name, r.email, r.country, r.tax_form_status,
          (Number(r.total_cents) / 100).toFixed(2), Number(r.total_cents), needs1099
        ].map(csvEscape).join(','));
      }
      return new Response(lines.join('\n') + '\n', {
        status: 200,
        headers: {
          'content-type': 'text/csv; charset=utf-8',
          'content-disposition': `attachment; filename="watchdog-partners-tax-${year}.csv"`,
          'cache-control': 'no-store'
        }
      });
    }

    if (path === '/api/admin/partners/audit' && req.method === 'GET') {
      const rows = await db.prepare('SELECT * FROM partner_audit_log ORDER BY created_at DESC LIMIT 100').all();
      return json({ audit: (rows && rows.results) || [] });
    }
  }

  return err(404, 'Not found.');
}
