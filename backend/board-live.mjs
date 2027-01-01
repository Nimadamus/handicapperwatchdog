// The live betting board feed: hwd-api reads the Watchdog export itself, at most once a minute per Worker instance.
//
// Server to server only. The browser talks to this API and never to the export host. The export names a handicapper by an
// internal slug; it is swapped for the site's masked id here, from a sealed file the build publishes (data/x/live.bin), and
// the slug is never returned, logged or stored. The key label of that file is one /api/pro/key refuses to hand out.
//
// The export re-checks every pick against the graded ledger on each request (started, held, moved, postponed and changed
// picks are gone at once), so a removal shows here within a minute. Validation and the join mirror tools/ranked_pending.py
// and tools/retention.py line for line; tests/test_board_live_parity.py holds the two together.
// When anything here fails, the board falls back to the last good answer or the build's sealed pending.bin, whichever is newer.

const EXPORT = 'https://wd.trustmyrecord.com/api/hwd/pending';   // fixed: never from a request, a setting or a feed
export const BOARD_TTL = 60e3, BOARD_STALE = 90 * 60e3;
const CTX_TTL = 15 * 60e3, TIMEOUT = 6000, MAX_BYTES = 3e6;
const FIELDS = ['league', 'matchup', 'bet_type', 'selection', 'odds', 'line', 'units', 'start', 'posted_at'];
const SOURCE = new Set(['slug', 'league', 'matchup', 'bet_type', 'selection', 'odds', 'line', 'units', 'start', 'lead_min']);
const TEXT = ['selection', 'matchup', 'league', 'bet_type'];

const stamp = (v) => typeof v === 'string' && /T.*(Z|[+-]\d\d:?\d\d)$/.test(v) ? Date.parse(v) : NaN;
const optional = (v, ok) => v == null || (typeof v === 'number' && Number.isFinite(v) && ok(v));

export function normalizeExport(data, nowMs) {
  const age = nowMs - stamp(data?.board_baked_at);
  if (!data || (data.schema != null && data.schema !== 1) || !Array.isArray(data.picks) || !(age >= -60e3 && age < BOARD_STALE)) throw new Error('invalid snapshot');
  const rows = [], seen = new Set();
  let bad = 0;
  for (const p of data.picks) {
    const start = stamp(p?.start);
    if (!p || typeof p !== 'object' || Object.keys(p).some((k) => !SOURCE.has(k)) || !/^th-\d{4}$/.test(p.slug)
      || !TEXT.every((k) => typeof p[k] === 'string' && p[k].trim() && p[k].length <= 150 && !/https?:\/\/|@[\p{L}\p{N}_]|[<>]/iu.test(p[k]))
      || Number.isNaN(start) || !optional(p.odds, (v) => Math.abs(v) >= 100 && Math.abs(v) < 100000) || !optional(p.line, () => true)
      || !optional(p.units, (v) => v > 0 && v <= 1000) || !optional(p.lead_min, (v) => Math.abs(v) < 1e7)) { bad++; continue; }
    if (start <= nowMs) continue;
    const sig = JSON.stringify(['slug', 'league', 'matchup', 'bet_type', 'selection', 'line', 'start'].map((k) => String(p[k]).trim().toLowerCase()));
    if (seen.has(sig)) continue;
    seen.add(sig);
    const row = { slug: p.slug };
    for (const k of FIELDS) row[k] = p[k] ?? null;
    row.posted_at = p.lead_min == null ? null : new Date(Math.min(start - p.lead_min * 60e3, nowMs)).toISOString().slice(0, 19) + 'Z';
    rows.push(row);
  }
  if (bad * 2 > data.picks.length) throw new Error('export format changed');   // never an almost empty board because one field was renamed
  return { baked_at: data.board_baked_at, picks: rows };
}

// The records file is lines of text, "th-0001 <masked id> {record}", so only the accounts on the board are ever parsed: a Worker has little CPU time.
export function records(file) {
  if (typeof file?.rows !== 'string') throw new Error('bad records file');
  return { built_at: file.built_at || null, by: new Map(file.rows.split('\n').map((l) => [l.slice(0, 7), l])) };
}
export function joinBoard(rows, ctx) {
  const board = [];
  for (const { slug, ...p } of rows) {
    const line = ctx.by.get(slug);
    if (!line) continue;   // not a tracked account on the site yet, or quiet for weeks: the next build adds it
    const id = line.slice(8, 18), c = JSON.parse(line.slice(19));
    const row = { ...p, id, name: c.name ?? null, cw: c.w, cl: c.l, cp: c.p, cpicks: c.picks, cu: c.units ?? null, croi: c.roi ?? null, tier: c.tier ?? null, r30: c.r30 ?? null, sport: c.bs?.[p.league] ?? null };
    if (c.u) row.u = c.u;
    if (c.src) row.src = c.src;
    board.push(row);
  }
  if (rows.length >= 5 && board.length * 2 < rows.length) throw new Error('export does not match the site');
  const cu = (r) => r.cu ?? -1e9;
  return board.sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : cu(b) - cu(a)));
}

// What anyone may see: safe public game aggregates (never a side, pick, price or account). Same rules as tools/board_preview.py.
export function previewCounts(picks, bakedAt) {
  const games = new Map(), leagues = new Map(), accounts = new Set();
  for (const p of picks) {
    const k = JSON.stringify([p.league, p.matchup, p.start]);
    const g = games.get(k) || { league: p.league, matchup: p.matchup, start: p.start, n: 0, accts: new Set(), est: new Set() };
    g.n++; g.accts.add(p.id);
    if ((p.cpicks || 0) >= 100 || p.tier === 'established') g.est.add(p.id);
    games.set(k, g); accounts.add(p.id);
  }
  for (const g of games.values()) { const l = leagues.get(g.league) || [0, 0]; l[0]++; l[1] += g.n; leagues.set(g.league, l); }
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0), bucket = (n) => { const b = [50, 25, 10, 5].find((x) => n >= x); return b ? b + '+' : ''; };
  return { baked_at: picks.length ? bakedAt : null, totals: { picks: picks.length, accounts: accounts.size, games: games.size },
    leagues: [...leagues].filter(([, v]) => v[1] >= 5).map(([k, v]) => [k, v[0]]).sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])),
    games: [...games.values()].sort((a, b) => Date.parse(a.start) - Date.parse(b.start) || cmp(a.league, b.league) || cmp(a.matchup, b.matchup)).slice(0, 8)
      .map((g) => ({ league: g.league, matchup: g.matchup, start: g.start, bucket: bucket(g.n), picks: g.n, accounts: g.accts.size, established: g.est.size })) };
}

let ctxCache = null, lastLive = null, answer = null, downUntil = 0;
export function resetBoard() { ctxCache = lastLive = answer = null; downUntil = 0; }   // tests

async function readExport(env, deps, nowMs) {
  const r = await deps.fetch(EXPORT, { headers: { 'x-watchdog-token': env.HWD_EXPORT_TOKEN, 'user-agent': 'HandicapperWatchdog/1.0' },
    redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(TIMEOUT) });
  if (r.status !== 200) throw new Error('export ' + r.status);
  const text = await r.text();
  if (text.length > MAX_BYTES) throw new Error('export too large');
  return normalizeExport(JSON.parse(text), nowMs);
}
async function context(deps, openSealed, nowMs) {
  if (ctxCache && nowMs - ctxCache.at < CTX_TTL) return ctxCache.data;
  try {
    ctxCache = { at: nowMs, data: records(await openSealed('live')) };
  } catch (e) { if (!ctxCache || nowMs - ctxCache.at > 6 * 3600e3) throw e; }   // records a few builds old are fine; the picks are not
  return ctxCache.data;
}
async function refresh(env, deps, openSealed, nowMs) {
  if (env.HWD_EXPORT_TOKEN) {
    try {
      const [feed, ctx] = await Promise.all([readExport(env, deps, nowMs), context(deps, openSealed, nowMs)]);
      return (lastLive = { source: 'live', baked_at: feed.baked_at, built_at: ctx.built_at, checked_at: new Date(nowMs).toISOString(), picks: joinBoard(feed.picks, ctx) });
    } catch (e) { console.warn('live board: using the fallback,', e?.name === 'TimeoutError' ? 'timeout' : /^(export|invalid|bad)/.test(e?.message) ? e.message : 'unavailable'); }
  }
  let built = null;
  try { built = await openSealed('pending'); } catch (e) { if (!lastLive) throw e; }
  // Never step back in time: a pick already seen leaving the live list must not return from an older build.
  if (lastLive && !(built && Date.parse(built.baked_at) > Date.parse(lastLive.checked_at))) return lastLive;
  return { source: 'build', baked_at: built.baked_at || null, built_at: built.built_at || null, checked_at: built.baked_at || null, picks: built.picks || [] };
}

// openSealed(name) reads and opens data/x/<name>.bin. One answer is shared for a minute by everybody on this instance.
// While one request refreshes, others get the answer that is about to be replaced: a Worker request must not wait on
// another request's connection.
export async function liveBoard(env, deps, openSealed, nowMs = Date.now()) {
  const site = env.SITE_URL || '';
  if (!answer || answer.site !== site || nowMs - answer.at >= BOARD_TTL) {
    const old = answer && answer.site === site ? answer : null;
    if (!old?.data || !(old.busy > nowMs) || nowMs - old.at >= 2 * BOARD_TTL) {
      if (nowMs < downUntil) throw new Error('unavailable');   // both sources just failed: do not hit them for every visitor
      if (old) old.busy = nowMs + 2 * TIMEOUT;
      try { answer = { site, at: nowMs, busy: 0, data: await refresh(env, deps, openSealed, nowMs) }; }
      catch (e) { if (old) old.busy = 0; downUntil = nowMs + 10e3; throw e; }
    }
  }
  const { picks, ...head } = answer.data, age = nowMs - Date.parse(head.baked_at || '');
  // An old list is never shown as current: say when it is from and send no picks.
  if (!(age <= BOARD_STALE)) return { ...head, stale: true, picks: [] };
  return { ...head, stale: false, picks: picks.filter((p) => Date.parse(p.start) > nowMs) };
}
