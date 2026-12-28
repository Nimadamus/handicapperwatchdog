/* Conversion preview (5 Dec 2026). Loaded by track.js ONLY when the device flag is on: open any page once with ?conv=1 (?conv=0 clears).
   Everything shown is built from live site data (data/index.json): real counts, no invented numbers. Pro stays $49.99 a month / $499 once for lifetime.
   Layout rule "proof free, action paid": free = every record and analysis; Pro = the tools to work with them.
   A/B assignment (HWDAB) is a SEPARATE flag, off unless localStorage hwd_ab = '1' (?ab=1 once). Off = always 'control'. */
(function () {
  'use strict';
  var esc = function (v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var fmt = function (n) { return (+n || 0).toLocaleString('en-US'); };
  var ls = function () { try { return window.localStorage; } catch (e) { return null; } };

  // ---------- A/B assignment (off by default). Spec: docs/AB_TEST_SPEC.md ----------
  var AB_TESTS = { headline: ['control', 'action'], preview_rows: ['4', '8'], annual_first: ['control', 'monthly_first'] };
  function abOn() { var s = ls(); try { var q = /[?&]ab=(\d)/.exec(location.search); if (q && s) { q[1] === '1' ? s.setItem('hwd_ab', '1') : s.removeItem('hwd_ab'); } return !!s && s.getItem('hwd_ab') === '1'; } catch (e) { return false; } }
  var AB = { on: abOn(), assign: {} };
  AB.get = function (name) {
    if (!AB.on || !AB_TESTS[name]) return AB_TESTS[name] ? AB_TESTS[name][0] : 'control';
    var s = ls(), k = 'hwd_ab_' + name, v = s && s.getItem(k);
    if (!v || AB_TESTS[name].indexOf(v) < 0) { v = AB_TESTS[name][Math.floor(Math.random() * AB_TESTS[name].length)]; if (s) s.setItem(k, v); }
    AB.assign[name] = v; return v;
  };
  window.HWDAB = AB;
  AB.tag = function () { return Object.keys(AB.assign).map(function (k) { return k + '=' + AB.assign[k]; }).join(','); };

  var path = location.pathname.replace(/\.html$/, '').replace(/\/$/, '/index');
  function ready(fn) { if (document.readyState !== 'loading') fn(); else document.addEventListener('DOMContentLoaded', fn); }
  function load() { return fetch('data/index.json').then(function (r) { return r.json(); }).then(function (d) { return d.meta || {}; }); }

  // ---------- homepage offer band ----------
  function home(m) {
    var el = document.querySelector('#pro .protext'); if (!el || !m.graded_picks) return;
    var est = m.established || m.qualified, h = el.querySelector('h2'), p2 = el.querySelector('.p2');
    el.setAttribute('data-conv', '1');
    if (h) h.textContent = 'The record is free. Pro is the toolbox.';
    if (p2) p2.innerHTML = '<div><b>Complete pick logs</b><p>Every graded pick behind a record: game, pick, odds, result, units and how early it was posted. Free shows the latest picks; Pro shows all of them.</p></div>' +
      '<div><b>The picks behind any stat</b><p>Click a row such as NBA spreads and see the exact graded picks, long shots or a steady run.</p></div>' +
      '<div><b>Filter and compare</b><p>Sport, bet type, price and date, and up to four records side by side.</p></div>' +
      '<div><b>Pending picks</b><p>Upcoming tracked picks before the game starts, plus what the top 100 of each Covers contest leaderboard has open, and where they agree. Rankings, headline records and the 10 latest graded picks stay free: ' + fmt(m.graded_picks) + ' graded picks across ' + fmt(m.tracked) + ' handicappers' + (est ? ', ' + fmt(est) + ' with 100 or more' : '') + '.</p></div>';
  }

  // ---------- pricing page ----------
  function pricing(m) {
    var h = document.querySelector('.pagehead h1');
    if (h && AB.get('headline') === 'action') h.textContent = 'Free shows the proof. Pro gives you the tools.';
    if (AB.get('annual_first') === 'monthly_first') { var pl = document.querySelector('.plans'); if (pl && pl.children.length > 1) pl.appendChild(pl.children[0]); }   // control = annual card first (current page)
    window.HWD_PV_ROWS = +AB.get('preview_rows') || 4;
    var anchor = document.getElementById('preview'); if (!anchor || !m.graded_picks) return;
    var est = m.established || m.qualified, sec = document.createElement('section');
    sec.className = 'panel'; sec.style.margin = '0 0 18px'; sec.id = 'proofaction'; sec.setAttribute('data-conv', '1');
    sec.innerHTML = '<div class="ph"><h2 style="font-size:15px">Proof is free. Action is Pro.</h2></div><div class="pb"><div class="g2" style="gap:14px">' +
      '<div><span class="badge">Free, always</span><ul class="small" style="margin:8px 0 0 18px;padding:0">' +
      '<li>Every ranking and record: ' + fmt(m.graded_picks) + ' graded picks, ' + fmt(m.tracked) + ' handicappers</li>' +
      '<li>Record, units, ROI, win rate, units chart and streaks on every profile</li>' +
      '<li>The 10 latest graded picks of each account, and every account name</li></ul></div>' +
      '<div><span class="lock">Watchdog Pro</span><ul class="small" style="margin:8px 0 0 18px;padding:0">' +
      '<li><b>Complete graded log</b> of every record' + (est ? ' (' + fmt(est) + ' have 100 or more picks)' : '') + '</li>' +
      '<li><b>Pending picks</b> from tracked accounts before the game starts</li>' +
      '<li><b>Every split</b>: sport, bet type, price, side, team, month and season, with the picks behind each row</li>' +
      '<li><b>Filters and compare</b>: sport, bet type, price, date, four records at once</li>' +
      '<li><b>Open contest picks</b> from the top 100 of each Covers leaderboard, with consensus</li>' +
      '<li><b>Daily dashboard</b>: new results from the accounts you follow, saved views, a daily morning email you can turn off</li></ul></div></div>' +
      '<p class="muted small" style="margin:10px 0 0">Contestants are separate from the accounts we grade. Pro does not tell you what to bet. Past results, not predictions. Same features on both plans.</p></div>';
    anchor.parentNode.insertBefore(sec, anchor);
  }

  ready(function () {
    var isHome = path === '/index' || path === '/', isPrice = path === '/pricing';
    if (!isHome && !isPrice) { if (/\/handicappers\//.test(path)) return; return; }   // profile prompt lives in capper.js (needs the profile data)
    load().then(function (m) { if (isHome) home(m); if (isPrice) pricing(m); }).catch(function () {});
  });
})();
