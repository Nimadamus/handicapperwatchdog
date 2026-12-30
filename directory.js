/* Handicapper directory. The page already lists the deepest records; the full account list is fetched only when someone searches or widens it. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var table = $('dirTable'), tools = $('dirTools'), pager = $('dirPager'), q = $('dirQ');
  if (!table || !tools || !pager || !q) return;
  var body = table.tBodies[0], fixed = Array.prototype.slice.call(body.rows), SIZE = 25;
  var sets = Array.prototype.slice.call(tools.querySelectorAll('.dirsets button'));
  var all = null, loading = null, min = -1, page = 0, turn = 0, timer;

  function load() {
    if (all) return Promise.resolve(all);
    if (!loading) {
      loading = fetch('../data/directory.json').then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      }).then(function (rows) { all = rows; return rows; });
      loading.catch(function () { loading = null; });
    }
    return loading;
  }
  function line(r, i) {
    var tr = document.createElement('tr');
    [String(i + 1), null, r[2], r[3].toLocaleString('en-US'), r[4], r[5]].forEach(function (v, n) {
      var td = document.createElement('td');
      if (n < 2) td.className = 'l';
      if (n === 5) td.className = 'hm';
      if (n === 1) {
        var a = document.createElement('a');
        a.href = r[6] ? r[6] + '/' : r[0] + '.html';
        a.textContent = r[1];
        td.appendChild(a);
      } else td.textContent = v;
      tr.appendChild(td);
    });
    return tr;
  }
  function show(rows, make) {
    var pages = Math.max(1, Math.ceil(rows.length / SIZE));
    page = Math.min(page, pages - 1);
    var from = page * SIZE, part = rows.slice(from, from + SIZE);
    body.textContent = '';
    part.forEach(function (r, i) { body.appendChild(make ? make(r, from + i) : r); });
    pager.hidden = false;
    $('dirPrev').disabled = page === 0;
    $('dirNext').disabled = page >= pages - 1;
    $('dirInfo').textContent = rows.length ? (from + 1).toLocaleString('en-US') + ' to ' + (from + part.length).toLocaleString('en-US') + ' of ' + rows.length.toLocaleString('en-US') : 'No account matches that search.';
  }
  function draw() {
    var mine = ++turn, text = q.value.trim().toLowerCase().replace(/^#/, '');
    if (!text && min < 0) return show(fixed);
    if (!all) $('dirInfo').textContent = 'Loading accounts';
    load().then(function (rows) {
      if (mine !== turn) return;
      /* A search always covers every account, whichever list was open. */
      show(rows.filter(function (r) { return text ? (r[1] + ' ' + r[0] + ' ' + (r[6] || '')).toLowerCase().indexOf(text) >= 0 : r[3] >= min; }), line);
    }).catch(function () {
      if (mine === turn) $('dirInfo').textContent = 'The account list did not load. Please try again.';
    });
  }
  function move(step) {
    page += step;
    draw();
    table.scrollIntoView({ block: 'start' });
  }
  sets.forEach(function (b) {
    b.addEventListener('click', function () {
      min = Number(b.dataset.min);
      sets.forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
      page = 0;
      draw();
    });
  });
  q.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(function () { page = 0; draw(); }, 150);
  });
  $('dirPrev').addEventListener('click', function () { move(-1); });
  $('dirNext').addEventListener('click', function () { move(1); });
  tools.hidden = false;
  draw();
  if (!document.getElementById('dirProBand') && pager.parentNode) {
    var band = document.createElement('section');
    band.id = 'dirProBand';
    band.className = 'proband';
    band.style.marginTop = '20px';
    band.innerHTML = '<div><span class="lock">Watchdog Pro</span><h2>See who is on tonight’s games before tipoff</h2>' +
      '<p class="muted" style="margin:4px 0 0">Open the live Betting Board, complete graded pick logs, stat-row drilldowns and 4-way comparisons across 6,000+ tracked handicappers. $49.99/month or $499 once for lifetime access.</p></div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center"><a class="btn pro" data-offer="directory_band" data-pro-entry href="../pricing.html">Unlock Watchdog Pro</a><a class="btn ghost" data-offer="directory_board" href="../betting-board.html">Preview the betting board</a></div>';
    pager.parentNode.appendChild(band);
  }
})();
