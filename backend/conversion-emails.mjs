// HWD_CONV_EMAILS: Abandoned-checkout and Watchdog Pro conversion recovery flows.
// STRICTLY DISABLED BY DEFAULT (requires env.HWD_CONV_EMAILS === 'on' to send live mail).
// Zero discounts, strict brand isolation (Handicapper Watchdog only), signed one-click
// unsubscribe, permanent per-step duplicate prevention, and active/lifetime Pro suppression.

const HOUR = 3600 * 1000;
const DAY = 86400;
const MAX_PER_RUN = 25;

export const CONV_STEPS = [
  {
    step: 'abandoned_1h',
    event: 'conv_abandoned_1h',
    afterPrevStep: null,
    minHours: 1,
    maxHours: 24,
  },
  {
    step: 'abandoned_24h',
    event: 'conv_abandoned_24h',
    afterPrevStep: 'abandoned_1h',
    minHours: 24,
    maxHours: 72,
  },
  {
    step: 'abandoned_72h',
    event: 'conv_abandoned_72h',
    afterPrevStep: 'abandoned_24h',
    minHours: 72,
    maxHours: 168,
  },
];

export function convEmailsEnabled(env) {
  return String((env && env.HWD_CONV_EMAILS) || '').trim().toLowerCase() === 'on';
}

export function normalizeEmail(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s || s.length > 254 || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s)) return '';
  return s;
}

export function isSuppressedAddress(env, email) {
  const e = normalizeEmail(email);
  if (!e) return true;
  if (e.startsWith('qa-') || e.includes('+qa') || e.endsWith('@example.com') || e.endsWith('@example.org') || e.endsWith('@invalid')) {
    return true;
  }
  const from = normalizeEmail(env && env.MAIL_FROM);
  if (from && e === from) return true;
  const owner = normalizeEmail(env && env.PURCHASE_NOTIFY_EMAIL);
  if (owner && e === owner) return true;
  return false;
}

async function signUnsubToken(env, email) {
  const secret = String((env && (env.SESSION_SECRET || env.HWD_PRO_KEY || env.ALERTS_TOKEN)) || 'hwd-conv-dev-secret');
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode('convunsub:' + email));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, '0')).join('').slice(0, 32);
}

export async function makeUnsubUrl(env, email) {
  const e = normalizeEmail(email);
  const api = (env && env.API_URL) || 'https://api.handicapperwatchdog.com';
  const tok = await signUnsubToken(env, e);
  return `${api}/api/conv-emails/unsub?e=${encodeURIComponent(e)}&t=${tok}`;
}

export async function verifyUnsubToken(env, email, tok) {
  const e = normalizeEmail(email);
  if (!e || !tok || typeof tok !== 'string') return false;
  const expected = await signUnsubToken(env, e);
  if (expected.length !== tok.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= expected.charCodeAt(i) ^ tok.charCodeAt(i);
  return diff === 0;
}

export async function recordCheckoutIntent(env, { email, plan, sessionId, src, nowMs = Date.now() }) {
  const e = normalizeEmail(email);
  if (!e || !env || !env.KV) return false;
  const key = 'convchk:' + e;
  const existingRaw = await env.KV.get(key);
  const existing = existingRaw ? JSON.parse(existingRaw) : null;
  const rec = {
    email: e,
    plan: plan === 'lifetime' || plan === 'annual' ? plan : 'monthly',
    sessionId: sessionId || (existing && existing.sessionId) || null,
    src: src || (existing && existing.src) || 'pricing',
    startedAt: (existing && existing.startedAt) || nowMs,
    updatedAt: nowMs,
    expiredAt: existing ? existing.expiredAt || null : null,
  };
  await env.KV.put(key, JSON.stringify(rec), { expirationTtl: 14 * DAY });
  return true;
}

export async function markCheckoutExpired(env, { email, plan, sessionId, nowMs = Date.now() }) {
  const e = normalizeEmail(email);
  if (!e || !env || !env.KV) return false;
  const key = 'convchk:' + e;
  const existingRaw = await env.KV.get(key);
  const existing = existingRaw ? JSON.parse(existingRaw) : null;
  const rec = {
    email: e,
    plan: plan === 'lifetime' || plan === 'annual' ? plan : (existing && existing.plan) || 'monthly',
    sessionId: sessionId || (existing && existing.sessionId) || null,
    src: (existing && existing.src) || 'stripe_expired',
    startedAt: (existing && existing.startedAt) || nowMs,
    updatedAt: nowMs,
    expiredAt: nowMs,
  };
  await env.KV.put(key, JSON.stringify(rec), { expirationTtl: 14 * DAY });
  return true;
}

export async function clearCheckoutIntent(env, email) {
  const e = normalizeEmail(email);
  if (!e || !env || !env.KV) return false;
  await env.KV.delete('convchk:' + e);
  return true;
}

export async function unsubscribeConversionEmail(env, email, nowMs = Date.now()) {
  const e = normalizeEmail(email);
  if (!e || !env || !env.KV) return false;
  await env.KV.put('convunsub:' + e, JSON.stringify({ at: new Date(nowMs).toISOString() }), { expirationTtl: 400 * DAY });
  await env.KV.delete('convchk:' + e);
  return true;
}

export function buildConversionEmailContent(step, { plan = 'monthly', siteUrl = 'https://handicapperwatchdog.com', unsubUrl }) {
  const chosenPlan = plan === 'lifetime' || plan === 'annual' ? plan : 'monthly';
  const resumeUrl = `${siteUrl}/pricing.html?plan=${encodeURIComponent(chosenPlan)}&src=email_${step}`;
  const boardUrl = `${siteUrl}/betting-board.html?src=email_${step}`;
  const rankingsUrl = `${siteUrl}/cappers.html?src=email_${step}`;

  const footer = [
    '',
    'Records are past graded results from public posts, not predictions or guarantees.',
    'Handicapper Watchdog',
    `Stop checkout reminders: ${unsubUrl}`,
  ].join('\n');

  if (step === 'abandoned_1h') {
    const planText = chosenPlan === 'lifetime'
      ? 'Founding Lifetime ($499 once, no renewals)'
      : 'Watchdog Pro Monthly ($49.99/month, cancel anytime)';
    return {
      subject: 'Your Watchdog Pro checkout is ready whenever you are',
      text: [
        'You started checking out for Watchdog Pro on Handicapper Watchdog and left before finishing.',
        '',
        `Selected plan: ${planText}`,
        `Finish checkout in one click: ${resumeUrl}`,
        '',
        'What unlocks immediately after Stripe checkout:',
        '- The Live Betting Board updated every 60 seconds with pending picks from tracked handicappers beside their graded units and ROI.',
        '- Full pick logs and drilldowns behind every handicapper profile so you can verify every win and loss yourself.',
        '- Optional daily morning summary and follow alerts.',
        '',
        'No password required — you sign in with a one-tap link right after checkout.',
        footer,
      ].join('\n'),
    };
  }

  if (step === 'abandoned_24h') {
    return {
      subject: 'See the live betting board behind Watchdog Pro',
      text: [
        'Quick follow-up from Handicapper Watchdog in case you got pulled away yesterday.',
        '',
        'Most pick sellers only screenshot their best week. Watchdog grades every public pick from 6,000+ tracked handicappers on the final score, wins and losses alike.',
        '',
        `Preview today's live game counts: ${boardUrl}`,
        `Browse public graded rankings: ${rankingsUrl}`,
        `Unlock full pending picks & pick logs: ${resumeUrl}`,
        '',
        'Full-price transparent plans ($49.99/month cancel anytime, or $499 one-time Lifetime). No hidden trials or surprise renewals.',
        footer,
      ].join('\n'),
    };
  }

  if (step === 'abandoned_72h') {
    return {
      subject: 'Final reminder: Monthly ($49.99) or Lifetime ($499 once) on Watchdog Pro',
      text: [
        'This is our final reminder about your unfinished Watchdog Pro checkout — we will not email you again about it.',
        '',
        'Two straightforward options:',
        '- Monthly: $49.99/month, cancel anytime in Manage billing.',
        '- Lifetime: $499 once (saves $100.88 vs. 12 months of monthly, zero renewals ever).',
        '',
        `Resume Watchdog Pro checkout: ${resumeUrl}`,
        footer,
      ].join('\n'),
    };
  }

  throw new Error('Unknown conversion email step: ' + step);
}

/**
 * Evaluate and optionally send due abandoned-checkout recovery emails.
 * Strictly honors `convEmailsEnabled(env)`: when HWD_CONV_EMAILS !== 'on' (or dryRun=true),
 * ZERO external emails are sent and ZERO sent-dedup keys are mutated, returning full preview receipts.
 */
export async function runConversionRecovery(env, deps, {
  dryRun = false,
  nowMs = Date.now(),
  accountByEmail,
  entitlement,
  hasBillableStripeSub,
  sendMail,
  withPostal,
} = {}) {
  const liveEnabled = convEmailsEnabled(env);
  const effectiveDryRun = Boolean(dryRun || !liveEnabled);
  const siteUrl = (env && env.SITE_URL) || 'https://handicapperwatchdog.com';
  const result = {
    ok: true,
    enabled: liveEnabled,
    dryRun: effectiveDryRun,
    checked: 0,
    eligible: [],
    sent: [],
    suppressed: [],
    errors: [],
  };

  if (!env || !env.KV) return result;

  let cursor;
  const candidates = [];
  do {
    const page = await env.KV.list({ prefix: 'convchk:', cursor });
    for (const k of page.keys || []) {
      const raw = await env.KV.get(k.name);
      if (!raw) continue;
      try {
        candidates.push(JSON.parse(raw));
      } catch {
        /* ignore malformed entry */
      }
      if (candidates.length >= MAX_PER_RUN * 4) break;
    }
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor && candidates.length < MAX_PER_RUN * 4);

  candidates.sort((a, b) => (a.startedAt || 0) - (b.startedAt || 0));

  for (const cand of candidates) {
    if (result.sent.length + result.eligible.length >= MAX_PER_RUN) break;
    result.checked++;
    const email = normalizeEmail(cand.email);
    if (isSuppressedAddress(env, email)) {
      result.suppressed.push({ email, reason: 'internal_or_invalid' });
      continue;
    }
    if (await env.KV.get('convunsub:' + email)) {
      result.suppressed.push({ email, reason: 'unsubscribed' });
      continue;
    }

    // Suppress active / lifetime subscribers
    let acct = null;
    try {
      acct = accountByEmail ? await accountByEmail(env, email, false) : null;
    } catch {
      acct = null;
    }
    if (acct && entitlement && entitlement(acct).pro) {
      result.suppressed.push({ email, reason: 'already_subscribed' });
      if (!effectiveDryRun) await clearCheckoutIntent(env, email);
      continue;
    }
    if (hasBillableStripeSub && await hasBillableStripeSub(env, deps, email, acct)) {
      result.suppressed.push({ email, reason: 'active_stripe_sub' });
      if (!effectiveDryRun) await clearCheckoutIntent(env, email);
      continue;
    }

    // Find the first eligible unsent step in sequence
    let chosenStep = null;
    for (const cfg of CONV_STEPS) {
      const sentKey = `convsent:${cfg.step}:${email}`;
      const alreadySent = await env.KV.get(sentKey);
      if (alreadySent) continue;

      let anchorMs = cand.expiredAt || cand.startedAt || 0;
      if (cfg.afterPrevStep) {
        const prevRaw = await env.KV.get(`convsent:${cfg.afterPrevStep}:${email}`);
        if (!prevRaw) break; // prior step not yet sent
        const prevTs = Number(prevRaw);
        if (!Number.isFinite(prevTs) || prevTs <= 0) break;
        anchorMs = prevTs;
      }
      const ageHours = (nowMs - anchorMs) / HOUR;
      if (ageHours >= cfg.minHours && ageHours <= cfg.maxHours) {
        chosenStep = cfg;
      }
      break; // evaluate only the next unsent step in the sequence
    }

    if (!chosenStep) {
      result.suppressed.push({ email, reason: 'outside_window_or_complete' });
      continue;
    }

    const unsubUrl = await makeUnsubUrl(env, email);
    const msg = buildConversionEmailContent(chosenStep.step, {
      plan: cand.plan,
      siteUrl,
      unsubUrl,
    });
    const finalText = withPostal ? withPostal(env, msg.text, false) : msg.text;
    const headers = {
      'List-Unsubscribe': `<${unsubUrl}>`,
      'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    };

    if (effectiveDryRun) {
      result.eligible.push({
        email,
        step: chosenStep.step,
        plan: cand.plan,
        subject: msg.subject,
        unsubUrl,
      });
      continue;
    }

    try {
      const ok = await sendMail(env, deps, email, msg.subject, finalText, null, headers);
      if (!ok) {
        result.errors.push({ email, step: chosenStep.step, error: 'mail_provider_rejected' });
        continue;
      }
      await env.KV.put(`convsent:${chosenStep.step}:${email}`, String(nowMs), { expirationTtl: 400 * DAY });
      result.sent.push({ email, step: chosenStep.step, plan: cand.plan, subject: msg.subject });
    } catch (e) {
      result.errors.push({ email, step: chosenStep.step, error: String((e && e.message) || e) });
    }
  }

  return result;
}
