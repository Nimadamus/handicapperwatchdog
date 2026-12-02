// Top contest handicappers: pending picks of the top 100 by record and the consensus. Pro only; data is sealed (data/x/consensus.bin).
(function () {
  'use strict';
  var root = document.getElementById('topRoot');
  if (!root || !window.HWD) return;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var head = '<nav class="crumbs" aria-label="Breadcrumb"><a href="./">Home</a><span aria-hidden="true">/</span><span aria-current="page">Top handicapper picks</span></nav>' +
    '<div class="pagehead"><div><div class="eyebrow">Watchdog Pro</div><h1>Top handicapper picks</h1>' +
    '<p class="muted">The picks the best contest handicappers by record in each sport have open right now, and where they agree. Refreshed about every 30 minutes. Past results, not predictions or guarantees.</p></div></div>';
  var set = function (h) { root.innerHTML = head + h; };
  var gate = function (msg) { set('<section class="panel"><div class="pb"><p>' + msg + '</p><p><a class="btn pro" href="pricing.html">See Watchdog Pro</a> <a class="btn ghost" href="account.html">Sign in</a></p></div></section>'); };
  set('<div class="skel" style="max-width:420px;margin:40px 0"></div>');
  HWD.ready.then(function (s) {
    if (!s.api) return gate('Watchdog Pro checkout is not open yet.');
    if (!s.signed_in) return gate('Sign in to a Watchdog Pro account to see the top handicapper picks.');
    if (!s.pro) return gate('Top handicapper picks are part of Watchdog Pro.');
    HWD.consensus().then(function (all) {
      var age = Math.round((Date.now() - Date.parse(all.fetched_at)) / 60000);
      var sports = Object.keys(all.sports);
      var view = function (sp) {
        var d = all.sports[sp];
        var cons = d.consensus.filter(function (e) { return e.n >= 3; }).slice(0, 40);
        var rows = cons.map(function (e) {
          var pct = Math.round(100 * e.n / d.size);
          return '<tr><td class="l">' + esc(e.d) + '</td><td class="l" style="white-space:normal">' + esc(e.m) + '</td><td class="l"><b>' + esc(e.side) + (e.line != null ? ' ' + (e.line > 0 && /^[A-Z]{2,5}$/.test(e.side) ? '+' : '') + e.line : '') + '</b></td><td><b>' + e.n + '</b> of ' + d.size + ' (' + pct + '%)</td><td class="hm">best rank ' + Math.min.apply(null, e.ranks) + '</td></tr>';
        }).join('');
        var cards = d.contestants.filter(function (c) { return c.picks.length; }).map(function (c) {
          var li = c.picks.map(function (p) { return '<li>' + esc(p.d) + ' &middot; ' + esc(p.m) + ' &middot; <b>' + esc(p.pick) + '</b></li>'; }).join('');
          return '<details class="panel" style="margin:6px 0"><summary style="padding:10px 14px;cursor:pointer"><b>#' + c.rank + '</b> &nbsp;' + c.w + '-' + c.l + (c.t ? '-' + c.t : '') + ' &middot; ' + esc(c.pct) + ' &middot; ' + esc(c.units) + ' units &middot; ' + c.picks.length + ' open</summary><ul style="margin:0;padding:6px 14px 12px 32px">' + li + '</ul></details>';
        }).join('');
        document.getElementById('tpBody').innerHTML = '<h2>' + esc(sp) + ' consensus: where the top ' + d.size + ' agree</h2>' +
          '<div class="tblwrap"><table class="tbl"><thead><tr><th class="l">Date</th><th class="l">Game</th><th class="l">Side</th><th>Handicappers</th><th class="hm">Top rank</th></tr></thead><tbody>' + (rows || '<tr><td colspan="5" class="l">No pick has 3 or more handicappers on it yet.</td></tr>') + '</tbody></table></div>' +
          '<h2 style="margin-top:28px">Every handicapper&rsquo;s open picks</h2>' + cards;
        document.querySelectorAll('[data-sp]').forEach(function (b) { b.className = b.getAttribute('data-sp') === sp ? 'btn pro' : 'btn ghost'; });
      };
      set('<p class="muted">Updated ' + (age < 90 ? age + ' minutes ago' : Math.round(age / 60) + ' hours ago') + '. Rank is by record in each sport&rsquo;s contest; handicappers are listed by rank and record only.</p><p>' +
        sports.map(function (sp) { return '<button type="button" class="btn ghost" data-sp="' + esc(sp) + '">' + esc(sp) + '</button> '; }).join('') + '</p><div id="tpBody"></div>');
      document.querySelectorAll('[data-sp]').forEach(function (b) { b.onclick = function () { view(b.getAttribute('data-sp')); }; });
      view(sports[0]);
    }).catch(function () { gate('The top handicapper picks could not be opened right now. Try again in a few minutes.'); });
  });
})();
