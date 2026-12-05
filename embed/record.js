/* Handicapper Watchdog record widget loader (self-contained, no cookies, no storage, no tracking of your visitors).
   Usage: <div class="hwd-record" data-id="ID" data-theme="auto|light|dark"><a href="PROFILE_URL">Record</a></div>
          <script async src="https://handicapperwatchdog.com/embed/record.js"></script>
   Replaces each div with a sandboxed iframe; the plain link stays in the div's place as a fallback and the attribution anchor. */
(function () {
  var s = document.currentScript, base = s && s.src ? s.src.replace(/record\.js(\?.*)?$/, '') : 'https://handicapperwatchdog.com/embed/';
  var origin = base.replace(/^(https?:\/\/[^/]+).*$/, '$1'), frames = {};
  function mount(box) {
    if (box.getAttribute('data-hwd') === '1') return;
    var id = (box.getAttribute('data-id') || '').toLowerCase();
    if (!/^[0-9a-f]{10}$/.test(id)) return;
    box.setAttribute('data-hwd', '1');
    var th = box.getAttribute('data-theme'), f = document.createElement('iframe');
    th = th === 'light' || th === 'dark' ? th : 'auto';
    f.src = base + 'w.html?id=' + id + '&t=' + th;
    f.title = 'Verified handicapper record from Handicapper Watchdog';
    f.loading = 'lazy'; f.referrerPolicy = 'strict-origin-when-cross-origin';
    f.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox');
    f.style.cssText = 'display:block;width:100%;max-width:' + (parseInt(box.getAttribute('data-max'), 10) || 480) + 'px;height:168px;border:0;overflow:hidden;background:transparent;color-scheme:normal';
    f.setAttribute('scrolling', 'no');
    var a = box.querySelector('a');
    if (a) { a.style.cssText = 'display:block;font:12px/1.4 system-ui,sans-serif;margin:4px 0 0'; box.insertBefore(f, a); } else box.appendChild(f);
    frames[id] = f;
  }
  function all() { var l = document.querySelectorAll('div.hwd-record'); for (var i = 0; i < l.length; i++) mount(l[i]); }
  window.addEventListener('message', function (e) {
    if (e.origin !== origin || !e.data || e.data.hwd !== 'h' || !frames[e.data.id]) return;
    var h = Math.min(400, Math.max(120, parseInt(e.data.h, 10) || 168)); frames[e.data.id].style.height = h + 'px';
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
})();
