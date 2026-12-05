// PREVIEW ONLY (never in the default build): fakes a signed in Pro session so the Pro board can be reviewed locally.
// ?plan=free shows the free state. Follows live in localStorage; nothing is written to any server.
(function () {
  var free = /[?&]plan=free/.test(location.search);
  window.HWD_PREVIEW = true;
  var f = []; try { f = JSON.parse(localStorage.getItem('hwd_pro_follows') || 'null'); } catch (e) {}
  var seed = f ? Promise.resolve(f) : fetch('data/index.json').then(function (r) { return r.json(); }).then(function (d) {
    return d.cappers.filter(function (c) { return c.tier === 'established' && c.profile; }).sort(function (a, b) { return b.units - a.units; }).slice(0, 5).map(function (c) { return c.id; }); });
  var st = { api: true, pro: !free, signed_in: true, billing: true, email: 'preview@example.invalid', follows: 0, digest: false };
  HWD.ready = Promise.resolve(st); HWD.state = function () { return st; };
  HWD.follows = function () { return seed.then(function (a) { HWD._fl = a; return a; }); };
  HWD.follow = function (id, on) { var a = HWD._fl || []; var i = a.indexOf(id); if (on && i < 0) a.push(id); if (!on && i >= 0) a.splice(i, 1); localStorage.setItem('hwd_pro_follows', JSON.stringify(a)); return Promise.resolve({ ids: a }); };
  HWD.capper = function () { return Promise.reject(new Error('preview: no encrypted ledgers')); };
})();
