(function () {
  var ORIGIN = location.origin, list = [], cur = null, q = document.getElementById('q'), res = document.getElementById('res');
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  fetch('../data/index.json').then(function (r) { return r.json(); }).then(function (d) {
    list = d.cappers.filter(function (c) { return c.profile && c.name && c.picks >= 20; }).sort(function (a, b) { return b.picks - a.picks; });
    var p = new URLSearchParams(location.search).get('id'); if (p) pick(p); show('');
  });
  function show(t) {
    t = t.toLowerCase(); var m = list.filter(function (c) { return !t || c.name.toLowerCase().indexOf(t) >= 0; }).slice(0, 8);
    res.innerHTML = m.map(function (c) { return '<button type="button" data-id="' + c.id + '">' + esc(c.name) + ' <small>' + esc(c.src || '') + ', ' + c.picks + ' picks</small></button>'; }).join('') || '<small>No match</small>';
  }
  function pick(id) { cur = list.filter(function (c) { return c.id === id; })[0]; if (cur) { q.value = cur.name; render(); } }
  function render() {
    if (!cur) return; var th = document.getElementById('th').value, w = document.getElementById('wd').value;
    var code = '<div class="hwd-record" data-id="' + cur.id + '" data-theme="' + th + '" data-max="' + w + '"><a href="' + ORIGIN + '/handicappers/' + (cur.u ? cur.u + '/' : cur.id + '.html') + '">' + esc(cur.name) + ' graded record at Handicapper Watchdog</a></div>\n<script async src="' + ORIGIN + '/embed/record.js"><\/script>';
    document.getElementById('code').value = code;
    document.getElementById('pv').innerHTML = '<iframe title="Preview" src="w.html?id=' + cur.id + '&t=' + th + '" style="border:0;width:100%;max-width:' + w + 'px;height:168px" scrolling="no"></iframe>';
    var bs = document.getElementById('bs').value, purl = ORIGIN + '/handicappers/' + (cur.u ? cur.u + '/' : cur.id + '.html') + '';
    var img = '<img src="' + ORIGIN + '/embed/' + bs + '" alt="' + esc(cur.name) + ' record graded by Handicapper Watchdog" width="240" height="60" style="border:0;max-width:100%;height:auto">';
    document.getElementById('bcode').value = '<a href="' + purl + '" title="' + esc(cur.name) + ' graded record at Handicapper Watchdog">' + img + '</a>';
    document.getElementById('bpv').innerHTML = '<a href="' + purl + '" target="_blank" rel="noopener"><img src="' + bs + '" alt="Graded by Handicapper Watchdog" width="240" height="60"></a>';
  }
  q.addEventListener('input', function () { show(q.value); });
  res.addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) pick(b.getAttribute('data-id')); });
  document.getElementById('th').addEventListener('change', render); document.getElementById('bs').addEventListener('change', render); document.getElementById('wd').addEventListener('change', render);
  document.getElementById('bcp').addEventListener('click', function () { var c = document.getElementById('bcode'); c.select(); try { navigator.clipboard.writeText(c.value); } catch (e) { document.execCommand('copy'); } this.textContent = 'Copied'; });
  document.getElementById('cp').addEventListener('click', function () { var c = document.getElementById('code'); c.select(); try { navigator.clipboard.writeText(c.value); } catch (e) { document.execCommand('copy'); } this.textContent = 'Copied'; });
})();
