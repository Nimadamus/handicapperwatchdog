import assert from 'node:assert/strict';
import {
  CONV_STEPS,
  convEmailsEnabled,
  recordCheckoutIntent,
  markCheckoutExpired,
  clearCheckoutIntent,
  unsubscribeConversionEmail,
  makeUnsubUrl,
  verifyUnsubToken,
  buildConversionEmailContent,
  runConversionRecovery,
} from './conversion-emails.mjs';
import { handle } from './core.mjs';

function makeKV() {
  const map = new Map();
  return {
    _map: map,
    async get(k) { return map.has(k) ? map.get(k) : null; },
    async put(k, v) { map.set(k, String(v)); },
    async delete(k) { map.delete(k); },
    async list({ prefix = '' } = {}) {
      const keys = [...map.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name }));
      return { keys, list_complete: true };
    },
  };
}

function makeEnv(extra = {}) {
  return {
    KV: makeKV(),
    SESSION_SECRET: 'test-session-secret-0123456789abcdef',
    ALERTS_TOKEN: 'test-alerts-token-999',
    SITE_URL: 'https://handicapperwatchdog.com',
    API_URL: 'https://api.handicapperwatchdog.com',
    MAIL_FROM: 'alerts@handicapperwatchdog.com',
    MAIL_POSTAL: 'Handicapper Watchdog, PO Box 123, Austin TX',
    ...extra,
  };
}

async function runTests() {
  const HOUR = 3600 * 1000;
  const t0 = Date.parse('2026-12-30T10:00:00Z');

  // 1. Default OFF: HWD_CONV_EMAILS unset or off NEVER sends live mail
  {
    const env = makeEnv();
    assert.equal(convEmailsEnabled(env), false);
    assert.equal(convEmailsEnabled(makeEnv({ HWD_CONV_EMAILS: 'off' })), false);
    assert.equal(convEmailsEnabled(makeEnv({ HWD_CONV_EMAILS: 'on' })), true);

    await recordCheckoutIntent(env, { email: 'buyer@gmail.com', plan: 'monthly', sessionId: 'cs_test_1', nowMs: t0 });
    const sentLog = [];
    const res = await runConversionRecovery(env, {}, {
      nowMs: t0 + 2 * HOUR,
      sendMail: async (...args) => { sentLog.push(args); return true; },
    });
    assert.equal(res.enabled, false);
    assert.equal(res.dryRun, true);
    assert.equal(res.sent.length, 0, 'Must send 0 real emails when HWD_CONV_EMAILS is OFF');
    assert.equal(sentLog.length, 0, 'sendMail must NOT be invoked when HWD_CONV_EMAILS is OFF');
    assert.equal(res.eligible.length, 1);
    assert.equal(res.eligible[0].step, 'abandoned_1h');
    assert.equal(await env.KV.get('convsent:abandoned_1h:buyer@gmail.com'), null, 'Dry-run must not write sent-dedup keys');
    console.log('ok - default OFF (HWD_CONV_EMAILS unset/off) stays strictly dry-run and sends zero emails');
  }

  // 2. Full 3-step cadence + duplicate-send prevention (in-memory mock mail only)
  {
    const env = makeEnv({ HWD_CONV_EMAILS: 'on' });
    await recordCheckoutIntent(env, { email: 'buyer2@gmail.com', plan: 'lifetime', sessionId: 'cs_test_2', nowMs: t0 });
    const sentLog = [];
    const mockSend = async (_env, _deps, to, subject, text, _html, headers) => {
      sentLog.push({ to, subject, text, headers });
      return true;
    };

    // Too early (30m) -> suppressed
    const r0 = await runConversionRecovery(env, {}, { nowMs: t0 + 0.5 * HOUR, sendMail: mockSend });
    assert.equal(r0.sent.length, 0);

    // Step 1 at +2h
    const r1 = await runConversionRecovery(env, {}, { nowMs: t0 + 2 * HOUR, sendMail: mockSend });
    assert.equal(r1.sent.length, 1);
    assert.equal(r1.sent[0].step, 'abandoned_1h');
    assert.ok(sentLog[0].headers['List-Unsubscribe']);
    assert.equal(sentLog[0].headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click');

    // Immediate re-run at +3h -> duplicate prevented (0 sent)
    const r1dup = await runConversionRecovery(env, {}, { nowMs: t0 + 3 * HOUR, sendMail: mockSend });
    assert.equal(r1dup.sent.length, 0, 'Duplicate send within step 1 window must be blocked');

    // Step 2 at +27h (25h after step 1)
    const r2 = await runConversionRecovery(env, {}, { nowMs: t0 + 27 * HOUR, sendMail: mockSend });
    assert.equal(r2.sent.length, 1);
    assert.equal(r2.sent[0].step, 'abandoned_24h');

    // Step 3 at +101h (74h after step 2)
    const r3 = await runConversionRecovery(env, {}, { nowMs: t0 + 101 * HOUR, sendMail: mockSend });
    assert.equal(r3.sent.length, 1);
    assert.equal(r3.sent[0].step, 'abandoned_72h');

    // After Step 3 -> complete, no 4th email ever
    const r4 = await runConversionRecovery(env, {}, { nowMs: t0 + 200 * HOUR, sendMail: mockSend });
    assert.equal(r4.sent.length, 0);
    assert.equal(sentLog.length, 3);
    console.log('ok - 3-step cadence (1h -> 24h -> 72h) and permanent duplicate-send prevention verified');
  }

  // 3. Suppression of already-subscribed (monthly & lifetime), Stripe active sub, and QA/internal emails
  {
    const env = makeEnv({ HWD_CONV_EMAILS: 'on' });
    await recordCheckoutIntent(env, { email: 'paid@gmail.com', plan: 'monthly', nowMs: t0 });
    await recordCheckoutIntent(env, { email: 'stripepaid@gmail.com', plan: 'monthly', nowMs: t0 });
    await recordCheckoutIntent(env, { email: 'qa-probe@gmail.com', plan: 'monthly', nowMs: t0 });
    await recordCheckoutIntent(env, { email: 'tester@example.com', plan: 'monthly', nowMs: t0 });
    const sentLog = [];
    const res = await runConversionRecovery(env, {}, {
      nowMs: t0 + 3 * HOUR,
      accountByEmail: async (_e, em) => (em === 'paid@gmail.com' ? { id: 'a1', email: em, status: 'active' } : null),
      entitlement: (a) => ({ pro: a.status === 'active' }),
      hasBillableStripeSub: async (_e, _d, em) => em === 'stripepaid@gmail.com',
      sendMail: async (...a) => { sentLog.push(a); return true; },
    });
    assert.equal(res.sent.length, 0);
    assert.equal(sentLog.length, 0);
    const reasons = Object.fromEntries(res.suppressed.map((x) => [x.email, x.reason]));
    assert.equal(reasons['paid@gmail.com'], 'already_subscribed');
    assert.equal(reasons['stripepaid@gmail.com'], 'active_stripe_sub');
    assert.equal(reasons['qa-probe@gmail.com'], 'internal_or_invalid');
    assert.equal(reasons['tester@example.com'], 'internal_or_invalid');
    console.log('ok - active subscribers, live Stripe subs, and QA/internal emails strictly suppressed');
  }

  // 4. Signed one-click unsubscribe (GET + POST) & tampered token rejection
  {
    const env = makeEnv({ HWD_CONV_EMAILS: 'on' });
    await recordCheckoutIntent(env, { email: 'unsubme@gmail.com', plan: 'monthly', nowMs: t0 });
    const url = await makeUnsubUrl(env, 'unsubme@gmail.com');
    const parsed = new URL(url);
    assert.equal(await verifyUnsubToken(env, 'unsubme@gmail.com', parsed.searchParams.get('t')), true);
    assert.equal(await verifyUnsubToken(env, 'unsubme@gmail.com', '0'.repeat(32)), false);

    // Tampered token via HTTP route returns 400 and does not unsubscribe
    const badRes = await handle(new Request(env.API_URL + '/api/conv-emails/unsub?e=unsubme%40gmail.com&t=' + '0'.repeat(32)), env, { fetch });
    assert.equal(badRes.status, 400);

    // Valid one-click POST unsubscribes and clears intent
    const goodRes = await handle(new Request(url, { method: 'POST' }), env, { fetch });
    assert.equal(goodRes.status, 200);
    const body = await goodRes.json();
    assert.equal(body.unsubscribed, true);

    // Re-recording intent after unsubscribe is STILL suppressed
    await recordCheckoutIntent(env, { email: 'unsubme@gmail.com', plan: 'monthly', nowMs: t0 });
    const run = await runConversionRecovery(env, {}, {
      nowMs: t0 + 3 * HOUR,
      sendMail: async () => { throw new Error('must not send to unsubscribed'); },
    });
    assert.equal(run.sent.length, 0);
    assert.equal(run.suppressed[0].reason, 'unsubscribed');
    console.log('ok - signed one-click unsubscribe works and permanently suppresses future reminders');
  }

  // 5. HTTP admin dry-run endpoint requires ALERTS_TOKEN and honors default-OFF
  {
    const env = makeEnv();
    const unauth = await handle(new Request(env.API_URL + '/api/conv-emails/run', { method: 'POST' }), env, { fetch });
    assert.equal(unauth.status, 401);
    await markCheckoutExpired(env, { email: 'exp@gmail.com', plan: 'monthly', sessionId: 'cs_exp_1', nowMs: Date.now() - 2 * HOUR });
    const okRes = await handle(new Request(env.API_URL + '/api/conv-emails/run?dry_run=1', {
      method: 'POST',
      headers: { 'x-alerts-token': env.ALERTS_TOKEN },
    }), env, { fetch });
    assert.equal(okRes.status, 200);
    const data = await okRes.json();
    assert.equal(data.enabled, false);
    assert.equal(data.dryRun, true);
    assert.equal(data.sent.length, 0);
    assert.equal(data.eligible.length, 1);
    await clearCheckoutIntent(env, 'exp@gmail.com');
    const afterClear = await handle(new Request(env.API_URL + '/api/conv-emails/run?dry_run=1', {
      method: 'POST',
      headers: { 'x-alerts-token': env.ALERTS_TOKEN },
    }), env, { fetch });
    assert.equal((await afterClear.json()).eligible.length, 0);
    console.log('ok - /api/conv-emails/run requires auth, runs dry-run cleanly, and honors checkout completion clear');
  }

  // 6. Strict brand isolation & zero-discount rule across all 3 templates
  {
    const forbidden = [/trustmyrecord/i, /betlegend/i, /sportsbettingprime/i, /promo\s*code/i, /coupon/i, /\b\d+%\s*off\b/i, /discount/i];
    for (const s of CONV_STEPS) {
      for (const plan of ['monthly', 'lifetime']) {
        const msg = buildConversionEmailContent(s.step, {
          plan,
          siteUrl: 'https://handicapperwatchdog.com',
          unsubUrl: 'https://api.handicapperwatchdog.com/api/conv-emails/unsub?e=x&t=y',
        });
        const combined = msg.subject + '\n' + msg.text;
        for (const pat of forbidden) {
          assert.equal(pat.test(combined), false, `Forbidden pattern ${pat} matched in ${s.step}/${plan}`);
        }
        assert.ok(msg.text.includes('Stop checkout reminders:'), `Missing unsubscribe footer in ${s.step}`);
      }
    }
    console.log('ok - strict brand isolation and zero-discount copy verified across all 3 steps');
  }

  console.log('\nALL 6 HWD CONVERSION RECOVERY EMAIL TESTS PASSED!');
}

runTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
