// Pro only pending picks REVIEW view (impl-pro-1205). Loaded ONLY when the preview build is made with --pending, which sets
// window.HWD_PENDING_REVIEW = true. Default off; the public build has no pending data in any file. Mock data only in preview.
// Spec: docs/pro-pending-picks.md.
(function () {
  'use strict';
  if (window.HWD_PENDING_REVIEW !== true || !window.HWDHub) return;
  var H = window.HWDHub, L = H.L, esc = H.esc;
  H.addTab('pending', 'Pending review (flag)', function (pane, S) {
    if (!S.pro) { pane.innerHTML = '<section class="panel"><div class="pb">Pending picks review is Pro only.</div></section>'; return; }
    pane.innerHTML = '<div class="pb muted">Loading mock pending picks...</div>';
    fetch('pending-mock.json', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (feed) {
      var cappers = {}; S.index.cappers.forEach(function (c) { cappers[c.id] = { id: c.id, src: c.src, sample: c.picks, tier: c.tier, name: c.name }; });
      var take = H.ls.get('takedown', []), now = Date.parse(feed.as_of), res = L.reviewPending(feed.picks, { now: now, cappers: cappers, takedown: take });
      var rows = res.accepted.map(function (p) { var c = cappers[p.capper] || {}; return { id: p.capper, name: c.name, sample: c.sample, tier: c.tier, date: String(p.start).slice(0, 10), sport: p.league, game: p.matchup, market: p.bet_type, pick: p.selection, odds: p.odds, result: null, pl: null }; });
      var cons = L.consensus(rows, { minSample: 100, minAgree: 2, includePending: true });
      pane.innerHTML = '<section class="panel"><div class="pb"><span class="lock">Review only, flag on</span> <b>MOCK DATA</b><p class="muted small" style="margin:6px 0 0">Mock picks from fictional games for design review. Source rules: external public posts only, accounts with 100+ graded picks, parser confidence 0.85+, posted within 36 hours, hidden once the game starts. Nothing here is a public page, alert or email.</p>' +
        '<p class="small" style="margin:6px 0 0">As of ' + esc(feed.as_of) + ' &middot; ' + res.accepted.length + ' shown, ' + res.rejected.length + ' rejected &middot; takedown list: <input class="hubin" id="td" value="' + esc(take.join(',')) + '" placeholder="account or pick ids, comma separated" style="width:240px"> <button class="btn sm ghost" id="tds">Apply</button></p></div>' +
        '<div class="tw"><table class="mini"><thead><tr><th class="l">Account</th><th class="l">League</th><th class="l">Game</th><th class="l">Pick</th><th>Odds</th><th>Units</th><th class="l">Starts</th><th class="l">Source</th></tr></thead><tbody>' +
        res.accepted.map(function (p) { var c = cappers[p.capper] || {}; return '<tr><td class="l">' + esc(c.name || p.capper) + '</td><td class="l">' + esc(p.league) + '</td><td class="l">' + esc(p.matchup) + '</td><td class="l">' + esc(p.bet_type) + ': ' + esc(p.selection) + '</td><td>' + (p.odds == null ? '<span class="dim">not posted</span>' : p.odds) + '</td><td>' + (p.units == null ? '<span class="dim">not posted</span>' : p.units) + '</td><td class="l">' + esc(p.start) + '</td><td class="l"><a href="' + esc(p.source_post) + '" rel="noopener nofollow ugc" target="_blank">original post</a></td></tr>'; }).join('') + '</tbody></table></div>' +
        '<div class="pb"><b>Consensus on pending (' + cons.length + ')</b><ul class="small">' + cons.map(function (g) { return '<li>' + g.n_agree + ' accounts on ' + esc(g.side) + ' in ' + esc(g.game) + (g.contested ? ' (contested)' : '') + '</li>'; }).join('') + '</ul>' +
        '<b>Rejected by the safeguards (' + res.rejected.length + ')</b><ul class="small">' + res.rejected.map(function (r) { return '<li>' + esc(r.id) + ': ' + esc(r.reasons.join(', ')) + '</li>'; }).join('') + '</ul></div></section>';
      document.getElementById('tds').onclick = function () { H.ls.set('takedown', document.getElementById('td').value.split(',').map(function (x) { return x.trim(); }).filter(Boolean)); S.tab = 'pending'; document.querySelector('[data-t=pending]').click(); };
    }).catch(function (e) { pane.innerHTML = '<div class="pb">Mock feed missing: ' + esc(e.message) + '</div>'; });
  });
})();
