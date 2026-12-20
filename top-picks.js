// Top contest handicappers: pending picks of the top 100 by record and the consensus. Pro only; data is sealed (data/x/consensus.bin).
(function () {
  'use strict';
  var root = document.getElementById('topRoot');
  if (!root || !window.HWD) return;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var head = '<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Top handicapper picks</span></nav>' +
    '<div class="pagehead"><div><div class="eyebrow">Watchdog Pro</div><h1>' + (document.querySelector('script[src*="ranked-pending"]') ? 'Covers contest picks' : 'Top handicapper picks') + '</h1>' +
    '<p class="muted">Open picks from the top 100 of each sport&rsquo;s public Covers King of Covers contest leaderboard, and where they agree. Refreshed about every 30 minutes. These contestants are separate from the accounts Handicapper Watchdog grades. Past results, not predictions or guarantees.</p></div></div>';
  var set = function (h) { root.innerHTML = head + h; };
  var gate = function (msg) { set('<section class="panel"><div class="pb"><p>' + msg + '</p><details class="proSample" data-sample="contest"><summary>How the consensus view works</summary><p class="muted">Illustration only. No current games or picks.</p><div class="sampleRows"><div><span>Example matchup · Side A</span><strong>6 entries</strong></div><div><span>Opposing side</span><strong>4 entries</strong></div></div><p>Pro groups open contest entries by game so you can inspect agreement and opposing views. Counts describe entries, not the chance of winning. Availability depends on Covers.</p></details><p><a class="btn pro" data-offer="contest_preview" href="pricing.html">See plans from $49.99/month</a> <a class="btn ghost" href="account.html">Sign in</a></p></div></section>'); };
  set('<div class="skel" style="max-width:420px;margin:40px 0"></div>');
  HWD.ready.then(function (s) {
    if (!s.api) return gate('Watchdog Pro accounts are unavailable right now. Please try again in a few minutes.');
    if (!s.signed_in) return gate('Sign in to a Watchdog Pro account to see the top handicapper picks.');
    if (!s.pro) return gate('Top handicapper picks are part of Watchdog Pro.');
    var cur = null, seen = null, seenDay = null;
    var load = function (quiet) {
    HWD.consensus().then(function (all) {
      if (!all || !all.sports || !Object.keys(all.sports).length) { HWD._cons = null; throw new Error('empty'); }
      var again = function () { setTimeout(function () { HWD._cons = null; load(false); }, 300000); };
      var today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles' }).format(new Date(Date.now()));
      var age = Math.round((Date.now() - Date.parse(all.fetched_at)) / 60000);
      var label = age < 2 ? 'just now' : age < 90 ? age + ' minutes ago' : Math.round(age / 60) + ' hours ago';
      if (seen === all.fetched_at && seenDay === today) {
        document.getElementById('contestAge').textContent = label;
        return again();
      }
      seen = all.fetched_at;
      seenDay = today;
      var open = {};
      document.querySelectorAll('#tpBody details[open][data-r]').forEach(function (n) { open[n.getAttribute('data-r')] = 1; });
      var sports = Object.keys(all.sports);
      var view = function (sp) {
        cur = sp;
        var d = all.sports[sp];
        var cons = d.consensus.filter(function (e) { return e.n >= 3 && ProLib.contestOpen(e.d, today); }).slice(0, 40);
        var rows = cons.map(function (e) {
          var pct = Math.round(100 * e.n / d.size);
          return '<tr><td class="l s2">' + esc(e.d) + '</td><td class="l s2">' + esc(e.m) + '</td><td class="l s1"><b>' + esc(e.side) + (e.line != null ? ' ' + (e.line > 0 && /^[A-Z]{2,5}$/.test(e.side) ? '+' : '') + e.line : '') + '</b></td><td class="s6"><b>' + e.n + '</b> of ' + d.size + ' (' + pct + '%)</td><td class="s2 s4" data-s="on the other side">' + ProLib.contestAgainst(e, d.consensus) + '</td></tr>';
        }).join('');
        var cards = d.contestants.map(function (c) {
          var picks = c.picks.filter(function (p) { return ProLib.contestOpen(p.d, today); });
          if (!picks.length) return '';
          var li = picks.map(function (p) { return '<li>' + esc(p.d) + ' &middot; ' + esc(p.m) + ' &middot; <b>' + esc(p.pick) + '</b></li>'; }).join('');
          return '<details class="panel" data-r="' + esc(sp + ':' + c.rank) + '" style="margin:6px 0"><summary style="padding:10px 14px;cursor:pointer"><b>#' + c.rank + '</b> &nbsp;' + c.w + '-' + c.l + (c.t ? '-' + c.t : '') + ' &middot; ' + esc(c.pct) + ' &middot; ' + esc(c.units) + ' contest units &middot; ' + picks.length + ' open</summary><ul style="margin:0;padding:6px 14px 12px 32px">' + li + '</ul></details>';
        }).join('');
        document.getElementById('tpBody').innerHTML = '<h2>' + esc(sp) + ' consensus: where the top ' + d.size + ' contestants agree</h2>' +
          '<div class="tw"><table class="mini stk tpc"><thead><tr><th class="l s2">Date</th><th class="l s2">Game</th><th class="l s1">Side</th><th class="s6">On this side</th><th class="s2">Other side</th></tr></thead><tbody>' + (rows || '<tr><td colspan="5" class="l empty">No pick has 3 or more contestants on it yet.</td></tr>') + '</tbody></table></div>' +
          '<h2 style="margin-top:28px">Every contestant&rsquo;s open picks</h2>' + (cards || '<p class="muted">No open picks for this sport.</p>');
        document.querySelectorAll('[data-sp]').forEach(function (b) { b.className = b.getAttribute('data-sp') === sp ? 'btn pro' : 'btn ghost'; });
      };
      set('<p class="muted">Updated <span id="contestAge">' + label + '</span>. Rank is by record in each sport&rsquo;s contest; contestants are listed by rank and record only. Each line or price is the most common one among the contestants on that side (NHL and MLB teams show the moneyline). Today&rsquo;s games may have started. Prior dates are excluded using Pacific time. Contest units are Covers contest points, not betting units: a standard win pays 500. <a href="dashboard.html" style="text-decoration:underline">Back to your dashboard</a></p><p>' +
        sports.map(function (sp) { return '<button type="button" class="btn ghost" data-sp="' + esc(sp) + '">' + esc(sp) + '</button> '; }).join('') + '</p><div id="tpBody"></div>');
      document.querySelectorAll('[data-sp]').forEach(function (b) { b.onclick = function () { view(b.getAttribute('data-sp')); }; });
      view(sports.indexOf(cur) >= 0 ? cur : sports[0]);
      document.querySelectorAll('#tpBody details[data-r]').forEach(function (n) { if (open[n.getAttribute('data-r')]) n.open = true; });
      again();
    }).catch(function () { seen = null; setTimeout(function () { load(true); }, 300000); if (quiet) return; set('<section class="panel" role="status"><div class="pb"><p><b>Open contest picks are temporarily unavailable.</b> This page checks again on its own every 5 minutes, so there is nothing you need to do. It depends on the public Covers contest site; when that site is under maintenance or between slates there are no open picks to show, and the list fills in on its own once it returns.</p><p>Everything else in your Pro account works as usual.</p><p><a class="btn ghost" href="dashboard.html">Back to your dashboard</a></p></div></section>'); });
    };
    load();
  });
})();
