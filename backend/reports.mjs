// Buyer Reports and "Request a Review": intake, private moderation queue and the approved public feed.
//
// OFF unless env.BUYER_REPORTS === 'on' and both secrets exist; until then every route here answers 404.
//   REPORTS_KEY    encrypts every private record and keys every hash (32+ characters)
//   MODERATOR_KEY  signs a moderator in to /api/admin/reports (24+ characters)
//
// Privacy rules this file enforces:
//   - Private records, contacts and proof images are AES-GCM encrypted in KV and bound to their own key name.
//   - Nothing public is ever derived by removing fields from a private record. publicView() builds the public copy
//     from a fixed list, only for an approved record, and publicFeed() reads only those copies.
//   - Proof goes only to a signed in moderator, is logged on every view, and is deleted at the decision or in 14 days.
//   - Visitor addresses are kept only as keyed hashes inside short lived rate counters.
import { ADMIN_HTML } from './reports-admin.mjs';

const enc = new TextEncoder(), dec = new TextDecoder();
const DAY = 86400;
export const RETENTION = { undecided: 90, rejected: 30, proof: 14, contactAfterDecision: 30, request: 180, audit: 730 };
export const LIMITS = { hour: 3, day: 6, all: 40, body: 3_200_000, proof: 2_000_000, side: 6000, pixels: 25_000_000 };
const now = () => Math.floor(Date.now() / 1000);
const iso = (t) => new Date(t * 1000).toLocaleDateString('en-CA', { timeZone: 'America/Los_Angeles' });   // the site's dates are Pacific

export const PURCHASE = { active: 'Current paying customer', canceled: 'Paid, then canceled', trial: 'Used a free trial or free plan', tried: 'Tried to buy or cancel and could not' };
export const TOPICS = { record: 'Record Transparency', pricing: 'Pricing & Billing', cancel: 'Cancellation & Refund', support: 'Customer Support', overall: 'Overall Experience' };
export const MARKS = { good: 'Good', mixed: 'Mixed', poor: 'Poor', na: 'Did not use' };
export const CONNECTION = { none: '', affiliate: 'Affiliate or referral partner', staff: 'Owner, employee or contractor', competitor: 'Works for a competing service', free: 'Received free access or payment', other: 'Other commercial connection' };
export const LABELS = { firsthand: 'First-hand report, unverified', evidence: 'Purchase evidence reviewed', allegation: 'Unresolved allegation' };
export const REASONS = { private_info: 'It contained private information we could not remove.', off_topic: 'It was not about buying or using this service.',
  not_firsthand: 'It did not describe a first-hand experience.', commercial: 'The writer has a commercial connection that rules out a buyer report.',
  duplicate: 'We already hold this report.', abuse: 'It contained threats, slurs or personal attacks.', unclear: 'There was not enough detail to publish.' };
const own = (o, k) => typeof k === 'string' && Object.prototype.hasOwnProperty.call(o, k);

// ---------- crypto ----------
const b64 = (buf) => { const u = new Uint8Array(buf); let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const b64u = (buf) => b64(buf).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
async function mac(secret, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return crypto.subtle.sign('HMAC', k, enc.encode(msg));
}
const tagged = async (env, purpose, msg) => b64u(await mac(env.REPORTS_KEY, purpose + '\n' + msg)).slice(0, 32);
function same(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
const aes = async (env) => crypto.subtle.importKey('raw', await mac(env.REPORTS_KEY, 'storage key v1'), 'AES-GCM', false, ['encrypt', 'decrypt']);
async function seal(env, key, bytes) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const body = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: enc.encode(key) }, await aes(env), bytes);
  return 'v1.' + b64(iv) + '.' + b64(body);
}
async function unseal(env, key, text) {
  const [v, iv, body] = text.split('.');
  if (v !== 'v1') throw new Error('unknown record version');
  return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(iv), additionalData: enc.encode(key) }, await aes(env), unb64(body)));
}
const ttlOpt = (ttl) => (ttl ? { expirationTtl: Math.max(60, Math.floor(ttl)) } : undefined);
const putSealed = async (env, key, value, ttl) => env.KV.put(key, await seal(env, key, value instanceof Uint8Array ? value : enc.encode(JSON.stringify(value))), ttlOpt(ttl));
const getSealed = async (env, key) => { const t = await env.KV.get(key); return t ? unseal(env, key, t) : null; };
const getRec = async (env, key) => { const b = await getSealed(env, key); return b ? JSON.parse(dec.decode(b)) : null; };
const newId = (prefix) => prefix + [...crypto.getRandomValues(new Uint8Array(12))].map((x) => 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'[x % 32]).join('');
const REF = /^BR-[A-Z2-9]{12}$/, RQ = /^RQ-[A-Z2-9]{12}$/;

// ---------- text ----------
class Bad extends Error { constructor(message, status = 400, extra) { super(message); this.status = status; this.extra = extra; } }

// Plain text only. Tags are removed until none are left, so nested tags cannot rebuild one. Every page escapes again.
export function plain(value, lines = false) {
  if (value === undefined || value === null) return '';
  if (typeof value !== 'string') throw new Bad('Use plain text in every field.');
  let s = value.normalize('NFC').replace(/\r\n?/g, '\n').replace(/[\u0000-\u0009\u000b-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/g, (c) => (c === '\t' ? ' ' : ''));
  for (let before = null; before !== s;) { before = s; s = s.replace(/<[/!?]?[a-z!-][^<>]*>/gi, '').replace(/<(?=[/!?a-z])/gi, ''); }
  s = lines ? s.replace(/[^\S\n]+/g, ' ').replace(/ ?\n ?/g, '\n').replace(/\n{3,}/g, '\n\n') : s.replace(/\s+/g, ' ');
  return s.trim();
}
function field(b, name, label, max, { min = 0, lines = false } = {}) {
  if (typeof b[name] === 'string' && b[name].length > max * 4 + 200) throw new Bad(`${label}: keep it under ${max} characters.`);
  const s = plain(b[name], lines);
  if (s.length > max) throw new Bad(`${label}: keep it under ${max} characters.`);
  if (s.length < min) throw new Bad(min > 1 ? `${label}: write at least ${min} characters.` : `${label} is required.`);
  return s;
}
const choice = (b, name, label, map) => { if (!own(map, b[name])) throw new Bad(`Choose an option for ${label}.`); return b[name]; };

export function hasCard(text) {
  for (const m of text.matchAll(/\d(?:[ .-]?\d){12,18}/g)) {
    const d = m[0].replace(/\D/g, '');
    let sum = 0;
    for (let i = 0; i < d.length; i++) { let n = +d[d.length - 1 - i]; if (i % 2) { n *= 2; if (n > 9) n -= 9; } sum += n; }
    if (sum % 10 === 0) return true;
  }
  return false;
}
export function privateBits(text, service = '') {
  const out = [];
  if (/[^\s@]+@[^\s@]+\.[a-z]{2,}/i.test(text)) out.push('email address');
  if (/(?:\+?\d{1,2}[ .-]?)?(?:\(\d{3}\)|\b\d{3})[ .-]?\d{3}[ .-]?\d{4}\b/.test(text)) out.push('phone number');
  const stem = service.replace(/[^a-z0-9]/g, '');   // the reviewed service's own name may look like a domain (Leans.ai)
  const site = [...text.matchAll(/\b([a-z0-9-]+)\.(com|net|org|io|co|app|ai|gg|me|bet|info|link|ly)\b/gi)].some((m) => !stem || ![m[1], m[1] + m[2]].some((x) => x.toLowerCase().replace(/-/g, '') === stem));
  if (/https?:|www\./i.test(text) || site) out.push('link');
  if (/(^|\s)@\w{3,}/.test(text)) out.push('account handle');
  if (/\b\d{1,5} (?:[A-Z][a-z]+ ){1,3}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Drive|Dr|Lane|Ln|Court|Ct)\b/.test(text)) out.push('street address');
  if (hasCard(text)) out.push('card number');
  return out;
}
const CUT = '[removed]';
// A moderator may only take words out. Everything outside the [removed] marks must be the writer's own text, in order.
export function onlyRedacts(original, edited) {
  const parts = edited.split(CUT);
  if (parts.length === 1) return edited === original;
  if (!original.startsWith(parts[0])) return false;
  let at = parts[0].length;
  for (const p of parts.slice(1, -1)) { const i = original.indexOf(p, at); if (i < 0) return false; at = i + p.length; }
  const last = parts[parts.length - 1];
  return original.length - last.length >= at && original.endsWith(last);
}

// ---------- proof images ----------
// PNG or JPEG only. The file is rebuilt from the parts a viewer needs: location data, comments, embedded thumbnails and
// anything after the image are dropped, so a disguised file does not survive.
export function cleanImage(u) {
  const bad = () => { throw new Bad('That picture could not be read. Use a PNG or JPEG screenshot.'); };
  const size = (w, h) => { if (!w || !h || w > LIMITS.side || h > LIMITS.side || w * h > LIMITS.pixels) throw new Bad('That picture is too large. Crop it and try again.'); };
  const join = (parts) => { const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); let i = 0; for (const p of parts) { out.set(p, i); i += p.length; } return out; };
  const view = new DataView(u.buffer, u.byteOffset, u.byteLength);
  if (u.length > 60 && [137, 80, 78, 71, 13, 10, 26, 10].every((x, i) => u[i] === x)) {
    const out = [u.subarray(0, 8)];
    let i = 8, data = false;
    for (let n = 0; ; n++) {
      if (i + 12 > u.length) bad();
      const len = view.getUint32(i), type = String.fromCharCode(...u.subarray(i + 4, i + 8)), end = i + 12 + len;
      if (end > u.length || (n === 0) !== (type === 'IHDR')) bad();
      if (type === 'IHDR') { if (len !== 13) bad(); size(view.getUint32(i + 8), view.getUint32(i + 12)); }
      if (type === 'IDAT') data = true;
      if (['IHDR', 'PLTE', 'tRNS', 'IDAT', 'IEND'].includes(type)) out.push(u.subarray(i, end));
      i = end;
      if (type === 'IEND') break;
    }
    if (!data) bad();
    return { type: 'image/png', bytes: join(out) };
  }
  if (u.length > 60 && u[0] === 0xff && u[1] === 0xd8 && u[2] === 0xff) {
    const out = [u.subarray(0, 2)];
    let i = 2, frame = false, scan = false;
    for (;;) {
      if (i + 2 > u.length || u[i] !== 0xff) bad();
      const m = u[i + 1];
      if (m === 0xff) { i++; continue; }
      if (m === 0xd9) { out.push(u.subarray(i, i + 2)); break; }
      if (m < 0xc0 || (m >= 0xd0 && m <= 0xd8) || i + 4 > u.length) bad();
      const len = view.getUint16(i + 2), end = i + 2 + len;
      if (len < 2 || end > u.length) bad();
      if (m >= 0xc0 && m <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(m)) { if (len < 8) bad(); size(view.getUint16(i + 7), view.getUint16(i + 5)); frame = true; }
      const adobe = m === 0xee && len === 14 && String.fromCharCode(...u.subarray(i + 4, i + 9)) === 'Adobe';
      if (adobe || !(m >= 0xe0 || m === 0xfe)) out.push(u.subarray(i, end));   // e0 to ef app data and fe comments go
      i = end;
      if (m === 0xda) {
        if (!frame) bad();
        scan = true;
        const from = i;
        while (i + 1 < u.length && !(u[i] === 0xff && u[i + 1] !== 0 && !(u[i + 1] >= 0xd0 && u[i + 1] <= 0xd7))) i++;
        if (i + 1 >= u.length) bad();
        out.push(u.subarray(from, i));
      }
    }
    if (!scan) bad();
    return { type: 'image/jpeg', bytes: join(out) };
  }
  return bad();
}
function readProof(b) {
  if (b.proof === undefined || b.proof === null || b.proof === '') return null;
  if (typeof b.proof !== 'string' || b.proof.length > LIMITS.proof * 4 / 3 + 4) throw new Bad('Keep the proof picture under 2 MB.');
  if (b.proof_redacted !== true) throw new Bad('Confirm that you covered card numbers, logins and paid picks in the picture.');
  let u;
  try { u = unb64(b.proof); } catch { throw new Bad('That picture could not be read. Use a PNG or JPEG screenshot.'); }
  if (u.length > LIMITS.proof) throw new Bad('Keep the proof picture under 2 MB.');
  return cleanImage(u);
}
const packProof = (p) => { const head = enc.encode(p.type === 'image/png' ? 'P' : 'J'); const out = new Uint8Array(1 + p.bytes.length); out.set(head); out.set(p.bytes, 1); return out; };

// ---------- the only road to the public ----------
// Called for approved records only. Adding a private field to a record can never publish it: this list has to change.
export function publicView(rec) {
  if (!rec || rec.state !== 'approved' || !own(LABELS, rec.label) || !rec.pub) return null;
  const notes = {}, ratings = {};
  for (const k of Object.keys(TOPICS)) { if (own(MARKS, rec.ratings?.[k])) ratings[k] = rec.ratings[k]; if (rec.notes?.[k]) notes[k] = String(rec.notes[k]); }
  return cleanPublic({ id: rec.pub, service: rec.service, label: rec.label, name: rec.name, month: rec.month, purchase: rec.purchase, price: rec.price, plan: rec.plan,
    ratings, notes, story: rec.story, connection: rec.connection, published: iso(rec.published_at), disputed: !!rec.disputed,
    reply: rec.reply ? { text: rec.reply.text, date: rec.reply.date } : null, corrections: (rec.corrections || []).map((c) => ({ text: c.text, date: c.date })) });
}
const cleanPublic = (p) => ({ id: String(p.id), service: String(p.service), label: String(p.label), name: String(p.name), month: String(p.month), purchase: String(p.purchase),
  price: String(p.price || ''), plan: String(p.plan || ''), ratings: { ...p.ratings }, notes: { ...p.notes }, story: String(p.story), connection: String(p.connection),
  published: String(p.published), disputed: !!p.disputed, reply: p.reply ? { text: String(p.reply.text), date: String(p.reply.date) } : null,
  corrections: (p.corrections || []).map((c) => ({ text: String(c.text), date: String(c.date) })) });

async function listKeys(env, prefix) {
  const out = [];
  let cursor;
  do { const page = await env.KV.list({ prefix, cursor }); out.push(...page.keys.map((k) => k.name)); cursor = page.list_complete ? null : page.cursor; } while (cursor);
  return out;
}
// One feed object, rebuilt from the published copies on every change, so a visitor costs one read. A removed report leaves a
// one day marker: a listing that is briefly behind cannot bring it back.
async function publish(env, rec, view) {
  const key = 'brpub:' + rec.id;
  await env.KV.put(key, JSON.stringify(view || { gone: true }), view ? undefined : ttlOpt(DAY));
  const items = view ? [view] : [];
  for (const k of await listKeys(env, 'brpub:')) {
    if (k === key) continue;
    const v = JSON.parse(await env.KV.get(k) || 'null');
    if (v && !v.gone) items.push(cleanPublic(v));
  }
  items.sort((a, b) => b.published.localeCompare(a.published) || a.id.localeCompare(b.id));
  await env.KV.put('brfeed', JSON.stringify({ reports: items }));
}
async function publicFeed(env) {
  const f = JSON.parse(await env.KV.get('brfeed') || '{"reports":[]}');
  return { reports: f.reports.map(cleanPublic) };
}

// ---------- records ----------
const audit = (env, id, who, action, detail = '') => env.KV.put(`brlog:${id}:${String(Date.now()).padStart(14, '0')}:${b64u(crypto.getRandomValues(new Uint8Array(4)))}`,
  JSON.stringify({ at: now(), who, action, detail }), ttlOpt(RETENTION.audit * DAY));
async function save(env, rec) {
  rec.rev = (rec.rev || 0) + 1;
  const left = rec.state === 'approved' ? 0 : rec.state === 'rejected' ? rec.decided_at + RETENTION.rejected * DAY - now() : (rec.reopened_at || rec.at) + RETENTION.undecided * DAY - now();
  await putSealed(env, 'br:' + rec.id, rec, rec.state === 'approved' ? 0 : Math.max(60, left));
}
async function dropProof(env, rec) { await env.KV.delete('brp:' + rec.id); if (rec.proof === 'waiting') rec.proof = 'deleted'; }
async function erase(env, rec) {
  if (rec.pub) await publish(env, rec, null);   // the public copy goes first
  for (const p of ['br:', 'brc:', 'brp:']) await env.KV.delete(p + rec.id);
  if (rec.dup) await env.KV.delete(rec.dup);
}

let services = null;
async function serviceMap(env, deps) {
  if (services && services.site === env.SITE_URL && services.until > now()) return services.map;
  const r = await deps.fetch(env.SITE_URL + '/data/services.json', { method: 'GET' }).catch(() => null);
  const d = r && r.ok ? await r.json().catch(() => null) : null;
  if (!d || !Array.isArray(d.services) || !d.services.length) throw new Bad('Reports are paused for a moment. Please try again shortly.', 503);
  const map = new Map(d.services.map((s) => [String(s[0]), String(s[1])]));
  services = { site: env.SITE_URL, until: now() + 600, map };
  return map;
}
export const forgetServices = () => { services = null; };

async function limited(req, env) {
  const who = await tagged(env, 'visitor', req.headers.get('cf-connecting-ip') || 'x');
  const day = iso(now());
  const rows = [['rl:br:h:' + who, LIMITS.hour, 3600], ['rl:br:d:' + who, LIMITS.day, DAY], ['rl:br:all:' + day, LIMITS.all, 2 * DAY]];
  const counts = await Promise.all(rows.map(([k]) => env.KV.get(k)));
  rows.forEach(([, max], i) => { if (+(counts[i] || 0) >= max) throw new Bad(i === 2 ? 'We have reached today\'s limit for new reports. Please try again tomorrow.' : 'Too many reports from this connection. Please try again later.', 429); });
  await Promise.all(rows.map(([k, , ttl], i) => env.KV.put(k, String(+(counts[i] || 0) + 1), ttlOpt(ttl))));
  return who;
}
async function body(req, cap = LIMITS.body) {
  if (!/^application\/json\b/i.test(req.headers.get('content-type') || '')) throw new Bad('Send this form from the page.', 415);
  if (+(req.headers.get('content-length') || 0) > cap) throw new Bad('That is too large to send.', 413);
  const reader = req.body?.getReader(), parts = [];
  let n = 0;
  while (reader) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.length;
    if (n > cap) { await reader.cancel(); throw new Bad('That is too large to send.', 413); }
    parts.push(value);
  }
  const all = new Uint8Array(n);
  let i = 0;
  for (const p of parts) { all.set(p, i); i += p.length; }
  let b;
  try { b = JSON.parse(dec.decode(all)); } catch { throw new Bad('That form could not be read.'); }
  if (!b || typeof b !== 'object' || Array.isArray(b)) throw new Bad('That form could not be read.');
  return b;
}
const validEmail = (e) => e.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e);
const contactOf = (b) => { const c = plain(b.contact).toLowerCase(); if (c && !validEmail(c)) throw new Bad('Enter a valid email, or leave it empty.'); return c; };

// ---------- moderator alert ----------
// One short email to our own mailbox that something is waiting. Reference, service name and queue link, nothing else:
// no report text, no buyer email, no proof. It can fail quietly, the report is already safe in the queue.
const ALERT_BOX = 'contact@handicapperwatchdog.com', QUEUE_URL = 'https://api.handicapperwatchdog.com/api/admin/reports';
async function alertModerator(env, deps, kind, ref, name) {
  if (!deps.mail) return;
  // A requested service name is typed by a visitor, so one that carries private details or a link stays in the queue.
  const safe = plain(name), shown = safe && !/[@/\n]/.test(safe) && !/\d[\d ().-]{6,}\d/.test(safe) && !privateBits(safe).some((x) => x !== 'link') ? safe : 'see the queue';
  const task = Promise.resolve().then(() => deps.mail({ ...env, MAIL_FROM: ALERT_BOX }, ALERT_BOX, `New ${kind}: ${ref}`, `Reference: ${ref}\nService: ${shown}\nQueue: ${QUEUE_URL}\n`))
    .then((ok) => { if (!ok) console.error('buyer reports: alert not sent'); }).catch(() => console.error('buyer reports: alert not sent'));
  if (deps.waitUntil) deps.waitUntil(task); else await task;
}

// ---------- public routes ----------
async function submit(req, env, deps) {
  const b = await body(req);
  if (b.website) return { ok: true };   // honeypot: a bot learns nothing and nothing is stored
  const map = await serviceMap(env, deps);
  if (typeof b.service !== 'string' || !map.has(b.service)) throw new Bad('Choose the service from the list. If it is missing, use Request a Review.');
  const rec = { v: 1, id: newId('BR-'), state: 'pending', at: now(), service: b.service, purchase: choice(b, 'purchase', 'purchase status', PURCHASE),
    price: field(b, 'price', 'Price', 40), plan: field(b, 'plan', 'Plan', 60), month: plain(b.month), ratings: {}, notes: {},
    story: field(b, 'story', 'What happened', 2000, { min: 40, lines: true }), name: field(b, 'name', 'Public name', 24) || 'Anonymous buyer',
    connection: choice(b, 'connection', 'commercial connection', CONNECTION), proof: 'none', thread: [] };
  if (!/^20\d\d-(0[1-9]|1[0-2])$/.test(rec.month) || rec.month > iso(now()).slice(0, 7) || rec.month < '2015-01') throw new Bad('Choose the month of your experience. It cannot be in the future.');
  const ratings = b.ratings && typeof b.ratings === 'object' ? b.ratings : {}, notes = b.notes && typeof b.notes === 'object' ? b.notes : {};
  for (const [k, label] of Object.entries(TOPICS)) {
    rec.ratings[k] = choice(ratings, k, label, MARKS);
    const note = field(notes, k, label + ' note', 300);
    if (note) rec.notes[k] = note;
  }
  if (rec.ratings.overall === 'na') throw new Bad('Choose Good, Mixed or Poor for Overall Experience.');
  if (/watchdog|moderator|admin|official|support team/i.test(rec.name) || rec.name.toLowerCase() === map.get(b.service).toLowerCase()) throw new Bad('Choose a different public name.');
  if (b.truth !== true || b.rules !== true) throw new Bad('Tick both confirmations to send the report.');
  const contact = contactOf(b);
  if (hasCard([rec.price, rec.plan, rec.name, rec.story, ...Object.values(rec.notes)].join('\n'))) throw new Bad('Remove the card number before you send this.');
  const proof = readProof(b);
  const dup = 'brdup:' + await tagged(env, 'duplicate', rec.service + '\n' + rec.story.toLowerCase().replace(/[^a-z0-9]+/g, ' '));
  if (await env.KV.get(dup)) throw new Bad('We already have this report. Use your reference to check on it.', 409);
  rec.dup = dup;
  const who = await limited(req, env);
  const again = 'brsub:' + await tagged(env, 'repeat', who + '\n' + rec.service);
  rec.repeat = !!(await env.KV.get(again));
  const key = b64u(crypto.getRandomValues(new Uint8Array(18)));
  rec.lock = await tagged(env, 'receipt', rec.id + '\n' + key);
  if (proof) { rec.proof = 'waiting'; await putSealed(env, 'brp:' + rec.id, packProof(proof), RETENTION.proof * DAY); }
  if (contact) await putSealed(env, 'brc:' + rec.id, { contact }, (RETENTION.undecided + RETENTION.contactAfterDecision) * DAY);
  await save(env, rec);
  await env.KV.put(dup, '1', ttlOpt(RETENTION.undecided * DAY));
  await env.KV.put(again, '1', ttlOpt(30 * DAY));
  await audit(env, rec.id, 'buyer', 'submitted', proof ? 'with proof' : '');
  await alertModerator(env, deps, 'Buyer Report', rec.id, map.get(rec.service));
  return { ok: true, ref: rec.id, key };
}

async function requestReview(req, env, deps) {
  const b = await body(req, 20000);
  if (b.website) return { ok: true };
  const name = field(b, 'name', 'Service or seller name', 80, { min: 2 }), link = field(b, 'link', 'Website or profile', 200);
  if (link && !/^https?:\/\/[^\s/]+\.[^\s]+$/i.test(link)) throw new Bad('Enter a full web address that starts with https, or leave it empty.');
  const rec = { v: 1, id: newId('RQ-'), state: 'open', at: now(), name, link, sells: field(b, 'sells', 'What they sell', 80), why: field(b, 'why', 'What we should check', 1000, { min: 10, lines: true }),
    connection: choice(b, 'connection', 'commercial connection', CONNECTION), contact: contactOf(b) };
  if (hasCard([rec.name, rec.sells, rec.why].join('\n'))) throw new Bad('Remove the card number before you send this.');
  const norm = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '');
  for (const [slug, title] of await serviceMap(env, deps)) if (norm(title) === norm(name) || norm(slug) === norm(name)) throw new Bad(`We already review ${title}.`, 409, { existing: slug });
  const dup = 'rqdup:' + await tagged(env, 'request', norm(name));
  await limited(req, env);
  const seen = await env.KV.get(dup);   // a second request is still welcome: the queue shows how many people asked
  rec.asked_before = +(seen || 0);
  await env.KV.put(dup, String(rec.asked_before + 1), ttlOpt(RETENTION.request * DAY));
  await putSealed(env, 'rq:' + rec.id, rec, RETENTION.request * DAY);
  await audit(env, rec.id, 'visitor', 'requested');
  await alertModerator(env, deps, 'review request', rec.id, rec.name);
  return { ok: true, ref: rec.id };
}

async function receipt(env, b) {
  const rec = typeof b.ref === 'string' && REF.test(b.ref) ? await getRec(env, 'br:' + b.ref) : null;
  if (!rec || typeof b.key !== 'string' || b.key.length > 64 || !same(rec.lock, await tagged(env, 'receipt', b.ref + '\n' + b.key))) throw new Bad('We could not find a report with that reference and key.', 404);
  return rec;
}
async function buyerSide(action, req, env, deps) {
  const b = await body(req, action === 'reply' ? LIMITS.body : 2000);
  const rec = await receipt(env, b);
  if (action === 'withdraw') { await erase(env, rec); await audit(env, rec.id, 'buyer', 'withdrawn'); return { ok: true, state: 'deleted' }; }
  if (action === 'reply') {
    if (rec.state !== 'needs_info') throw new Bad('There is no open question on this report.', 409);
    const text = field(b, 'text', 'Your answer', 1000, { min: 2, lines: true });
    if (hasCard(text)) throw new Bad('Remove the card number before you send this.');
    const proof = readProof(b);
    if (proof) { await putSealed(env, 'brp:' + rec.id, packProof(proof), RETENTION.proof * DAY); rec.proof = 'waiting'; rec.proof_seen = false; }
    rec.thread.push({ from: 'buyer', at: now(), text });
    rec.state = 'pending';
    await save(env, rec);
    await audit(env, rec.id, 'buyer', 'answered', proof ? 'with proof' : '');
  }
  const map = await serviceMap(env, deps);
  return { ok: true, state: rec.state, service: map.get(rec.service) || rec.service, sent: iso(rec.at), thread: rec.thread.map((m) => ({ from: m.from, date: iso(m.at), text: m.text })),
    reason: rec.state === 'rejected' ? REASONS[rec.reason] : '', label: rec.state === 'approved' ? LABELS[rec.label] : '', proof: rec.proof };
}

const HEAD = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' };
const json = (d, status = 200, headers = {}) => new Response(JSON.stringify(d), { status, headers: { ...HEAD, ...headers } });
const missing = () => json({ error: 'Not found.' }, 404);
export const reportsOn = (env) => env.BUYER_REPORTS === 'on' && (env.REPORTS_KEY || '').length >= 32 && (env.MODERATOR_KEY || '').length >= 24;
async function answer(work) {
  try { return json(await work()); } catch (e) {
    if (e instanceof Bad) return json({ error: e.message, ...(e.extra || {}) }, e.status);
    console.error('buyer reports: ' + (e && e.name));   // the name only: a message could carry a visitor's words
    return json({ error: 'That did not go through. Please try again shortly.' }, 503);
  }
}

/** Public routes. Returns null when the path is not ours. */
export async function publicReports(req, env, deps, path) {
  if (!/^\/api\/(reports|review-requests)(\/|$)/.test(path)) return null;
  if (!reportsOn(env)) return missing();
  if (path === '/api/reports/public' && req.method === 'GET') {
    const r = await answer(() => publicFeed(env));
    if (r.status === 200) r.headers.set('cache-control', 'public, max-age=60');
    return r;
  }
  if (req.method !== 'POST') return missing();
  if (req.headers.get('origin') !== new URL(env.SITE_URL || req.url).origin) return json({ error: 'Send this form from the site.' }, 403);
  if (path === '/api/reports') return answer(() => submit(req, env, deps));
  if (path === '/api/review-requests') return answer(() => requestReview(req, env, deps));
  const m = path.match(/^\/api\/reports\/(status|reply|withdraw)$/);
  return m ? answer(() => buyerSide(m[1], req, env, deps)) : missing();
}

// ---------- moderation ----------
const COOKIE = 'hwd_mod', ADMIN = '/api/admin/reports', SHIFT = 8 * 3600;
const stamp = async (env, exp) => b64u(await mac(env.REPORTS_KEY + '\n' + env.MODERATOR_KEY, 'moderator session ' + exp));
async function signedIn(req, env) {
  const m = (req.headers.get('cookie') || '').match(/(?:^|;\s*)hwd_mod=(\d{10})\.([A-Za-z0-9_-]{43})(?:;|$)/);
  return !!m && +m[1] > now() && same(m[2], await stamp(env, m[1]));
}
async function login(req, env) {
  const b = await body(req, 2000);
  const who = 'rl:brmod:' + await tagged(env, 'visitor', req.headers.get('cf-connecting-ip') || 'x'), n = +(await env.KV.get(who) || 0);
  if (n >= 8) return json({ error: 'Too many tries. Wait an hour.' }, 429);
  if (typeof b.key !== 'string' || !same(await tagged(env, 'login', b.key), await tagged(env, 'login', env.MODERATOR_KEY))) {
    await env.KV.put(who, String(n + 1), ttlOpt(3600));
    return json({ error: 'That key is not right.' }, 401);
  }
  const exp = String(now() + SHIFT);
  return json({ ok: true }, 200, { 'set-cookie': `${COOKIE}=${exp}.${await stamp(env, exp)}; Path=${ADMIN}; Max-Age=${SHIFT}; HttpOnly; Secure; SameSite=Strict` });
}
const texts = (rec) => ({ price: rec.price, plan: rec.plan, name: rec.name, story: rec.story, ...Object.fromEntries(Object.entries(rec.notes).map(([k, v]) => ['note_' + k, v])) });
const flagsOf = (rec) => Object.fromEntries(Object.entries(texts(rec)).map(([k, v]) => [k, privateBits(v, rec.service)]).filter(([, v]) => v.length));

async function queue(env, deps) {
  const map = await serviceMap(env, deps).catch(() => new Map());
  const load = async (prefix) => (await Promise.all((await listKeys(env, prefix)).map((k) => getRec(env, k)))).filter(Boolean);
  const all = await load('br:');
  const balance = {};
  for (const k of ['good', 'mixed', 'poor']) balance[k] = { approved: 0, rejected: 0 };
  for (const r of all) if (balance[r.ratings.overall]?.[r.state] !== undefined) balance[r.ratings.overall][r.state]++;
  const rows = all.sort((a, b) => a.at - b.at).map((r) => ({ id: r.id, state: r.state, date: iso(r.at), service: r.service, service_name: map.get(r.service) || r.service, overall: r.ratings.overall,
    proof: r.proof, connection: r.connection, flags: Object.keys(flagsOf(r)).length, repeat: r.repeat, label: r.label || '', disputed: !!r.disputed }));
  return { rows, balance, requests: (await load('rq:')).sort((a, b) => a.at - b.at).map((r) => ({ ...r, date: iso(r.at) })) };
}
async function item(env, deps, id) {
  const rec = REF.test(id) ? await getRec(env, 'br:' + id) : null;
  if (!rec) throw new Bad('That report is gone.', 404);
  const { lock, dup, ...shown } = rec;
  const contact = await getRec(env, 'brc:' + id);
  if (rec.proof === 'waiting' && !(await env.KV.get('brp:' + id))) shown.proof = 'expired';
  const log = [];
  for (const k of (await listKeys(env, `brlog:${id}:`)).sort()) log.push(JSON.parse(await env.KV.get(k) || '{}'));
  const map = await serviceMap(env, deps).catch(() => new Map());
  return { ...shown, date: iso(rec.at), service_name: map.get(rec.service) || rec.service, contact: contact ? contact.contact : '', flags: flagsOf(rec), log };
}
const need = (rec, ...states) => { if (!states.includes(rec.state)) throw new Bad('That step does not fit this report\'s current state.', 409); };
async function decide(env, rec) {   // every decision ends the life of the proof and starts the contact clock
  rec.decided_at = now();
  await dropProof(env, rec);
  const c = await getRec(env, 'brc:' + rec.id);
  if (c) await putSealed(env, 'brc:' + rec.id, c, RETENTION.contactAfterDecision * DAY);
}
function applyRedactions(rec, edits) {
  if (edits !== undefined && (typeof edits !== 'object' || !edits)) throw new Bad('Those edits could not be read.');
  const before = texts(rec);
  let cut = 0;
  for (const [k, v] of Object.entries(edits || {})) {
    if (!own(before, k) || typeof v !== 'string') throw new Bad('Those edits could not be read.');
    if (v === before[k]) continue;
    if (!onlyRedacts(before[k], v)) throw new Bad(`You can only replace words with ${CUT}. Nothing else in the buyer's text may change (${k}).`);
    cut++;
    if (k.startsWith('note_')) rec.notes[k.slice(5)] = v; else rec[k] = v;
  }
  const left = flagsOf(rec);
  if (Object.keys(left).length) throw new Bad('Private details are still in the text: ' + Object.entries(left).map(([k, v]) => `${k} (${v.join(', ')})`).join('; ') + `. Replace them with ${CUT}.`, 409);
  return cut;
}
function publicNote(b, name, label, max) {   // words the site itself adds to a public report
  const s = field(b, name, label, max, { min: 5, lines: true }), bits = privateBits(s).filter((x) => x !== 'link');
  if (bits.length) throw new Bad(`${label} contains private details: ${bits.join(', ')}.`);
  return s;
}

const ACTIONS = {
  async proof_match(env, rec) { need(rec, 'pending', 'needs_info'); if (rec.proof !== 'waiting' || !(await env.KV.get('brp:' + rec.id))) throw new Bad('There is no proof to review.', 409); if (!rec.proof_seen) throw new Bad('Open the proof first.', 409); await env.KV.delete('brp:' + rec.id); rec.proof = 'matched'; },
  async proof_no_match(env, rec) { need(rec, 'pending', 'needs_info'); if (rec.proof !== 'waiting') throw new Bad('There is no proof to review.', 409); await env.KV.delete('brp:' + rec.id); rec.proof = 'not_matched'; },
  async approve(env, rec, b) {
    need(rec, 'pending', 'needs_info');
    if (!own(LABELS, b.label)) throw new Bad('Choose the evidence label.');
    if (rec.connection === 'staff') throw new Bad('Owners and employees cannot file buyer reports. Reject this one and use the seller\'s reply instead.', 409);
    if (b.label === 'evidence' && rec.proof !== 'matched') throw new Bad('That label needs a reviewed proof of purchase.', 409);
    if (b.confirm !== true) throw new Bad('Confirm that you read the whole report.');
    const cut = applyRedactions(rec, b.edits);
    await decide(env, rec);
    Object.assign(rec, { state: 'approved', label: b.label, pub: rec.pub || b64u(crypto.getRandomValues(new Uint8Array(9))), published_at: rec.published_at || now(), thread: [] });   // private questions and answers are not kept
    return b.label + (cut ? `, ${cut} field(s) redacted` : '');
  },
  async reject(env, rec, b) { need(rec, 'pending', 'needs_info'); if (!own(REASONS, b.reason)) throw new Bad('Choose a reason.'); await decide(env, rec); Object.assign(rec, { state: 'rejected', reason: b.reason }); return b.reason; },
  async request_info(env, rec, b) { need(rec, 'pending', 'needs_info'); if (rec.thread.length >= 10) throw new Bad('This report has had enough questions. Decide it.', 409); rec.thread.push({ from: 'moderator', at: now(), text: field(b, 'text', 'Question', 600, { min: 5, lines: true }) }); rec.state = 'needs_info'; },
  async seller_reply(env, rec, b) { need(rec, 'approved'); if (b.confirm !== true) throw new Bad('Confirm that you checked who sent this reply.'); rec.reply = { text: publicNote(b, 'text', 'Seller\'s reply', 1500), date: iso(now()) }; },
  async correct(env, rec, b) {
    need(rec, 'approved');
    const cut = applyRedactions(rec, b.edits);
    if (b.label !== undefined && b.label !== rec.label) { if (!own(LABELS, b.label) || (b.label === 'evidence' && rec.proof !== 'matched')) throw new Bad('That label needs a reviewed proof of purchase.', 409); rec.label = b.label; }
    rec.corrections = [...(rec.corrections || []), { text: publicNote(b, 'text', 'Correction note', 500), date: iso(now()) }];
    return cut ? `${cut} field(s) redacted` : '';
  },
  async dispute_open(env, rec) { need(rec, 'approved'); rec.disputed = true; },
  async dispute_close(env, rec) { need(rec, 'approved'); rec.disputed = false; },
  async unpublish(env, rec) { need(rec, 'approved'); rec.state = 'pending'; rec.reopened_at = now(); },
  async reopen(env, rec) { need(rec, 'rejected'); rec.state = 'pending'; rec.reopened_at = now(); delete rec.reason; },
};
async function act(req, env) {
  const b = await body(req, 60000);
  if (typeof b.id !== 'string') throw new Bad('That report is gone.', 404);
  if (RQ.test(b.id) && b.action === 'delete') { await env.KV.delete('rq:' + b.id); await audit(env, b.id, 'moderator', 'request deleted'); return { ok: true }; }
  const rec = REF.test(b.id) ? await getRec(env, 'br:' + b.id) : null;
  if (!rec) throw new Bad('That report is gone.', 404);
  if (b.rev !== rec.rev) throw new Bad('This report changed since you opened it. Open it again.', 409);
  if (b.action === 'delete') { await erase(env, rec); await audit(env, rec.id, 'moderator', 'deleted'); return { ok: true }; }
  if (!own(ACTIONS, b.action)) throw new Bad('Unknown step.');
  const was = rec.state, detail = await ACTIONS[b.action](env, rec, b);
  if (was === 'approved' && rec.state !== 'approved') await publish(env, rec, null);   // hidden before anything else is saved
  await save(env, rec);
  await audit(env, rec.id, 'moderator', b.action, detail || '');
  if (rec.state === 'approved') await publish(env, rec, publicView(rec));
  return { ok: true, state: rec.state };
}
async function proofImage(env, id) {
  const rec = REF.test(id) ? await getRec(env, 'br:' + id) : null, data = rec && await getSealed(env, 'brp:' + id);
  if (!data) return missing();
  await audit(env, id, 'moderator', 'proof viewed');   // logged before it is shown
  if (!rec.proof_seen) { rec.proof_seen = true; rec.rev--; await save(env, rec); }
  return new Response(data.subarray(1), { headers: { 'content-type': data[0] === 80 ? 'image/png' : 'image/jpeg', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff',
    'content-security-policy': "default-src 'none'; sandbox", 'cross-origin-resource-policy': 'same-origin', 'referrer-policy': 'no-referrer', 'content-disposition': 'inline; filename="proof"' } });
}

/** Moderator routes. They run outside the site's CORS wrapper, so no other origin can read them. Null when not ours. */
export async function adminReports(req, env, deps) {
  const url = new URL(req.url), path = url.pathname.replace(/\/+$/, '');
  if (path !== ADMIN && !path.startsWith(ADMIN + '/')) return null;
  if (!reportsOn(env)) return missing();
  const sub = path.slice(ADMIN.length);
  if (req.method === 'GET' && sub === '') {
    const nonce = b64(crypto.getRandomValues(new Uint8Array(16)));
    return new Response(ADMIN_HTML.replaceAll('{{NONCE}}', nonce), { headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-robots-tag': 'noindex, nofollow', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer',
      'content-security-policy': `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` } });
  }
  if (req.method === 'POST' && req.headers.get('origin') !== url.origin) return json({ error: 'Wrong origin.' }, 403);
  const wrap = async (work) => { let direct; const r = await answer(async () => { const x = await work(); if (x instanceof Response) { direct = x; return {}; } return x; }); return direct || r; };
  if (req.method === 'POST' && sub === '/login') return wrap(() => login(req, env));
  if (!(await signedIn(req, env))) return json({ error: 'Sign in.' }, 401);
  if (req.method === 'POST' && sub === '/logout') return json({ ok: true }, 200, { 'set-cookie': `${COOKIE}=; Path=${ADMIN}; Max-Age=0; HttpOnly; Secure; SameSite=Strict` });
  if (req.method === 'GET' && sub === '/list') return wrap(() => queue(env, deps));
  if (req.method === 'GET' && sub === '/item') return wrap(() => item(env, deps, url.searchParams.get('id') || ''));
  if (req.method === 'GET' && sub === '/proof') return wrap(() => proofImage(env, url.searchParams.get('id') || ''));
  if (req.method === 'POST' && sub === '/act') return wrap(() => act(req, env));
  return missing();
}
