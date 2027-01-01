/* The betting board (Watchdog Pro).
   One renderer, two uses. live: the member board, filled by /api/pro/board after the API has checked the subscription.
   preview: the public page. It holds one settled game and the public counts for live games. No live pick, side, price or
   account is ever sent to that view, so there is nothing behind the closed sections to uncover. */
(function (root) {
  'use strict';
  var STALE_MS = 90 * 60e3, AGING_MS = 45 * 60e3, POLL_MS = 60e3, TICK_MS = 30e3, ROWS = 40;
  var ZONE = 'America/Los_Angeles';

  // ---------- pure helpers ----------
  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function plural(n, one, many) { return n.toLocaleString('en-US') + ' ' + (n === 1 ? one : many || one + 's'); }
  function clock(ms) { return new Intl.DateTimeFormat('en-US', { timeZone: ZONE, hour: 'numeric', minute: '2-digit' }).format(ms) + ' PT'; }
  function dayKey(ms) { return new Intl.DateTimeFormat('en-CA', { timeZone: ZONE }).format(ms); }
  function dayName(ms, now) {
    var k = dayKey(ms);
    if (k === dayKey(now)) return 'Today';
    if (k === dayKey(now + 864e5)) return 'Tomorrow';
    return new Intl.DateTimeFormat('en-US', { timeZone: ZONE, weekday: 'long', month: 'short', day: 'numeric' }).format(ms);
  }
  function when(ms, now) { var d = dayName(ms, now); return (d === 'Today' || d === 'Tomorrow' ? d : new Intl.DateTimeFormat('en-US', { timeZone: ZONE, weekday: 'short', month: 'short', day: 'numeric' }).format(ms)) + ', ' + clock(ms); }
  function ago(ms, now) { var m = Math.max(0, Math.round((now - ms) / 60e3)); return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min ago'; }
  function before(min) { return min < 90 ? min + ' min before start' : min < 2880 ? Math.round(min / 60) + ' hours before start' : Math.round(min / 1440) + ' days before start'; }
  function signed(n, d) { if (n == null || !isFinite(n)) return ''; var s = Math.abs(n).toFixed(d == null ? 2 : d); return (n > 0 ? '+' : n < 0 && +s ? '-' : '') + s; }
  function tone(n) { return n > 0 ? 'pos' : n < 0 ? 'neg' : 'flat'; }
  function odds(n) { return n == null ? '' : n > 0 ? '+' + n : String(n); }
  function teams(m) { var i = String(m).indexOf(' @ '); return i < 0 ? [String(m), ''] : [m.slice(0, i), m.slice(i + 3)]; }

  // What a pick is on. side: away, home, draw, over, under, or '' when the wording does not say.
  function market(p) {
    var t = String(p.bet_type || ''), period = /^(1H|first half)\b/i.test(t) ? 'First half' : (/^(2H|second half|[1-4]Q|[1-3]P|F5|first 5|first five)\b/i.exec(t) || [''])[0];
    var rest = t.toLowerCase(), sel = String(p.selection || '').trim(), low = sel.toLowerCase(), tm = teams(p.matchup), side = '', kind, m;
    kind = /team total/.test(rest) ? 'Team total' : /spread|run line|puck line|handicap/.test(rest) ? 'Spread' : /moneyline|money line/.test(rest) ? 'Moneyline' : /total/.test(rest) ? 'Total' : t || 'Other';
    if (kind === 'Team total') {
      m = /^(.*?)\s+(over|under)\b/i.exec(sel);
      if (m) { side = m[2].toLowerCase(); return { kind: kind, period: period, side: side, team: m[1] }; }
    } else if (kind === 'Total') { m = /^(over|under)\b/i.exec(sel); if (m) side = m[1].toLowerCase(); }
    else if (kind === 'Spread' || kind === 'Moneyline') {
      var name = low.replace(/\s*(?:[-+]?\d+(?:\.\d+)?|pk|pick|ml)$/i, '').trim();
      side = name === tm[0].toLowerCase() || low === tm[0].toLowerCase() ? 'away' : name === tm[1].toLowerCase() || low === tm[1].toLowerCase() ? 'home' : /^(draw|tie)$/.test(name) ? 'draw' : '';
    }
    return { kind: kind, period: period, side: side, team: '' };
  }
  // Spread and moneyline on one team are one opinion on the side. Totals are their own question.
  function family(m) {
    if (!m.side) return '';
    if (m.kind === 'Spread' || m.kind === 'Moneyline') return 'side|' + m.period;
    if (m.kind === 'Total') return 'total|' + m.period;
    if (m.kind === 'Team total') return 'tt|' + m.period + '|' + m.team.toLowerCase();
    return '';
  }
  function normalise(rows) {
    return (rows || []).map(function (p, i) {
      var t = teams(p.matchup), m = market(p), s = p.sport;
      return { i: i, id: p.id, name: p.name || '#' + String(p.id || '').slice(0, 6).toUpperCase(), u: p.u || '', src: p.src || '', league: p.league || 'Other',
        matchup: p.matchup, game: [p.league, p.matchup, p.start].join('|'), away: t[0], home: t[1], start: Date.parse(p.start), m: m, fam: family(m),
        wager: (m.period ? m.period + ' ' : '') + (m.period ? m.kind.toLowerCase() : m.kind), sel: String(p.selection || ''), odds: p.odds, units: p.units,
        posted: p.posted_at ? Date.parse(p.posted_at) : null, lead: p.lead,
        recent: Array.isArray(p.recent) ? p.recent : [],
        lg: s ? { n: s[0], units: s[1], roi: s[2], win: s[3], rec: s[4], priced: s[5] } : null,
        all: p.cpicks != null ? { n: p.cpicks, units: p.cu, roi: p.croi, win: p.cw + p.cl ? 100 * p.cw / (p.cw + p.cl) : null, rec: p.cw + '-' + p.cl + (p.cp ? '-' + p.cp : '') } : null,
        r30: p.r30 || null, tier: p.tier || '', r: p.r, pl: p.pl, key: [p.id, p.matchup, p.start, p.bet_type, p.selection].join('|') };
    });
  }
  // How many different handicappers. An account with the spread and the moneyline on one team is counted once.
  function heads(list) { var s = {}; list.forEach(function (p) { s[p.id] = 1; }); return Object.keys(s).length; }
  function onSide(list, kind, side, period) { return list.filter(function (p) { return p.fam === kind + '|' + (period || '') && p.m.side === side; }); }
  function upIn(list) { var s = {}; list.forEach(function (p) { if (p.lg && p.lg.units > 0) s[p.id] = 1; }); return Object.keys(s).length; }
  function groupBy(list, f) { var o = Object.create(null), keys = []; list.forEach(function (x) { var k = f(x); if (!o[k]) { o[k] = []; keys.push(k); } o[k].push(x); }); return keys.map(function (k) { return { k: k, list: o[k] }; }); }
  // One account can back both teams, or hold two bets on one side. The table says so.
  function flags(list) {
    var by = {}, out = {};
    list.forEach(function (p) { if (p.fam) (by[p.id + '|' + p.game + '|' + p.fam] = by[p.id + '|' + p.game + '|' + p.fam] || []).push(p); });
    Object.keys(by).forEach(function (k) {
      var g = by[k]; if (g.length < 2) return;
      var both = g.some(function (p) { return p.m.side !== g[0].m.side; });
      g.forEach(function (p) { out[p.i] = both ? 'Both sides' : 'Same side twice'; });
    });
    return out;
  }
  // Blank values stay last in either direction. Equal values fall back to league units, then the name.
  function sorter(get, dir) {
    return function (a, b) {
      var x = get(a), y = get(b), ex = x == null || x === '', ey = y == null || y === '';
      if (ex !== ey) return ex ? 1 : -1;
      var c = ex ? 0 : typeof x === 'string' ? x.localeCompare(y) : x - y;
      if (c) return c * dir;
      var u = (b.lg ? b.lg.units : -1e9) - (a.lg ? a.lg.units : -1e9);
      return u || a.name.localeCompare(b.name) || a.i - b.i;
    };
  }
  function toWin(rec) { var x = /^(\d+)-(\d+)/.exec(rec || ''); return x ? +x[1] - +x[2] : null; }
  var COLS = {
    name: ['Handicapper', function (p) { return p.name.toLowerCase().replace(/^@/, ''); }, 1], src: ['Source', function (p) { return p.src; }, 1],
    rec: ['Record', function (p) { return p.st && toWin(p.st.rec); }, -1], units: ['Units', function (p) { return p.st && p.st.units; }, -1],
    roi: ['ROI', function (p) { return p.st && p.st.roi; }, -1], win: ['Win %', function (p) { return p.st && p.st.win; }, -1],
    sel: ['Pick', function (p) { return p.sel; }, 1], odds: ['Odds', function (p) { return p.odds; }, -1], stake: ['Stake', function (p) { return p.units; }, -1],
    n: ['Graded', function (p) { return p.st && p.st.n; }, -1], r30: ['Last 30 days', function (p) { return p.r30 && p.r30.picks ? p.r30.net : null; }, -1], open: ['Pending', function (p) { return p.count; }, -1],
    res: ['Result', function (p) { return p.pl; }, -1]
  };
  var lib = { market: market, family: family, normalise: normalise, heads: heads, onSide: onSide, upIn: upIn, flags: flags, sorter: sorter, signed: signed, COLS: COLS, STALE_MS: STALE_MS };
  if (typeof module !== 'undefined' && module.exports) { module.exports = lib; return; }

  function stage(e) { try { if (root.HWDT && HWDT.stage) HWDT.stage(e); } catch (x) { /* analytics never blocks the board */ } }

  // ---------- the board ----------
  // o: {mode: 'live' | 'preview', picks, baked_at, demo, preview, embed, ctaHref, base, profile(p), load(), follows, follow(id, on)}
  function mount(el, o) {
    var live = o.mode === 'live', now = Date.now();
    var S = { tab: 'games', league: '', wager: '', src: '', q: '', posOnly: false, gsort: 'start', game: '', side: '', sort: ['units', -1], lsort: ['units', -1], open: {}, more: false, reveal: false, sealed: null };
    var D = { picks: [], baked: 0, checkedAt: 0, withheld: false, error: '', busy: false, fresh: {}, seen: null }, follows = {}, followNote = '', dead = false, timers = [];
    var demoMeta = o.demo || null;
    var demoList = (o.demo && Array.isArray(o.demo.demos) && o.demo.demos.length ? o.demo.demos : o.demo ? [o.demo] : []).map(function (dm) {
      return { picks: normalise(dm.picks), start: Date.parse(dm.start), day: dm.day || '', final: dm.final, league: dm.league, matchup: dm.matchup };
    });
    var demo = demoList[0] || null;
    function demoFor(gameId) {
      if (!gameId) return (S.league && demoList.find(function (d) { return d.league === S.league; })) || demo;
      return demoList.find(function (d) { return d.picks[0] && d.picks[0].game === gameId; }) || demo;
    }
    var pub = o.preview || null;
    el.classList.add('bb'); if (o.embed) el.classList.add('bb-embed');
    el.innerHTML = '<div class="bb-head"></div><div class="bb-tools"></div><div class="bb-view"></div><p class="sr" role="status" aria-live="polite"></p>';
    var head = el.children[0], tools = el.children[1], view = el.children[2], say = el.children[3];

    function take(d) {
      var rows = normalise(d.picks), seen = {};
      D.baked = Date.parse(d.baked_at) || 0; D.checkedAt = d.source === 'live' ? Date.parse(d.checked_at) || 0 : 0; D.withheld = !!d.stale; D.fresh = {};
      rows.forEach(function (p) { seen[p.key] = 1; if (D.seen && !D.seen[p.key]) D.fresh[p.key] = 1; });
      if (!d.stale) D.seen = seen;
      D.picks = d.stale ? [] : rows;
    }
    function drop() { D.picks = []; D.seen = null; D.fresh = {}; }
    // Games leave the board the moment they start, without waiting for the next refresh.
    function expire() {
      now = Date.now();
      var n = D.picks.length;
      D.picks = D.picks.filter(function (p) { return p.start > now; });
      if (D.baked && now - D.baked > STALE_MS && !D.withheld) { D.withheld = true; drop(); return true; }
      return n !== D.picks.length;
    }
    function base() {
      if (live) return D.picks;
      if (!demoList.length) return [];
      var out = [];
      demoList.forEach(function (d) { out = out.concat(d.picks); });
      return out;
    }
    function inGame() { return S.tab === 'games' && S.game; }
    function match(p, skip) {
      if (S.league && skip !== 'league' && p.league !== S.league) return false;
      if (S.wager && skip !== 'wager' && p.wager !== S.wager) return false;
      if (S.src && skip !== 'src' && p.src !== S.src) return false;
      if (S.posOnly && !(p.lg && p.lg.units > 0)) return false;
      if (S.q && skip !== 'q') {
        var hay = (p.name + ' ' + p.matchup + ' ' + p.sel + ' ' + p.league + ' ' + p.src).toLowerCase();
        if (!S.q.toLowerCase().split(/\s+/).every(function (w) { return hay.indexOf(w) >= 0; })) return false;
      }
      return true;
    }
    function rows(skip) { return base().filter(function (p) { return match(p, skip); }); }

    // ----- pieces -----
    function star(id, name) {
      var on = !!follows[id];
      return '<button type="button" class="bb-star' + (on ? ' on' : '') + '" data-act="follow" data-id="' + esc(id) + '" data-k="f' + esc(id) + '" aria-pressed="' + on + '" aria-label="' + (on ? 'Unfollow ' : 'Follow ') + esc(name) + '" title="' + (on ? 'Following' : 'Follow') + '">' + (on ? '★' : '☆') + '</button>';
    }
    function source(s) { return s ? '<span class="bb-src s-' + esc(s.toLowerCase().replace(/[^a-z]/g, '')) + '">' + esc(s) + '</span>' : ''; }
    function units(n) { return n == null ? '<span class="dim">None</span>' : '<b class="num ' + tone(n) + '">' + signed(n) + 'u</b>'; }
    function who(p) {
      var href = p.u ? 'handicappers/' + encodeURIComponent(p.u) + '/' : 'handicappers/' + encodeURIComponent(p.id) + '.html';
      return '<a class="bb-who" href="' + esc((o.base || '') + href) + '">' + esc(p.name) + '</a>';
    }
    function bar(a, b) { var t = a + b; return '<div class="bb-split" aria-hidden="true">' + (t ? '<i class="a" style="width:' + (100 * a / t).toFixed(1) + '%"></i><i class="h" style="width:' + (100 * b / t).toFixed(1) + '%"></i>' : '') + '</div>'; }

    function card(g, settled, demoObj) {
      var p = g.list[0], a = heads(onSide(g.list, 'side', 'away')), h = heads(onSide(g.list, 'side', 'home')), ov = heads(onSide(g.list, 'total', 'over')), un = heads(onSide(g.list, 'total', 'under'));
      var other = g.list.filter(function (x) { return x.fam !== 'side|' && x.fam !== 'total|'; }).length, best = {}, top;
      g.list.forEach(function (x) { if (!best[x.id]) best[x.id] = x; });
      top = Object.keys(best).map(function (k) { return best[k]; }).sort(sorter(function (x) { return x.lg && x.lg.units; }, -1)).slice(0, 3);
      var settledTag = 'Settled · Free Demo';
      if (settled && demoObj && demoObj.final) {
        settledTag = 'Settled' + (demoObj.day ? ' · ' + esc(demoObj.day) : '') + ' · Final ' + demoObj.final[p.away] + '-' + demoObj.final[p.home];
      }
      return '<article class="bb-card' + (settled ? ' settled' : '') + '"><div class="bb-chead"><span class="bb-lg">' + esc(p.league) + '</span>' +
        (settled ? '<span class="bb-tag gold">' + settledTag + '</span>' : '<time datetime="' + new Date(p.start).toISOString() + '">' + esc(when(p.start, now)) + '</time>') + '</div>' +
        '<h3 class="bb-teams"><span class="a"><em>' + esc(p.away) + '</em><b class="num">' + a + '</b></span><span class="h"><em>' + esc(p.home) + '</em><b class="num">' + h + '</b></span></h3>' + bar(a, h) +
        '<p class="bb-mini"><span>Over <b class="num">' + ov + '</b> · Under <b class="num">' + un + '</b></span>' + (other ? '<span>Other markets <b class="num">' + other + '</b></span>' : '') + (settled ? '<span>Graded <b class="num">' + wl(g.list) + '</b></span>' : '') + '</p>' +
        '<ul class="bb-top">' + top.map(function (x) {
          return '<li><span class="n">' + esc(x.name) + '</span>' + (x.lg ? units(x.lg.units) : '<span class="dim">no ' + esc(x.league) + ' record</span>') + '<span class="s">' + esc(x.sel) + (x.m.kind === 'Moneyline' ? ' ML' : '') + '</span></li>';
        }).join('') + '</ul>' +
        '<div class="bb-cfoot"><span>' + plural(heads(g.list), 'handicapper') + ' · ' + plural(g.list.length, 'pick') + '</span><button type="button" class="bb-open" data-act="game" data-id="' + esc(g.k) + '" data-k="g' + esc(g.k) + '" aria-label="Open ' + esc(p.matchup) + '">' + (settled ? 'Inspect picks &amp; records' : 'Open matchup') + '</button></div></article>';
    }
    // The same safe aggregate shape for every live game. Never reveals a side, selection, price or individual account.
    function sealedCard(g) {
      var t = teams(g.matchup), i = pub.games.indexOf(g);
      var acctTxt = g.accounts ? '<b>' + g.accounts.toLocaleString('en-US') + ' tracked handicapper' + (g.accounts === 1 ? '' : 's') + '</b> posted <b>' + (g.picks || g.accounts).toLocaleString('en-US') + ' pick' + ((g.picks || g.accounts) === 1 ? '' : 's') + '</b> on this game.'
        : (g.bucket ? '<b>' + esc(g.bucket) + ' picks</b> posted on this game.' : 'Tracked picks posted on this game.');
      var estTxt = g.established ? ' <span>' + g.established.toLocaleString('en-US') + ' have established records (100+ graded picks).</span>' : '';
      var upd = pub && pub.baked_at ? 'Updated ' + esc(clock(Date.parse(pub.checked_at || pub.baked_at))) : '';
      return '<article class="bb-card sealed"><div class="bb-chead"><span class="bb-lg">' + esc(g.league) + '</span><time datetime="' + esc(g.start) + '">' + esc(when(Date.parse(g.start), now)) + '</time></div>' +
        '<h3 class="bb-teams"><span><em>' + esc(t[0]) + '</em></span><span><em>' + esc(t[1]) + '</em></span></h3>' +
        '<div class="bb-agg"><p>' + acctTxt + estTxt + '</p><p class="bb-agg-sub">See who took each side and investigate their complete graded betting histories.' + (upd ? ' <small>' + upd + '</small>' : '') + '</p></div>' +
        '<div class="bb-cfoot"><span>Selections locked before start</span><button type="button" class="bb-open pro" data-act="sealed" data-id="' + i + '" data-k="s' + i + '" aria-label="Unlock picks and records for ' + esc(g.matchup) + '">Unlock Picks &amp; Records</button></div></article>';
    }
    function cta(slot, text) { return '<a class="btn pro" href="' + esc(o.ctaHref || 'pricing.html') + '" data-bb-cta data-offer="' + slot + '">' + esc(text || 'Get Watchdog Pro, $49.99 a month') + '</a>'; }

    function empty(title, text, clear) { return '<div class="bb-empty"><h3>' + esc(title) + '</h3><p>' + esc(text) + '</p>' + (clear ? '<button type="button" class="btn sm ghost" data-act="clear" data-k="clear">Clear filters</button>' : '') + '</div>'; }
    function filtered() { return !!(S.league || S.wager || S.src || S.q); }

    // ----- screens -----
    function games() {
      if (!live) return previewGames();
      if (D.withheld) return empty('Picks are paused', 'The last update is more than 90 minutes old, so nothing is shown as current. The board returns with the next update. It checks again every 5 minutes.');
      var gs = groupBy(rows(), function (p) { return p.game; });
      if (!gs.length) return filtered() ? empty('No games match these filters', 'Try another league, wager type or source.', true) : empty('No upcoming picks right now', 'New picks appear here as soon as a tracked handicapper posts one for a game that has not started.');
      var by = { start: function (a, b) { return a.list[0].start - b.list[0].start; }, picks: function (a, b) { return b.list.length - a.list.length; }, heads: function (a, b) { return heads(b.list) - heads(a.list); } };
      gs.sort(function (a, b) { return by[S.gsort](a, b) || by.start(a, b) || a.k.localeCompare(b.k); });
      if (S.gsort !== 'start') return '<div class="bb-cards">' + gs.map(function (g) { return card(g); }).join('') + '</div>';
      return groupBy(gs, function (g) { return dayName(g.list[0].start, now); }).map(function (d) {
        return '<h2 class="bb-day">' + esc(d.k) + '<span>' + plural(d.list.length, 'game') + '</span></h2><div class="bb-cards">' + d.list.map(function (g) { return card(g); }).join('') + '</div>';
      }).join('');
    }
    function previewGames() {
      var out = '', ok = pub && now - Date.parse(pub.baked_at) <= STALE_MS;
      var next = ok ? pub.games.filter(function (g) { return Date.parse(g.start) > now && (!S.league || g.league === S.league); }).slice(0, o.embed ? 2 : 8) : [];
      var shownDemos = demoList.filter(function (d) { return d.picks.length && (!S.league || d.league === S.league); });
      if (!shownDemos.length && demo && demo.picks.length && !S.league) shownDemos = [demo];
      var slateBanner = '';
      if (!o.embed && demoList.length) {
        var slateLabel = (demoMeta && demoMeta.slate_label) || (demo && demo.day ? 'Completed game — ' + demo.day + ' (PT)' : 'Free completed-game demo');
        var stot = (demoMeta && demoMeta.slate_totals) || { games: demoList.length, picks: base().length, accounts: heads(base()) };
        slateBanner = '<div class="bb-slate-banner"><div><span class="bb-tag gold">' + (demoMeta && demoMeta.slate_is_yesterday ? 'Yesterday\u2019s Free Slate' : 'Free Completed Slate') + '</span><b>' + esc(slateLabel) + '</b><span>' + plural(stot.games, 'completed game') + ' · ' + plural(stot.picks, 'independently graded pick') + ' · ' + plural(stot.accounts, 'tracked handicapper') + ' · Every win, loss and push included. No signup required.</span></div></div>';
      }
      var demoCards = (o.embed ? shownDemos.slice(0, 1) : shownDemos).map(function (d) { return card({ k: d.picks[0].game, list: d.picks }, true, d); }).join('');
      var liveCards = next.map(sealedCard).join('');
      out = demoCards + liveCards;
      return slateBanner + '<div class="bb-cards">' + out + '</div>' + (ok ? '' : '<p class="bb-note">Live games are being updated. The settled examples remain open in the meantime.</p>') +
        (ok && !next.length ? '<div class="bb-empty"><h3>No upcoming picks are available right now</h3><p>Explore a finished game and see exactly how we track and grade public picks.</p>' + (demo ? '<button type="button" class="btn sm pro" data-act="game" data-id="' + esc(demo.picks[0].game) + '" data-k="emptyDemo">Explore a finished game free</button>' : '') + '</div>' : '') +
        '<div class="bb-sell"><div><b>' + (ok ? plural(pub.totals.picks, 'live pick') + ' on ' + plural(pub.totals.games, 'game') + ' behind this board' : 'The live board is for members') + '</b><span>Every side, line, price and stake, with the independently graded record of the handicapper who posted it. $49.99/mo or $499 lifetime.</span></div>' + cta('board_grid', 'Unlock Picks & Records') + '</div>';
    }
    function sealedView() {
      var g = pub.games[S.sealed], t = teams(g.matchup), dm = demoList.find(function (d) { return d.league === g.league; }) || demo;
      return back('All games') + '<div class="bb-mhead"><span class="bb-lg">' + esc(g.league) + '</span><h2>' + esc(t[0]) + '<small>at</small>' + esc(t[1]) + '</h2><p>' + esc(when(Date.parse(g.start), now)) + (g.bucket ? ' · ' + esc(g.bucket) + ' picks listed' : '') + '</p></div>' +
        '<div class="bb-up"><div><h3>This game is open to members</h3><p>Members see, before the start:</p><ul><li>How many handicappers are on each side and each total</li><li>Every pick with its line, price, stake and posting time, when the handicapper gave them</li><li>Each handicapper’s graded ' + esc(g.league) + ' record beside the pick, losses included</li><li>Sorting by units, ROI and win rate, and alerts from the handicappers you follow</li></ul><p class="dim">These picks are not in this page. They are sent only to signed in members.</p></div>' +
        '<div class="bb-upbuy"><b class="num">$49.99</b><span>a month, or <b>$499 once</b> for lifetime. Cancel monthly any time.</span>' + cta('board_game', 'Get Watchdog Pro') + (dm ? '<button type="button" class="btn ghost" data-act="game" data-id="' + esc(dm.picks[0].game) + '" data-k="demo">Open settled ' + esc(dm.league) + ' example</button>' : '') + '<a class="small" href="' + esc(o.base || '') + 'account.html">Already a member? Sign in</a></div></div>';
    }
    function back(t) { return '<button type="button" class="bb-back" data-act="back" data-k="back"><span aria-hidden="true">←</span> ' + esc(t) + '</button>'; }

    function sideFilter(list) {
      if (!S.side) return list;
      var k = S.side.split('~');
      return list.filter(function (p) { return k[0] === 'q' ? p.fam === k[1] && p.m.side === k[2] : p.wager === k[1] && (p.m.team + p.m.side || 'other') === k[2]; });
    }
    function sideLabel(all) {
      var k = S.side.split('~'), p = sideFilter(all)[0]; if (!p) return '';
      return k[0] === 'q' ? (k[2] === 'away' ? p.away : k[2] === 'home' ? p.home : k[2] === 'over' ? 'Over' : 'Under') : p.wager + ', ' + sideName(p);
    }
    function sideName(p) { return p.m.side === 'away' ? p.away : p.m.side === 'home' ? p.home : p.m.team ? p.m.team + ' ' + p.m.side : p.m.side ? p.m.side[0].toUpperCase() + p.m.side.slice(1) : 'Other'; }
    function wl(list) { var w = 0, l = 0, u = 0; list.forEach(function (p) { if (p.r === 'W') w++; else if (p.r === 'L') l++; u += p.pl || 0; }); return w + '-' + l; }

    function matchup() {
      var all = base().filter(function (p) { return p.game === S.game; }), dm = !live;
      if (!all.length) return back('All games') + empty(D.withheld ? 'Picks are paused' : 'This game is no longer on the board', D.withheld ? 'The last update is more than 90 minutes old, so nothing is shown as current.' : 'It has started, or its picks were taken down. Graded results go to each handicapper’s record.');
      var p0 = all[0], lg = p0.league, reveal = dm && S.reveal, curDemo = dm ? demoFor(S.game) : null;
      var q = [['side|', 'away', p0.away, 'a'], ['side|', 'home', p0.home, 'h'], ['total|', 'over', 'Over', 'o'], ['total|', 'under', 'Under', 'u']].map(function (x) {
        var l = onSide(all, x[0].slice(0, -1), x[1]), k = 'q~' + x[0] + '~' + x[1], n = heads(l), up = upIn(l);
        return '<button type="button" class="bb-q ' + x[3] + (S.side === k ? ' on' : '') + '" data-act="side" data-id="' + esc(k) + '" data-k="' + esc(k) + '" aria-pressed="' + (S.side === k) + '"' + (n ? '' : ' disabled') + '><span>' + esc(x[2]) + '</span><b class="num">' + n + '</b><small>' + (n ? up + ' of ' + n + ' up in ' + esc(lg) : 'No picks') + (reveal && l.length ? ' · picks went ' + wl(l) : '') + '</small></button>';
      }).join('');
      var order = ['Spread', 'Moneyline', 'Total', 'Team total'];
      var mk = groupBy(all, function (p) { return p.wager; }).sort(function (a, b) { function r(g) { var i = order.indexOf(g.list[0].m.kind); return (g.list[0].m.period ? 10 : 0) + (i < 0 ? 9 : i); } return r(a) - r(b); }).map(function (g) {
        var tot = g.list.length;
        return '<div class="bb-mk"><span>' + esc(g.k) + '</span><div>' + groupBy(g.list, function (p) { return p.m.team + p.m.side || 'other'; }).sort(function (a, b) { return b.list.length - a.list.length; }).map(function (s) {
          var k = 'm~' + g.k + '~' + s.k, pc = Math.round(100 * s.list.length / tot);
          return '<button type="button" class="' + (S.side === k ? 'on' : '') + '" style="--p:' + pc + '%" data-act="side" data-id="' + esc(k) + '" data-k="' + esc(k) + '" aria-pressed="' + (S.side === k) + '"><em>' + esc(sideName(s.list[0])) + '</em><b class="num">' + s.list.length + '</b><small class="num">' + pc + '%</small></button>';
        }).join('') + '</div></div>';
      }).join('');
      var headHtml = '<div class="bb-mhead"><span class="bb-lg">' + esc(lg) + '</span>' + (dm ? '<span class="bb-tag gold">Settled example</span>' : '') +
        '<h2>' + esc(p0.away) + '<small>at</small>' + esc(p0.home) + '</h2><p>' + (dm ? 'Kickoff ' + esc(new Intl.DateTimeFormat('en-US', { timeZone: ZONE, weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(p0.start)) + ', ' + esc(clock(p0.start)) : esc(when(p0.start, now))) + '</p>' +
        '<dl class="bb-tiles"><div><dt>Handicappers</dt><dd class="num">' + heads(all) + '</dd></div><div><dt>' + (dm ? 'Picks' : 'Pending picks') + '</dt><dd class="num">' + all.length + '</dd></div><div><dt>Up in ' + esc(lg) + '</dt><dd class="num">' + upIn(all) + '</dd></div>' +
        (reveal && curDemo ? '<div><dt>Final</dt><dd class="num">' + curDemo.final[p0.away] + '-' + curDemo.final[p0.home] + '</dd></div>' : '<div><dt>' + (dm ? 'Shown as' : 'Updated') + '</dt><dd>' + (dm ? 'Before kickoff' : esc(ago(D.baked, now))) + '</dd></div>') + '</dl></div>';
      var rv = '';
      if (dm && curDemo) {
        var upl = all.filter(function (p) { return p.lg && p.lg.units > 0; }), dn = all.filter(function (p) { return p.lg && !(p.lg.units > 0); });
        rv = '<div class="bb-reveal"><div>' + (reveal ? '<b>' + esc(p0.away) + ' ' + curDemo.final[p0.away] + ', ' + esc(p0.home) + ' ' + curDemo.final[p0.home] + '. All picks: ' + wl(all) + '.</b><span>Handicappers who were up in ' + esc(lg) + ' went ' + wl(upl) + ' here. Those who were not went ' + wl(dn) + '. One game is not a track record, and past results do not predict the next one.</span>' :
          '<b>These are the picks as they stood before kickoff.</b><span>Records are from before the game. Sort, filter and open any row, then see how every pick was graded.</span>') + '</div><button type="button" class="btn sm" data-act="reveal" data-k="reveal" aria-pressed="' + S.reveal + '">' + (S.reveal ? 'Hide results' : 'Reveal the results') + '</button></div>';
      }
      var demoDate = dm ? new Intl.DateTimeFormat('en-US', { timeZone: ZONE, month: 'long', day: 'numeric', year: 'numeric' }).format(p0.start) : '';
      var workedBox = dm ? '<div class="bb-worked"><div><span class="bb-tag gold">Why prices &amp; breakdowns matter</span><h3>Same handicapper. Two very different records.</h3><p>In a verified snapshot of <b>SnowsPicks</b>, the NBA record was <b>81&ndash;37 (+8.09u, +7.3% ROI)</b> across 118 picks, while MLB was <b>27&ndash;22 (&minus;4.99u, &minus;10.4% ROI)</b> across 49 picks. How can someone win 27 bets, lose 22 and still lose money? Open the individual wagers and see the prices — a win at short odds pays far less than a loss costs.</p></div><a class="btn sm ghost" href="' + esc(o.base || '') + 'cappers.html?q=SnowsPicks">Inspect SnowsPicks&rsquo; record &rarr;</a></div>' : '';
      var closeBar = dm ? '<div class="bb-sell"><div><b>That was ' + esc(demoDate) + '&rsquo;s board. Imagine researching today&rsquo;s ' + (pub && pub.totals && pub.totals.games ? plural(pub.totals.games, 'upcoming game') : 'upcoming games') + ' before they start.</b><span>See who took each side before game time, plus every handicapper&rsquo;s full graded history and splits. $49.99/month or $499 once for lifetime.</span></div>' + cta('board_demo', 'Unlock Today\u2019s Live Board') + '</div>' : '';
      return back('All games') + headHtml + rv + '<p class="bb-cap">Handicappers on each side. Spread and moneyline count together, once per handicapper.</p><div class="bb-qs">' + q + '</div><div class="bb-mks">' + mk + '</div><div class="bb-tablebox">' + table() + '</div>' + workedBox + closeBar;
    }
    function th(k, sort, act, cls) {
      var on = sort[0] === k;
      return '<th scope="col" class="' + (cls || '') + '"' + (on ? ' aria-sort="' + (sort[1] > 0 ? 'ascending' : 'descending') + '"' : '') + '><button type="button" data-act="' + act + '" data-id="' + k + '" data-k="' + act + k + '">' + (k === 'open' && !live ? 'Picks' : COLS[k][0]) + '<i aria-hidden="true">' + (on ? (sort[1] > 0 ? '▲' : '▼') : '') + '</i></button></th>';
    }
    function table() {
      var all = base().filter(function (p) { return p.game === S.game; }), dm = !live, reveal = dm && S.reveal, lg = all[0].league;
      var list = sideFilter(all.filter(function (p) { return match(p, 'league'); })), fl = flags(all), cols = ['name', 'src', 'rec', 'units', 'roi', 'win', 'sel', 'odds', 'stake'];
      if (reveal) cols.push('res');
      list.forEach(function (p) { p.st = p.lg; });
      var rank = {}; all.slice().sort(sorter(function (p) { return p.lg && p.lg.units; }, -1)).forEach(function (p) { if (p.lg && !rank[p.id]) rank[p.id] = Object.keys(rank).length + 1; });
      list.sort(sorter(COLS[S.sort[0]][1], S.sort[1]));
      var on = [S.side && sideLabel(all), S.wager, S.src, S.q && '“' + S.q + '”'].filter(Boolean);
      var info = '<p class="bb-count">' + (on.length ? 'Showing ' + list.length + ' of ' + all.length + ' picks · ' + esc(on.join(', ')) + ' <button type="button" class="lnk" data-act="everyone" data-k="everyone">Show everyone</button>' : plural(all.length, 'pick') + ' from ' + plural(heads(all), 'handicapper')) + '<span>Records are ' + esc(lg) + ' only' + (dm ? ', from before this game' : '') + '. Losses included.</span></p>';
      if (!list.length) return info + empty('No pick on this game matches these filters', 'Clear a filter to see the rest.');
      var shown = S.more ? list : list.slice(0, ROWS);
      return info + '<table class="bb-table"><caption class="sr">Picks on ' + esc(all[0].matchup) + '</caption><thead><tr><th scope="col" class="r">#</th>' + cols.map(function (k) { return th(k, S.sort, 'sort', 'c-' + k); }).join('') + '<th scope="col"><span class="sr">Details</span></th></tr></thead><tbody>' + shown.map(function (p) {
        var s = p.lg, op = !!S.open[p.key];
        return '<tr class="' + (op ? 'op' : '') + '"><td class="r num">' + (rank[p.id] || '') + '</td><td class="c-name">' + star(p.id, p.name) + who(p) + (D.fresh[p.key] ? '<span class="bb-tag new">New</span>' : '') + (fl[p.i] ? '<span class="bb-tag">' + fl[p.i] + '</span>' : '') + '</td><td class="c-src" data-l="Source">' + source(p.src) + '</td>' +
          (s ? '<td class="num" data-l="Record">' + esc(s.rec) + '</td><td data-l="Units">' + units(s.units) + '</td><td class="num ' + tone(s.roi) + '" data-l="ROI">' + signed(s.roi, 1) + '%</td><td class="num" data-l="Win %">' + (s.win == null ? '' : s.win.toFixed(1) + '%') + '</td>' : '<td class="dim norec" colspan="4">No graded ' + esc(p.league) + ' record yet</td>') +
          '<td class="c-sel"><b>' + esc(p.sel) + '</b><small>' + esc(p.wager) + '</small></td><td class="num" data-l="Odds">' + (p.odds == null ? '<span class="dim">Not stated</span>' : odds(p.odds)) + '</td><td class="num" data-l="Stake">' + (p.units == null ? '<span class="dim">Not stated</span>' : p.units + 'u') + '</td>' +
          (reveal ? '<td data-l="Result"><b class="' + (p.r === 'W' ? 'pos' : p.r === 'L' ? 'neg' : 'flat') + '">' + (p.r === 'W' ? 'Won' : p.r === 'L' ? 'Lost' : 'Push') + '</b> <span class="num">' + signed(p.pl) + 'u</span></td>' : '') +
          '<td class="c-x"><button type="button" class="bb-x" data-act="row" data-id="' + esc(p.key) + '" data-k="r' + esc(p.key) + '" aria-expanded="' + op + '" aria-label="Details for ' + esc(p.name) + ', ' + esc(p.sel) + '">' + (op ? '−' : '+') + '</button></td></tr>' + (op ? '<tr class="bb-more"><td colspan="' + (cols.length + 2) + '">' + detail(p) + '</td></tr>' : '');
      }).join('') + '</tbody></table>' + (list.length > shown.length ? '<button type="button" class="btn ghost bb-all" data-act="more" data-k="more">Show all ' + list.length + ' picks</button>' : '');
    }
    function detail(p) {
      var a = p.all, r = p.r30, out = [];
      if (a) out.push(['Overall record', plural(a.n, 'graded pick') + ' · ' + esc(a.rec) + ' · ' + signed(a.units) + 'u · ' + (a.roi == null ? 'ROI n/a' : signed(a.roi, 1) + '% ROI')]);
      if (p.lg) out.push([esc(p.league) + ' record (before game)', esc(p.lg.rec) + ' · ' + plural(p.lg.n, 'graded pick') + (p.lg.priced != null ? ' (' + p.lg.priced + ' priced)' : '')]);
      if (a) out.push(['Last 30 days · all sports', r && r.picks ? plural(r.picks, 'graded pick') + ' · ' + r.w + '-' + r.l + (r.p ? '-' + r.p : '') + ' · ' + signed(r.net) + 'u' : 'No graded picks']);
      out.push(['Posted', p.posted ? esc(when(p.posted, now)) + (p.lead != null ? ' (' + before(p.lead) + ')' : '') : p.lead != null ? before(p.lead) : 'Not stated']);
      var recentHtml = '';
      if (p.recent && p.recent.length) {
        recentHtml = '<div class="bb-recent-wagers"><b>Recent graded ' + esc(p.league) + ' wagers behind this record</b><ul>' + p.recent.map(function (rw) {
          var cls = rw.r === 'W' ? 'pos' : rw.r === 'L' ? 'neg' : 'flat';
          var resTxt = rw.r === 'W' ? 'Won' : rw.r === 'L' ? 'Lost' : 'Push';
          return '<li><span class="dim">' + esc(rw.d) + '</span> <b>' + esc(rw.pk) + '</b> <span class="dim">(' + esc(rw.mk || '') + (rw.o != null ? ' · ' + odds(rw.o) : '') + ')</span> <span class="dim">' + esc(rw.m) + '</span> <b class="' + cls + '">' + resTxt + (rw.pl != null ? ' ' + signed(rw.pl) + 'u' : '') + '</b></li>';
        }).join('') + '</ul></div>';
      }
      return '<dl class="bb-detail">' + out.map(function (x) { return '<div><dt>' + x[0] + '</dt><dd>' + x[1] + '</dd></div>'; }).join('') + '</dl>' + recentHtml + who(p).replace('bb-who', 'bb-full').replace(/>[^<]*<\/a>$/, '>Open complete tracked history &amp; breakdowns &rarr;</a>');
    }

    function people(list) {
      return groupBy(list, function (p) { return p.id; }).map(function (g) {
        var p = g.list[0], one = S.league || !live;
        return { i: p.i, id: p.id, name: p.name, u: p.u, src: p.src, lg: p.lg, st: one ? p.lg : p.all, r30: p.r30, tier: p.tier, count: g.list.length, picks: g.list.slice().sort(function (a, b) { return a.start - b.start; }) };
      });
    }
    function pickLines(list) {
      return '<ul class="bb-lines">' + list.map(function (p) {
        return '<li><span class="bb-lg">' + esc(p.league) + '</span><b>' + esc(p.sel) + '</b><small>' + esc(p.wager) + (p.odds == null ? '' : ' · ' + odds(p.odds)) + (p.units == null ? '' : ' · ' + p.units + 'u') + '</small><button type="button" class="lnk" data-act="game" data-id="' + esc(p.game) + '" data-k="l' + esc(p.key) + '">' + esc(p.matchup) + '</button><time>' + (live ? esc(when(p.start, now)) : 'Settled') + '</time></li>';
      }).join('') + '</ul>';
    }
    function leaders() {
      if (D.withheld) return games();
      var list = people(rows()), lg = S.league || (demo && !live ? demo.league : '');
      if (!list.length) return empty('Nobody matches these filters', 'Only handicappers with a pending pick are listed here.', filtered());
      list.sort(sorter(COLS[S.lsort[0]][1], S.lsort[1]));
      var cols = ['name', 'src', 'rec', 'units', 'roi', 'win', 'n'].concat(live ? ['r30'] : [], ['open']), shown = S.more ? list : list.slice(0, ROWS);
      return '<p class="bb-count">' + plural(list.length, 'handicapper') + (live ? ' with a pending pick' : ' on the settled example') + '<span>' + (lg ? esc(lg) + ' records only' : 'All graded picks') + (live ? '' : ', from before that game') + '. Losses included.</span></p><table class="bb-table bb-lead"><caption class="sr">Handicappers ranked</caption><thead><tr><th scope="col" class="r">#</th>' + cols.map(function (k) { return th(k, S.lsort, 'lsort', 'c-' + k); }).join('') + '<th scope="col"><span class="sr">Picks</span></th></tr></thead><tbody>' + shown.map(function (p, i) {
        var s = p.st, k = 'p' + p.id, op = !!S.open[k];
        return '<tr class="' + (op ? 'op' : '') + '"><td class="r num">' + (i + 1) + '</td><td class="c-name">' + star(p.id, p.name) + who(p) + (live && p.tier && p.tier !== 'established' ? '<span class="bb-tag">Short record</span>' : '') + '</td><td class="c-src" data-l="Source">' + source(p.src) + '</td>' +
          (s ? '<td class="num" data-l="Record">' + esc(s.rec) + '</td><td data-l="Units">' + units(s.units) + '</td><td class="num ' + tone(s.roi) + '" data-l="ROI">' + signed(s.roi, 1) + '%</td><td class="num" data-l="Win %">' + (s.win == null ? '' : s.win.toFixed(1) + '%') + '</td><td class="num" data-l="Graded">' + s.n.toLocaleString('en-US') + '</td>' : '<td class="dim norec" colspan="5">No graded ' + esc(lg) + ' record yet</td>') +
          (live ? '<td data-l="Last 30 days">' + (p.r30 && p.r30.picks ? units(p.r30.net) : '<span class="dim">None</span>') + '</td>' : '') + '<td class="num" data-l="' + (live ? 'Pending' : 'Picks') + '">' + p.count + '</td><td class="c-x"><button type="button" class="bb-x" data-act="row" data-id="' + esc(k) + '" data-k="' + esc(k) + '" aria-expanded="' + op + '" aria-label="Picks from ' + esc(p.name) + '">' + (op ? '−' : '+') + '</button></td></tr>' + (op ? '<tr class="bb-more"><td colspan="' + (cols.length + 2) + '">' + pickLines(p.picks) + '</td></tr>' : '');
      }).join('') + '</tbody></table>' + (list.length > shown.length ? '<button type="button" class="btn ghost bb-all" data-act="more" data-k="more">Show all ' + list.length + '</button>' : '');
    }
    function following() {
      if (D.withheld) return games();
      var n = Object.keys(follows).length, mine = people(rows().filter(function (p) { return follows[p.id]; }));
      var note = followNote ? '<p class="bb-note" role="alert">' + esc(followNote) + '</p>' : '';
      if (!n) return note + empty('You are not following anyone yet', 'Press the star beside a handicapper on any matchup or on the leaderboard. Their pending picks then show here together.' + (live ? '' : ' In this preview, follows are not saved.'));
      if (!mine.length) return note + empty('No pending picks from the handicappers you follow', filtered() ? 'Nothing matches the current filters.' : 'You follow ' + n + '. Their next pick shows here as soon as it is posted.', filtered());
      mine.sort(function (a, b) { return a.picks[0].start - b.picks[0].start || a.name.localeCompare(b.name); });
      return note + '<p class="bb-count">' + (n === 1 ? 'The handicapper you follow ' : mine.length + ' of the ' + n + ' handicappers you follow ') + (mine.length === 1 ? 'has' : 'have') + (live ? ' a pending pick' : ' a pick in this example') + '</p><div class="bb-follows">' + mine.map(function (p) {
        var s = p.st;
        return '<section class="bb-fcard"><header>' + star(p.id, p.name) + who(p) + source(p.src) + (s ? '<span class="num">' + esc(s.rec) + '</span>' + units(s.units) : '') + '</header>' + pickLines(p.picks) + '</section>';
      }).join('') + '</div>';
    }

    // ----- painting -----
    function status() {
      if (!live) {
        var ok = pub && now - Date.parse(pub.baked_at) <= STALE_MS;
        return ok ? '<span class="bb-dot"></span><b>Live board</b><span>' + plural(pub.totals.picks, 'pick') + ' · ' + plural(pub.totals.games, 'game') + ' · ' + plural(pub.totals.accounts, 'handicapper') + '</span><span class="dim">Counts updated ' + esc(ago(Date.parse(pub.checked_at || pub.baked_at), now)) + '</span>' : '<span class="bb-dot old"></span><b>Live counts are updating</b>';
      }
      var age = D.baked ? now - D.baked : 0, c = D.withheld ? 'off' : age > AGING_MS ? 'old' : '';
      return '<span class="bb-dot ' + c + '"></span><b>' + (D.withheld ? 'Paused' : c ? 'Update is late' : 'Live') + '</b><span>' + (D.withheld ? 'waiting for a new update' : plural(D.picks.length, 'pick') + ' · ' + plural(groupBy(D.picks, function (p) { return p.game; }).length, 'game') + ' · ' + plural(heads(D.picks), 'handicapper')) + '</span>' + (D.baked ? '<span class="dim">' + (D.checkedAt ? 'Checked ' : 'Updated ') + esc(ago(D.checkedAt || D.baked, now)) + ', ' + esc(clock(D.checkedAt || D.baked)) + '</span>' : '') + (D.error ? '<span class="warn">' + esc(D.error) + '</span>' : '');
    }
    function paintHead() {
      var tabs = [['games', 'Games'], ['leaders', 'Leaderboard'], ['following', 'Following']];
      head.innerHTML = '<div class="bb-status">' + status() + (live ? '<button type="button" class="btn sm ghost" data-act="refresh" data-k="refresh"' + (D.busy ? ' disabled' : '') + '>' + (D.busy ? 'Refreshing' : 'Refresh') + '</button>' : '') + '</div><nav class="bb-tabs" aria-label="Board views">' + tabs.map(function (t) {
        return '<button type="button" data-act="tab" data-id="' + t[0] + '" data-k="t' + t[0] + '" class="' + (S.tab === t[0] ? 'on' : '') + '" aria-pressed="' + (S.tab === t[0]) + '">' + t[1] + (t[0] === 'following' && Object.keys(follows).length ? ' <b class="num">' + Object.keys(follows).length + '</b>' : '') + '</button>';
      }).join('') + '</nav>';
    }
    function chips(act, cur, items, all) {
      return '<div class="bb-chips">' + [['', all]].concat(items).map(function (x) { return '<button type="button" data-act="' + act + '" data-id="' + esc(x[0]) + '" data-k="' + act + esc(x[0]) + '" class="' + (cur === x[0] ? 'on' : '') + '" aria-pressed="' + (cur === x[0]) + '">' + esc(x[1]) + (x[2] != null ? ' <b class="num">' + x[2] + '</b>' : '') + '</button>'; }).join('') + '</div>';
    }
    function counted(skip, f, scope) {
      var c = {}; (scope || base()).forEach(function (p) { if (match(p, skip)) c[f(p)] = (c[f(p)] || 0) + 1; else if (!(f(p) in c)) c[f(p)] = 0; });
      delete c[''];
      return Object.keys(c).sort(function (a, b) { return c[b] - c[a] || a.localeCompare(b); }).map(function (k) { return [k, k, c[k]]; });
    }
    // Save only a league label on this browser, never an account or a pick.
    var favorite = '', memoryError = false;
    function available(lg) {
      return D.picks.some(function (p) { return p.league === lg && p.start > Date.now(); });
    }
    function dailyLeague() {
      if (!live || o.embed || S.tab !== 'games') return '';
      var status = favorite ? (available(favorite) ? 'Preferred league on this browser: ' + esc(favorite) : 'No upcoming ' + esc(favorite) + ' picks right now. Check back as picks are posted.') : '';
      if (memoryError) status = 'This browser could not save the change.';
      var save = S.league && S.league !== favorite && available(S.league);
      if (!status && !save) return '';
      return '<div class="bb-chips">' +
        (save ? '<button type="button" data-act="favorite" data-id="save" data-k="fav">Start with ' + esc(S.league) + ' on this browser</button>' : '') +
        (favorite ? '<button type="button" data-act="favorite" data-id="clear" data-k="favclear">Forget league</button>' : '') +
        '</div><p role="status" style="margin:4px 0;font-size:14px">' + status + '</p>';
    }
    function paintTools() {
      var out = '', g = inGame(), scope = g ? base().filter(function (p) { return p.game === S.game; }) : base();
      if (S.sealed != null || D.withheld) { tools.innerHTML = ''; return; }
      if (live && !g) out += chips('league', S.league, counted('league', function (p) { return p.league; }), 'All leagues');
      if (!g) out += dailyLeague();
      if (!live && !g && S.tab === 'games' && !o.embed) {
        var lgCounts = {};
        if (pub && Array.isArray(pub.leagues)) pub.leagues.forEach(function (x) { lgCounts[x[0]] = (lgCounts[x[0]] || 0) + x[1]; });
        demoList.forEach(function (d) { if (d.league) lgCounts[d.league] = (lgCounts[d.league] || 0) + 1; });
        var lgItems = Object.keys(lgCounts).sort(function (a, b) { return lgCounts[b] - lgCounts[a] || a.localeCompare(b); }).map(function (k) { return [k, k, lgCounts[k]]; });
        if (lgItems.length > 1) out += chips('league', S.league, lgItems, 'All sports');
      }
      if (live || g || S.tab !== 'games') {
        var sk = g ? { l: S.league } : null; if (g) S.league = '';
        out += '<div class="bb-row">' + (scope.some(function (p) { return p.src; }) ? chips('src', S.src, counted('src', function (p) { return p.src; }, scope), 'All sources') : '') +
          '<label class="bb-sel"><span>Wager</span><select data-act="wager" data-k="wager"><option value="">All wagers</option>' + counted('wager', function (p) { return p.wager; }, scope).map(function (x) { return '<option value="' + esc(x[0]) + '"' + (S.wager === x[0] ? ' selected' : '') + '>' + esc(x[0]) + ' (' + x[2] + ')</option>'; }).join('') + '</select></label>' +
          (g ? '<button type="button" class="bb-pos-btn' + (S.posOnly ? ' on' : '') + '" data-act="posOnly" data-k="posOnly" aria-pressed="' + S.posOnly + '">Positive net units</button>' : '') +
          (S.tab === 'games' && !g ? '<label class="bb-sel"><span>Sort</span><select data-act="gsort" data-k="gsort">' + [['start', 'Start time'], ['picks', 'Most picks'], ['heads', 'Most handicappers']].map(function (x) { return '<option value="' + x[0] + '"' + (S.gsort === x[0] ? ' selected' : '') + '>' + x[1] + '</option>'; }).join('') + '</select></label>' : '') +
          '<label class="bb-search"><span class="sr">Search</span><input type="search" data-act="q" data-k="q" autocomplete="off" placeholder="' + (g ? 'Search handicapper or pick' : 'Search team, handicapper or pick') + '" value="' + esc(S.q) + '"></label></div>';
        if (sk) S.league = sk.l;
      }
      tools.innerHTML = out;
    }
    function paintView() { view.innerHTML = S.sealed != null ? sealedView() : S.tab === 'leaders' ? leaders() : S.tab === 'following' ? following() : S.game ? matchup() : games(); }
    function paint(keep) {
      if (dead) return;
      var a = document.activeElement, k = el.contains(a) && a.getAttribute('data-k'), pos = a && a.type === 'search' ? a.selectionStart : null;
      paintHead(); paintTools(); paintView();
      if (keep !== false && k) { var n = el.querySelector('[data-k="' + CSS.escape(k) + '"]'); if (n) { n.focus({ preventScroll: true }); if (pos != null) try { n.setSelectionRange(pos, pos); } catch (e) { /* not a text field */ } } }
    }

    // ----- moving around. The back button works on the board page, never inside an embed. -----
    var lastScroll = 0;
    function hash() { return S.sealed != null ? '' : S.tab === 'leaders' ? '#leaderboard' : S.tab === 'following' ? '#following' : S.game ? (live ? '#game=' + encodeURIComponent(S.game) : '#example') : ''; }
    function push() { if (!o.embed) try { history.pushState({ bb: 1 }, '', location.pathname + location.search + hash()); } catch (e) { /* the view still changes */ } }
    function fromHash() {
      var h = location.hash; S.sealed = null; S.side = ''; S.more = false;
      S.tab = h === '#leaderboard' ? 'leaders' : h === '#following' ? 'following' : 'games'; S.game = '';
      if (live && h.indexOf('#game=') === 0) try { S.game = decodeURIComponent(h.slice(6)); } catch (e) { S.game = ''; }
      if (!live && h === '#example' && demo) S.game = demo.picks[0].game;
    }
    function toTop() { var y = el.getBoundingClientRect().top + scrollY - 84; if (scrollY > y) scrollTo(0, y); }
    function go(f) { f(); S.more = false; push(); paint(false); toTop(); var h = view.querySelector('.bb-back,h2'); if (h) { if (!h.matches('button')) h.tabIndex = -1; h.focus({ preventScroll: true }); } }

    var acts = {
      tab: function (id) { go(function () { S.tab = id; S.game = ''; S.sealed = null; S.side = ''; if (!live) S.league = ''; }); if (!live) stage('board_demo_use'); },
      game: function (id) {
        lastScroll = scrollY; go(function () { S.tab = 'games'; S.game = id; S.sealed = null; S.side = ''; S.sort = ['units', -1]; });
        if (!live) stage('board_demo_open');
        else if (D.picks.some(function (p) { return p.game === id && p.start > Date.now(); })) stage('board_game_live');
      },
      sealed: function (id) { lastScroll = scrollY; go(function () { S.sealed = +id; }); },
      back: function () { S.game = ''; S.sealed = null; S.side = ''; S.more = false; push(); paint(false); scrollTo(0, lastScroll); },
      favorite: function (action) {
        if (!live || o.embed) return;
        var value = action === 'save' ? S.league : '';
        if (value && !available(value)) return;
        try {
          if (value) localStorage.setItem('hwd_board_league', value);
          else localStorage.removeItem('hwd_board_league');
          favorite = value;
          memoryError = false;
        } catch (_) { memoryError = true; }
        paint();
        var focusTarget = tools.querySelector('[data-act="favorite"]') || tools.querySelector('[data-act="league"]');
        if (focusTarget) focusTarget.focus({preventScroll:true});
      },
      league: function (id) { S.league = id; S.more = false; paint(); },
      src: function (id) { S.src = id; S.more = false; paint(); if (!live) stage('board_demo_use'); },
      side: function (id) { S.side = S.side === id ? '' : id; S.more = false; paint(); if (!live) stage('board_demo_use'); },
      posOnly: function () { S.posOnly = !S.posOnly; S.more = false; paint(); if (!live) stage('board_demo_use'); },
      everyone: function () { S.side = S.wager = S.src = S.q = ''; S.posOnly = false; paint(); },
      clear: function () { S.league = S.wager = S.src = S.q = ''; S.posOnly = false; paint(); },
      sort: function (id) { S.sort = S.sort[0] === id ? [id, -S.sort[1]] : [id, COLS[id][2]]; paint(); if (!live) stage('board_demo_use'); },
      lsort: function (id) { S.lsort = S.lsort[0] === id ? [id, -S.lsort[1]] : [id, COLS[id][2]]; paint(); },
      row: function (id) { S.open[id] = !S.open[id]; paint(); if (!live) stage('board_demo_use'); },
      more: function () { S.more = true; paint(); },
      reveal: function () { S.reveal = !S.reveal; if (S.reveal) { S.open = {}; stage('board_demo_reveal'); } else if (S.sort[0] === 'res') S.sort = ['units', -1]; paint(); say.textContent = S.reveal ? 'Results are shown' : 'Results are hidden'; },
      refresh: function () { load(true); },
      follow: function (id) {
        var on = !follows[id];
        if (!live) { if (on) follows[id] = 1; else delete follows[id]; stage('board_demo_use'); paint(); return; }
        followNote = '';
        o.follow(id, on).then(function (ids) { setFollows(ids); if (on && ids.indexOf(id) !== -1) stage('watch_saved'); say.textContent = on ? 'Following' : 'No longer following'; }).catch(function (e) { followNote = (e && e.message) || 'Could not save that. Try again.'; D.error = followNote; }).then(function () { paint(); });
      }
    };
    function setFollows(ids) { follows = {}; (ids || []).forEach(function (x) { follows[x] = 1; }); }
    function click(e) {
      var c = e.target.closest('[data-bb-cta]'); if (c && el.contains(c)) { stage('board_cta'); return; }
      var b = e.target.closest('button[data-act]'); if (!b || !el.contains(b)) return;
      acts[b.getAttribute('data-act')](b.getAttribute('data-id'));
    }
    function change(e) { var k = e.target.getAttribute('data-act'); if (k === 'wager' || k === 'gsort') { S[k] = e.target.value; paint(); } }
    function input(e) {
      if (e.target.getAttribute('data-act') !== 'q') return;
      S.q = e.target.value.trim(); S.more = false;
      if (inGame()) view.querySelector('.bb-tablebox').innerHTML = table(); else paintView();   // the field keeps its text and cursor
    }
    el.addEventListener('click', click); el.addEventListener('change', change); el.addEventListener('input', input);
    function pop() { fromHash(); paint(false); if (!S.game) scrollTo(0, lastScroll); }
    if (!o.embed) { addEventListener('popstate', pop); fromHash(); }

    function load(manual) {
      if (!live || D.busy || dead) return Promise.resolve();
      D.busy = true; if (manual) paintHead();
      return o.load().then(function (d) { if (!dead) { D.error = ''; take(d); expire(); } }, function (e) {
        if (e && (e.status === 401 || e.status === 402)) { drop(); location.reload(); return; }
        D.error = 'Refresh failed. Trying again in a minute.';
      }).then(function () { D.busy = false; D.checked = Date.now(); if (manual) say.textContent = D.error || 'Board refreshed'; paint(); });
    }
    // The public page keeps its counts current too. Nothing moves while a game is open, so a reader is never interrupted.
    function recount() {
      if (dead || S.sealed != null || S.game) return Promise.resolve();
      D.checked = Date.now();
      return o.counts().then(function (d) { if (!dead && S.sealed == null && !S.game && d) { pub = d; now = Date.now(); paint(); } }, function () { /* the last counts stay until they are too old */ });
    }
    function visible() { if (!document.hidden && Date.now() - (D.checked || 0) > POLL_MS) (live ? load : recount)(); }
    if (live) {
      take(o.data); D.checked = Date.now(); setFollows(o.follows);
      if (!o.embed) {
        try { favorite = (localStorage.getItem('hwd_board_league') || '').slice(0, 24); } catch (_) {}
        if (!location.hash && favorite && available(favorite)) S.league = favorite;
      }
      timers.push(setInterval(function () { if (!document.hidden) load(); }, POLL_MS));
      document.addEventListener('visibilitychange', visible);
    } else if (o.counts && !o.embed) {
      D.checked = Date.now();
      timers.push(setInterval(function () { if (!document.hidden) recount(); }, POLL_MS));
      document.addEventListener('visibilitychange', visible);
    }
    expire(); paint(false);
    // A game leaving the board repaints everything. Otherwise only the age in the status line moves.
    timers.push(setInterval(function () { if (expire()) paint(); else { var s = head.querySelector('.bb-status'); if (s && !el.contains(document.activeElement)) paintHead(); } }, TICK_MS));
    return { destroy: function () { dead = true; timers.forEach(clearInterval); drop(); el.innerHTML = ''; el.removeEventListener('click', click); el.removeEventListener('change', change); el.removeEventListener('input', input); removeEventListener('popstate', pop); document.removeEventListener('visibilitychange', visible); }, load: load };
  }
  root.HWDBoard = { mount: mount, lib: lib };

  // ---------- page wiring ----------
  var HINT = 'hwd_bb_member';
  function hint(v) { try { if (v) localStorage.setItem(HINT, '1'); else localStorage.removeItem(HINT); } catch (e) { /* storage blocked */ } }
  function getJson(u) { return fetch(u, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw Error(u + ' ' + r.status); return r.json(); }); }
  // Live counts from the API. The file from the last site build stands in when the API does not answer.
  function counts(base) {
    var ctrl = new AbortController(), timer = setTimeout(function () { ctrl.abort(); }, 8000);
    return fetch(((root.HWD && HWD.api) || '') + '/api/public/board-preview', { signal: ctrl.signal, credentials: 'omit' }).then(function (r) { if (!r.ok) throw Error('counts ' + r.status); return r.json(); })
      .then(function (d) { if (!d || !d.totals || !Array.isArray(d.games) || !Array.isArray(d.leagues) || !d.baked_at) throw Error('counts'); return d; })
      .finally(function () { clearTimeout(timer); })
      .catch(function () { return getJson(base + 'data/board-preview.json'); });
  }
  function preview(el) {
    if (el._bb) return Promise.resolve();
    el._bb = 1;
    var base = el.getAttribute('data-base') || '';
    return Promise.all([getJson(base + 'data/board-demo.json'), counts(base).catch(function () { return null; })]).then(function (d) {
      mount(el, { mode: 'preview', demo: d[0], preview: d[1], counts: function () { return counts(base); }, embed: el.getAttribute('data-bb') === 'embed', base: base, ctaHref: el.getAttribute('data-cta') || base + 'pricing.html' });
      if (!('IntersectionObserver' in root)) return stage('board_preview');
      var io = new IntersectionObserver(function (x) { if (x.some(function (y) { return y.isIntersecting; })) { io.disconnect(); stage('board_preview'); } }, { threshold: .15 });
      io.observe(el);
    }).catch(function () { el._bb = 0; });   // the built page text stays in place
  }
  function boot() {
    var pubEl = document.querySelector('[data-bb="page"]'), liveEl = document.getElementById('bbLive'), html = document.documentElement;
    document.querySelectorAll('[data-bb="embed"]').forEach(preview);
    if (!pubEl || !liveEl) return;
    var welcome = /[?&]welcome=1/.test(location.search);
    if (welcome) history.replaceState(null, '', location.pathname + location.hash);
    addEventListener('pageshow', function (e) { if (e.persisted) location.reload(); });   // the board stops when the page is left
    function showPublic(msg) {
      html.classList.remove('bb-member'); document.getElementById('bbPublic').hidden = false; liveEl.hidden = true;
      var n = document.getElementById('bbNotice'); if (msg && n) { n.textContent = msg; n.hidden = false; }
      return preview(pubEl);
    }
    if (!html.classList.contains('bb-member')) preview(pubEl);
    if (!root.HWD) return showPublic();
    HWD.ready.then(function (s) {
      if (welcome && !(s.api && s.signed_in && s.pro)) return location.replace('dashboard.html?welcome=1');   // it explains how to restore access after a purchase
      if (!s.api) return showPublic(html.classList.contains('bb-member') ? 'We could not check your membership just now. Reload the page in a minute to open the live board.' : '');
      if (!s.signed_in || !s.pro) { hint(false); return showPublic(); }
      hint(true);
      document.getElementById('bbPublic').hidden = true; liveEl.hidden = false; html.classList.add('bb-member');
      var box = document.getElementById('bbBoard'), board = null, hello = document.getElementById('bbWelcome');
      if (welcome && hello) {
        hello.innerHTML = '<p><b>You have Watchdog Pro.</b> Open a game and compare picks with each handicapper’s record. Star a handicapper here to see their pending picks in Following, or open a profile in the <a href="cappers.html" style="text-decoration:underline">rankings</a> and choose Follow. Check your dashboard tomorrow for new picks and results.</p><a class="btn sm" href="dashboard.html?welcome=1">Open my dashboard</a>';
        hello.hidden = false; stage('welcome_seen');
      }
      function open() {
        return Promise.all([HWD.liveBoard(), HWD.followsNow().catch(function () { return null; })]).then(function (d) {
          board = mount(box, { mode: 'live', data: d[0], follows: d[1] || [], load: function () { return HWD.liveBoard(); }, follow: function (id, on) {
            return HWD.follow(id, on).then(function (r) { if (!Array.isArray(r.ids)) throw Error(r.error || 'Could not save that. Try again.'); return r.ids; });
          } });
          stage('board_ready');
        });
      }
      function fail(e) {
        box.innerHTML = '<div class="bb-empty"><h3>The board did not load</h3><p></p><button type="button" class="btn sm">Try again</button></div>';
        box.querySelector('p').textContent = (e && e.message) || 'Try again in a minute.';
        box.querySelector('button').onclick = function () { this.disabled = true; open().catch(fail); };
      }
      open().catch(fail);
      addEventListener('pagehide', function () { if (board) board.destroy(); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})(typeof window === 'undefined' ? globalThis : window);
