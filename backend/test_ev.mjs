// node --test backend/test_ev.mjs : visit classification (human / bot / ai-fetcher / internal / ai-referral), backward compatible legacy counters
import test from 'node:test';
import assert from 'node:assert/strict';
import { handle, uaClass, sourceGroup, visitClass } from './core.mjs';
const SITE = 'https://handicapperwatchdog.com';
const CH = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36';
function kv() { const m = new Map(); return { get: async (k) => m.get(k) ?? null, put: async (k, v) => { m.set(k, v); }, delete: async (k) => { m.delete(k); } }; }
const env = () => ({ KV: kv(), SITE_URL: SITE, ALERTS_TOKEN: 'tok', SESSION_SECRET: 's', HWD_INTERNAL_IPS: '9.9.9.9' });
const post = (en, body, ua, ip) => handle(new Request(SITE + '/api/ev', { method: 'POST', headers: { origin: SITE, 'user-agent': ua, ...(ip ? { 'cf-connecting-ip': ip } : {}) }, body: JSON.stringify(body) }), en);
const summary = async (e) => (await handle(new Request(SITE + '/api/ev/summary?days=1&classes=1', { headers: { 'x-alerts-token': 'tok' } }), e)).json();

test('uaClass', () => {
  assert.equal(uaClass(CH), 'browser');
  assert.equal(uaClass('Mozilla/5.0 AppleWebKit/537.36; compatible; ChatGPT-User/1.0; +https://openai.com/bot'), 'ai-fetcher');
  assert.equal(uaClass('GPTBot/1.1'), 'ai-fetcher');
  assert.equal(uaClass('Googlebot/2.1'), 'bot');
  assert.equal(uaClass('HeadlessChrome/120'), 'bot');
  assert.equal(uaClass('python-requests/2.31'), 'bot');
  assert.equal(uaClass(''), 'bot');
});
test('sourceGroup tags chatgpt.com as ai-referral', () => {
  assert.equal(sourceGroup('chatgpt.com'), 'ai-referral');
  assert.equal(sourceGroup('google.com'), 'google.com');
});
test('visitClass', () => {
  assert.equal(visitClass('land', CH, false), 'unengaged');
  assert.equal(visitClass('engaged', CH, false), 'human');
  assert.equal(visitClass('engaged', CH, true), 'internal');
  assert.equal(visitClass('land', 'Googlebot', false), 'bot');
});
test('end to end: classes recorded in parallel, legacy record unchanged for browsers', async () => {
  const e = env();
  await post(e, { e: 'land', s: 'chatgpt.com', l: '/index' }, CH);
  await post(e, { e: 'engaged', s: 'chatgpt.com', l: '/index' }, CH);
  await post(e, { e: 'land', s: 'google.com', l: '/index', x: 1 }, CH);          // owner flag
  await post(e, { e: 'land', s: 'direct', l: '/index' }, CH, '9.9.9.9');          // listed IP
  await post(e, { e: 'land', s: 'direct', l: '/index' }, 'ChatGPT-User/1.0');
  await post(e, { e: 'land', s: 'direct', l: '/index' }, 'Googlebot/2.1');
  const j = await summary(e), d = Object.values(j.classes)[0], leg = Object.values(j.days)[0];
  assert.equal(d['land unengaged ai-referral'], 1);
  assert.equal(d['engaged human ai-referral'], 1);
  assert.equal(d['land internal google.com'], 1);
  assert.equal(d['land internal direct'], 1);
  assert.equal(d['land ai-fetcher direct'], 1);
  assert.equal(d['land bot direct'], 1);
  assert.equal(leg['land chatgpt.com /index'], 1);      // legacy key shape unchanged
  assert.equal(leg['land google.com /index'], undefined); // internal flagged visits stay out of legacy
  assert.equal(Object.keys(leg).some((k) => k.startsWith('engaged')), false);
});
test('summary without classes=1 is the legacy shape', async () => {
  const e = env(); await post(e, { e: 'land', s: 'x', l: '/a' }, CH);
  const j = await (await handle(new Request(SITE + '/api/ev/summary?days=1', { headers: { 'x-alerts-token': 'tok' } }), e)).json();
  assert.deepEqual(Object.keys(j), ['days']);
});
