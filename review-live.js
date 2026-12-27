/* Review and comparison pages: puts the live numbers from data/review_live.json into boxes that already have the right size.
   Without it each box keeps a sentence that is always true. */
(function () {
  var me = document.currentScript, boxes = document.querySelectorAll('[data-live]');
  if (!me || !boxes.length || !window.fetch) return;
  function el(tag, text, cls) { var e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; }
  function tone(v) { return v.charAt(0) === '+' ? 'up' : v.charAt(0) === '-' ? 'dn' : 'ev'; }
  function link(row) { var a = el('a'); a.href = '../' + row[1]; return a; }
  function good(row) { return Array.isArray(row) && row.length === 5 && /^handicappers\/[\w.-]+(\/|\.html)$/.test(row[1]); }
  var fill = {
    badge: function (box, d) {
      var b = d.badge, age = b ? Date.now() - Date.parse(b.at) : NaN;
      if (!(b && b.n > 0 && age < 54e5)) return;   // an old build must not claim live picks
      var k = b.t > 0 ? b.t : b.n;
      box.querySelector('b').textContent = k + ' Active Pending Pick' + (k === 1 ? '' : 's') + (b.t > 0 ? ' Tonight' : '');
    },
    top: function (box, d) {
      var rows = (d.top || []).filter(good), wait = box.querySelector('.pcWait');
      if (rows.length < 3 || !wait) return;
      var ol = el('ol');
      rows.slice(0, 3).forEach(function (r) {
        var li = el('li'), a = link(r);
        a.append(el('b', r[0]), el('span', r[2]), el('span', r[3] + 'u', tone(r[3])), el('span', r[4] + '%'));
        li.append(a); ol.append(li);
      });
      wait.replaceWith(ol);
    },
    sample: function (box, d) { if (d.top && good(d.top[0])) box.href = '../' + d.top[0][1]; },
    cards: function (box, d) {
      var pool = (d.pool || []).filter(good), n = pool.length, at = +box.dataset.seed % n;
      if (n < 3) return;
      box.replaceChildren.apply(box, [0, 1, 2].map(function (i) {
        var r = pool[(at + i * Math.floor(n / 3)) % n], a = link(r), dl = el('dl');
        [['Picks', r[2]], ['Units', r[3], tone(r[3])], ['ROI', r[4] + '%', tone(r[4])]].forEach(function (x) {
          var div = el('div'); div.append(el('dt', x[0]), el('dd', x[1], x[2])); dl.append(div);
        });
        a.append(el('span', 'Tracked profile'), el('b', r[0]), dl);
        return a;
      }));
    }
  };
  fetch(new URL('data/review_live.json', me.src)).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
    if (d) boxes.forEach(function (box) { var f = fill[box.dataset.live]; if (f) f(box, d); });
  }).catch(function () {});   // the sentences stay
})();
