/* Widget page script. Reads one small public JSON file (d/<id>.json), renders the card, tells the parent its height.
   Impression count: COUNT is empty in the default build (no network call). A same-site endpoint can be set later; it would
   send only the widget id and the embedding host name, never cookies, storage or visitor identifiers. */
(function () {
  var COUNT = '', q = new URLSearchParams(location.search), id = (q.get('id') || '').toLowerCase(), t = q.get('t');
  document.documentElement.className = t === 'dark' ? 'dark' : t === 'light' ? 'light' : 'auto';
  var box = document.getElementById('w');
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function sg(n, d) { return (n > 0 ? '+' : '') + n.toFixed(d); }
  function cls(n) { return n > 0 ? 'pos' : n < 0 ? 'neg' : ''; }
  var last = 0;
  function size() { var h = Math.ceil(box.getBoundingClientRect().height) + 2; if (h === last) return; last = h; try { parent.postMessage({ hwd: 'h', id: id, h: h }, '*'); } catch (e) { /* standalone */ } }
  if (!/^[0-9a-f]{10}$/.test(id)) { box.innerHTML = '<p class="msg">Record not found.</p>'; return size(); }
  fetch('d/' + id + '.json').then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (d) {
    var small = d.picks < 20, tier = d.tier === 'established' ? 'Established, ' + d.picks + ' graded' : d.tier === 'developing' ? 'Developing, ' + d.picks + ' graded' : 'Small sample, ' + d.picks + ' graded';
    var url = 'https://handicapperwatchdog.com/handicappers/' + (d.u ? d.u + '/' : d.id + '.html') + '?utm_source=embed&utm_medium=widget';
    box.innerHTML = '<div class="top"><div class="nm">' + esc(d.name || 'Tracked handicapper') + '</div><span class="chip">' + esc(tier) + '</span></div>' +
      '<div class="grid"><div><b>' + d.w + '-' + d.l + (d.p ? '-' + d.p : '') + '</b><span>Record</span></div>' +
      '<div><b class="' + cls(d.units) + '">' + sg(d.units, 1) + 'u</b><span>Units</span></div>' +
      '<div><b class="' + cls(d.roi) + '">' + (d.roi == null ? 'n/a' : sg(d.roi, 1) + '%') + '</b><span>ROI</span></div>' +
      '<div><b>' + d.picks + '</b><span>Graded picks</span></div></div>' +
      (small ? '<p class="cav">Small sample: too few picks to say anything about skill.</p>' : '') +
      '<div class="ft"><span>Updated ' + esc(d.asof) + ' PT. Past results, no guarantee.</span><a href="' + url + '" target="_blank" rel="noopener">Verified by Handicapper Watchdog</a></div>';
    size();
    if (COUNT) { try { var h = ''; try { h = new URL(document.referrer).hostname; } catch (e) { h = ''; } navigator.sendBeacon(COUNT, JSON.stringify({ id: id, host: h })); } catch (e) { /* ignore */ } }
  }).catch(function () { box.innerHTML = '<p class="msg">Record not available.</p>'; size(); });
  window.addEventListener('load', size);
})();
