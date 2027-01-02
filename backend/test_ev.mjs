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

test('parallel journey writes, attribution, pagination, exclusions and aggregate reporting', async () => {
  const e = env(), saved = new Map();
  e.KV.put = async (name, value, options) => { saved.set(name, {name,metadata:options.metadata}); };
  e.KV.list = async ({prefix, cursor}) => {
    const rows = [...saved.values()].filter(x=>x.name.startsWith(prefix));
    return cursor ? {keys:rows.slice(1),list_complete:true} : {keys:rows.slice(0,1),cursor:'next',list_complete:false};
  };
  const send = (event,ua=CH,ip='',x=0) => post(e,{e:event,s:'google.com',slot:'/cappers|rankings_preview',x,email:'never@example.com'},ua,ip);
  await Promise.all(['checkout_created','activation_ok','dashboard_ready','watch_saved','history_ready'].map(k=>send(k)));
  await send('activation_ok','HeadlessChrome'); await send('activation_ok',CH,'9.9.9.9');
  await send('activation_ok',CH,'',1); await send('purchase');
  assert.equal(saved.size,5);
  const path = SITE + '/api/ev/summary?journey=1';
  assert.equal((await handle(new Request(path),e)).status,401);
  const res = await handle(new Request(path,{headers:{'x-alerts-token':'tok'}}),e);
  const d = await res.json();
  assert.equal(d.slots['slot:/cappers|rankings_preview'].activation_ok,1);
  assert.equal(d.sources['src:google.com'].watch_saved,1);
  assert.equal(Object.values(d.days)[0].history_ready,1);
  assert.ok(!JSON.stringify([...saved.values()]).includes('@'));
});

test('offer impressions and clicks by placement leave out bots, our addresses and QA runs', async () => {
  const e = env(), saved = new Map(), plain = e.KV.put;
  e.KV.put = async (name, value, options) => { if (name.startsWith('journey:')) saved.set(name, options.metadata); else await plain(name, value); };
  const slot = '/reviews/the-jewish-sharp|review_mid';
  for (const ev of ['offer_impression', 'offer_click']) {
    await post(e, { e: ev, s: 'google.com', l: '/reviews/the-jewish-sharp', slot }, CH);
    await post(e, { e: ev, s: 'google.com', l: '/reviews/the-jewish-sharp', slot, x: 1 }, CH);
    await post(e, { e: ev, s: 'google.com', l: '/reviews/the-jewish-sharp', slot }, CH, '9.9.9.9');
    await post(e, { e: ev, s: 'hwdqa', l: '/reviews/the-jewish-sharp', slot }, CH);
    await post(e, { e: ev, s: 'google.com', l: '/reviews/the-jewish-sharp', slot }, 'HeadlessChrome/120');
  }
  assert.deepEqual([...saved.values()], [{ event: 'offer_impression', source: 'google.com', slot }]);
  const day = Object.values((await summary(e)).days)[0];
  assert.deepEqual(day, { ['offer_click google.com ' + slot]: 1 });
});

test('Stage 4: profile_view, promo_click, and feature journey events are accepted and never silently dropped', async () => {
  const e = env(), saved = new Map();
  e.KV.put = async (name, value, options) => { saved.set(name, { name, metadata: options.metadata }); };
  for (const ev of ['profile_view', 'promo_click', 'search_executed', 'search_zero_results', 'compare_used', 'leaderboard_filter', 'review_engaged', 'sportsbook_engaged']) {
    const res = await post(e, { e: ev, s: 'google.com', l: '/handicappers/snowspicks', slot: 'test_slot' }, CH);
    const j = await res.json();
    assert.equal(j.ok, true, `expected ${ev} to be accepted`);
  }
  assert.equal(saved.size, 8);
});
